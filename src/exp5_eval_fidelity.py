"""
Exp 5 (Table 6 + Appendix Fig. 4) & Verified Task Split Builder:
Evaluates real SWE-smith JS/TS tasks across all 8 W30 repos identically in:
  - Official Docker (swebench/swesmith.x86_64.*)  -> Verify-c
  - NodeLite OverlayFS CoW Sandbox                -> Verify-n
Tests BOTH Buggy state (patch applied -> expects FAIL) and Golden state (clean commit -> expects PASS),
measuring exact TP, TN, FP, FN, Exception, exact failure-set agreement, and saving 3 side-by-side
raw terminal transcripts for Appendix Fig. 4.
Also writes /data/nodelite/datasets/w30_verified_tasks.json (Train / Held-out Eval split) for Exp. 2 RL!
"""
from __future__ import annotations
import json, os, random, re, shutil, subprocess, sys, time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

sys.path.insert(0, "/data/nodelite/src")
import nodelite_core as NC
import test_runner as TR

EXP = Path("/data/nodelite/repos/experiment_result")
INP = EXP / "20261127-CTDP-p6-fresh-state/input"
SOURCES = Path("/data/nodelite/sources")
VIEWS = Path("/data/nodelite/views/w30_cow")
RUNS = Path("/data/nodelite/runs/exp5_fidelity")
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

def load_profiles_and_views():
    profiles = {}
    for l in (INP / "profile_manifest.jsonl").read_text().splitlines():
        if l.strip():
            p = json.loads(l)
            profiles[p["repo"]] = p
            profiles[p["profile_id"]] = p
    views = {}
    for mf in VIEWS.glob("*/manifest.json"):
        m = json.loads(mf.read_text())
        repo = m["profile_id"].split("__")[-1].split(".")[0]
        views[repo] = mf.parent
    return profiles, views

def find_test_files_for_repo(src_dir: Path) -> list[tuple[str, str]]:
    """Return list of (rel_path, content) for candidate test files in repo."""
    out = []
    for f in sorted(src_dir.rglob("*")):
        if not f.is_file():
            continue
        rel = f.relative_to(src_dir).as_posix()
        if "node_modules/" in rel or rel.startswith(".git/"):
            continue
        if not any(rel.endswith(ext) for ext in (".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs")):
            continue
        low = rel.lower()
        if any(k in low for k in ("test", "spec", "__tests__")):
            try:
                txt = f.read_text(errors="ignore")
                out.append((rel, txt))
            except Exception:
                pass
    return out

def extract_patch_files(patch_text: str) -> list[str]:
    files = []
    for line in patch_text.splitlines():
        if line.startswith("+++ b/"):
            f = line[6:].strip()
            if f not in files:
                files.append(f)
    return files

def map_task_to_test_files(task: dict, repo_tests: list[tuple[str, str]], known_w30_files: dict[str, list[str]]) -> list[str]:
    tid = task["instance_id"]
    if tid in known_w30_files:
        return known_w30_files[tid]
    f2p = task.get("FAIL_TO_PASS") or []
    matched = []
    for tname in f2p:
        # Match longest descriptive segment of test name in test files
        parts = [seg.strip() for seg in re.split(r"[:>]|  +", tname) if len(seg.strip()) >= 6]
        cands = sorted(set(parts + [tname]), key=len, reverse=True)
        found = None
        for cand in cands:
            for rel, txt in repo_tests:
                if cand in txt:
                    found = rel
                    break
            if found:
                break
        if found and found not in matched:
            matched.append(found)
    return matched[:3]

def run_in_nodelite(profile: dict, view_dir: Path, test_files: list[str], bug_patch: str, tag: str) -> dict:
    rdir = RUNS / f"nl_{tag}"
    sb = NC.OverlaySandbox(profile, SOURCES / profile["safe_profile_id"], view_dir, rdir)
    t0 = time.perf_counter()
    try:
        ws = sb.start()
        if bug_patch.strip():
            ap = TR.apply_patch(ws, bug_patch)
            if ap.returncode != 0:
                return {"ok": False, "exception": True, "err": f"patch_fail:{ap.stderr[:120]}", "passed": False, "fails": [], "passes": 0, "wall_s": round(time.perf_counter()-t0, 3), "raw": ap.stderr[:1500]}
        runner = profile.get("test_runner", "mocha")
        files_arg = " ".join(f"\x27{f}\x27" for f in test_files)
        if runner == "mocha":
            cmd = f"if [ -x ./node_modules/.bin/mocha ]; then ./node_modules/.bin/mocha {files_arg} --reporter json --timeout 30000 --exit; else node node_modules/mocha/bin/mocha.js {files_arg} --reporter json --timeout 30000 --exit; fi"
            pr = sb.exec(cmd, timeout=120, use_ns=True)
            fails, passes = TR.parse_mocha(pr.stdout)
            raw = (pr.stdout[:2000] + "\n" + pr.stderr[:1000]).strip()
        else:
            res_file = rdir / "jest_out.json"
            cmd = f"./node_modules/.bin/jest {files_arg} --json --outputFile=\x27{res_file}\x27 --ci --runInBand --silent"
            pr = sb.exec(cmd, timeout=120, use_ns=True)
            fails, passes = TR.parse_jest(res_file)
            raw = (pr.stderr[:2000] + "\n" + pr.stdout[:1000]).strip()
        passed = (pr.returncode == 0) and (passes > 0) and (len(fails) == 0)
        exc = (passes == 0 and len(fails) == 0)
        return {"ok": True, "exception": exc, "passed": passed, "rc": pr.returncode, "passes": passes, "fails": sorted(set(fails)), "wall_s": round(time.perf_counter()-t0, 3), "raw": raw}
    except Exception as e:
        return {"ok": False, "exception": True, "err": str(e)[:200], "passed": False, "fails": [], "passes": 0, "wall_s": round(time.perf_counter()-t0, 3), "raw": str(e)[:1000]}
    finally:
        sb.cleanup()

