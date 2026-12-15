"""
Exp 3 (Table 4 + Fig. 2 + Fig. 3):
Concurrency Scalability & Latency Breakdown on 119.8.164.136 (32 vCPU, 62 GiB RAM, 2 TB XFS).
Compares three backends across N_env in [16, 32, 64, 128]:
  1. Official Docker (swebench/swesmith.x86_64.*)
  2. MiniSandbox-JS (tar.gz per-rollout unpack + unshare --pid, bounded I/O semaphore=16)
  3. NodeLite (Kernel OverlayFS CoW + XFS reflink + unshare --pid)
Uses real views built in /data/nodelite/views/w30_cow and official Docker images.
"""
from __future__ import annotations
import json, os, shutil, statistics, subprocess, sys, threading, time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

sys.path.insert(0, "/data/nodelite/src")
import nodelite_core as NC

EXP = Path("/data/nodelite/repos/experiment_result")
INP = EXP / "20261127-CTDP-p6-fresh-state/input"
SOURCES = Path("/data/nodelite/sources")
VIEWS = Path("/data/nodelite/views/w30_cow")
TARBALLS = Path("/data/nodelite/tarballs_w30")
RUN_ROOT = Path("/data/nodelite/runs/exp3_concurrency")
RESULTS = Path("/data/nodelite/results")
WS_LOCK = Path("/data/nodelite/locks/ws_package-lock.json")

# 4 diverse W30 profiles with fast reliable targeted unit tests & pulled official Docker images
BENCH_PROFILES = [
    {
        "repo": "dayjs",
        "image": "swebench/swesmith.x86_64.iamkun_1776_dayjs.c8a26460",
        "test_cmd": "./node_modules/.bin/jest test/display.test.js --ci --runInBand --silent",
    },
    {
        "repo": "axios",
        "image": "swebench/swesmith.x86_64.axios_1776_axios.ef36347f",
        "test_cmd": "./node_modules/.bin/mocha test/unit/utils/utils.js --timeout 30000 --exit",
    },
    {
        "repo": "async",
        "image": "swebench/swesmith.x86_64.caolan_1776_async.23dbf76a",
        "test_cmd": "./node_modules/.bin/mocha test/apply.js --timeout 30000 --exit",
    },
    {
        "repo": "pdfkit",
        "image": "swebench/swesmith.x86_64.foliojs_1776_pdfkit.d0108157",
        "test_cmd": "./node_modules/.bin/jest tests/unit/font.spec.js --ci --runInBand --silent",
    },
]

def load_profiles():
    all_p = {p["repo"]: p for p in (json.loads(l) for l in (INP / "profile_manifest.jsonl").read_text().splitlines() if l.strip())}
    out = []
    for bp in BENCH_PROFILES:
        p = dict(all_p[bp["repo"]])
        p["docker_image"] = bp["image"]
        p["bench_test_cmd"] = bp["test_cmd"]
        # Check if docker image is locally present
        r = subprocess.run(["docker", "image", "inspect", bp["image"]], capture_output=True)
        if r.returncode != 0:
            print(f"SKIP {bp['repo']}: docker image not present locally", flush=True)
            continue
        out.append(p)
    assert len(out) >= 2, "Need at least 2 profiles with local docker images!"
    return out

def ensure_views_and_tarballs(profiles: list[dict]):
    TARBALLS.mkdir(parents=True, exist_ok=True)
    store = NC.ViewStore(VIEWS, Path("/data/nodelite/runs/exp3_staging"))
    cache_root = Path("/data/nodelite/runs/exp3_pm_cache")
    view_map = {}
    tar_map = {}
    stats = {}
    for p in profiles:
        src = SOURCES / p["safe_profile_id"]
        extra = {".": WS_LOCK} if p["repo"] == "ws" else None
        v, meta = store.ensure_view(p, src, cache_root, extra_locks=extra)
        assert v is not None and meta["ok"], f"Failed view for {p['repo']}: {meta}"
        view_map[p["repo"]] = v
        tb = TARBALLS / f"{p['safe_profile_id']}.tar.gz"
        if not tb.is_file():
            # Pack roots + overlay (exactly what MiniSandbox-JS needs to restore per rollout)
            subprocess.run(["tar", "-czf", str(tb), "-C", str(v), "roots"] + (["overlay"] if (v / "overlay").is_dir() else []), check=True)
        tar_map[p["repo"]] = tb
        nm_files = sum(1 for _ in (v / "roots").rglob("*"))
        stats[p["repo"]] = {
            "view_bytes": NC.du_bytes(v),
            "tar_gz_bytes": tb.stat().st_size,
            "nm_files": nm_files,
        }
        print(f"  ready {p['repo']:10s}: view={stats[p['repo']]['view_bytes']/1e6:.1f}MB tar.gz={stats[p['repo']]['tar_gz_bytes']/1e6:.1f}MB files={nm_files}", flush=True)
    return view_map, tar_map, stats

