import hashlib, json, os, shutil, subprocess, sys, tempfile, threading, time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

BASE = Path("/mnt/data/users/xingkun/nodelite")
TMP_RUN = BASE / "tmp_run"
NODE18 = BASE / "toolchain/node/node-v18.20.8-linux-x64/bin"
SOURCES = BASE / "sources"
VIEWS = BASE / "views"
TARBALLS = BASE / "tarballs"
RESULTS = BASE / "results"
for d in (SOURCES, VIEWS, TARBALLS, RESULTS, TMP_RUN):
    d.mkdir(parents=True, exist_ok=True)

PROFILES = [
    {
        "name": "dayjs",
        "git_url": "https://github.com/iamkun/dayjs.git",
        "commit": "c8a264602a634b19f842b629bc566c322b3e5163",
        "install_cmd": "npm install --no-audit --no-fund",
        "test_cmd": "./node_modules/.bin/jest test/display.test.js --ci --runInBand --silent",
    },
    {
        "name": "axios",
        "git_url": "https://github.com/axios/axios.git",
        "commit": "ef36347fb559383b46974534022e849059958d07",
        "install_cmd": "npm install --no-audit --no-fund",
        "test_cmd": "./node_modules/.bin/mocha test/unit/utils/utils.js --timeout 30000 --exit",
    },
]

def base_env(home_dir: Path):
    e = dict(os.environ)
    e["PATH"] = f"{NODE18}:/usr/local/bin:/usr/bin:/bin"
    e["HOME"] = str(home_dir)
    e["TMPDIR"] = str(home_dir / "tmp")
    e["npm_config_cache"] = str(BASE / "pm-cache/npm")
    e["npm_config_userconfig"] = "/dev/null"
    e["CI"] = "1"
    e["NO_COLOR"] = "1"
    (home_dir / "tmp").mkdir(parents=True, exist_ok=True)
    return e

print("=== Preparing dayjs & axios views + tarballs on cluster-4090 ===", flush=True)
meta_stats = {}
for p in PROFILES:
    name = p["name"]
    src = SOURCES / name
    if not src.is_dir():
        with tempfile.TemporaryDirectory(dir=TMP_RUN) as td:
            subprocess.run(["git", "init", "-q", td], check=True)
            subprocess.run(["git", "-C", td, "fetch", "-q", "--depth=1", p["git_url"], p["commit"]], check=True)
            subprocess.run(["git", "-C", td, "checkout", "-q", "--detach", "FETCH_HEAD"], check=True)
            shutil.copytree(td, src, symlinks=True, ignore=shutil.ignore_patterns(".git"))
        print(f"  fetched {name}", flush=True)
    view = VIEWS / name
    if not (view / "node_modules").is_dir():
        build = TMP_RUN / f"build_{name}"
        if build.exists():
            shutil.rmtree(build)
        shutil.copytree(src, build, symlinks=True)
        t0 = time.perf_counter()
        proc = subprocess.run(
            ["sh", "-c", p["install_cmd"]],
            cwd=str(build), env=base_env(TMP_RUN / f"home_{name}"),
            capture_output=True, text=True, timeout=600,
        )
        assert proc.returncode == 0, proc.stderr[-500:]
        view.mkdir(parents=True, exist_ok=True)
        shutil.move(str(build / "node_modules"), str(view / "node_modules"))
        shutil.rmtree(build, ignore_errors=True)
        print(f"  built view {name} in {time.perf_counter()-t0:.1f}s", flush=True)
    tb = TARBALLS / f"{name}.tar.gz"
    if not tb.is_file():
        subprocess.run(["tar", "-czf", str(tb), "-C", str(view), "node_modules"], check=True)
    nm_files = sum(1 for _ in (view / "node_modules").rglob("*"))
    nm_bytes = int(subprocess.check_output(["du", "-sb", str(view / "node_modules")], text=True).split()[0])
    tb_bytes = tb.stat().st_size
    meta_stats[name] = {"nm_files": nm_files, "nm_bytes": nm_bytes, "tar_gz_bytes": tb_bytes}
    print(f"  {name}: files={nm_files}, view={nm_bytes/1e6:.1f}MB, tar.gz={tb_bytes/1e6:.1f}MB", flush=True)

# Verify rootless bwrap --overlay write isolation
print("\n=== Verifying rootless bwrap --overlay write isolation ===", flush=True)
test_file = next(
    f for f in sorted((VIEWS / "dayjs/node_modules").rglob("*.js"))
    if f.is_file() and not f.is_symlink() and f.stat().st_size > 100
)
rel_tf = test_file.relative_to(VIEWS / "dayjs/node_modules")
orig_sha = hashlib.sha256(test_file.read_bytes()).hexdigest()
iso_dir = TMP_RUN / "iso_bwrap"
if iso_dir.exists():
    shutil.rmtree(iso_dir)
