# Hat kontrolu: tam arama (exact) ile recall 1.000 cikmali
import os
import numpy as np
from dotenv import load_dotenv
from qdrant_client import QdrantClient, models as m

load_dotenv()
c = QdrantClient(url=os.getenv("QDRANT_URL", "http://127.0.0.1:6333"),
                 api_key=os.getenv("QDRANT_ANAHTAR"), timeout=900)

yol = "veri/kiyaslama/rastgele_yer_tutucu_100000"
sorgu = np.load(f"{yol}_sorgu.npy")
dogru = np.load(f"{yol}_dogru.npy")

rec = []
for q, dg in zip(sorgu[:100], dogru[:100]):
    r = c.query_points("kiyas_rastgele_yer_tutucu_100000", query=q.tolist(), limit=10,
                       search_params=m.SearchParams(exact=True))
    rec.append(len({p.id for p in r.points} & set(dg[:10].tolist())) / 10)
print("exact=True recall@10:", round(float(np.mean(rec)), 3), "(100 sorgu)")