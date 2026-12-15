from __future__ import annotations
import hashlib, json, os, shutil, subprocess, threading, time
from pathlib import Path
from typing import Any

ROOT = Path("/data/nodelite")
TOOLCHAIN = ROOT / "toolchain"
NODE_BINS = {
    "18": TOOLCHAIN / "node/node-v18.20.8-linux-x64/bin",
    "20": TOOLCHAIN / "node/node-v20.19.5-linux-x64/bin",
    "22": TOOLCHAIN / "node/node-v22.14.0-linux-x64/bin",
}
PM_BINS = {
    "yarn-classic": TOOLCHAIN / "pm/yarn-classic/node_modules/.bin",
    "yarn-berry-3": TOOLCHAIN / "pm/yarn-berry-3/node_modules/.bin",
    "yarn-berry-4": TOOLCHAIN / "pm/yarn-berry-4/node_modules/.bin",
    "pnpm-9": TOOLCHAIN / "pm/pnpm-9/node_modules/.bin",
    "npm-10": TOOLCHAIN / "pm/npm-10/node_modules/.bin",
    "bun": TOOLCHAIN / "pm/bun/bin",
}
EXCLUDE_OVERLAY = {
    "package-lock.json", "pnpm-lock.yaml", "yarn.lock", "bun.lock", "bun.lockb",
    ".npmrc", ".yarnrc", ".yarnrc.yml", "package.json",
}

def du_bytes(path: Path) -> int:
    if not path.exists():
        return 0
    out = subprocess.check_output(["du", "-sb", str(path)], text=True)
    return int(out.split()[0])

def root_slug(r: str) -> str:
    return "root" if r == "." else r.replace("/", "__")

def node_bin_for(node_ver: str) -> Path:
    major = str(node_ver).lstrip("v").split(".")[0]
    return NODE_BINS.get(major, NODE_BINS["18"])

def pm_bin_for(profile: dict) -> list[Path]:
    pm = profile.get("package_manager", "npm")
    pmv = str(profile.get("package_manager_version") or "")
    bins = []
    if pm == "yarn" or "yarn" in pm:
        if pmv.startswith("4"):
            bins.append(PM_BINS["yarn-berry-4"])
        elif pmv.startswith("3") or pmv.startswith("2"):
            bins.append(PM_BINS["yarn-berry-3"])
        else:
            bins.append(PM_BINS["yarn-classic"])
    elif pm == "pnpm":
        bins.append(PM_BINS["pnpm-9"])
    elif pm == "bun":
        bins.append(PM_BINS["bun"])
    return bins

def build_env(profile: dict, cache_root: Path, home_dir: Path) -> dict[str, str]:
    env = dict(os.environ)
    for k in ("YARN_NPM_REGISTRY_SERVER", "NPM_CONFIG_REGISTRY", "npm_config_registry", "NODE_PATH", "PYTHONPATH"):
        env.pop(k, None)
    nb = node_bin_for(profile.get("node_version", "18"))
    pbs = pm_bin_for(profile)
    path_parts = [str(p) for p in pbs] + [str(nb), "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"]
    home_dir.mkdir(parents=True, exist_ok=True)
    cache_root.mkdir(parents=True, exist_ok=True)
    env.update({
        "PATH": ":".join(path_parts),
        "HOME": str(home_dir),
        "XDG_CACHE_HOME": str(home_dir / "xdg-cache"),
        "XDG_DATA_HOME": str(home_dir / "xdg-data"),
        "TMPDIR": str(home_dir / "tmp"),
        "npm_config_cache": str(cache_root / "npm"),
        "npm_config_userconfig": "/dev/null",
        "YARN_CACHE_FOLDER": str(cache_root / "yarn"),
        "YARN_ENABLE_GLOBAL_CACHE": "false",
        "PNPM_HOME": str(cache_root / "pnpm"),
        "pnpm_config_store_dir": str(cache_root / "pnpm-store"),
        "BUN_INSTALL_CACHE_DIR": str(cache_root / "bun"),
        "CI": "1",
        "NO_COLOR": "1",
        "TERM": "dumb",
    })
    (home_dir / "tmp").mkdir(parents=True, exist_ok=True)
    return env

