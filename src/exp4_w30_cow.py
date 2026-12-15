"""
Exp 4 Panel A1 + Per-PM Breakdown:
Strict Cold-Start Paired Comparison on W30 (8 profiles, 30 real SWE-smith tasks, 3 paired repeats)
using real Kernel OverlayFS CoW Sandbox (zero hardlink contamination!).
Compares:
  - P0-R (Native On-Demand + CoW Prepared View Reuse)
  - P2-R (NodeLite Native Pipelined k=2 BG + CoW Prepared View Reuse)
Alternating order across 3 repeats: [P0-R, P2-R], [P2-R, P0-R], [P0-R, P2-R].
"""
from __future__ import annotations
import json, shutil, statistics, sys, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, "/data/nodelite/src")
import nodelite_core as NC
import test_runner as TR

EXP = Path("/data/nodelite/repos/experiment_result")
INP = EXP / "20261127-CTDP-p6-fresh-state/input"
SOURCES = Path("/data/nodelite/sources")
WS_LOCK = Path("/data/nodelite/locks/ws_package-lock.json")
RUNS = Path("/data/nodelite/runs/exp4_w30_cow")
RESULTS = Path("/data/nodelite/results")

def load_w30():
    profiles = {p["profile_id"]: p for p in (json.loads(l) for l in (INP / "profile_manifest.jsonl").read_text().splitlines() if l.strip())}
    order = json.loads((INP / "task_order.json").read_text())
    selected = json.loads((INP / "selected_tasks.json").read_text())
    manifest = {r["task_id"]: r for r in (json.loads(l) for l in (INP / "task_manifest.jsonl").read_text().splitlines() if l.strip())}
    # Load axios re-baselined reference from joint pilot if present
    drift_path = EXP / "20261127-P2-RG-CostDB-joint-pilot/inputs/reference_drift.json"
    drift = json.loads(drift_path.read_text()) if drift_path.is_file() else {}
    tasks = []
    for item in order:
        pid = item["profile_id"]
        tid = item["instance_id"]
        entry = next(t for t in selected[pid] if t["instance_id"] == tid)
        ref = manifest[tid]
        tasks.append({
            "instance_id": tid,
            "profile_id": pid,
            "profile": profiles[pid],
            "files": item["files"],
            "patch": entry["patch"],
            "ref_failures": ref["reference_failures"],
        })
    return profiles, tasks, drift

def extra_locks_for(profile: dict) -> dict[str, Path] | None:
    if profile["repo"] == "ws":
        return {".": WS_LOCK}
    return None

