# DBR-104, FR-55: anlik yedek al, yeni koleksiyona geri yukle, dogrula
import os
import numpy as np
from dotenv import load_dotenv
from qdrant_client import QdrantClient

load_dotenv()
c = QdrantClient(url=os.getenv("QDRANT_URL", "http://127.0.0.1:6333"),
                 api_key=os.getenv("QDRANT_ANAHTAR"), timeout=900)

KAYNAK = c.get_aliases().aliases[0].collection_name   # vakalar -> vakalar_v3
TEST = "geri_yukleme_testi"

snap = c.create_snapshot(KAYNAK)
print("Yedek:", snap.name, "| boyut (MB): %.0f" % (snap.size / 1e6))

if c.collection_exists(TEST):
    c.delete_collection(TEST)
c.recover_snapshot(TEST, location=f"file:///qdrant/snapshots/{KAYNAK}/{snap.name}",
                   wait=True)

n_kaynak = c.count(KAYNAK, exact=True).count
n_test = c.count(TEST, exact=True).count
print("Nokta sayisi: kaynak", n_kaynak, "| geri yuklenen", n_test)

# Bir kaydi karsilastir
nokta = c.scroll(KAYNAK, limit=1, with_vectors=True, with_payload=True)[0][0]
geri = c.retrieve(TEST, ids=[nokta.id], with_vectors=True, with_payload=True)[0]
print("Payload ayni:", geri.payload == nokta.payload)
print("Vektorler ayni:", all(np.allclose(nokta.vector[k], geri.vector[k])
                              for k in nokta.vector))

c.delete_collection(TEST)
print("Test koleksiyonu silindi.")
print("\nBilgisayara kopyalamak icin:")
print(f"docker cp vtys_qdrant:/qdrant/snapshots/{KAYNAK}/{snap.name} yedekler\\")