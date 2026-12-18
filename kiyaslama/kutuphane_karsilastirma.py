import os, time, random, warnings
import numpy as np
import requests
import httpx
from dotenv import load_dotenv
from qdrant_client import QdrantClient, models as m

warnings.filterwarnings("ignore")
load_dotenv()
url = os.getenv("QDRANT_URL", "http://127.0.0.1:6333")
anahtar = os.getenv("QDRANT_ANAHTAR", "")
AD = "kiyas_rastgele_yer_tutucu_100000"
sorgu = np.load("veri/kiyaslama/rastgele_yer_tutucu_100000_sorgu.npy")

qc = QdrantClient(url=url, api_key=anahtar, timeout=900)
qc2 = QdrantClient(url=url, api_key=anahtar, timeout=900,
                   limits=httpx.Limits(max_connections=10,
                                       max_keepalive_connections=10))
rq = requests.Session()
hx = httpx.Client(headers={"api-key": anahtar}, timeout=900)
ayar = m.SearchParams(hnsw_ef=40)
adres = f"{url}/collections/{AD}/points/query"


def gov(q):
    return {"query": q.tolist(), "limit": 10, "params": {"hnsw_ef": 40}}


yontemler = {
    "qdrant_client": lambda q: qc.query_points(
        AD, query=q.tolist(), limit=10, search_params=ayar),
    "qdrant_keepalive": lambda q: qc2.query_points(
        AD, query=q.tolist(), limit=10, search_params=ayar),
    "requests": lambda q: rq.post(adres, json=gov(q), headers={"api-key": anahtar}),
    "httpx": lambda q: hx.post(adres, json=gov(q)),
}

for q in sorgu[:50]:                      # isinma
    for f in yontemler.values():
        f(q)

rng = random.Random(42)
sure = {ad: [] for ad in yontemler}
for q in sorgu:
    sira = list(yontemler)
    rng.shuffle(sira)
    for ad in sira:
        t0 = time.perf_counter()
        yontemler[ad](q)
        sure[ad].append((time.perf_counter() - t0) * 1000)

for ad, s in sure.items():
    s = np.array(s)
    p = np.percentile(s, [50, 90, 95, 99])
    print(f"{ad:14s} p50={p[0]:.1f} p90={p[1]:.1f} p95={p[2]:.1f} p99={p[3]:.1f} ms"
          f" | 25 ms ustu: %{100 * (s > 25).mean():.0f}")