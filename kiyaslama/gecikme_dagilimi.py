# Gecikme dagilimi: neden p95 ortalamanin 2 kati? (tani betigi)
import os
import time
import numpy as np
from dotenv import load_dotenv
from qdrant_client import QdrantClient, models as m

load_dotenv()
sorgular = np.load("veri/kiyaslama/sorgu_100000.npy")
ayar = m.SearchParams(hnsw_ef=40)

for url in ("http://localhost:6333", "http://127.0.0.1:6333"):
    c = QdrantClient(url=url, api_key=os.getenv("QDRANT_ANAHTAR"), timeout=600)
    for q in sorgular[:50]:                                   # isinma
        c.query_points("kiyas_100000", query=q.tolist(), limit=10, search_params=ayar)
    s = []
    for q in sorgular:
        t0 = time.perf_counter()
        c.query_points("kiyas_100000", query=q.tolist(), limit=10, search_params=ayar)
        s.append((time.perf_counter() - t0) * 1000)
    s = np.array(s)
    p = np.percentile(s, [50, 90, 95, 99])
    print(f"{url:24s} p50={p[0]:.1f}  p90={p[1]:.1f}  p95={p[2]:.1f}  p99={p[3]:.1f} ms  "
          f"| 25 ms ustu: %{100 * (s > 25).mean():.0f}")