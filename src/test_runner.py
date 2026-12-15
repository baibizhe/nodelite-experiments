from __future__ import annotations
import json, subprocess, time
from pathlib import Path
import nodelite_core as NC

def apply_patch(ws: Path, patch_text: str) -> subprocess.CompletedProcess:
    pfile = ws / ".nodelite_task.patch"
    pfile.write_text(patch_text)
    try:
        proc = subprocess.run(
            ["git", "apply", "--whitespace=nowarn", str(pfile)],
            cwd=str(ws),
            capture_output=True,
            text=True,
            timeout=60,
        )
        return proc
    finally:
        pfile.unlink(missing_ok=True)

def parse_mocha(stdout: str) -> tuple[list[str], int]:
    try:
        idx = stdout.index("{")
        data = json.loads(stdout[idx:])
        fails = [t.get("fullTitle", "") for t in data.get("failures", [])]
        passes = len(data.get("passes", []))
        return fails, passes
    except Exception:
        return [], 0

def parse_jest(json_path: Path) -> tuple[list[str], int]:
    if not json_path.is_file():
        return [], 0
    try:
        data = json.loads(json_path.read_text())
        fails, passes = [], 0
        for tr in data.get("testResults", []):
            for a in tr.get("assertionResults", []):
                if a.get("status") == "failed":
                    fails.append(a.get("fullName") or a.get("title") or "")
                elif a.get("status") == "passed":
                    passes += 1
        return fails, passes
    except Exception:
        return [], 0

def run_targeted_tests(profile: dict, files: list[str], sandbox: NC.OverlaySandbox, use_ns: bool = True) -> dict:
    runner = profile.get("test_runner", "mocha")
    t0 = time.perf_counter()
    if runner == "mocha":
        files_arg = " ".join(f"\x27{f}\x27" for f in files)
        cmd = (
            f"if [ -x ./node_modules/.bin/mocha ]; then ./node_modules/.bin/mocha {files_arg} --reporter json --timeout 30000 --exit; "
            f"else node node_modules/mocha/bin/mocha.js {files_arg} --reporter json --timeout 30000 --exit; fi"
        )
        proc = sandbox.exec(cmd, timeout=240, use_ns=use_ns)
        dur_ms = (time.perf_counter() - t0) * 1000
        fails, passes = parse_mocha(proc.stdout)
        return {"test_ms": dur_ms, "rc": proc.returncode, "fails": fails, "passes": passes, "stderr": proc.stderr[-500:]}
    else:
        res_file = sandbox.rollout_dir / "jest_out.json"
        files_arg = " ".join(f"\x27{f}\x27" for f in files)
        cmd = f"./node_modules/.bin/jest {files_arg} --json --outputFile=\x27{res_file}\x27 --ci --runInBand --silent"
        proc = sandbox.exec(cmd, timeout=240, use_ns=use_ns)
        dur_ms = (time.perf_counter() - t0) * 1000
        fails, passes = parse_jest(res_file)
        return {"test_ms": dur_ms, "rc": proc.returncode, "fails": fails, "passes": passes, "stderr": proc.stderr[-500:]}
