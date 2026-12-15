import json, subprocess, time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from collections import Counter

counts = Counter()
for fn in ("swe_smith_js.jsonl", "swe_smith_ts.jsonl"):
    for line in (Path("/data/nodelite/datasets") / fn).open():
        r = json.loads(line)
        counts[r["image_name"]] += 1

images = sorted(counts.keys())
print(f"Total unique SWE-smith JS/TS Docker images: {len(images)}, total tasks: {sum(counts.values())}", flush=True)

w30_repos = ("dayjs", "axios", "redux-saga", "emotion", "async", "pdfkit", "audiobookshelf", "ws")
w30_imgs = [img for img in images if any(f"_1776_{r}." in img for r in w30_repos)]
rest_imgs = [img for img in images if img not in w30_imgs]

def pull_one(img):
    t0 = time.perf_counter()
    p = subprocess.run(["docker", "pull", "-q", img], capture_output=True, text=True, timeout=600)
    dt = time.perf_counter() - t0
    size = 0
    if p.returncode == 0:
        ins = subprocess.run(["docker", "image", "inspect", img, "--format", "{{.Size}}"], capture_output=True, text=True)
        if ins.returncode == 0:
            size = int(ins.stdout.strip())
    return {"image": img, "tasks": counts[img], "rc": p.returncode, "pull_s": round(dt, 2), "virtual_size_bytes": size, "err": p.stderr.strip()[:200]}

results = []
print("=== Pulling W30 8 official Docker images ===", flush=True)
with ThreadPoolExecutor(max_workers=4) as ex:
    futs = [ex.submit(pull_one, img) for img in w30_imgs]
    for f in as_completed(futs):
        r = f.result()
        results.append(r)
        rc, sz, ps, im = r["rc"], r["virtual_size_bytes"]/1e9, r["pull_s"], r["image"]
        print(f"  W30 rc={rc} size={sz:.2f}GB pull={ps}s {im}", flush=True)

du_w30 = int(subprocess.check_output(["du", "-sb", "/data/docker/overlay2"], text=True).split()[0])
print(f"W30_DOCKER_READY overlay2_bytes={du_w30/1e9:.2f}GB", flush=True)
Path("/data/nodelite/results/exp1_docker_w30_ready.json").write_text(json.dumps({"w30_overlay2_bytes": du_w30, "images": results}, indent=2))

print("=== Pulling remaining 56 official Docker images ===", flush=True)
with ThreadPoolExecutor(max_workers=6) as ex:
    futs = [ex.submit(pull_one, img) for img in rest_imgs]
    for idx, f in enumerate(as_completed(futs), 1):
        r = f.result()
        results.append(r)
        if idx % 8 == 0 or r["rc"] != 0 or idx == len(rest_imgs):
            rc, sz, im = r["rc"], r["virtual_size_bytes"]/1e9, r["image"]
            print(f"  [{idx}/{len(rest_imgs)}] rc={rc} size={sz:.2f}GB {im}", flush=True)

du_all = int(subprocess.check_output(["du", "-sb", "/data/docker/overlay2"], text=True).split()[0])
du_docker = int(subprocess.check_output(["du", "-sb", "/data/docker"], text=True).split()[0])
df_out = subprocess.check_output(["docker", "system", "df", "--format", "json"], text=True)
ok_cnt = sum(1 for r in results if r["rc"] == 0)
sum_virt = sum(r["virtual_size_bytes"] for r in results)
summary = {
    "total_images": len(images),
    "pulled_ok": ok_cnt,
    "total_tasks": sum(counts.values()),
    "sum_virtual_size_bytes": sum_virt,
    "actual_overlay2_bytes": du_all,
    "actual_docker_root_bytes": du_docker,
    "w30_overlay2_bytes": du_w30,
    "docker_system_df": [json.loads(l) for l in df_out.splitlines() if l.strip()],
    "images": sorted(results, key=lambda x: x["image"]),
}
Path("/data/nodelite/results/exp1_docker_64_storage.json").write_text(json.dumps(summary, indent=2))
print(f"DONE_ALL_64 ok={ok_cnt}/64 sum_virtual={sum_virt/1e9:.2f}GB actual_overlay2={du_all/1e9:.2f}GB actual_docker={du_docker/1e9:.2f}GB", flush=True)
