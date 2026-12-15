"""
Unified Remote Execution Server for NodeLite ICML 2027 Exp. 2 (RL Training) & Exp. 5.
Listens on port 443 (reachable from cluster-a100 / cluster-5090 / cluster-4090 at ~46ms RTT).
Supports IDENTICAL API for both:
  - backend="docker"   (Official swebench/swesmith.x86_64.* container per rollout)
  - backend="nodelite" (Kernel OverlayFS CoW + XFS reflink + unshare --pid)
"""
from __future__ import annotations
import json, os, shutil, subprocess, sys, threading, time, uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any
from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel
import uvicorn

sys.path.insert(0, "/data/nodelite/src")
import nodelite_core as NC
import test_runner as TR

TOKEN = os.environ.get("NL_AUTH_TOKEN", "CHANGE_ME")
EXP = Path("/data/nodelite/repos/experiment_result")
INP = EXP / "20261127-CTDP-p6-fresh-state/input"
SOURCES = Path("/data/nodelite/sources")
VIEWS = Path("/data/nodelite/views/w30_cow")
SESS_ROOT = Path("/data/nodelite/runs/rl_sessions")
SESS_ROOT.mkdir(parents=True, exist_ok=True)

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

PROFILES_BY_ID: dict[str, dict] = {}
VIEW_DIR_BY_REPO: dict[str, Path] = {}

def load_state():
    PROFILES_BY_ID.clear()
    VIEW_DIR_BY_REPO.clear()
    for l in (INP / "profile_manifest.jsonl").read_text().splitlines():
        if not l.strip():
            continue
        p = json.loads(l)
        PROFILES_BY_ID[p["profile_id"]] = p
        PROFILES_BY_ID[p["repo"]] = p
    if VIEWS.is_dir():
        for mf in VIEWS.glob("*/manifest.json"):
            m = json.loads(mf.read_text())
            repo = m["profile_id"].split("__")[-1].split(".")[0]
            VIEW_DIR_BY_REPO[repo] = mf.parent
            VIEW_DIR_BY_REPO[m["profile_id"]] = mf.parent

load_state()
app = FastAPI(title="NodeLite Unified RL Execution Server")
SESSIONS: dict[str, dict[str, Any]] = {}
LOCK = threading.Lock()
POOL = ThreadPoolExecutor(max_workers=64)

def check_auth(authorization: str | None):
    if authorization != f"Bearer {TOKEN}":
        raise HTTPException(status_code=401, detail="Unauthorized")

class CreateReq(BaseModel):
    backend: str  # "docker" or "nodelite"
    profile_id: str
    bug_patch: str = ""
    session_tag: str = ""

class ExecReq(BaseModel):
    session_id: str
    cmd: str
    timeout: int = 60

class EvalReq(BaseModel):
    session_id: str
    test_files: list[str]
    f2p_tests: list[str]
    fix_patch: str | None = None
    timeout: int = 120

class CloseReq(BaseModel):
    session_id: str

@app.get("/health")
def health():
    load_state()
    return {"ok": True, "views_ready": sorted(set(k for k in VIEW_DIR_BY_REPO if "/" not in k)), "active_sessions": len(SESSIONS)}

