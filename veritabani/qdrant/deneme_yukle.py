# Deneme: parquet'ten payload hazirla, sahte vektorle yukle, filtreli ara
import os
import uuid
import numpy as np
import pandas as pd
from dotenv import load_dotenv
from qdrant_client import QdrantClient, models as m

load_dotenv()
c = QdrantClient(url="http://localhost:6333", api_key=os.getenv("QDRANT_ANAHTAR"))

AD = "vakalar_test"
AD_ALANI = uuid.UUID("6f1c2a52-0000-4000-8000-000000000000")  # sabit, hep ayni

# 1. Deneme koleksiyonunu bastan kur
if c.collection_exists(AD):
    c.delete_collection(AD)
c.create_collection(
    AD,
    vectors_config={
        "clip": m.VectorParams(size=512, distance=m.Distance.COSINE),
        "biomedclip": m.VectorParams(size=512, distance=m.Distance.COSINE),
    },
)
for alan, tur in [("yas", m.PayloadSchemaType.INTEGER),
                  ("cinsiyet_kod", m.PayloadSchemaType.KEYWORD),
                  ("teshis_kod", m.PayloadSchemaType.KEYWORD),
                  ("lezyon_id", m.PayloadSchemaType.KEYWORD)]:
    c.create_payload_index(AD, field_name=alan, field_schema=tur)

# 2. Parquet'ten ilk 1000 satir
df = pd.read_parquet("veri/ust_veri.parquet").head(1000)

def payload_hazirla(satir):
    p = {}
    for k, v in satir.items():
        if pd.isna(v):
            p[k] = None          # bos degerler None olur
        elif k == "yas":
            p[k] = int(v)
        elif k in ("kotu_huylu", "dosya_var"):
            p[k] = bool(v)
        else:
            p[k] = v
    return p

# 3. Sahte, birim uzunlukta vektorler (sabit tohum)
rng = np.random.default_rng(42)
def sahte(n):
    v = rng.normal(size=(n, 512)).astype("float32")
    return v / np.linalg.norm(v, axis=1, keepdims=True)

clip_v, bio_v = sahte(len(df)), sahte(len(df))

noktalar = [
    m.PointStruct(
        id=str(uuid.uuid5(AD_ALANI, satir["goruntu_id"])),
        vector={"clip": clip_v[i].tolist(), "biomedclip": bio_v[i].tolist()},
        payload=payload_hazirla(satir),
    )
    for i, (_, satir) in enumerate(df.iterrows())
]
c.upload_points(AD, noktalar, batch_size=256)
print("Yuklenen nokta:", c.count(AD, exact=True).count)

# 4. Filtreli arama: yas 40-60, ilk satirin lezyonu haric
haric = df.iloc[0]["lezyon_id"]
filtre = m.Filter(
    must=[m.FieldCondition(key="yas", range=m.Range(gte=40, lte=60))],
    must_not=[m.FieldCondition(key="lezyon_id", match=m.MatchValue(value=haric))],
)
r = c.query_points(AD, query=clip_v[0].tolist(), using="clip",
                   limit=5, query_filter=filtre, with_payload=True)
for p in r.points:
    print(round(p.score, 3), p.payload["goruntu_id"], p.payload["yas"],
          p.payload["teshis_kod"])