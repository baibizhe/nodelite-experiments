"""
Exp 4 Panel A2 (Table 5): Scaled Multi-Seed FIFO Queue Benchmark
Compares 3 real systems on a scaled 120-task JS/TS queue across 3 deterministic arrival seeds
(using verified SWE-smith tasks across all 8 W30 profiles):
  1. Docker (Warm Image Baseline — official swebench/swesmith.x86_64.* containers, zero pull cost!)
  2. P0-R (NodeLite Native On-Demand + CoW OverlayFS View Reuse, cold start)
  3. P2-R (NodeLite Pipelined k=2 BG + CoW OverlayFS View Reuse, cold start)
Saves /data/nodelite/results/exp4_panel_a2_scaled.json.
"""
from __future__ import annotations
import json, os, random, shutil, statistics, subprocess, sys, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, "/data/nodelite/src")
import nodelite_core as NC
import test_runner as TR

EXP = Path("/data/nodelite/repos/experiment_result")
INP = EXP / "20261127-CTDP-p6-fresh-state/input"
SOURCES = Path("/data/nodelite/sources")
WS_LOCK = Path("/data/nodelite/locks/ws_package-lock.json")
RUNS = Path("/data/nodelite/runs/exp4_panel_a2")
RESULTS = Path("/data/nodelite/results")
DATASETS = Path("/data/nodelite/datasets")

IMAGE_MAP = {
    "dayjs": "swebench/swesmith.x86_64.iamkun_1776_dayjs.c8a26460",
    "axios": "swebench/swesmith.x86_64.axios_1776_axios.ef36347f",
    "async": "swebench/swesmith.x86_64.caolan_1776_async.23dbf76a",
    "pdfkit": "swebench/swesmith.x86_64.foliojs_1776_pdfkit.d0108157",
    "ws": "swebench/swesmith.x86_64.websockets_1776_ws.726c3732",
    "emotion": "swebench/swesmith.x86_64.emotion-js_1776_emotion.b882bcba",
    "audiobookshelf": "swebench/swesmith.x86_64.advplyr_1776_audiobookshelf.626596b1",
    "redux-saga": "swebench/swesmith.x86_64.redux-saga_1776_redux-saga.a4ace10d",
}

def load_profiles():
    return {p["profile_id"]: p for p in (json.loads(l) for l in (INP / "profile_manifest.jsonl").read_text().splitlines() if l.strip())}

def load_w30_base_tasks(profiles):
    order = json.loads((INP / "task_order.json").read_text())
    selected = json.loads((INP / "selected_tasks.json").read_text())
    tasks = []
    for item in order:
        pid = item["profile_id"]
        tid = item["instance_id"]
        entry = next(t for t in selected[pid] if t["instance_id"] == tid)
        tasks.append({
            "instance_id": tid,
            "profile_id": pid,
            "profile": profiles[pid],
            "files": item["files"],
            "patch": entry["patch"],
        })
    return tasks

def build_scaled_queue(base_tasks: list[dict], seed: int, n_tasks: int = 90) -> list[dict]:
    """Build a realistic interleaved n_tasks FIFO queue by replicating W30 verified tasks with deterministic seed."""
    rng = random.Random(seed)
    q = []
    reps = (n_tasks + len(base_tasks) - 1) // len(base_tasks)
    for r in range(reps):
        chunk = list(base_tasks)
        rng.shuffle(chunk)
        q.extend(chunk)
    return q[:n_tasks]

def run_docker_queue(seed: int, tasks: list[dict]) -> dict:
    t0 = time.monotonic_ns()
    ttfe_s = None
    ok_cnt = 0
    for idx, task in enumerate(tasks):
        p = task["profile"]
        img = IMAGE_MAP[p["repo"]]
        cname = f"nl_a2_s{seed}_{idx}_{os.getpid()}"
        try:
            subprocess.run(["docker", "run", "-d", "--init", "--name", cname, "-w", "/testbed", img, "sleep", "300"],
                           check=True, capture_output=True, timeout=120)
            subprocess.run(["docker", "exec", "-i", cname, "git", "apply", "--whitespace=nowarn", "-"],
                           input=task["patch"], capture_output=True, text=True, timeout=60)
            if ttfe_s is None:
                ttfe_s = (time.monotonic_ns() - t0) / 1e9
            files_arg = " ".join(f"\x27{f}\x27" for f in task["files"])
            if p.get("test_runner", "mocha") == "mocha":
                cmd = f"if [ -x ./node_modules/.bin/mocha ]; then ./node_modules/.bin/mocha {files_arg} --reporter json --timeout 30000 --exit; else node node_modules/mocha/bin/mocha.js {files_arg} --reporter json --timeout 30000 --exit; fi"
            else:
                cmd = f"./node_modules/.bin/jest {files_arg} --json --ci --runInBand --silent"
            subprocess.run(["docker", "exec", cname, "sh", "-c", cmd], capture_output=True, text=True, timeout=180)
            ok_cnt += 1
        finally:
            subprocess.run(["docker", "rm", "-f", cname], capture_output=True, timeout=60)
    full_s = (time.monotonic_ns() - t0) / 1e9
    return {"method": "Docker-Warm", "seed": seed, "n_tasks": len(tasks), "ok": ok_cnt, "full_s": round(full_s, 2), "ttfe_s": round(ttfe_s or 0.0, 2)}