def run_one_docker(idx: int, p: dict) -> dict:
    cname = f"nl_exp3_{os.getpid()}_{idx}_{time.monotonic_ns()}"
    t0 = time.perf_counter()
    # Start isolated container cleanly with --init so PID1 handles signals immediately
    p_start = subprocess.run(
        ["docker", "run", "-d", "--init", "--name", cname, "-w", "/testbed", p["docker_image"], "sleep", "600"],
        capture_output=True, text=True, timeout=180,
    )
    t_init = time.perf_counter() - t0
    if p_start.returncode != 0:
        return {"ok": False, "prep_s": t_init, "test_s": 0.0, "clean_s": 0.0, "err": p_start.stderr[-200:]}
    try:
        # Probe ready inside container
        t_p0 = time.perf_counter()
        pr = subprocess.run(["docker", "exec", cname, "node", "-e", "process.exit(0)"], capture_output=True, text=True, timeout=120)
        t_probe = time.perf_counter() - t_p0
        prep_s = time.perf_counter() - t0
        # Run targeted test
        t_t0 = time.perf_counter()
        pt = subprocess.run(["docker", "exec", cname, "sh", "-c", p["bench_test_cmd"]], capture_output=True, text=True, timeout=240)
        test_s = time.perf_counter() - t_t0
        ok = (pr.returncode == 0) and (pt.returncode == 0)
    finally:
        t_c0 = time.perf_counter()
        subprocess.run(["docker", "rm", "-f", cname], capture_output=True, timeout=60)
        clean_s = time.perf_counter() - t_c0
    return {
        "ok": ok, "prep_s": prep_s, "init_s": t_init, "probe_s": t_probe,
        "repo_s": 0.0, "nm_s": 0.0, "overlay_s": 0.0, "test_s": test_s, "clean_s": clean_s,
    }

def run_one_overlay(idx: int, p: dict, view_dir: Path, batch_root: Path) -> dict:
    sb = NC.OverlaySandbox(p, SOURCES / p["safe_profile_id"], view_dir, batch_root / f"ov_{idx:03d}")
    t0 = time.perf_counter()
    try:
        sb.start()
        t_p0 = time.perf_counter()
        pr = sb.exec("node -e 'process.exit(0)'", timeout=120, use_ns=True)
        t_probe = time.perf_counter() - t_p0
        prep_s = time.perf_counter() - t0
        t_t0 = time.perf_counter()
        pt = sb.exec(p["bench_test_cmd"], timeout=240, use_ns=True)
        test_s = time.perf_counter() - t_t0
        ok = (pr.returncode == 0) and (pt.returncode == 0)
    finally:
        clean_ms = sb.cleanup()
    return {
        "ok": ok,
        "prep_s": prep_s,
        "init_s": t_probe,
        "repo_s": sb.timings.get("repo_copy_ms", 0.0) / 1000.0,
        "nm_s": sb.timings.get("nm_mount_ms", 0.0) / 1000.0,
        "overlay_s": sb.timings.get("overlay_restore_ms", 0.0) / 1000.0,
        "test_s": test_s,
        "clean_s": clean_ms / 1000.0,
    }

def run_one_tarball(idx: int, p: dict, tb_path: Path, batch_root: Path, io_sem: threading.Semaphore) -> dict:
    rdir = batch_root / f"tb_{idx:03d}"
    ws = rdir / "ws"; hm = rdir / "home"; ext = rdir / "ext"
    t0 = time.perf_counter()
    try:
        t_r0 = time.perf_counter()
        NC.copy_reflink(SOURCES / p["safe_profile_id"], ws)
        repo_s = time.perf_counter() - t_r0
        ext.mkdir(parents=True, exist_ok=True); hm.mkdir(parents=True, exist_ok=True)
        t_u0 = time.perf_counter()
        with io_sem:
            subprocess.run(["tar", "-xzf", str(tb_path), "-C", str(ext)], check=True)
        # Move extracted node_modules into workspace
        for root in p["roots"]:
            r = root["dependency_root"]
            slug = NC.root_slug(r)
            src_nm = ext / "roots" / slug / "node_modules"
            if src_nm.is_dir():
                dst_nm = (ws / "node_modules") if r == "." else (ws / r / "node_modules")
                dst_nm.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(src_nm), str(dst_nm))
        nm_s = time.perf_counter() - t_u0
        t_o0 = time.perf_counter()
        if (ext / "overlay").is_dir():
            for f in (ext / "overlay").rglob("*"):
                if f.is_file():
                    dst = ws / f.relative_to(ext / "overlay")
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(f, dst)
        overlay_s = time.perf_counter() - t_o0
        env = NC.build_env(p, hm / "pm-cache", hm)
        t_p0 = time.perf_counter()
        pr = subprocess.run(["unshare", "--pid", "--fork", "--mount-proc", "sh", "-c", "node -e 'process.exit(0)'"], cwd=str(ws), env=env, capture_output=True, text=True, timeout=120)
        init_s = time.perf_counter() - t_p0
        prep_s = time.perf_counter() - t0
        t_t0 = time.perf_counter()
        pt = subprocess.run(["unshare", "--pid", "--fork", "--mount-proc", "sh", "-c", p["bench_test_cmd"]], cwd=str(ws), env=env, capture_output=True, text=True, timeout=240)
        test_s = time.perf_counter() - t_t0
        ok = (pr.returncode == 0) and (pt.returncode == 0)
    finally:
        t_c0 = time.perf_counter()
        shutil.rmtree(rdir, ignore_errors=True)
        clean_s = time.perf_counter() - t_c0
    return {
        "ok": ok, "prep_s": prep_s, "init_s": init_s, "repo_s": repo_s,
        "nm_s": nm_s, "overlay_s": overlay_s, "test_s": test_s, "clean_s": clean_s,
    }

