# Sunum 1 icin: Qdrant veri yapisinin gercek ozeti
import os
from dotenv import load_dotenv
from qdrant_client import QdrantClient

load_dotenv()
c = QdrantClient(url="http://localhost:6333", api_key=os.getenv("QDRANT_ANAHTAR"))

for a in c.get_aliases().aliases:
    print("Takma ad:", a.alias_name, "->", a.collection_name)
ad = c.get_aliases().aliases[0].collection_name

info = c.get_collection(ad)
print("\nKoleksiyon:", ad, "| nokta:", info.points_count)
for vad, v in info.config.params.vectors.items():
    print("Vektor:", vad, v.size, v.distance)
h = info.config.hnsw_config
print("HNSW: m =", h.m, "| ef_construct =", h.ef_construct)

print("\nPayload indeksleri:")
for k, v in info.payload_schema.items():
    print(" ", k, "-", v.data_type)

nokta = c.scroll(ad, limit=1, with_payload=True)[0][0]
print("\nOrnek payload alanlari:")
print(" ", list(nokta.payload.keys()))