def compute_profile_key(profile: dict, source_dir: Path, extra_locks: dict[str, Path] | None = None) -> str:
    """Content-addressed profile key: repo + commit + Node + PM/ver + every root package.json + lockfile + install cmds."""
    parts = [
        profile["profile_id"],
        profile["commit"],
        str(profile.get("node_version", "18")),
        str(profile.get("package_manager", "npm")),
        str(profile.get("package_manager_version", "")),
        "linux-x86_64",
    ]
    for root in profile["roots"]:
        r = root["dependency_root"]
        rd = source_dir if r == "." else source_dir / r
        pj = rd / "package.json"
        pj_sha = hashlib.sha256(pj.read_bytes()).hexdigest() if pj.is_file() else ""
        lk_sha = ""
        for fn in root.get("lockfiles", []):
            lf = rd / fn
            if lf.is_file():
                lk_sha = hashlib.sha256(lf.read_bytes()).hexdigest()
                break
        if not lk_sha and extra_locks and r in extra_locks and extra_locks[r].is_file():
            lk_sha = hashlib.sha256(extra_locks[r].read_bytes()).hexdigest()
        cmds = ";".join(root.get("install_commands", []))
        parts.append(f"{r}|{pj_sha}|{lk_sha}|{cmds}")
    return hashlib.sha256("|".join(parts).encode()).hexdigest()[:16]