def run_in_docker(profile: dict, test_files: list[str], bug_patch: str, tag: str) -> dict:
    img = IMAGE_MAP[profile["repo"]]
    cname = f"nl_exp5_{tag}_{os.getpid()}"
    t0 = time.perf_counter()
    try:
        ps = subprocess.run(["docker", "run", "-d", "--init", "--name", cname, "-w", "/testbed", img, "sleep", "300"], capture_output=True, text=True, timeout=120)
        if ps.returncode != 0:
            return {"ok": False, "exception": True, "err": ps.stderr[:200], "passed": False, "fails": [], "passes": 0, "wall_s": round(time.perf_counter()-t0, 3), "raw": ps.stderr[:1000]}
        if bug_patch.strip():
            ap = subprocess.run(["docker", "exec", "-i", cname, "git", "apply", "--whitespace=nowarn", "-"], input=bug_patch, capture_output=True, text=True, timeout=60)
            if ap.returncode != 0:
                return {"ok": False, "exception": True, "err": f"patch_fail:{ap.stderr[:120]}", "passed": False, "fails": [], "passes": 0, "wall_s": round(time.perf_counter()-t0, 3), "raw": ap.stderr[:1500]}
        runner = profile.get("test_runner", "mocha")
        files_arg = " ".join(f"\x27{f}\x27" for f in test_files)
        if runner == "mocha":
            cmd = f"if [ -x ./node_modules/.bin/mocha ]; then ./node_modules/.bin/mocha {files_arg} --reporter json --timeout 30000 --exit; else node node_modules/mocha/bin/mocha.js {files_arg} --reporter json --timeout 30000 --exit; fi"
            pr = subprocess.run(["docker", "exec", cname, "sh", "-c", cmd], capture_output=True, text=True, timeout=120)
            fails, passes = TR.parse_mocha(pr.stdout)
            raw = (pr.stdout[:2000] + "\n" + pr.stderr[:1000]).strip()
        else:
            cmd = f"./node_modules/.bin/jest {files_arg} --json --outputFile=/tmp/jest_out.json --ci --runInBand --silent; EC=$?; echo '===JEST_JSON==='; cat /tmp/jest_out.json 2>/dev/null; exit $EC"
            pr = subprocess.run(["docker", "exec", cname, "sh", "-c", cmd], capture_output=True, text=True, timeout=120)
            fails, passes = [], 0
            if "===JEST_JSON===" in pr.stdout:
                jtxt = pr.stdout.split("===JEST_JSON===", 1)[1].strip()
                try:
                    data = json.loads(jtxt[jtxt.index("{"):])
                    for tr in data.get("testResults", []):
                        for a in tr.get("assertionResults", []):
                            if a.get("status") == "failed":
                                fails.append(a.get("fullName") or a.get("title") or "")
                            elif a.get("status") == "passed":
                                passes += 1
                except Exception:
                    pass
            raw = (pr.stderr[:2000] + "\n" + pr.stdout.split("===JEST_JSON===")[0][:1000]).strip()
        passed = (pr.returncode == 0) and (passes > 0) and (len(fails) == 0)
        exc = (passes == 0 and len(fails) == 0)
        return {"ok": True, "exception": exc, "passed": passed, "rc": pr.returncode, "passes": passes, "fails": sorted(set(fails)), "wall_s": round(time.perf_counter()-t0, 3), "raw": raw}
    except Exception as e:
        return {"ok": False, "exception": True, "err": str(e)[:200], "passed": False, "fails": [], "passes": 0, "wall_s": round(time.perf_counter()-t0, 3), "raw": str(e)[:1000]}
    finally:
        subprocess.run(["docker", "rm", "-f", cname], capture_output=True, timeout=60)

