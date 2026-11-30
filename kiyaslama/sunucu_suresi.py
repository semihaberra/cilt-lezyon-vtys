import os, time
import numpy as np
import requests
from dotenv import load_dotenv

load_dotenv()
url = os.getenv("QDRANT_URL", "http://127.0.0.1:6333")
baslik = {"api-key": os.getenv("QDRANT_ANAHTAR", "")}
AD = "kiyas_rastgele_yer_tutucu_100000"
sorgu = np.load("veri/kiyaslama/rastgele_yer_tutucu_100000_sorgu.npy")
oturum = requests.Session()


def sor(q):
    gov = {"query": q.tolist(), "limit": 10, "params": {"hnsw_ef": 40}}
    t0 = time.perf_counter()
    r = oturum.post(f"{url}/collections/{AD}/points/query",
                    json=gov, headers=baslik)
    t1 = time.perf_counter()
    return (t1 - t0) * 1000, r.json()["time"] * 1000


for q in sorgu[:50]:                       # isinma
    sor(q)

istemci, sunucu = [], []
for q in sorgu:
    i, s = sor(q)
    istemci.append(i)
    sunucu.append(s)


def ozet(ad, x):
    x = np.array(x)
    p = np.percentile(x, [50, 90, 95, 99])
    print(f"{ad:8s} p50={p[0]:.1f} p90={p[1]:.1f} p95={p[2]:.1f} p99={p[3]:.1f} ms"
          f" | 25 ms ustu: %{100 * (x > 25).mean():.0f}")


ozet("istemci", istemci)
ozet("sunucu", sunucu)