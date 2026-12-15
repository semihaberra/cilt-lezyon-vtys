# DBR-120 - DBR-123, DBR-127, DBR-128: Qdrant olcumu, 3 tekrar, CSV'ye kayit
import csv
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
TEKRAR = 3
EF_DEGERLERI = (16, 40, 128)
VERI = "rastgele_yer_tutucu"   # gercek vektorler gelince "clip" yazilacak

CSV_YOLU = f"kiyaslama/sonuclar/qdrant_{N}.csv"
os.makedirs("kiyaslama/sonuclar", exist_ok=True)
BASLIK = ["sistem", "veri", "n", "ef_search", "tekrar", "recall_at_10",
          "ort_ms", "p95_ms", "sorgu_sn"]

sorgular = np.load(f"veri/kiyaslama/sorgu_{N}.npy")
dogru = np.load(f"veri/kiyaslama/dogru_{N}.npy")


def olc(ef):
    ayar = m.SearchParams(hnsw_ef=ef)
    for q in sorgular[:ISINMA]:                       # isinma (sicak olcum)
        c.query_points(AD, query=q.tolist(), limit=K, search_params=ayar)
    sureler, recaller = [], []
    for q, dg in zip(sorgular, dogru):
        t0 = time.perf_counter()
        r = c.query_points(AD, query=q.tolist(), limit=K, search_params=ayar)
        sureler.append((time.perf_counter() - t0) * 1000)
        recaller.append(len({p.id for p in r.points} & set(dg[:K].tolist())) / K)
    sureler = np.array(sureler)
    return (float(np.mean(recaller)), float(sureler.mean()),
            float(np.percentile(sureler, 95)), float(1000 / sureler.mean()))


yeni = not os.path.exists(CSV_YOLU)
with open(CSV_YOLU, "a", newline="", encoding="utf-8") as f:
    w = csv.writer(f)
    if yeni:
        w.writerow(BASLIK)
    for ef in EF_DEGERLERI:
        for t in range(1, TEKRAR + 1):
            rec, ort, p95, qps = olc(ef)
            w.writerow(["qdrant", VERI, N, ef, t,
                        round(rec, 4), round(ort, 2), round(p95, 2), round(qps, 1)])
            f.flush()                                  # her olcum hemen diske yazilir
            print(f"ef={ef:4d} tekrar={t}  recall={rec:.3f}  ort={ort:.1f} ms  "
                  f"p95={p95:.1f} ms  sorgu/sn={qps:.0f}")

# Ozet: ortalama ve standart sapma
import pandas as pd
df = pd.read_csv(CSV_YOLU)
df = df[(df["veri"] == VERI) & (df["n"] == N)]
ozet = df.groupby("ef_search")[["recall_at_10", "ort_ms", "p95_ms", "sorgu_sn"]].agg(["mean", "std"])
print("\n", ozet.round(3))

print("CSV yolu:", os.path.abspath(CSV_YOLU))
print("Dosya var mi:", os.path.exists(CSV_YOLU))