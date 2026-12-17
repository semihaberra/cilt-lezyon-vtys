# Tani 2: p95 sicramasi sorguya mi bagli, isteklere mi?
import os
import time
import numpy as np
from dotenv import load_dotenv
from qdrant_client import QdrantClient, models as m

load_dotenv()
c = QdrantClient(url=os.getenv("QDRANT_URL", "http://127.0.0.1:6333"),
                 api_key=os.getenv("QDRANT_ANAHTAR"), timeout=900)
AD = "kiyas_rastgele_yer_tutucu_100000"
sorgu = np.load("veri/kiyaslama/rastgele_yer_tutucu_100000_sorgu.npy")
ayar = m.SearchParams(hnsw_ef=40)


def olc(sorgular):
    for q in sorgular[:50]:                               # isinma
        c.query_points(AD, query=q.tolist(), limit=10, search_params=ayar)
    s = []
    for q in sorgular:
        t0 = time.perf_counter()
        c.query_points(AD, query=q.tolist(), limit=10, search_params=ayar)
        s.append((time.perf_counter() - t0) * 1000)
    return np.array(s)


def yaz(ad, s):
    p = np.percentile(s, [50, 90, 95, 99])
    print(f"{ad:20s} p50={p[0]:.1f}  p90={p[1]:.1f}  p95={p[2]:.1f}  p99={p[3]:.1f} ms"
          f"  | 25 ms ustu: %{100 * (s > 25).mean():.0f}")


yaz("ayni sorgu x1000", olc([sorgu[0]] * 1000))
tur1 = olc(list(sorgu))
yaz("1000 farkli (1. tur)", tur1)
tur2 = olc(list(sorgu))
yaz("1000 farkli (2. tur)", tur2)
y1, y2 = tur1 > 25, tur2 > 25
print("Iki turda da yavas olan sorgu:", int((y1 & y2).sum()),
      "| 1. turda yavas:", int(y1.sum()), "| 2. turda yavas:", int(y2.sum()))