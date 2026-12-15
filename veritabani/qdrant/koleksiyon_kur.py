# DBR-109 - DBR-113: vakalar koleksiyonunu kurar (Bolum 8.8)
import os
from dotenv import load_dotenv
from qdrant_client import QdrantClient, models as m

load_dotenv()
c = QdrantClient(url="http://localhost:6333", api_key=os.getenv("QDRANT_ANAHTAR"))

AD = "vakalar_v1"

if c.collection_exists(AD):
    print(AD, "zaten var, atlandi.")
else:
    c.create_collection(
        AD,
        vectors_config={
            "clip": m.VectorParams(size=512, distance=m.Distance.COSINE),
            "biomedclip": m.VectorParams(size=512, distance=m.Distance.COSINE),
        },
        hnsw_config=m.HnswConfigDiff(m=16, ef_construct=64),
        # yukleme sirasinda indeksleme kapali, yukleme bitince 20000 yapilir
        optimizers_config=m.OptimizersConfigDiff(indexing_threshold=0),
    )
    print(AD, "olusturuldu.")

# Filtre alanlari icin payload indeksleri
alanlar = [
    ("yas", m.PayloadSchemaType.INTEGER),
    ("cinsiyet_kod", m.PayloadSchemaType.KEYWORD),
    ("bolge_kod", m.PayloadSchemaType.KEYWORD),
    ("teshis_kod", m.PayloadSchemaType.KEYWORD),
    ("lezyon_id", m.PayloadSchemaType.KEYWORD),
    ("hasta_id", m.PayloadSchemaType.KEYWORD),
    ("kotu_huylu", m.PayloadSchemaType.BOOL),
    ("veri_seti", m.PayloadSchemaType.KEYWORD),
]
for alan, tur in alanlar:
    c.create_payload_index(AD, field_name=alan, field_schema=tur)
    print("indeks:", alan)

print(c.get_collection(AD).payload_schema.keys())