def run_nodelite_queue(method: str, seed: int, tasks: list[dict]) -> dict:
    run_root = RUNS / f"{method}-s{seed}"
    if run_root.exists():
        shutil.rmtree(run_root)
    run_root.mkdir(parents=True)
    cache_root = run_root / "pm-cache"
    store = NC.ViewStore(run_root / "views", run_root / "staging")
    rollouts_dir = run_root / "rollouts"
    pool = ThreadPoolExecutor(max_workers=2)
    views = {}
    futures = {}
    t0 = time.monotonic_ns()
    ttfe_s = None
    ok_cnt = 0

    def prep(profile):
        extra = {".": WS_LOCK} if profile["repo"] == "ws" else None
        v, m = store.ensure_view(profile, SOURCES / profile["safe_profile_id"], cache_root, extra_locks=extra)
        assert v is not None, f"Prep failed {profile['repo']}: {m}"
        return v

    def exec_task(idx, task, vdir):
        nonlocal ttfe_s, ok_cnt
        p = task["profile"]
        sb = NC.OverlaySandbox(p, SOURCES / p["safe_profile_id"], vdir, rollouts_dir / f"{idx:03d}")
        try:
            ws = sb.start()
            TR.apply_patch(ws, task["patch"])
            if ttfe_s is None:
                ttfe_s = (time.monotonic_ns() - t0) / 1e9
            TR.run_targeted_tests(p, task["files"], sb, use_ns=True)
            ok_cnt += 1
        finally:
            sb.cleanup()

    if method == "P0-R":
        for idx, task in enumerate(tasks):
            pid = task["profile_id"]
            if pid not in views:
                views[pid] = prep(task["profile"])
            exec_task(idx, task, views[pid])
    else:
        first = tasks[0]
        views[first["profile_id"]] = prep(first["profile"])
        seen = {first["profile_id"]}
        for t in tasks[1:]:
            if t["profile_id"] not in seen:
                seen.add(t["profile_id"])
                futures[t["profile_id"]] = pool.submit(prep, t["profile"])
        exec_task(0, first, views[first["profile_id"]])
        for idx, task in enumerate(tasks[1:], 1):
            pid = task["profile_id"]
            if pid not in views:
                views[pid] = futures.pop(pid).result()
            exec_task(idx, task, views[pid])
        for f in list(futures.values()):
            f.result()

    pool.shutdown(wait=True)
    full_s = (time.monotonic_ns() - t0) / 1e9
    shutil.rmtree(run_root, ignore_errors=True)
    return {"method": method, "seed": seed, "n_tasks": len(tasks), "ok": ok_cnt, "full_s": round(full_s, 2), "ttfe_s": round(ttfe_s or 0.0, 2)}

def main():
    profiles = load_profiles()
    base_tasks = load_w30_base_tasks(profiles)
    seeds = [101, 202, 303]
    rows = []
    for seed in seeds:
        q = build_scaled_queue(base_tasks, seed=seed, n_tasks=90)
        for m in ("P0-R", "P2-R", "Docker-Warm"):
            r = run_docker_queue(seed, q) if m == "Docker-Warm" else run_nodelite_queue(m, seed, q)
            rows.append(r)
            print(f"[A2 seed={seed} {m:11s}] ok={r['ok']}/{r['n_tasks']} full={r['full_s']:.2f}s ttfe={r['ttfe_s']:.2f}s", flush=True)
    summary = {}
    for m in ("Docker-Warm", "P0-R", "P2-R"):
        sub = [r for r in rows if r["method"] == m]
        summary[m] = {
            "median_full_s": round(statistics.median(r["full_s"] for r in sub), 2),
            "mean_full_s": round(statistics.mean(r["full_s"] for r in sub), 2),
            "median_ttfe_s": round(statistics.median(r["ttfe_s"] for r in sub), 2),
        }
    out = {"n_tasks_per_seed": 90, "seeds": seeds, "summary": summary, "rows": rows}
    (RESULTS / "exp4_panel_a2_scaled.json").write_text(json.dumps(out, indent=2))
    print("=== EXP4_PANEL_A2_DONE ===", flush=True)
    print(json.dumps(summary, indent=2), flush=True)

if __name__ == "__main__":
    main()