def run_batch(method: str, repeat: int, tasks: list[dict], keep_final_views: bool = False) -> dict:
    run_root = RUNS / f"{method}-r{repeat}"
    if run_root.exists():
        shutil.rmtree(run_root)
    run_root.mkdir(parents=True)
    cache_root = run_root / "pm-cache"
    store = NC.ViewStore(run_root / "views", run_root / "staging")
    rollouts_dir = run_root / "rollouts"

    t0 = time.monotonic_ns()
    events = []
    records = []
    views: dict[str, Path] = {}
    futures: dict[str, any] = {}
    pool = ThreadPoolExecutor(max_workers=2)

    def ev(kind: str, **kw):
        events.append({"ts_s": round((time.monotonic_ns() - t0) / 1e9, 4), "event": kind, **kw})

    def prep_profile(profile: dict, bg: bool):
        ev("view_prepare_start", profile=profile["safe_profile_id"], pm=profile["package_manager"], bg=bg)
        src = SOURCES / profile["safe_profile_id"]
        v, meta = store.ensure_view(profile, src, cache_root, extra_locks=extra_locks_for(profile))
        ev("view_prepare_end", profile=profile["safe_profile_id"], pm=profile["package_manager"], bg=bg,
           ms=round(meta["build_ms"], 1), ok=meta["ok"], key=meta["key"], bytes=meta.get("bytes", 0))
        return v, meta

    def run_task(idx: int, task: dict, view_dir: Path, view_hit: bool):
        p = task["profile"]
        sb = NC.OverlaySandbox(p, SOURCES / p["safe_profile_id"], view_dir, rollouts_dir / f"{idx:02d}-{p['safe_profile_id']}")
        try:
            ws = sb.start()
            ap = TR.apply_patch(ws, task["patch"])
            ready = (ap.returncode == 0)
            exec_start_s = None
            tres = {"test_ms": 0.0, "rc": -1, "fails": [], "passes": 0}
            if ready:
                exec_start_s = (time.monotonic_ns() - t0) / 1e9
                ev("exec_start", idx=idx, profile=p["safe_profile_id"])
                tres = TR.run_targeted_tests(p, task["files"], sb, use_ns=True)
                ev("exec_end", idx=idx, profile=p["safe_profile_id"], ms=round(tres["test_ms"], 1))
            clean_ms = sb.cleanup()
        except Exception as e:
            clean_ms = sb.cleanup()
            raise RuntimeError(f"Task {idx} {task['instance_id']} error: {e}") from e
        rec = {
            "index": idx,
            "task_id": task["instance_id"],
            "profile_id": task["profile_id"],
            "safe_profile_id": p["safe_profile_id"],
            "view_hit": view_hit,
            "ready": ready,
            "attach_ms": round(sb.timings.get("attach_total_ms", 0.0), 2),
            "repo_copy_ms": round(sb.timings.get("repo_copy_ms", 0.0), 2),
            "nm_mount_ms": round(sb.timings.get("nm_mount_ms", 0.0), 2),
            "overlay_restore_ms": round(sb.timings.get("overlay_restore_ms", 0.0), 2),
            "test_ms": round(tres["test_ms"], 2),
            "cleanup_ms": round(clean_ms, 2),
            "rc": tres["rc"],
            "passes": tres["passes"],
            "n_fails": len(tres["fails"]),
            "fails": tres["fails"],
            "ref_exact_match": set(tres["fails"]) == set(task["ref_failures"]),
            "exec_start_s": round(exec_start_s, 4) if exec_start_s is not None else None,
            "finished_s": round((time.monotonic_ns() - t0) / 1e9, 4),
        }
        records.append(rec)
        return rec

    ev("run_start", method=method, repeat=repeat)
    seen_profiles = set()
    if method == "P0-R":
        for idx, task in enumerate(tasks):
            pid = task["profile_id"]
            hit = pid in views
            if not hit:
                v, m = prep_profile(task["profile"], bg=False)
                assert v is not None, f"Prep failed for {pid}: {m}"
                views[pid] = v
            run_task(idx, task, views[pid], hit)
    elif method == "P2-R":
        # 1st profile synchronously
        first = tasks[0]
        v0, m0 = prep_profile(first["profile"], bg=False)
        assert v0 is not None, f"Prep failed for {first['profile_id']}: {m0}"
        views[first["profile_id"]] = v0
        # Remaining unique profiles in first-need order submitted to k=2 bg workers
        rest_profiles = []
        seen = {first["profile_id"]}
        for t in tasks[1:]:
            if t["profile_id"] not in seen:
                seen.add(t["profile_id"])
                rest_profiles.append(t["profile"])
        for p in rest_profiles:
            futures[p["profile_id"]] = pool.submit(prep_profile, p, True)
        # Execute foreground strictly FIFO
        run_task(0, first, views[first["profile_id"]], False)
        for idx, task in enumerate(tasks[1:], 1):
            pid = task["profile_id"]
            if pid in views:
                hit = True
            else:
                f = futures.pop(pid)
                wt0 = time.monotonic_ns()
                ev("wait_start", idx=idx, profile=task["profile"]["safe_profile_id"])
                v, m = f.result()
                wait_ms = (time.monotonic_ns() - wt0) / 1e6
                ev("wait_end", idx=idx, profile=task["profile"]["safe_profile_id"], wait_ms=round(wait_ms, 2))
                assert v is not None, f"BG prep failed for {pid}: {m}"
                views[pid] = v
                hit = True
            run_task(idx, task, views[pid], hit)
        for f in list(futures.values()):
            f.result()

    pool.shutdown(wait=True)
    full_s = (time.monotonic_ns() - t0) / 1e9
    ev("run_end", full_s=round(full_s, 4))

    view_bytes = NC.du_bytes(run_root / "views")
    cache_bytes = NC.du_bytes(cache_root)
    wait_s = sum(e.get("wait_ms", 0.0) for e in events if e["event"] == "wait_end") / 1000.0
    ttfe_s = min((r["exec_start_s"] for r in records if r["exec_start_s"] is not None), default=None)

    # Optionally save views from the last P2-R run to /data/nodelite/views/w30_cow for Exp 3/5!
    if keep_final_views:
        dest = Path("/data/nodelite/views/w30_cow")
        if dest.exists():
            shutil.rmtree(dest)
        shutil.copytree(run_root / "views", dest, symlinks=True)

    # Clean up per-run disk except results json
    shutil.rmtree(run_root / "views", ignore_errors=True)
    shutil.rmtree(cache_root, ignore_errors=True)
    shutil.rmtree(run_root / "staging", ignore_errors=True)
    shutil.rmtree(rollouts_dir, ignore_errors=True)

    summary = {
        "method": method,
        "repeat": repeat,
        "full_s": round(full_s, 3),
        "ttfe_s": round(ttfe_s, 3) if ttfe_s is not None else None,
        "wait_s": round(wait_s, 3),
        "view_prepare_sum_s": round(sum(e.get("ms", 0.0) for e in events if e["event"] == "view_prepare_end") / 1000.0, 3),
        "attach_sum_s": round(sum(r["attach_ms"] for r in records) / 1000.0, 3),
        "nm_mount_mean_ms": round(statistics.mean(r["nm_mount_ms"] for r in records), 2),
        "repo_copy_mean_ms": round(statistics.mean(r["repo_copy_ms"] for r in records), 2),
        "test_sum_s": round(sum(r["test_ms"] for r in records) / 1000.0, 3),
        "cleanup_sum_s": round(sum(r["cleanup_ms"] for r in records) / 1000.0, 3),
        "attempted": len(records),
        "ref_exact_matches": sum(1 for r in records if r["ref_exact_match"]),
        "view_bytes": view_bytes,
        "cache_bytes": cache_bytes,
        "events": events,
        "records": records,
    }
    (run_root / "summary.json").write_text(json.dumps(summary, indent=2))
    print(f"[{method} r{repeat}] full={full_s:.2f}s ttfe={ttfe_s:.2f}s wait={wait_s:.2f}s attach_sum={summary['attach_sum_s']:.2f}s (nm_mount_avg={summary['nm_mount_mean_ms']:.2f}ms) exact_ref={summary['ref_exact_matches']}/30 views={view_bytes/1e9:.2f}GB", flush=True)
    return summary