def eval_pair(idx: int, item: dict, profile: dict, view_dir: Path, mode: str) -> dict:
    bug_patch = item["patch"] if mode == "buggy" else ""
    tag = f"{idx:03d}_{mode}_{profile['repo']}"
    dc = run_in_docker(profile, item["test_files"], bug_patch, tag)
    nl = run_in_nodelite(profile, view_dir, item["test_files"], bug_patch, tag)
    agree_verdict = (dc["passed"] == nl["passed"]) and (not dc["exception"]) and (not nl["exception"])
    agree_fails = (dc["fails"] == nl["fails"])
    return {
        "instance_id": item["instance_id"],
        "repo": profile["repo"],
        "mode": mode,
        "test_files": item["test_files"],
        "docker": {k: v for k, v in dc.items() if k != "raw"},
        "nodelite": {k: v for k, v in nl.items() if k != "raw"},
        "agree_verdict": agree_verdict,
        "agree_fails": agree_fails,
        "docker_raw": dc.get("raw", "") if idx < 12 else "",
        "nodelite_raw": nl.get("raw", "") if idx < 12 else "",
    }

def main():
    if RUNS.exists():
        shutil.rmtree(RUNS)
    RUNS.mkdir(parents=True)
    profiles, views = load_profiles_and_views()
    print(f"Loaded {len(views)} views: {sorted(views.keys())}", flush=True)

    # Known W30 task -> files mapping
    w30_order = json.loads((INP / "task_order.json").read_text())
    known_w30_files = {x["instance_id"]: x["files"] for x in w30_order}

    # Index test files for each repo
    repo_tests = {repo: find_test_files_for_repo(SOURCES / profiles[repo]["safe_profile_id"]) for repo in views}

    # Gather all W30 tasks from SWE-smith JS/TS JSONLs with valid mapped test_files & single/small patch
    by_repo: dict[str, list[dict]] = {r: [] for r in views}
    for fn in (DATASETS / "swe_smith_js.jsonl", DATASETS / "swe_smith_ts.jsonl"):
        for line in fn.read_text().splitlines():
            if not line.strip():
                continue
            r = json.loads(line)
            repo = r["repo"].split("__")[-1].split(".")[0]
            if repo not in by_repo:
                continue
            tfiles = map_task_to_test_files(r, repo_tests[repo], known_w30_files)
            if not tfiles:
                continue
            pfiles = extract_patch_files(r.get("patch", ""))
            if not pfiles:
                continue
            by_repo[repo].append({
                "instance_id": r["instance_id"],
                "repo": repo,
                "profile_id": r["repo"],
                "problem_statement": r.get("problem_statement", ""),
                "patch": r.get("patch", ""),
                "patch_files": pfiles,
                "test_files": tfiles,
                "FAIL_TO_PASS": r.get("FAIL_TO_PASS", []),
                "PASS_TO_PASS": r.get("PASS_TO_PASS", [])[:5],
            })

    print("Mapped candidate tasks per repo:", {k: len(v) for k, v in sorted(by_repo.items())}, flush=True)

    # Build deterministic selection: up to 15 tasks/repo for Exp 5 (120 tasks x 2 modes = 240 evaluations!)
    # Prioritize W30 tasks first, then deterministic shuffle
    rng = random.Random(42)
    selected_exp5 = []
    all_verified_pool = []
    for repo in sorted(by_repo.keys()):
        items = by_repo[repo]
        w30_first = [x for x in items if x["instance_id"] in known_w30_files]
        others = [x for x in items if x["instance_id"] not in known_w30_files]
        rng.shuffle(others)
        ordered = w30_first + others
        selected_exp5.extend(ordered[:15])
        all_verified_pool.extend(ordered[:50])

    print(f"Running Exp 5 Fidelity on {len(selected_exp5)} unique tasks x 2 states (buggy + golden) = {len(selected_exp5)*2} paired Docker vs NodeLite evals...", flush=True)

    jobs = []
    for idx, item in enumerate(selected_exp5):
        jobs.append((idx * 2, item, "buggy"))
        jobs.append((idx * 2 + 1, item, "golden"))

    results = []
    t_start = time.perf_counter()
    with ThreadPoolExecutor(max_workers=8) as ex:
        futs = [ex.submit(eval_pair, jidx, item, profiles[item["repo"]], views[item["repo"]], mode) for jidx, item, mode in jobs]
        for f in as_completed(futs):
            r = f.result()
            results.append(r)
            if len(results) % 20 == 0 or len(results) == len(jobs):
                ag = sum(1 for x in results if x["agree_verdict"])
                print(f"  progress {len(results)}/{len(jobs)} | agree_verdict={ag}/{len(results)} ({100*ag/len(results):.1f}%) elapsed={time.perf_counter()-t_start:.1f}s", flush=True)

    results.sort(key=lambda x: (x["repo"], x["instance_id"], x["mode"]))

    # Aggregate Table 6 metrics
    def agg(sub):
        n = len(sub)
        vc = sum(1 for x in sub if x["docker"]["passed"])
        vn = sum(1 for x in sub if x["nodelite"]["passed"])
        tp = sum(1 for x in sub if x["docker"]["passed"] and x["nodelite"]["passed"])
        tn = sum(1 for x in sub if (not x["docker"]["passed"]) and (not x["nodelite"]["passed"]) and (not x["docker"]["exception"]) and (not x["nodelite"]["exception"]))
        fp = sum(1 for x in sub if (not x["docker"]["passed"]) and x["nodelite"]["passed"])
        fn = sum(1 for x in sub if x["docker"]["passed"] and (not x["nodelite"]["passed"]))
        exc_c = sum(1 for x in sub if x["docker"]["exception"])
        exc_n = sum(1 for x in sub if x["nodelite"]["exception"])
        exact_fail = sum(1 for x in sub if x["agree_fails"])
        avg_dc = round(sum(x["docker"]["wall_s"] for x in sub) / max(1, n), 3)
        avg_nl = round(sum(x["nodelite"]["wall_s"] for x in sub) / max(1, n), 3)
        return {
            "total": n, "Verify_c": vc, "Verify_n": vn,
            "TP": tp, "TN": tn, "FP": fp, "FN": fn,
            "Exception_docker": exc_c, "Exception_nodelite": exc_n,
            "verdict_agreement_pct": round(100.0 * (tp + tn) / max(1, n), 2),
            "exact_failure_set_agreement_pct": round(100.0 * exact_fail / max(1, n), 2),
            "avg_docker_s": avg_dc, "avg_nodelite_s": avg_nl,
        }

    by_repo_summary = {}
    for repo in sorted(views.keys()):
        by_repo_summary[repo] = agg([x for x in results if x["repo"] == repo])

    overall = agg(results)
    buggy_agg = agg([x for x in results if x["mode"] == "buggy"])
    golden_agg = agg([x for x in results if x["mode"] == "golden"])
    disagreements = [x for x in results if not x["agree_verdict"]]

    # Build verified RL task set: tasks where golden PASSES and buggy FAILS in BOTH Docker & NodeLite!
    by_tid = {}
    for x in results:
        by_tid.setdefault(x["instance_id"], {})[x["mode"]] = x
    verified_ids = {
        tid for tid, m in by_tid.items()
        if "buggy" in m and "golden" in m
        and (not m["buggy"]["docker"]["passed"]) and (not m["buggy"]["nodelite"]["passed"])
        and m["golden"]["docker"]["passed"] and m["golden"]["nodelite"]["passed"]
    }
    # Prefer fast repos for RL training (dayjs, axios, async, ws, pdfkit, redux-saga, audiobookshelf)
    verified_tasks = [x for x in selected_exp5 if x["instance_id"] in verified_ids]
    rng2 = random.Random(2027)
    rng2.shuffle(verified_tasks)
    n_eval = min(24, max(12, len(verified_tasks) // 4))
    rl_split = {
        "total_verified": len(verified_tasks),
        "eval_tasks": verified_tasks[:n_eval],
        "train_tasks": verified_tasks[n_eval:],
    }
    (DATASETS / "w30_verified_rl_split.json").write_text(json.dumps(rl_split, indent=2))

    # Save 3 clean side-by-side transcripts for Appendix Fig. 4
    transcripts = []
    for target_repo in ("dayjs", "axios", "pdfkit"):
        cand = next((x for x in results if x["repo"] == target_repo and x["agree_verdict"] and x["docker_raw"] and x["nodelite_raw"]), None)
        if cand:
            transcripts.append(cand)

    out = {
        "overall": overall,
        "buggy_only": buggy_agg,
        "golden_only": golden_agg,
        "by_repo": by_repo_summary,
        "n_disagreements": len(disagreements),
        "disagreements": [{k: v for k, v in d.items() if not k.endswith("_raw")} for d in disagreements[:30]],
        "verified_rl_tasks": len(verified_tasks),
        "transcripts": transcripts,
    }
    (RESULTS / "exp5_eval_fidelity.json").write_text(json.dumps(out, indent=2))
    print("\n=== EXP5_EVAL_FIDELITY_DONE ===", flush=True)
    print(json.dumps({"overall": overall, "buggy_only": buggy_agg, "golden_only": golden_agg, "verified_rl_tasks": len(verified_tasks)}, indent=2), flush=True)

if __name__ == "__main__":
    main()
