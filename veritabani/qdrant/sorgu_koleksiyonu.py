# DBR-110, FR-38: sorgu_vektorleri koleksiyonu (gecmis sorgunun vektoru)
import os
import numpy as np
from dotenv import load_dotenv
from qdrant_client import QdrantClient, models as m

load_dotenv()
c = QdrantClient(url="http://localhost:6333", api_key=os.getenv("QDRANT_ANAHTAR"))

AD = "sorgu_vektorleri"
if not c.collection_exists(AD):
    c.create_collection(
        AD,
        vectors_config={
            "clip": m.VectorParams(size=512, distance=m.Distance.COSINE),
            "biomedclip": m.VectorParams(size=512, distance=m.Distance.COSINE),
        },
    )
    print(AD, "olusturuldu.")
else:
    print(AD, "zaten var.")

# Deneme: bir sorgu vektoru yaz, geri oku, sil
rng = np.random.default_rng(5)
v = rng.normal(size=512)
v = v / np.linalg.norm(v)
c.upsert(AD, points=[m.PointStruct(
    id=999999, vector={"clip": v.tolist()},
    payload={"sorgu_id": 999999, "model": "clip"})])

oku = c.retrieve(AD, ids=[999999], with_vectors=True, with_payload=True)[0]
print("Geri okunan:", oku.id, oku.payload)
print("Vektorler:", list(oku.vector.keys()), "| boyut:", len(oku.vector["clip"]))

c.delete(AD, points_selector=m.PointIdsList(points=[999999]))
print("Deneme kaydi silindi, nokta sayisi:", c.count(AD, exact=True).count)