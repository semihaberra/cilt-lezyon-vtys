# DBR-113: INT8 niceleme ile Qdrant olcumu (3 tekrar, CSV)
import csv
import os
import time
import numpy as np
from dotenv import load_dotenv
from qdrant_client import QdrantClient, models as m

load_dotenv()
c = QdrantClient(url="http://localhost:6333", api_key=os.getenv("QDRANT_ANAHTAR"),
                 timeout=600)

N = 100_000
AD = f"kiyas_{N}_int8"
K, ISINMA, TEKRAR = 10, 50, 3
EF_DEGERLERI = (16, 40, 128)
VERI = "rastgele_yer_tutucu"   # gercek vektorler gelince "clip" yazilacak

CSV_YOLU = f"kiyaslama/sonuclar/qdrant_int8_{N}.csv"
os.makedirs("kiyaslama/sonuclar", exist_ok=True)
BASLIK = ["sistem", "veri", "n", "ef_search", "tekrar", "recall_at_10",
          "ort_ms", "p95_ms", "sorgu_sn"]

sorgular = np.load(f"veri/kiyaslama/sorgu_{N}.npy")
dogru = np.load(f"veri/kiyaslama/dogru_{N}.npy")

# 1. Nicelemeli koleksiyonu kur (yoksa)
if not c.collection_exists(AD):
    veri = np.load(f"veri/kiyaslama/veri_{N}.npy")
    c.create_collection(
        AD,
        vectors_config=m.VectorParams(size=512, distance=m.Distance.COSINE),
        hnsw_config=m.HnswConfigDiff(m=16, ef_construct=64),
        optimizers_config=m.OptimizersConfigDiff(indexing_threshold=0),
        quantization_config=m.ScalarQuantization(
            scalar=m.ScalarQuantizationConfig(type=m.ScalarType.INT8, always_ram=True)),
    )
    c.upload_collection(AD, vectors=veri, ids=range(len(veri)), batch_size=256)
    c.update_collection(AD, optimizers_config=m.OptimizersConfigDiff(indexing_threshold=20000))
    while c.get_collection(AD).status != m.CollectionStatus.GREEN:
        time.sleep(2)
    print("Koleksiyon kuruldu:", c.count(AD, exact=True).count, "nokta")


def olc(ef):
    ayar = m.SearchParams(
        hnsw_ef=ef,
        quantization=m.QuantizationSearchParams(rescore=True))
    for q in sorgular[:ISINMA]:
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
            w.writerow(["qdrant_int8", VERI, N, ef, t,
                        round(rec, 4), round(ort, 2), round(p95, 2), round(qps, 1)])
            f.flush()
            print(f"ef={ef:4d} tekrar={t}  recall={rec:.3f}  ort={ort:.1f} ms  "
                  f"p95={p95:.1f} ms  sorgu/sn={qps:.0f}")
print("CSV:", os.path.abspath(CSV_YOLU))