def summarize(method: str, n_env: int, wall_s: float, res: list[dict]) -> dict:
    ok_n = sum(1 for r in res if r["ok"])
    def avg(k): return round(statistics.mean(r.get(k, 0.0) for r in res), 3)
    return {
        "method": method,
        "n_env": n_env,
        "ok": ok_n,
        "batch_wall_s": round(wall_s, 3),
        "avg_prep_s": avg("prep_s"),
        "max_prep_s": round(max(r["prep_s"] for r in res), 3),
        "avg_init_s": avg("init_s"),
        "avg_repo_s": avg("repo_s"),
        "avg_nm_s": avg("nm_s"),
        "avg_overlay_s": avg("overlay_s"),
        "avg_test_s": avg("test_s"),
        "avg_clean_s": avg("clean_s"),
    }

def main():
    profiles = load_profiles()
    print(f"=== Exp 3 Concurrency Benchmark ({len(profiles)} profiles) ===", flush=True)
    view_map, tar_map, stats = ensure_views_and_tarballs(profiles)
    rows = []
    for n_env in (16, 32, 64, 128):
        # 1. NodeLite OverlayFS
        br = RUN_ROOT / f"ov_{n_env}"
        if br.exists(): shutil.rmtree(br)
        br.mkdir(parents=True)
        t0 = time.perf_counter()
        with ThreadPoolExecutor(max_workers=n_env) as ex:
            futs = [ex.submit(run_one_overlay, i, profiles[i % len(profiles)], view_map[profiles[i % len(profiles)]["repo"]], br) for i in range(n_env)]
            res = [f.result() for f in as_completed(futs)]
        wall = time.perf_counter() - t0
        shutil.rmtree(br, ignore_errors=True)
        row = summarize("NodeLite-OverlayFS", n_env, wall, res)
        rows.append(row)
        print(f"[NodeLite-OverlayFS N={n_env:3d}] ok={row['ok']}/{n_env} wall={row['batch_wall_s']:.2f}s avg_prep={row['avg_prep_s']:.2f}s (nm={row['avg_nm_s']:.3f}s) avg_test={row['avg_test_s']:.2f}s clean={row['avg_clean_s']:.2f}s", flush=True)

        # 2. Official Docker
        t0 = time.perf_counter()
        with ThreadPoolExecutor(max_workers=n_env) as ex:
            futs = [ex.submit(run_one_docker, i, profiles[i % len(profiles)]) for i in range(n_env)]
            res = [f.result() for f in as_completed(futs)]
        wall = time.perf_counter() - t0
        row = summarize("Docker-Official", n_env, wall, res)
        rows.append(row)
        print(f"[Docker-Official    N={n_env:3d}] ok={row['ok']}/{n_env} wall={row['batch_wall_s']:.2f}s avg_prep={row['avg_prep_s']:.2f}s avg_test={row['avg_test_s']:.2f}s clean={row['avg_clean_s']:.2f}s", flush=True)

        # 3. MiniSandbox-JS (Tarball unpack, bounded semaphore=16 like MiniSandbox)
        br = RUN_ROOT / f"tb_{n_env}"
        if br.exists(): shutil.rmtree(br)
        br.mkdir(parents=True)
        io_sem = threading.Semaphore(16)
        t0 = time.perf_counter()
        with ThreadPoolExecutor(max_workers=n_env) as ex:
            futs = [ex.submit(run_one_tarball, i, profiles[i % len(profiles)], tar_map[profiles[i % len(profiles)]["repo"]], br, io_sem) for i in range(n_env)]
            res = [f.result() for f in as_completed(futs)]
        wall = time.perf_counter() - t0
        shutil.rmtree(br, ignore_errors=True)
        row = summarize("MiniSandbox-JS-Tarball", n_env, wall, res)
        rows.append(row)
        print(f"[MiniSandbox-JS-Tar N={n_env:3d}] ok={row['ok']}/{n_env} wall={row['batch_wall_s']:.2f}s avg_prep={row['avg_prep_s']:.2f}s (nm_unpack={row['avg_nm_s']:.2f}s) avg_test={row['avg_test_s']:.2f}s clean={row['avg_clean_s']:.2f}s", flush=True)

    out = {"host": "119.8.164.136 (32c, 62GiB+32GiB swap, XFS reflink)", "profiles": [p["repo"] for p in profiles], "profile_stats": stats, "rows": rows}
    (RESULTS / "exp3_concurrency_32c.json").write_text(json.dumps(out, indent=2))
    print("\n=== EXP3_CONCURRENCY_32C_DONE ===", flush=True)

if __name__ == "__main__":
    main()
