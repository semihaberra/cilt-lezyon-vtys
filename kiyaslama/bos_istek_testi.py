# Tani: arama yapmayan bos istegin gecikme dagilimi (p95 nereden geliyor?)
import os
import time
import httpx
import numpy as np
from dotenv import load_dotenv

load_dotenv()
url = os.getenv("QDRANT_URL", "http://127.0.0.1:6333")

with httpx.Client() as h:
    for _ in range(50):
        h.get(url + "/healthz")                       # isinma
    s = []
    for _ in range(1000):
        t0 = time.perf_counter()
        h.get(url + "/healthz")
        s.append((time.perf_counter() - t0) * 1000)

s = np.array(s)
p = np.percentile(s, [50, 90, 95, 99])
print(f"bos istek: p50={p[0]:.1f}  p90={p[1]:.1f}  p95={p[2]:.1f}  p99={p[3]:.1f} ms"
      f"  | 25 ms ustu: %{100 * (s > 25).mean():.0f}")