def main():
    profiles, tasks, drift = load_w30()
    schedule = [(1, ["P0-R", "P2-R"]), (2, ["P2-R", "P0-R"]), (3, ["P0-R", "P2-R"])]
    all_runs = []
    for rep, methods in schedule:
        for m in methods:
            keep = (rep == 3 and m == "P2-R")
            s = run_batch(m, rep, tasks, keep_final_views=keep)
            all_runs.append(s)

    # Check cross-repeat consistency of failure sets across all 6 batches (catches any network drift cleanly!)
    by_task_fails = {}
    for s in all_runs:
        for r in s["records"]:
            by_task_fails.setdefault(r["task_id"], []).append(sorted(set(r["fails"])))
    consistent_tasks = sum(1 for v in by_task_fails.values() if all(x == v[0] for x in v))

    # Paired deltas
    paired = []
    for rep in (1, 2, 3):
        p0 = next(s for s in all_runs if s["method"] == "P0-R" and s["repeat"] == rep)
        p2 = next(s for s in all_runs if s["method"] == "P2-R" and s["repeat"] == rep)
        paired.append({
            "repeat": rep,
            "P0_R_s": p0["full_s"],
            "P2_R_s": p2["full_s"],
            "delta_s": round(p0["full_s"] - p2["full_s"], 3),
            "speedup": round(p0["full_s"] / p2["full_s"], 4),
        })

    out = {
        "host": "119.8.164.136 (32c, XFS reflink, OverlayFS CoW)",
        "paired": paired,
        "median_P0_R_s": round(statistics.median(x["P0_R_s"] for x in paired), 3),
        "median_P2_R_s": round(statistics.median(x["P2_R_s"] for x in paired), 3),
        "median_delta_s": round(statistics.median(x["delta_s"] for x in paired), 3),
        "median_speedup": round(statistics.median(x["speedup"] for x in paired), 4),
        "cross_batch_consistent_tasks": f"{consistent_tasks}/30",
        "runs": [{k: v for k, v in s.items() if k not in ("records", "events")} for s in all_runs],
    }
    (RESULTS / "exp4_w30_cow_paired.json").write_text(json.dumps(out, indent=2))
    print("\n=== EXP4_W30_COW_DONE ===", flush=True)
    print(json.dumps({k: v for k, v in out.items() if k != "runs"}, indent=2), flush=True)

if __name__ == "__main__":
    main()
