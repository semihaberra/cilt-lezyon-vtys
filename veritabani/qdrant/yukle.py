# DBR-100: payload + iki vektoru yukler, dogrular, takma adi cevirir
#
# Kullanim:
#   python -m veritabani.qdrant.yukle <vektor_klasoru> <yeni_koleksiyon_adi>
#   ornek: python -m veritabani.qdrant.yukle veri/gercek vakalar_v5
#
# Guvenlik kurallari:
#   * Var olan bir koleksiyonun uzerine, --uzerine-yaz verilmedikce yazilmaz.
#   * Su an takma adla kullanilan koleksiyon hicbir kosulda silinmez.
#   * Takma ad, yalnizca yukleme ve dogrulama bittikten sonra cevrilir.
#   * Takma ad adimi hata verirse yeni koleksiyon, takma adin nereyi gosterdigi
#     dogrulanmadan silinmez.
import argparse
import os
import sys
import time
import uuid

import numpy as np
import pandas as pd
from dotenv import load_dotenv
from qdrant_client import QdrantClient, models as m

ALIAS = "vakalar"
BOYUT = 512
NORM_TOLERANS = 1e-3
AD_ALANI = uuid.UUID("6f1c2a52-0000-4000-8000-000000000000")  # sabit, hep ayni
UST_VERI = "veri/ust_veri.parquet"

INDEKSLER = [("yas", m.PayloadSchemaType.INTEGER),
             ("cinsiyet_kod", m.PayloadSchemaType.KEYWORD),
             ("bolge_kod", m.PayloadSchemaType.KEYWORD),
             ("teshis_kod", m.PayloadSchemaType.KEYWORD),
             ("lezyon_id", m.PayloadSchemaType.KEYWORD),
             ("hasta_id", m.PayloadSchemaType.KEYWORD),
             ("kotu_huylu", m.PayloadSchemaType.BOOL),
             ("veri_seti", m.PayloadSchemaType.KEYWORD),
             ("kopya_mi", m.PayloadSchemaType.BOOL)]


class YuklemeHatasi(Exception):
    """Yukleme baslamadan once bulunan, kullaniciya oldugu gibi gosterilen hata."""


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


def _ornek(indeksler, n=3):
    return [int(i) for i in indeksler[:n]]


def vektorleri_dogrula(kimlikler, clip, bio):
    """Her vektoru tek tek denetler; sorun varsa YuklemeHatasi firlatir."""
    kimlikler = pd.Series(kimlikler)
    if kimlikler.isna().any() or (kimlikler.astype(str).str.strip() == "").any():
        raise YuklemeHatasi("kimlikler.csv icinde bos kimlik var")
    kopya = kimlikler[kimlikler.duplicated()]
    if len(kopya):
        raise YuklemeHatasi(f"kimlikler.csv icinde {len(kopya)} tekrarli kimlik var, "
                            f"ornek: {list(kopya.iloc[:3])}")
    for ad, v in (("clip", clip), ("biomedclip", bio)):
        if v.ndim != 2 or v.shape[1] != BOYUT:
            raise YuklemeHatasi(f"{ad}: sekil {v.shape}, beklenen (N, {BOYUT})")
        if not np.issubdtype(v.dtype, np.floating):
            raise YuklemeHatasi(f"{ad}: sayi turu {v.dtype}, ondalikli olmali")
        if len(v) != len(kimlikler):
            raise YuklemeHatasi(f"{ad}: {len(v)} vektor var, {len(kimlikler)} kimlik var")
        sonlu = np.isfinite(v).all(axis=1)
        if not sonlu.all():
            kotu = np.flatnonzero(~sonlu)
            raise YuklemeHatasi(f"{ad}: {len(kotu)} vektorde NaN/sonsuz deger var, "
                                f"satir ornekleri: {_ornek(kotu)}")
        sapma = np.abs(np.linalg.norm(v.astype("float64"), axis=1) - 1.0)
        kotu = np.flatnonzero(sapma > NORM_TOLERANS)
        if len(kotu):
            raise YuklemeHatasi(f"{ad}: {len(kotu)} vektor birim uzunlukta degil "
                                f"(en buyuk sapma {sapma.max():.4g}), "
                                f"satir ornekleri: {_ornek(kotu)}")