def _create_one(req: CreateReq) -> dict:
    p = PROFILES_BY_ID.get(req.profile_id)
    if p is None:
        raise ValueError(f"Unknown profile: {req.profile_id}")
    sid = f"{req.backend}_{p['repo']}_{uuid.uuid4().hex[:10]}"
    t0 = time.perf_counter()
    if req.backend == "nodelite":
        vdir = VIEW_DIR_BY_REPO.get(p["repo"]) or VIEW_DIR_BY_REPO.get(p["profile_id"])
        if vdir is None:
            load_state()
            vdir = VIEW_DIR_BY_REPO.get(p["repo"])
        assert vdir is not None, f"Prepared view missing for {p['repo']}"
        rdir = SESS_ROOT / sid
        sb = NC.OverlaySandbox(p, SOURCES / p["safe_profile_id"], vdir, rdir)
        ws = sb.start()
        # Init git (excluding node_modules so git add -A is instant!)
        subprocess.run(["git", "init", "-q"], cwd=str(ws), check=True)
        excl = ws / ".git/info/exclude"
        excl.write_text("node_modules/\n**/node_modules/\n.nodelite_task.patch\n")
        subprocess.run(["git", "add", "-A"], cwd=str(ws), capture_output=True)
        subprocess.run(["git", "-c", "user.name=nl", "-c", "user.email=nl@local", "commit", "-q", "-m", "base"], cwd=str(ws), capture_output=True)
        patch_ok = True
        if req.bug_patch.strip():
            ap = TR.apply_patch(ws, req.bug_patch)
            patch_ok = (ap.returncode == 0)
            if patch_ok:
                subprocess.run(["git", "add", "-A"], cwd=str(ws), capture_output=True)
                subprocess.run(["git", "-c", "user.name=nl", "-c", "user.email=nl@local", "commit", "-q", "-m", "bug"], cwd=str(ws), capture_output=True)
        prep_s = time.perf_counter() - t0
        with LOCK:
            SESSIONS[sid] = {"backend": "nodelite", "profile": p, "sb": sb, "created_at": time.time()}
        return {"session_id": sid, "ok": patch_ok, "env_prepare_s": round(prep_s, 4), "timings": sb.timings}
    elif req.backend == "docker":
        img = IMAGE_MAP[p["repo"]]
        cname = f"nl_rl_{sid}"
        ps = subprocess.run(
            ["docker", "run", "-d", "--init", "--name", cname, "-w", "/testbed", img, "sleep", "1800"],
            capture_output=True, text=True, timeout=180,
        )
        if ps.returncode != 0:
            raise RuntimeError(f"docker run failed: {ps.stderr[-300:]}")
        patch_ok = True
        if req.bug_patch.strip():
            ap = subprocess.run(
                ["docker", "exec", "-i", cname, "git", "apply", "--whitespace=nowarn", "-"],
                input=req.bug_patch, capture_output=True, text=True, timeout=60,
            )
            patch_ok = (ap.returncode == 0)
            if patch_ok:
                subprocess.run(
                    ["docker", "exec", cname, "sh", "-c", "git add -A && git -c user.name=nl -c user.email=nl@local commit -q -m bug"],
                    capture_output=True, timeout=60,
                )
        prep_s = time.perf_counter() - t0
        with LOCK:
            SESSIONS[sid] = {"backend": "docker", "profile": p, "cname": cname, "created_at": time.time()}
        return {"session_id": sid, "ok": patch_ok, "env_prepare_s": round(prep_s, 4)}
    else:
        raise ValueError(f"Unknown backend: {req.backend}")

@app.post("/session/create")
def create_session(req: CreateReq, authorization: str | None = Header(default=None)):
    check_auth(authorization)
    try:
        return _create_one(req)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/batch/create")
def batch_create(reqs: list[CreateReq], authorization: str | None = Header(default=None)):
    check_auth(authorization)
    t0 = time.perf_counter()
    futs = [POOL.submit(_create_one, r) for r in reqs]
    out = []
    for f in futs:
        try:
            out.append(f.result())
        except Exception as e:
            out.append({"ok": False, "error": str(e), "env_prepare_s": 0.0})
    return {"wall_s": round(time.perf_counter() - t0, 4), "results": out}

def _exec_one(req: ExecReq) -> dict:
    with LOCK:
        sess = SESSIONS.get(req.session_id)
    if not sess:
        return {"ok": False, "rc": -1, "stdout": "", "stderr": "session not found", "step_s": 0.0, "timed_out": False}
    t0 = time.perf_counter()
    timed_out = False
    try:
        if sess["backend"] == "nodelite":
            p = sess["sb"].exec(req.cmd, timeout=req.timeout, use_ns=True)
        else:
            p = subprocess.run(
                ["docker", "exec", sess["cname"], "sh", "-c", req.cmd],
                capture_output=True, text=True, timeout=req.timeout,
            )
        dt = time.perf_counter() - t0
        return {"ok": p.returncode == 0, "rc": p.returncode, "stdout": p.stdout[:8000], "stderr": p.stderr[:4000], "step_s": round(dt, 4), "timed_out": False}
    except subprocess.TimeoutExpired:
        dt = time.perf_counter() - t0
        return {"ok": False, "rc": 124, "stdout": "", "stderr": "TIMEOUT", "step_s": round(dt, 4), "timed_out": True}

@app.post("/session/exec")
def exec_session(req: ExecReq, authorization: str | None = Header(default=None)):
    check_auth(authorization)
    return _exec_one(req)

@app.post("/batch/exec")
def batch_exec(reqs: list[ExecReq], authorization: str | None = Header(default=None)):
    check_auth(authorization)
    t0 = time.perf_counter()
    futs = [POOL.submit(_exec_one, r) for r in reqs]
    return {"wall_s": round(time.perf_counter() - t0, 4), "results": [f.result() for f in futs]}

