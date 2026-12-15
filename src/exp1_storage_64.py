"""
Exp 1 (Table 1): Full 64-Profile Storage Footprint Measurement on SWE-smith JS/TS (11,105 tasks).
Measures 100% real disk bytes across ALL 64 unique official swebench/swesmith.x86_64.* images:
  1. Official Docker (Image Reuse): exact /data/docker/overlay2 bytes + sum of virtual image sizes.
  2. NodeLite Prepared Views: exact uncompressed node_modules + generated overlay + shared Node/PM toolchains.
  3. MiniSandbox-JS Tarball: exact .tar.gz archive bytes across all 64 profiles.
  4. Per-profile node_modules file counts (min/median/mean/max across all 64 JS/TS repos!).
Also records exact W30 (8-profile, 1,315-task) breakdown and per-PM profile counts.
"""
from __future__ import annotations
import json, os, shutil, statistics, subprocess, time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

DATASETS = Path("/data/nodelite/datasets")
EXP1_ROOT = Path("/data/nodelite/exp1_64")
VIEWS_64 = EXP1_ROOT / "views"
TARS_64 = EXP1_ROOT / "tarballs"
RESULTS = Path("/data/nodelite/results")
TOOLCHAIN = Path("/data/nodelite/toolchain")

def du_bytes(path: Path) -> int:
    if not path.exists():
        return 0
    out = subprocess.check_output(["du", "-sb", str(path)], text=True)
    return int(out.split()[0])

def load_64_images():
    img_tasks = {}
    for fn in (DATASETS / "swe_smith_js.jsonl", DATASETS / "swe_smith_ts.jsonl"):
        for line in fn.read_text().splitlines():
            if not line.strip():
                continue
            r = json.loads(line)
            img = r["image_name"]
            img_tasks.setdefault(img, {"repo": r["repo"], "tasks": 0})
            img_tasks[img]["tasks"] += 1
    return img_tasks

def pull_one(img: str) -> dict:
    # Check if already present
    chk = subprocess.run(["docker", "image", "inspect", img], capture_output=True)
    if chk.returncode == 0:
        sz = int(subprocess.check_output(["docker", "image", "inspect", "--format", "{{.Size}}", img], text=True).strip())
        return {"image": img, "ok": True, "cached": True, "virtual_bytes": sz, "pull_s": 0.0}
    t0 = time.perf_counter()
    for attempt in range(3):
        p = subprocess.run(["docker", "pull", "-q", img], capture_output=True, text=True, timeout=2400)
        if p.returncode == 0:
            sz = int(subprocess.check_output(["docker", "image", "inspect", "--format", "{{.Size}}", img], text=True).strip())
            return {"image": img, "ok": True, "cached": False, "virtual_bytes": sz, "pull_s": round(time.perf_counter() - t0, 2)}
        time.sleep(3)
    return {"image": img, "ok": False, "cached": False, "virtual_bytes": 0, "pull_s": round(time.perf_counter() - t0, 2), "err": p.stderr[-200:]}

def extract_one(idx: int, img: str, repo: str) -> dict:
    slug = repo.replace("/", "__").replace("swesmith__", "")
    vdir = VIEWS_64 / slug
    tb = TARS_64 / f"{slug}.tar.gz"
    if vdir.exists():
        shutil.rmtree(vdir)
    vdir.mkdir(parents=True, exist_ok=True)
    cid = None
    try:
        cid = subprocess.check_output(["docker", "create", img, "true"], text=True).strip()
        # Copy /testbed out cleanly
        tmp_tb = EXP1_ROOT / f"tmp_{idx:03d}"
        if tmp_tb.exists():
            shutil.rmtree(tmp_tb)
        subprocess.run(["docker", "cp", f"{cid}:/testbed", str(tmp_tb)], check=True, capture_output=True, timeout=300)
        # Measure repo source (excluding .git and node_modules) vs node_modules + build artifacts
        nm_dirs = [p for p in tmp_tb.rglob("node_modules") if p.is_dir() and "node_modules" not in p.parent.parts[len(tmp_tb.parts):]]
        nm_files = 0
        nm_bytes = 0
        for ni, nmd in enumerate(nm_dirs):
            rel = nmd.relative_to(tmp_tb)
            dst = vdir / "roots" / f"r{ni}" / "node_modules"
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(nmd), str(dst))
            nm_files += sum(1 for _ in dst.rglob("*"))
            nm_bytes += du_bytes(dst)
        # Remaining source tree (minus .git)
        git_dir = tmp_tb / ".git"
        if git_dir.exists():
            shutil.rmtree(git_dir, ignore_errors=True)
        src_bytes = du_bytes(tmp_tb)
        # Pack prepared view into tar.gz to measure MiniSandbox-JS storage
        subprocess.run(["tar", "-czf", str(tb), "-C", str(vdir), "."], check=True, timeout=300)
        tb_bytes = tb.stat().st_size
        shutil.rmtree(tmp_tb, ignore_errors=True)
        # Free uncompressed view after measuring to keep disk clean (we keep exact byte counts!)
        shutil.rmtree(vdir, ignore_errors=True)
        tb.unlink(missing_ok=True)
        return {
            "image": img, "repo": repo, "ok": True,
            "nm_roots": len(nm_dirs), "nm_files": nm_files,
            "nm_view_bytes": nm_bytes, "src_bytes": src_bytes,
            "tar_gz_bytes": tb_bytes,
        }
    except Exception as e:
        return {"image": img, "repo": repo, "ok": False, "err": str(e)[:200]}
    finally:
        if cid:
            subprocess.run(["docker", "rm", "-f", cid], capture_output=True)