ws = iso_dir / "ws"; up = iso_dir / "up"; wk = iso_dir / "wk"; hm = iso_dir / "hm"
shutil.copytree(SOURCES / "dayjs", ws, symlinks=True)
(ws / "node_modules").mkdir(exist_ok=True); up.mkdir(parents=True); wk.mkdir(parents=True); hm.mkdir(parents=True)
cmd = [
    "bwrap", "--ro-bind", "/", "/", "--dev", "/dev", "--proc", "/proc", "--unshare-pid",
    "--bind", str(iso_dir), str(iso_dir),
    "--overlay-src", str(VIEWS / "dayjs/node_modules"),
    "--overlay", str(up), str(wk), str(ws / "node_modules"),
    "--chdir", str(ws),
    "sh", "-c", f"echo //POISON_BWRAP >> node_modules/{rel_tf} && sha256sum node_modules/{rel_tf}",
]
r = subprocess.run(cmd, env=base_env(hm), capture_output=True, text=True, check=True)
sha_inside = r.stdout.strip().split()[0]
sha_after = hashlib.sha256(test_file.read_bytes()).hexdigest()
bwrap_iso_ok = (sha_inside != orig_sha) and (sha_after == orig_sha) and (up / rel_tf).is_file()
shutil.rmtree(iso_dir, ignore_errors=True)
print(f"ROOTLESS_BWRAP_ISOLATION_OK={bwrap_iso_ok} (inside_changed={sha_inside!=orig_sha}, lower_intact={sha_after==orig_sha})", flush=True)

def run_one_bwrap(idx: int, p: dict, run_root: Path):
    rdir = run_root / f"r{idx:03d}"
    ws = rdir / "ws"; up = rdir / "up"; wk = rdir / "wk"; hm = rdir / "hm"
    t0 = time.perf_counter()
    shutil.copytree(SOURCES / p["name"], ws, symlinks=True)
    t_repo = time.perf_counter() - t0
    (ws / "node_modules").mkdir(exist_ok=True); up.mkdir(parents=True); wk.mkdir(parents=True); hm.mkdir(parents=True)
    t_m0 = time.perf_counter()
    bwrap_base = [
        "bwrap", "--ro-bind", "/", "/", "--dev", "/dev", "--proc", "/proc", "--unshare-pid",
        "--bind", str(rdir), str(rdir),
        "--overlay-src", str(VIEWS / p["name"] / "node_modules"),
        "--overlay", str(up), str(wk), str(ws / "node_modules"),
        "--chdir", str(ws),
    ]
    pr = subprocess.run(bwrap_base + ["node", "-e", "process.exit(0)"], env=base_env(hm), capture_output=True, text=True, timeout=180)
    t_mount_init = time.perf_counter() - t_m0
    prep_s = time.perf_counter() - t0
    t_test0 = time.perf_counter()
    pt = subprocess.run(bwrap_base + ["sh", "-c", p["test_cmd"]], env=base_env(hm), capture_output=True, text=True, timeout=300)
    test_s = time.perf_counter() - t_test0
    t_c0 = time.perf_counter()
    shutil.rmtree(rdir, ignore_errors=True)
    clean_s = time.perf_counter() - t_c0
    return {"ok": pr.returncode == 0 and pt.returncode == 0, "prep_s": prep_s, "repo_s": t_repo, "mount_init_s": t_mount_init, "test_s": test_s, "clean_s": clean_s}

def run_one_tarball(idx: int, p: dict, run_root: Path, io_sem: threading.Semaphore):
    rdir = run_root / f"r{idx:03d}"
    ws = rdir / "ws"; hm = rdir / "hm"
    t0 = time.perf_counter()
    shutil.copytree(SOURCES / p["name"], ws, symlinks=True)
    t_repo = time.perf_counter() - t0
    hm.mkdir(parents=True, exist_ok=True)
    t_u0 = time.perf_counter()
    tb_path = TARBALLS / (p["name"] + ".tar.gz")
    with io_sem:
        subprocess.run(["tar", "-xzf", str(tb_path), "-C", str(ws)], check=True)
    t_unpack = time.perf_counter() - t_u0
    bwrap_base = [
        "bwrap", "--ro-bind", "/", "/", "--dev", "/dev", "--proc", "/proc", "--unshare-pid",
        "--bind", str(rdir), str(rdir), "--chdir", str(ws),
    ]
    pr = subprocess.run(bwrap_base + ["node", "-e", "process.exit(0)"], env=base_env(hm), capture_output=True, text=True, timeout=180)
    prep_s = time.perf_counter() - t0
    t_test0 = time.perf_counter()
    pt = subprocess.run(bwrap_base + ["sh", "-c", p["test_cmd"]], env=base_env(hm), capture_output=True, text=True, timeout=300)
    test_s = time.perf_counter() - t_test0
    t_c0 = time.perf_counter()
    shutil.rmtree(rdir, ignore_errors=True)
    clean_s = time.perf_counter() - t_c0
    return {"ok": pr.returncode == 0 and pt.returncode == 0, "prep_s": prep_s, "repo_s": t_repo, "unpack_s": t_unpack, "test_s": test_s, "clean_s": clean_s}

