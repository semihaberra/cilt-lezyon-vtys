# DBR-100, DBR-109: 100 bin sentetik vektoru Qdrant'a yukler (kiyaslama icin)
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
veri = np.load(f"veri/kiyaslama/veri_{N}.npy")

if c.collection_exists(AD):
    c.delete_collection(AD)

c.create_collection(
    AD,
    vectors_config=m.VectorParams(size=512, distance=m.Distance.COSINE),
    hnsw_config=m.HnswConfigDiff(m=16, ef_construct=64),
    optimizers_config=m.OptimizersConfigDiff(indexing_threshold=0),  # yuklerken kapali
)

t0 = time.perf_counter()
c.upload_collection(AD, vectors=veri, ids=range(len(veri)), batch_size=256)
print("Yukleme: %.1f sn" % (time.perf_counter() - t0))

# Yukleme bitti, indekslemeyi ac
c.update_collection(AD, optimizers_config=m.OptimizersConfigDiff(indexing_threshold=20000))

t1 = time.perf_counter()
while c.get_collection(AD).status != m.CollectionStatus.GREEN:
    time.sleep(2)
print("Indeksleme: %.1f sn" % (time.perf_counter() - t1))
print("Nokta sayisi:", c.count(AD, exact=True).count)