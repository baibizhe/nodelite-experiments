import ast, json, subprocess
from pathlib import Path
from collections import Counter

# 1. Extract all unique image_names & repos from SWE-smith JS/TS datasets
img_by_repo = {}
counts = Counter()
sample_row = None
for fn in ("swe_smith_js.jsonl", "swe_smith_ts.jsonl"):
    for line in (Path("/data/nodelite/datasets") / fn).open():
        r = json.loads(line)
        if sample_row is None: sample_row = r
        img = r.get("image_name", "")
        repo = r.get("repo", "")
        counts[img] += 1
        img_by_repo[img] = repo

print("Sample keys:", list(sample_row.keys()))
print(f"Total unique images in 11,105 JS/TS tasks: {len(counts)}")
for img, cnt in counts.most_common(12):
    print(f"  {cnt:5d} | {img}")

# 2. Check Docker Hub manifest for first 10 images + W30 8 profiles
w30_repos = ("dayjs", "axios", "redux-saga", "emotion", "async", "pdfkit", "audiobookshelf", "ws")
check_imgs = [img for img in counts if any(f"_{r}." in img or f"_1776_{r}." in img for r in w30_repos)][:10]
if not check_imgs:
    check_imgs = [img for img, _ in counts.most_common(8)]
print("\n=== Docker Hub Manifest Inspect ===")
for img in check_imgs:
    r = subprocess.run(["docker", "manifest", "inspect", img], capture_output=True, text=True)
    sz = 0
    if r.returncode == 0:
        d = json.loads(r.stdout)
        layers = d.get("layers", [])
        if not layers and "manifests" in d:
            # multi-arch manifest list
            sz = -1
        else:
            sz = sum(l.get("size", 0) for l in layers)
    print(f"  rc={r.returncode} | compressed={sz/1e6:7.1f}MB | {img} | {r.stderr.strip()[:60]}")
