import json, subprocess, sys
from pathlib import Path

sys.path.insert(0, "/data/nodelite/repos/SWE-smith")
from swesmith.profiles import registry

ids = [l.strip() for l in Path("/data/nodelite/repos/CTDP/swe_smith_64_project_ids.txt").read_text().splitlines() if l.strip()]
by_key = {f"swesmith/{p.owner}__{p.repo}.{p.commit[:8]}": p for p in registry.values()}
matched = [i for i in ids if i in by_key]
print(f"Total registry: {len(registry)} | CTDP 64 matched: {len(matched)}/{len(ids)}")

out = []
for i in matched:
    p = by_key[i]
    out.append({
        "profile_id": i,
        "safe_profile_id": i.split("/", 1)[1],
        "owner": p.owner,
        "repo": p.repo,
        "commit": p.commit,
        "image_name": p.image_name,
        "test_cmd": getattr(p, "test_cmd", ""),
        "dockerfile": getattr(p, "dockerfile", ""),
        "exts": list(getattr(p, "exts", [])),
    })
Path("/data/nodelite/datasets/profiles_64.json").write_text(json.dumps(out, indent=2))
print("Saved profiles_64.json:", len(out))

samples = [x for x in out if x["repo"] in ("dayjs", "axios", "redux-saga", "emotion", "ws", "pdfkit", "audiobookshelf", "async")]
for s in samples:
    img = s["image_name"]
    r = subprocess.run(["docker", "manifest", "inspect", img], capture_output=True, text=True)
    sz = 0
    if r.returncode == 0:
        d = json.loads(r.stdout)
        layers = d.get("layers", [])
        sz = sum(l.get("size", 0) for l in layers)
    repo = s["repo"]
    err = r.stderr.strip()[:80]
    print(f"  {repo:15s} | {img} | rc={r.returncode} | compressed={sz/1e6:.1f}MB | err={err}")