bench_rows = []
for n_env in (16, 32, 64, 128, 256):
    # Rootless bwrap OverlayFS
    rr = TMP_RUN / f"bwrap_{n_env}"
    if rr.exists(): shutil.rmtree(rr)
    rr.mkdir(parents=True)
    t0 = time.perf_counter()
    with ThreadPoolExecutor(max_workers=n_env) as ex:
        futs = [ex.submit(run_one_bwrap, i, PROFILES[i % 2], rr) for i in range(n_env)]
        res = [f.result() for f in as_completed(futs)]
    wall = time.perf_counter() - t0
    shutil.rmtree(rr, ignore_errors=True)
    avg_prep = sum(r["prep_s"] for r in res) / len(res)
    max_prep = max(r["prep_s"] for r in res)
    avg_repo = sum(r["repo_s"] for r in res) / len(res)
    avg_mnt = sum(r["mount_init_s"] for r in res) / len(res)
    avg_test = sum(r["test_s"] for r in res) / len(res)
    avg_clean = sum(r["clean_s"] for r in res) / len(res)
    ok_n = sum(1 for r in res if r["ok"])
    bench_rows.append({"method": "NodeLite-Rootless-bwrap", "n_env": n_env, "ok": ok_n, "batch_wall_s": round(wall, 3), "avg_prep_s": round(avg_prep, 3), "max_prep_s": round(max_prep, 3), "avg_repo_s": round(avg_repo, 3), "avg_mount_s": round(avg_mnt, 3), "avg_test_s": round(avg_test, 3), "avg_clean_s": round(avg_clean, 3)})
    print(f"[bwrap-overlay N={n_env:3d}] ok={ok_n}/{n_env} wall={wall:.2f}s avg_prep={avg_prep:.2f}s max_prep={max_prep:.2f}s avg_test={avg_test:.2f}s avg_clean={avg_clean:.2f}s", flush=True)

    # MiniSandbox-JS Tarball
    rr = TMP_RUN / f"tar_{n_env}"
    if rr.exists(): shutil.rmtree(rr)
    rr.mkdir(parents=True)
    io_sem = threading.Semaphore(16)
    t0 = time.perf_counter()
    try:
        with ThreadPoolExecutor(max_workers=n_env) as ex:
            futs = [ex.submit(run_one_tarball, i, PROFILES[i % 2], rr, io_sem) for i in range(n_env)]
            res = [f.result() for f in as_completed(futs)]
        wall = time.perf_counter() - t0
        avg_prep = sum(r["prep_s"] for r in res) / len(res)
        max_prep = max(r["prep_s"] for r in res)
        avg_repo = sum(r["repo_s"] for r in res) / len(res)
        avg_unp = sum(r["unpack_s"] for r in res) / len(res)
        avg_test = sum(r["test_s"] for r in res) / len(res)
        avg_clean = sum(r["clean_s"] for r in res) / len(res)
        ok_n = sum(1 for r in res if r["ok"])
        bench_rows.append({"method": "MiniSandbox-JS-Tarball", "n_env": n_env, "ok": ok_n, "batch_wall_s": round(wall, 3), "avg_prep_s": round(avg_prep, 3), "max_prep_s": round(max_prep, 3), "avg_repo_s": round(avg_repo, 3), "avg_unpack_s": round(avg_unp, 3), "avg_test_s": round(avg_test, 3), "avg_clean_s": round(avg_clean, 3)})
        print(f"[tarball-js    N={n_env:3d}] ok={ok_n}/{n_env} wall={wall:.2f}s avg_prep={avg_prep:.2f}s max_prep={max_prep:.2f}s avg_unpack={avg_unp:.2f}s avg_test={avg_test:.2f}s avg_clean={avg_clean:.2f}s", flush=True)
    except Exception as exc:
        wall = time.perf_counter() - t0
        bench_rows.append({"method": "MiniSandbox-JS-Tarball", "n_env": n_env, "ok": 0, "error": str(exc)[:300], "batch_wall_s": round(wall, 3)})
        print(f"[tarball-js    N={n_env:3d}] FAILED after {wall:.2f}s: {exc}", flush=True)
    finally:
        shutil.rmtree(rr, ignore_errors=True)
    # Save incremental progress after every N
    final = {"host": "FA002260 (64c, 247GiB, NVMe, rootless bwrap)", "meta": meta_stats, "bwrap_isolation_ok": bwrap_iso_ok, "rows": bench_rows}
    (RESULTS / "exp3_rootless_bwrap_concurrency.json").write_text(json.dumps(final, indent=2))

final = {"host": "FA002260 (64c, 247GiB, rootless bwrap)", "meta": meta_stats, "bwrap_isolation_ok": bwrap_iso_ok, "rows": bench_rows}
(RESULTS / "exp3_rootless_bwrap_concurrency.json").write_text(json.dumps(final, indent=2))
print("DONE_4090_ROOTLESS_CONCURRENCY", flush=True)