def snap_non_nm(root: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    for f in root.rglob("*"):
        if not f.is_file() or f.is_symlink():
            continue
        if any(x in f.parts for x in ("node_modules", ".git")):
            continue
        try:
            out[str(f.relative_to(root))] = hashlib.sha256(f.read_bytes()).hexdigest()
        except Exception:
            pass
    return out

def copy_reflink(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["cp", "-a", "--reflink=auto", str(src), str(dst)], check=True)

class ViewStore:
    """Thread-safe atomic single-flight Prepared-View store."""
    def __init__(self, views_root: Path, staging_root: Path):
        self.views_root = views_root
        self.staging_root = staging_root
        self.views_root.mkdir(parents=True, exist_ok=True)
        self.staging_root.mkdir(parents=True, exist_ok=True)
        self._cond = threading.Condition()
        self._inflight: dict[str, bool] = {}
        self.build_counts: dict[str, int] = {}

    def get_ready(self, key: str) -> Path | None:
        v = self.views_root / key
        if (v / "manifest.json").is_file():
            return v
        return None

    def ensure_view(
        self,
        profile: dict,
        source_dir: Path,
        cache_root: Path,
        extra_locks: dict[str, Path] | None = None,
        timeout: int = 900,
    ) -> tuple[Path | None, dict[str, Any]]:
        key = compute_profile_key(profile, source_dir, extra_locks=extra_locks)
        with self._cond:
            while True:
                ready = self.get_ready(key)
                if ready is not None:
                    return ready, {"ok": True, "key": key, "hit": True, "build_ms": 0.0}
                if not self._inflight.get(key):
                    self._inflight[key] = True
                    break
                self._cond.wait(timeout=0.5)

        # Single-flight build
        t0 = time.perf_counter()
        tmp_build = self.staging_root / f"build-{key}-{threading.get_ident()}-{time.monotonic_ns()}"
        tmp_view = self.staging_root / f"view-{key}-{threading.get_ident()}-{time.monotonic_ns()}"
        ok = True
        cmds_log = []
        err_msg = ""
        try:
            copy_reflink(source_dir, tmp_build)
            if not (tmp_build / ".git").exists():
                subprocess.run(["git", "init", "-q", str(tmp_build)], check=True)
            # Inject canonical lockfile if missing upstream (e.g. ws)
            if extra_locks:
                for r, lpath in extra_locks.items():
                    if lpath.is_file():
                        rd = tmp_build if r == "." else tmp_build / r
                        target_lock = rd / lpath.name
                        if not target_lock.exists():
                            shutil.copy2(lpath, target_lock)
                            with open(rd / ".npmrc", "a") as f:
                                f.write("\npackage-lock=true\n")
            before = snap_non_nm(tmp_build)
            home_dir = tmp_build.parent / f"home-{key}-{time.monotonic_ns()}"
            env = build_env(profile, cache_root, home_dir)
            for root in profile["roots"]:
                r = root["dependency_root"]
                for cmd in root.get("install_commands", []):
                    ct0 = time.perf_counter()
                    proc = subprocess.run(
                        ["sh", "-c", cmd],
                        cwd=str(tmp_build),
                        env=env,
                        capture_output=True,
                        text=True,
                        timeout=timeout,
                    )
                    cms = (time.perf_counter() - ct0) * 1000
                    cmds_log.append({"root": r, "cmd": cmd, "rc": proc.returncode, "ms": round(cms, 1)})
                    if proc.returncode != 0:
                        ok = False
                        err_msg = proc.stderr[-2000:]
                        break
                if not ok:
                    break

            if ok:
                (tmp_view / "roots").mkdir(parents=True, exist_ok=True)
                roots_meta = []
                for root in profile["roots"]:
                    r = root["dependency_root"]
                    rd = tmp_build if r == "." else tmp_build / r
                    nm = rd / "node_modules"
                    if nm.exists():
                        dst = tmp_view / "roots" / root_slug(r) / "node_modules"
                        dst.parent.mkdir(parents=True, exist_ok=True)
                        shutil.move(str(nm), str(dst))
                        roots_meta.append({"root": r, "node_modules_bytes": du_bytes(dst)})
                    else:
                        roots_meta.append({"root": r, "node_modules_bytes": 0})
                after = snap_non_nm(tmp_build)
                changed = sorted(k for k, v in after.items() if before.get(k) != v)
                overlay_meta = []
                for rel in changed:
                    if Path(rel).name in EXCLUDE_OVERLAY:
                        continue
                    src = tmp_build / rel
                    if not src.is_file():
                        continue
                    dst = tmp_view / "overlay" / rel
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(src, dst)
                    overlay_meta.append({"path": rel, "sha256": after[rel], "bytes": src.stat().st_size})
                install_ms = (time.perf_counter() - t0) * 1000
                manifest = {
                    "schema_version": 2,
                    "view_key": key,
                    "profile_id": profile["profile_id"],
                    "safe_profile_id": profile["safe_profile_id"],
                    "commit": profile["commit"],
                    "node_version": profile.get("node_version", "18"),
                    "package_manager": profile.get("package_manager", "npm"),
                    "package_manager_version": profile.get("package_manager_version"),
                    "install_ms": round(install_ms, 2),
                    "commands": cmds_log,
                    "roots": roots_meta,
                    "overlay": overlay_meta,
                    "total_bytes": du_bytes(tmp_view),
                }
                (tmp_view / "manifest.json").write_text(json.dumps(manifest, indent=2))
                final_view = self.views_root / key
                if final_view.exists():
                    shutil.rmtree(final_view)
                os.replace(tmp_view, final_view)
                with self._cond:
                    self.build_counts[key] = self.build_counts.get(key, 0) + 1
                    self._inflight.pop(key, None)
                    self._cond.notify_all()
                return final_view, {"ok": True, "key": key, "hit": False, "build_ms": install_ms, "bytes": manifest["total_bytes"], "commands": cmds_log}
            else:
                raise RuntimeError(f"Install failed: {cmds_log[-1] if cmds_log else err_msg}")
        except Exception as e:
            err_msg = str(e)
            with self._cond:
                self._inflight.pop(key, None)
                self._cond.notify_all()
            return None, {"ok": False, "key": key, "hit": False, "build_ms": (time.perf_counter() - t0) * 1000, "error": err_msg, "commands": cmds_log}
        finally:
            shutil.rmtree(tmp_build, ignore_errors=True)
            shutil.rmtree(tmp_view, ignore_errors=True)
            if "home_dir" in locals():
                shutil.rmtree(home_dir, ignore_errors=True)


class OverlaySandbox:
    """Kernel OverlayFS CoW sandbox with namespace isolation and guaranteed clean unmount."""
    def __init__(self, profile: dict, source_dir: Path, view_dir: Path, rollout_dir: Path):
        self.profile = profile
        self.source_dir = source_dir
        self.view_dir = view_dir
        self.rollout_dir = rollout_dir
        self.ws = rollout_dir / "ws"
        self.ov_state = rollout_dir / "ov"
        self.home = rollout_dir / "home"
        self.mounts: list[Path] = []
        self.timings: dict[str, float] = {}

    def start(self) -> Path:
        t0 = time.perf_counter()
        if self.rollout_dir.exists():
            self.cleanup()
        self.rollout_dir.mkdir(parents=True, exist_ok=True)
        self.home.mkdir(parents=True, exist_ok=True)
        (self.home / "tmp").mkdir(parents=True, exist_ok=True)

        # 1. Repo source copy (XFS reflink = near-zero bytes copied)
        t_repo0 = time.perf_counter()
        copy_reflink(self.source_dir, self.ws)
        self.timings["repo_copy_ms"] = (time.perf_counter() - t_repo0) * 1000

        # 2. OverlayFS mount for every dependency root node_modules
        t_nm0 = time.perf_counter()
        for root in self.profile["roots"]:
            r = root["dependency_root"]
            slug = root_slug(r)
            lower = self.view_dir / "roots" / slug / "node_modules"
            if not lower.is_dir():
                continue
            target = (self.ws / "node_modules") if r == "." else (self.ws / r / "node_modules")
            upper = self.ov_state / slug / "upper"
            work = self.ov_state / slug / "work"
            target.mkdir(parents=True, exist_ok=True)
            upper.mkdir(parents=True, exist_ok=True)
            work.mkdir(parents=True, exist_ok=True)
            opts = f"lowerdir={lower},upperdir={upper},workdir={work}"
            subprocess.run(["mount", "-t", "overlay", "overlay", "-o", opts, str(target)], check=True)
            self.mounts.append(target)
        self.timings["nm_mount_ms"] = (time.perf_counter() - t_nm0) * 1000

        # 3. Restore install/build-time generated overlay files (private CoW copies)
        t_ov0 = time.perf_counter()
        ov_src = self.view_dir / "overlay"
        if ov_src.is_dir():
            for f in ov_src.rglob("*"):
                if not f.is_file():
                    continue
                dst = self.ws / f.relative_to(ov_src)
                dst.parent.mkdir(parents=True, exist_ok=True)
                copy_reflink(f, dst)
        self.timings["overlay_restore_ms"] = (time.perf_counter() - t_ov0) * 1000
        self.timings["attach_total_ms"] = (time.perf_counter() - t0) * 1000
        return self.ws

    def exec(self, cmd: str, timeout: int = 300, use_ns: bool = True) -> subprocess.CompletedProcess:
        env = build_env(self.profile, self.home / "pm-cache", self.home)
        argv = ["unshare", "--pid", "--fork", "--mount-proc", "sh", "-c", cmd] if use_ns else ["sh", "-c", cmd]
        return subprocess.run(argv, cwd=str(self.ws), env=env, capture_output=True, text=True, timeout=timeout)

    def cleanup(self) -> float:
        t0 = time.perf_counter()
        for m in reversed(self.mounts):
            subprocess.run(["umount", str(m)], capture_output=True)
            if m.exists():
                subprocess.run(["umount", "-l", str(m)], capture_output=True)
        self.mounts.clear()
        shutil.rmtree(self.rollout_dir, ignore_errors=True)
        dt = (time.perf_counter() - t0) * 1000
        self.timings["cleanup_ms"] = dt
        return dt
