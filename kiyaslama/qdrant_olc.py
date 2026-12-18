# DBR-120 - DBR-123: Qdrant recall@10 ve gecikme olcumu (tek tekrar, deneme)
import os
import time
import numpy as np
from dotenv import load_dotenv
from qdrant_client import QdrantClient, models as m

load_dotenv()
c = QdrantClient(url="http://localhost:6333", api_key=os.getenv("QDRANT_ANAHTAR"),
                 timeout=300)

N = 100_000
AD = f"kiyas_{N}"
K = 10
ISINMA = 50

sorgular = np.load(f"veri/kiyaslama/sorgu_{N}.npy")
dogru = np.load(f"veri/kiyaslama/dogru_{N}.npy")


def olc(ef):
    ayar = m.SearchParams(hnsw_ef=ef)
    for q in sorgular[:ISINMA]:                      # isinma (sicak olcum)
        c.query_points(AD, query=q.tolist(), limit=K, search_params=ayar)

    sureler, recaller = [], []
    for q, dg in zip(sorgular, dogru):
        t0 = time.perf_counter()
        r = c.query_points(AD, query=q.tolist(), limit=K, search_params=ayar)
        sureler.append((time.perf_counter() - t0) * 1000)
        bulunan = {p.id for p in r.points}
        recaller.append(len(bulunan & set(dg[:K].tolist())) / K)

    sureler = np.array(sureler)
    print(f"ef={ef:4d}  recall@{K}={np.mean(recaller):.3f}  "
          f"ort={sureler.mean():.1f} ms  p95={np.percentile(sureler, 95):.1f} ms  "
          f"sorgu/sn={1000 / sureler.mean():.0f}")


for ef in (16, 40, 128):
    olc(ef)

# Hat kontrolu: exact=True ile recall 1.000 cikmali
ayar = m.SearchParams(exact=True)
rec = []
for q, dg in zip(sorgular[:100], dogru[:100]):
    r = c.query_points(AD, query=q.tolist(), limit=K, search_params=ayar)
    rec.append(len({p.id for p in r.points} & set(dg[:K].tolist())) / K)
print(f"exact=True  recall@{K}={np.mean(rec):.3f}  (100 sorgu)")