def _eval_one(req: EvalReq) -> dict:
    with LOCK:
        sess = SESSIONS.get(req.session_id)
    if not sess:
        return {"ok": False, "reward": 0.0, "reward_s": 0.0, "error": "session not found"}
    p = sess["profile"]
    t0 = time.perf_counter()
    applied = True
    if req.fix_patch is not None and req.fix_patch.strip():
        if sess["backend"] == "nodelite":
            ap = TR.apply_patch(sess["sb"].ws, req.fix_patch)
            applied = (ap.returncode == 0)
        else:
            ap = subprocess.run(
                ["docker", "exec", "-i", sess["cname"], "git", "apply", "--whitespace=nowarn", "-"],
                input=req.fix_patch, capture_output=True, text=True, timeout=60,
            )
            applied = (ap.returncode == 0)
    runner = p.get("test_runner", "mocha")
    files_arg = " ".join(f"\x27{f}\x27" for f in req.test_files)
    if runner == "mocha":
        cmd = (
            f"if [ -x ./node_modules/.bin/mocha ]; then ./node_modules/.bin/mocha {files_arg} --reporter json --timeout 30000 --exit; "
            f"else node node_modules/mocha/bin/mocha.js {files_arg} --reporter json --timeout 30000 --exit; fi"
        )
    else:
        if sess["backend"] == "nodelite":
            res_file = sess["sb"].rollout_dir / "jest_eval.json"
            cmd = f"./node_modules/.bin/jest {files_arg} --json --outputFile=\x27{res_file}\x27 --ci --runInBand --silent"
        else:
            cmd = f"./node_modules/.bin/jest {files_arg} --json --outputFile=/tmp/jest_eval.json --ci --runInBand --silent; EC=$?; echo '===JEST_JSON==='; cat /tmp/jest_eval.json 2>/dev/null; exit $EC"
    try:
        if sess["backend"] == "nodelite":
            pr = sess["sb"].exec(cmd, timeout=req.timeout, use_ns=True)
        else:
            pr = subprocess.run(["docker", "exec", sess["cname"], "sh", "-c", cmd], capture_output=True, text=True, timeout=req.timeout)
        timed_out = False
        stdout = pr.stdout
    except subprocess.TimeoutExpired:
        timed_out = True
        stdout = ""
        pr = None

    fails, passes = [], 0
    if not timed_out:
        if runner == "mocha":
            fails, passes = TR.parse_mocha(stdout)
        elif sess["backend"] == "nodelite":
            fails, passes = TR.parse_jest(sess["sb"].rollout_dir / "jest_eval.json")
        else:
            if "===JEST_JSON===" in stdout:
                jtxt = stdout.split("===JEST_JSON===", 1)[1].strip()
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

    # Check if all FAIL_TO_PASS tests now pass (no longer in fails) and total passes > 0
    f2p_still_failing = [t for t in req.f2p_tests if any(t == f or f.endswith(t) or t in f for f in fails)]
    resolved = (not timed_out) and (passes > 0) and (len(f2p_still_failing) == 0) and (len(fails) == 0)
    reward = 1.0 if resolved else (0.1 if (applied and passes > 0 and len(f2p_still_failing) < len(req.f2p_tests)) else 0.0)
    dt = time.perf_counter() - t0
    return {
        "ok": True,
        "applied": applied,
        "resolved": resolved,
        "reward": reward,
        "reward_s": round(dt, 4),
        "passes": passes,
        "n_fails": len(fails),
        "fails": fails[:30],
        "timed_out": timed_out,
    }

@app.post("/session/evaluate")
def eval_session(req: EvalReq, authorization: str | None = Header(default=None)):
    check_auth(authorization)
    return _eval_one(req)

@app.post("/batch/evaluate")
def batch_eval(reqs: list[EvalReq], authorization: str | None = Header(default=None)):
    check_auth(authorization)
    t0 = time.perf_counter()
    futs = [POOL.submit(_eval_one, r) for r in reqs]
    return {"wall_s": round(time.perf_counter() - t0, 4), "results": [f.result() for f in futs]}

def _close_one(sid: str) -> dict:
    with LOCK:
        sess = SESSIONS.pop(sid, None)
    if not sess:
        return {"ok": True, "cleanup_s": 0.0}
    t0 = time.perf_counter()
    if sess["backend"] == "nodelite":
        sess["sb"].cleanup()
    else:
        subprocess.run(["docker", "rm", "-f", sess["cname"]], capture_output=True, timeout=60)
    return {"ok": True, "cleanup_s": round(time.perf_counter() - t0, 4)}

@app.post("/session/close")
def close_session(req: CloseReq, authorization: str | None = Header(default=None)):
    check_auth(authorization)
    return _close_one(req.session_id)

@app.post("/batch/close")
def batch_close(reqs: list[CloseReq], authorization: str | None = Header(default=None)):
    check_auth(authorization)
    futs = [POOL.submit(_close_one, r.session_id) for r in reqs]
    return {"results": [f.result() for f in futs]}

if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=443, log_level="warning")