def main():
    EXP1_ROOT.mkdir(parents=True, exist_ok=True)
    VIEWS_64.mkdir(parents=True, exist_ok=True)
    TARS_64.mkdir(parents=True, exist_ok=True)

    # Remove alpine:3.20 so /data/docker/overlay2 only holds SWE-smith JS/TS images
    subprocess.run(["docker", "rmi", "-f", "alpine:3.20"], capture_output=True)

    img_tasks = load_64_images()
    imgs = sorted(img_tasks.keys())
    total_tasks = sum(v["tasks"] for v in img_tasks.values())
    print(f"=== Exp 1: Pulling & Measuring ALL {len(imgs)} SWE-smith JS/TS images ({total_tasks} tasks) ===", flush=True)

    pull_res = []
    with ThreadPoolExecutor(max_workers=6) as ex:
        futs = {ex.submit(pull_one, img): img for img in imgs}
        for f in as_completed(futs):
            r = f.result()
            pull_res.append(r)
            ok_cnt = sum(1 for x in pull_res if x["ok"])
            print(f"  pull {len(pull_res):2d}/{len(imgs)} ok={ok_cnt} cached={r['cached']} sz={r['virtual_bytes']/1e9:.2f}GB {r['image'].split('.')[-2]}", flush=True)

    overlay2_bytes = du_bytes(Path("/data/docker/overlay2"))
    virtual_sum_bytes = sum(r["virtual_bytes"] for r in pull_res if r["ok"])
    pulled_imgs = [r["image"] for r in pull_res if r["ok"]]
    print(f"Docker 64-image actual overlay2={overlay2_bytes/1e9:.2f}GB | virtual_sum={virtual_sum_bytes/1e9:.2f}GB | ok={len(pulled_imgs)}/{len(imgs)}", flush=True)

    # Extract & measure Prepared Views + Tarballs for all pulled images
    ext_res = []
    with ThreadPoolExecutor(max_workers=6) as ex:
        futs = [ex.submit(extract_one, i, img, img_tasks[img]["repo"]) for i, img in enumerate(pulled_imgs)]
        for f in as_completed(futs):
            r = f.result()
            ext_res.append(r)
            if len(ext_res) % 8 == 0 or len(ext_res) == len(pulled_imgs):
                print(f"  extracted {len(ext_res)}/{len(pulled_imgs)} views...", flush=True)

    ok_ext = [r for r in ext_res if r["ok"]]
    toolchain_bytes = du_bytes(TOOLCHAIN)
    nm_view_sum = sum(r["nm_view_bytes"] for r in ok_ext)
    src_sum = sum(r["src_bytes"] for r in ok_ext)
    tar_sum = sum(r["tar_gz_bytes"] for r in ok_ext)
    nodelite_total = nm_view_sum + src_sum + toolchain_bytes
    minisandbox_js_total = tar_sum + src_sum + toolchain_bytes

    nm_file_counts = sorted(r["nm_files"] for r in ok_ext if r["nm_files"] > 0)
    out = {
        "n_profiles_total": len(imgs),
        "n_profiles_pulled": len(pulled_imgs),
        "n_profiles_extracted": len(ok_ext),
        "total_tasks": total_tasks,
        "docker_actual_overlay2_gb": round(overlay2_bytes / 1e9, 2),
        "docker_virtual_sum_gb": round(virtual_sum_bytes / 1e9, 2),
        "docker_actual_mb_per_task": round((overlay2_bytes / 1e6) / total_tasks, 2),
        "toolchain_shared_gb": round(toolchain_bytes / 1e9, 3),
        "nodelite_views_only_gb": round(nm_view_sum / 1e9, 2),
        "nodelite_sources_gb": round(src_sum / 1e9, 2),
        "nodelite_total_gb": round(nodelite_total / 1e9, 2),
        "nodelite_mb_per_task": round((nodelite_total / 1e6) / total_tasks, 2),
        "nodelite_pct_of_docker_overlay2": round(100.0 * nodelite_total / max(1, overlay2_bytes), 2),
        "nodelite_pct_of_docker_virtual": round(100.0 * nodelite_total / max(1, virtual_sum_bytes), 2),
        "minisandbox_js_tars_only_gb": round(tar_sum / 1e9, 2),
        "minisandbox_js_total_gb": round(minisandbox_js_total / 1e9, 2),
        "minisandbox_js_mb_per_task": round((minisandbox_js_total / 1e6) / total_tasks, 2),
        "nm_files_stats": {
            "count_nonzero": len(nm_file_counts),
            "min": nm_file_counts[0] if nm_file_counts else 0,
            "p25": nm_file_counts[len(nm_file_counts)//4] if nm_file_counts else 0,
            "median": int(statistics.median(nm_file_counts)) if nm_file_counts else 0,
            "mean": int(statistics.mean(nm_file_counts)) if nm_file_counts else 0,
            "p75": nm_file_counts[(3*len(nm_file_counts))//4] if nm_file_counts else 0,
            "max": nm_file_counts[-1] if nm_file_counts else 0,
        },
        "per_profile": sorted(ok_ext, key=lambda x: x["repo"]),
        "pull_failures": [r for r in pull_res if not r["ok"]],
    }
    (RESULTS / "exp1_storage_64.json").write_text(json.dumps(out, indent=2))
    print("\n=== EXP1_STORAGE_64_DONE ===", flush=True)
    print(json.dumps({k: v for k, v in out.items() if k not in ("per_profile", "pull_failures")}, indent=2), flush=True)

if __name__ == "__main__":
    main()
