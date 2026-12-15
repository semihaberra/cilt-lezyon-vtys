# DBR-100: payload + iki vektoru yukler, dogrular, takma adi cevirir
import os
import sys
import time
import uuid
import numpy as np
import pandas as pd
from dotenv import load_dotenv
from qdrant_client import QdrantClient, models as m

load_dotenv()
c = QdrantClient(url="http://localhost:6333", api_key=os.getenv("QDRANT_ANAHTAR"),
                 timeout=600)

VEKTOR_KLASORU = sys.argv[1] if len(sys.argv) > 1 else "veri/sahte"
AD = sys.argv[2] if len(sys.argv) > 2 else "vakalar_v2"
ALIAS = "vakalar"
AD_ALANI = uuid.UUID("6f1c2a52-0000-4000-8000-000000000000")  # sabit, hep ayni


def temiz(v):
    if pd.isna(v):
        return None
    if hasattr(v, "item"):
        v = v.item()
    return v


def payload_hazirla(satir):
    p = {k: temiz(v) for k, v in satir.items()}
    if p.get("yas") is not None:
        p["yas"] = int(p["yas"])
    for k in ("kotu_huylu", "dosya_var", "kopya_mi"):
        if p.get(k) is not None:
            p[k] = bool(p[k])
    return p


# 1. Verileri oku ve kimlik sirasina gore hizala
kimlikler = pd.read_csv(f"{VEKTOR_KLASORU}/kimlikler.csv")["goruntu_id"]
ust = pd.read_parquet("veri/ust_veri.parquet").set_index("goruntu_id")
eksik = set(kimlikler) - set(ust.index)
if eksik:
    sys.exit(f"HATA: {len(eksik)} kimlik ust veride yok, ornek: {list(eksik)[:3]}")
ust = ust.loc[kimlikler].reset_index()

clip = np.load(f"{VEKTOR_KLASORU}/vektorler_clip.npy")
bio = np.load(f"{VEKTOR_KLASORU}/vektorler_biomedclip.npy")
if not (len(ust) == len(clip) == len(bio)):
    sys.exit(f"HATA: satir sayilari uyusmuyor: {len(ust)}, {len(clip)}, {len(bio)}")
for ad, v in (("clip", clip), ("biomedclip", bio)):
    if abs(float(np.linalg.norm(v[0])) - 1.0) > 1e-3:
        sys.exit(f"HATA: {ad} vektorleri birim uzunlukta degil")
print("Okundu:", len(ust), "satir")

# 2. Yeni koleksiyonu kur
bagli = {a.alias_name: a.collection_name for a in c.get_aliases().aliases}
if bagli.get(ALIAS) == AD:
    sys.exit(f"HATA: {AD} su an '{ALIAS}' takma adiyla kullaniliyor, silinmez. "
             "Baska bir koleksiyon adi ver.")
if c.collection_exists(AD):
    c.delete_collection(AD)
try:
    c.create_collection(
        AD,
        vectors_config={
            "clip": m.VectorParams(size=512, distance=m.Distance.COSINE),
            "biomedclip": m.VectorParams(size=512, distance=m.Distance.COSINE),
        },
        hnsw_config=m.HnswConfigDiff(m=16, ef_construct=64),
        optimizers_config=m.OptimizersConfigDiff(indexing_threshold=0),
    )
    for alan, tur in [("yas", m.PayloadSchemaType.INTEGER),
                      ("cinsiyet_kod", m.PayloadSchemaType.KEYWORD),
                      ("bolge_kod", m.PayloadSchemaType.KEYWORD),
                      ("teshis_kod", m.PayloadSchemaType.KEYWORD),
                      ("lezyon_id", m.PayloadSchemaType.KEYWORD),
                      ("hasta_id", m.PayloadSchemaType.KEYWORD),
                      ("kotu_huylu", m.PayloadSchemaType.BOOL),
                      ("veri_seti", m.PayloadSchemaType.KEYWORD),
                      ("kopya_mi", m.PayloadSchemaType.BOOL)]:
        c.create_payload_index(AD, field_name=alan, field_schema=tur)

    # 3. Yukle
    t0 = time.perf_counter()
    noktalar = (
        m.PointStruct(
            id=str(uuid.uuid5(AD_ALANI, str(satir["goruntu_id"]))),
            vector={"clip": clip[i].tolist(), "biomedclip": bio[i].tolist()},
            payload=payload_hazirla(satir),
        )
        for i, satir in enumerate(ust.to_dict("records"))
    )
    c.upload_points(AD, noktalar, batch_size=256)
    print("Yukleme: %.1f sn" % (time.perf_counter() - t0))

    c.update_collection(AD, optimizers_config=m.OptimizersConfigDiff(indexing_threshold=20000))
    while c.get_collection(AD).status != m.CollectionStatus.GREEN:
        time.sleep(2)

    # 4. Dogrula
    sayi = c.count(AD, exact=True).count
    print("Nokta sayisi:", sayi, "(beklenen:", len(ust), ")")
    if sayi != len(ust):
        raise RuntimeError("Nokta sayisi uyusmuyor")

    # 5. Takma adi tek islemle cevir
    mevcut = [a.alias_name for a in c.get_aliases().aliases]
    islemler = []
    if ALIAS in mevcut:
        islemler.append(m.DeleteAliasOperation(delete_alias=m.DeleteAlias(alias_name=ALIAS)))
    islemler.append(m.CreateAliasOperation(
        create_alias=m.CreateAlias(collection_name=AD, alias_name=ALIAS)))
    c.update_collection_aliases(change_aliases_operations=islemler)
    print("Takma ad cevrildi:", c.get_aliases())

except Exception as e:
    print("HATA:", e, "-> yeni koleksiyon siliniyor, takma ad degismedi")
    c.delete_collection(AD)
    raise