def veriyi_oku(klasor, ust_veri_yolu=UST_VERI):
    """Klasoru okur, kimlik sirasina gore hizalar, dogrular. (ust, clip, bio) doner."""
    for dosya in ("kimlikler.csv", "vektorler_clip.npy", "vektorler_biomedclip.npy"):
        if not os.path.isfile(os.path.join(klasor, dosya)):
            raise YuklemeHatasi(f"{klasor}/{dosya} bulunamadi")
    tablo = pd.read_csv(os.path.join(klasor, "kimlikler.csv"))
    if "goruntu_id" not in tablo.columns:
        raise YuklemeHatasi("kimlikler.csv icinde 'goruntu_id' sutunu yok")
    kimlikler = tablo["goruntu_id"]
    clip = np.load(os.path.join(klasor, "vektorler_clip.npy"))
    bio = np.load(os.path.join(klasor, "vektorler_biomedclip.npy"))
    vektorleri_dogrula(kimlikler, clip, bio)

    ust = pd.read_parquet(ust_veri_yolu)
    if "goruntu_id" not in ust.columns:
        raise YuklemeHatasi(f"{ust_veri_yolu} icinde 'goruntu_id' sutunu yok")
    if ust["goruntu_id"].duplicated().any():
        raise YuklemeHatasi(f"{ust_veri_yolu} icinde tekrarli goruntu_id var")
    ust = ust.set_index("goruntu_id")
    eksik = set(kimlikler) - set(ust.index)
    if eksik:
        raise YuklemeHatasi(f"{len(eksik)} kimlik ust veride yok, ornek: {list(eksik)[:3]}")
    ust = ust.loc[kimlikler].reset_index()
    if not (ust["goruntu_id"].to_numpy() == kimlikler.to_numpy()).all():
        raise YuklemeHatasi("ust veri satirlari kimlik sirasiyla eslesmedi")
    print("Okundu:", len(ust), "satir, vektorler dogrulandi")
    return ust, clip, bio


def alias_hedefleri(c):
    return {a.alias_name: a.collection_name for a in c.get_aliases().aliases}


def ornek_dogrula(c, ad, ust, clip, bio, n=20):
    """Yuklenen noktalardan bir kismini geri okuyup kimlik ve vektor eslesmesini denetler."""
    adet = len(ust)
    secim = sorted(set([0, adet - 1] + list(np.linspace(0, adet - 1, min(n, adet),
                                                        dtype=int))))
    idler = [str(uuid.uuid5(AD_ALANI, str(ust["goruntu_id"].iloc[i]))) for i in secim]
    bulunan = {p.id: p for p in c.retrieve(ad, ids=idler, with_payload=True,
                                           with_vectors=True)}
    for i, pid in zip(secim, idler):
        p = bulunan.get(pid)
        if p is None:
            raise RuntimeError(f"ornek nokta bulunamadi (satir {i})")
        if p.payload.get("goruntu_id") != ust["goruntu_id"].iloc[i]:
            raise RuntimeError(f"ornek noktanin kimligi eslesmedi (satir {i})")
        for model, v in (("clip", clip), ("biomedclip", bio)):
            if not np.allclose(np.asarray(p.vector[model]), v[i], atol=1e-5):
                raise RuntimeError(f"ornek noktanin {model} vektoru eslesmedi (satir {i})")


