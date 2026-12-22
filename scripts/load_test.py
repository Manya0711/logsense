"""Load test against a running backend: upload, processing time, accuracy, endpoint latency.

Usage (backend running on localhost:8000, ideally on PostgreSQL):
    python scripts/load_test.py <work-dir>

Generates two labelled synthetic files in <work-dir> if they are not there yet
(~30k and ~96k lines), uploads them, then reports throughput, accuracy against
the labels, per-endpoint latency and a 20-client concurrency run.
"""

from __future__ import annotations

import csv
import statistics
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx

BASE = "http://localhost:8000/api"
DIR = Path(sys.argv[1])
DIR.mkdir(parents=True, exist_ok=True)
for _name, (_seed, _size) in {"mid": (12, 30_000), "big": (11, 100_000)}.items():
    if not (DIR / f"{_name}.log").exists():
        from logsense_ml.synthetic import generate, write_dataset

        write_dataset(generate(seed=_seed, normal_events=_size), DIR / f"{_name}.log", DIR / f"{_name}_labels.csv")
c = httpx.Client(base_url=BASE, timeout=120)

for _ in range(30):
    try:
        if c.get("/health").status_code == 200:
            break
    except httpx.HTTPError:
        time.sleep(1)


def upload_and_wait(name: str) -> dict:
    path = DIR / f"{name}.log"
    t0 = time.perf_counter()
    r = c.post("/logs/upload", files={"file": (path.name, path.read_bytes(), "text/plain")})
    r.raise_for_status()
    accepted = time.perf_counter() - t0
    fid = r.json()["id"]
    while True:
        f = c.get(f"/logs/files/{fid}").json()
        if f["status"] in ("completed", "failed"):
            break
        time.sleep(0.5)
    total = time.perf_counter() - t0
    print(f"{name}: {f['status']} {f['parsed_count']} entries, {f['anomaly_count']} anomalies, model {f['model_version']}; "
          f"accepted in {accepted:.2f}s, processed in {total:.1f}s ({f['parsed_count'] / total:,.0f} lines/s)")
    return f


def accuracy(f: dict, name: str) -> None:
    truth = {int(r["line_number"]): r["is_anomaly"] == "1" for r in csv.DictReader((DIR / f"{name}_labels.csv").open())}
    flagged: set[int] = set()
    page = 1
    while True:
        body = c.get("/logs/entries", params={"file_id": f["id"], "is_anomaly": True, "page": page, "page_size": 200}).json()
        flagged |= {e["line_number"] for e in body["items"]}
        if page >= body["pages"]:
            break
        page += 1
    tp = sum(1 for n in flagged if truth.get(n))
    fp = len(flagged) - tp
    pos = sum(truth.values())
    p, r = tp / max(1, len(flagged)), tp / max(1, pos)
    print(f"  accuracy vs labels: precision {p:.3f}, recall {r:.3f}, F1 {2 * p * r / max(1e-9, p + r):.3f}, "
          f"FPR {fp / max(1, len(truth) - pos):.3%}")


def latency(label: str, path: str, params: dict | None = None, n: int = 15) -> float:
    times = []
    for _ in range(n):
        t0 = time.perf_counter()
        r = c.get(path, params=params)
        times.append((time.perf_counter() - t0) * 1000)
        assert r.status_code == 200, (path, r.text[:200])
    p50, p95 = statistics.median(times), sorted(times)[int(0.95 * (n - 1))]
    print(f"  {label:<42} p50 {p50:7.1f} ms   p95 {p95:7.1f} ms")
    return p95


files = {name: upload_and_wait(name) for name in ("mid", "big")}
for name, f in files.items():
    accuracy(f, name)

print("Endpoint latency (all files, PostgreSQL):")
anomaly_id = c.get("/anomalies", params={"page_size": 1}).json()["items"][0]["id"]
checks = [
    ("dashboard summary", "/dashboard/summary", None),
    ("dashboard summary, one file", "/dashboard/summary", {"file_id": files["big"]["id"]}),
    ("log explorer page 1", "/logs/entries", None),
    ("log explorer, deep page 400", "/logs/entries", {"page": 400}),
    ("log explorer, search 'timed out'", "/logs/entries", {"search": "timed out"}),
    ("log explorer, ERROR + service + time", "/logs/entries",
     {"level": "ERROR", "service": "api-gateway", "start": "2024-05-02T00:00:00Z"}),
    ("anomalies by score", "/anomalies", {"sort": "score_desc"}),
    ("anomalies, category filter", "/anomalies", {"category": "TIMEOUT"}),
    ("anomaly detail (context 30 min)", f"/anomalies/{anomaly_id}", {"context_minutes": 30}),
    ("error patterns", "/errors/patterns", None),
    ("error categories", "/errors/categories", None),
    ("export anomalies CSV", "/reports/export", {"type": "anomalies", "format": "csv"}),
    ("export summary PDF", "/reports/export", {"type": "summary", "format": "pdf"}),
]
slow = [label for label, path, params in checks if latency(label, path, params, n=5 if "export" in label else 15) > 1000]

print("Concurrency: 20 clients x 10 dashboard+explorer requests")
def worker(_: int) -> list[float]:
    out = []
    with httpx.Client(base_url=BASE, timeout=60) as wc:
        for i in range(10):
            t0 = time.perf_counter()
            r = wc.get("/dashboard/summary" if i % 2 else "/logs/entries", params={"page": i + 1})
            r.raise_for_status()
            out.append((time.perf_counter() - t0) * 1000)
    return out
t0 = time.perf_counter()
with ThreadPoolExecutor(20) as pool:
    all_times = [t for ts in pool.map(worker, range(20)) for t in ts]
wall = time.perf_counter() - t0
print(f"  {len(all_times)} requests in {wall:.1f}s ({len(all_times) / wall:.0f} req/s), "
      f"p50 {statistics.median(all_times):.0f} ms, p95 {sorted(all_times)[int(0.95 * len(all_times))]:.0f} ms, 0 errors")
print("SLOW (>1s p95):", slow or "none")