def yukle(c, klasor, ad, alias=ALIAS, ust_veri_yolu=UST_VERI, uzerine_yaz=False):
    ust, clip, bio = veriyi_oku(klasor, ust_veri_yolu)

    # Yeni koleksiyonu kurmadan once: neyin uzerine yazilacagini denetle
    if alias_hedefleri(c).get(alias) == ad:
        raise YuklemeHatasi(f"{ad} su an '{alias}' takma adiyla kullaniliyor, silinmez. "
                            "Baska bir koleksiyon adi ver.")
    if c.collection_exists(ad):
        if not uzerine_yaz:
            raise YuklemeHatasi(f"{ad} zaten var, uzerine yazilmadi. "
                                "Baska bir ad ver ya da bilerek --uzerine-yaz kullan.")
        c.delete_collection(ad)

    alias_adimi_basladi = False
    try:
        c.create_collection(
            ad,
            vectors_config={
                "clip": m.VectorParams(size=BOYUT, distance=m.Distance.COSINE),
                "biomedclip": m.VectorParams(size=BOYUT, distance=m.Distance.COSINE),
            },
            hnsw_config=m.HnswConfigDiff(m=16, ef_construct=64),
            optimizers_config=m.OptimizersConfigDiff(indexing_threshold=0),
        )
        for alan, tur in INDEKSLER:
            c.create_payload_index(ad, field_name=alan, field_schema=tur)

        t0 = time.perf_counter()
        noktalar = (
            m.PointStruct(
                id=str(uuid.uuid5(AD_ALANI, str(satir["goruntu_id"]))),
                vector={"clip": clip[i].tolist(), "biomedclip": bio[i].tolist()},
                payload=payload_hazirla(satir),
            )
            for i, satir in enumerate(ust.to_dict("records"))
        )
        c.upload_points(ad, noktalar, batch_size=256)
        print("Yukleme: %.1f sn" % (time.perf_counter() - t0))

        c.update_collection(ad, optimizers_config=m.OptimizersConfigDiff(
            indexing_threshold=20000))
        while c.get_collection(ad).status != m.CollectionStatus.GREEN:
            time.sleep(2)

        sayi = c.count(ad, exact=True).count
        print("Nokta sayisi:", sayi, "(beklenen:", len(ust), ")")
        if sayi != len(ust):
            raise RuntimeError("Nokta sayisi uyusmuyor")
        ornek_dogrula(c, ad, ust, clip, bio)
        print("Ornek noktalar geri okunup dogrulandi")

        # Takma adi tek islemle cevir (bu satirdan sonra sonuc belirsiz olabilir)
        islemler = []
        if alias in alias_hedefleri(c):
            islemler.append(m.DeleteAliasOperation(
                delete_alias=m.DeleteAlias(alias_name=alias)))
        islemler.append(m.CreateAliasOperation(
            create_alias=m.CreateAlias(collection_name=ad, alias_name=alias)))
        alias_adimi_basladi = True
        c.update_collection_aliases(change_aliases_operations=islemler)
        print("Takma ad cevrildi:", c.get_aliases())

    except Exception as e:
        print("HATA:", e)
        _hatadan_sonra_temizle(c, ad, alias, alias_adimi_basladi)
        raise


def _hatadan_sonra_temizle(c, ad, alias, alias_adimi_basladi):
    """Yeni koleksiyonu, yalnizca takma adin ona bakmadigi KESIN ise siler."""
    if alias_adimi_basladi:
        try:
            hedef = alias_hedefleri(c).get(alias)
        except Exception:
            print(f"UYARI: takma adin nereyi gosterdigi okunamadi. {ad} SILINMEDI; "
                  f"durumu elle kontrol et (alias: {alias}).")
            return
        if hedef == ad:
            print(f"Takma ad '{alias}' {ad} koleksiyonunu gosteriyor, silinmedi. "
                  "Yukleme dogrulandi, yalniz son adim hata verdi.")
            return
    try:
        c.delete_collection(ad)
        print(f"Yeni koleksiyon ({ad}) silindi, takma ad degismedi")
    except Exception as e2:
        print(f"UYARI: {ad} silinemedi ({e2}); elle sil.")


def main(argv=None):
    ap = argparse.ArgumentParser(description="Vektorleri ve payload'i Qdrant'a yukler.")
    ap.add_argument("klasor", help="kimlikler.csv ve vektorler_*.npy klasoru, orn. veri/gercek")
    ap.add_argument("ad", help="olusturulacak koleksiyon adi, orn. vakalar_v5")
    ap.add_argument("--alias", default=ALIAS)
    ap.add_argument("--ust-veri", default=UST_VERI)
    ap.add_argument("--uzerine-yaz", action="store_true",
                    help="ayni adli, takma adla kullanilmayan koleksiyonu silip yeniden kur")
    a = ap.parse_args(argv)
    load_dotenv()
    c = QdrantClient(url=os.getenv("QDRANT_URL", "http://localhost:6333"),
                     api_key=os.getenv("QDRANT_ANAHTAR"), timeout=600)
    try:
        yukle(c, a.klasor, a.ad, a.alias, a.ust_veri, a.uzerine_yaz)
    except YuklemeHatasi as e:
        sys.exit(f"HATA: {e}")


if __name__ == "__main__":
    main()
