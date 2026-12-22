# DBR-100: payload + iki vektoru yukler, dogrular, takma adi cevirir
#
# Kullanim:
#   python -m veritabani.qdrant.yukle <vektor_klasoru> <yeni_koleksiyon_adi>
#   ornek: python -m veritabani.qdrant.yukle veri/gercek vakalar_v5
#
#   FR-64 (ice aktarma klasoru, mevcut koleksiyona ekleme):
#   python -m veritabani.qdrant.yukle --ekle veri/ice_aktarma/<klasor> [--kuru]
#   python -m veritabani.qdrant.yukle --geri-al veri/ice_aktarma/<klasor> [--onayla]   (yarim kalirsa)
#
# Guvenlik kurallari:
#   * Var olan bir koleksiyonun uzerine, --uzerine-yaz verilmedikce yazilmaz.
#   * Su an takma adla kullanilan koleksiyon hicbir kosulda silinmez.
#   * Takma ad, yalnizca yukleme ve dogrulama bittikten sonra cevrilir.
#   * Takma ad adimi hata verirse yeni koleksiyon, takma adin nereyi gosterdigi
#     dogrulanmadan silinmez.
import argparse
import hashlib
import json
import os
import sys
import time
import uuid
from datetime import datetime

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


# ---------------------------------------------------------------------------
# FR-64: ice aktarma klasorunu MEVCUT koleksiyona ekleme
# Klasor: kimlikler.csv, vektorler_clip.npy, vektorler_biomedclip.npy, kayitlar.json
# (i. satir/kayit hep ayni goruntu). Qdrant'ta islem (transaction) yoktur; bu
# yuzden once her sey dogrulanir, once tum kimlikler denetlenir, yarim kalirsa
# yalnizca BU YUKLEMEDE eklenen noktalar silinir.
HAZIR = "hazir.txt"              # PostgreSQL'e yazma onaylandi ve sayilar dogrulandi
DOGRULANMADI = "DOGRULANMADI.txt"
YUKLENDI = "qdrant_yuklendi.txt"
YUKLENIYOR = "qdrant_yukleniyor.txt"   # yukleme BASLADI isareti (yalniz --geri-al bunu okur)
# ust_veri.parquet'in 18 sutunu; kayitlar.json bunlari ayni adla tasir
KAYIT_ALANLARI = ("goruntu_id", "veri_seti", "dosya_yolu", "hasta_id", "lezyon_id", "yas",
                  "cinsiyet_kod", "bolge_kod", "bolge_orijinal", "teshis_kod",
                  "teshis_orijinal", "kotu_huylu", "teshis", "bolge", "cinsiyet",
                  "dosya_var", "kopya_asil_id", "kopya_mi")
# PostgreSQL'e giden, Qdrant payload'inda tutulmayan alanlar
PAYLOAD_DISI = ("genislik", "yukseklik")


def ice_aktarma_oku(klasor):
    """Klasoru okur ve dogrular; (kayitlar_df, clip, bio) doner. Hata: YuklemeHatasi."""
    if not os.path.isdir(klasor):
        raise YuklemeHatasi(f"{klasor} klasoru bulunamadi")
    if os.path.isfile(os.path.join(klasor, DOGRULANMADI)):
        raise YuklemeHatasi(f"{klasor} icinde {DOGRULANMADI} var: PostgreSQL yazimi dogrulanamadi, "
                            "bu klasor yuklenmez.")
    if not os.path.isfile(os.path.join(klasor, HAZIR)):
        raise YuklemeHatasi(f"{klasor} icinde {HAZIR} yok: PostgreSQL yazimi onaylanmadan "
                            "Qdrant'a yuklenmez.")
    for dosya in ("kimlikler.csv", "vektorler_clip.npy", "vektorler_biomedclip.npy",
                  "kayitlar.json"):
        if not os.path.isfile(os.path.join(klasor, dosya)):
            raise YuklemeHatasi(f"{klasor}/{dosya} bulunamadi")

    tablo = pd.read_csv(os.path.join(klasor, "kimlikler.csv"))
    if "goruntu_id" not in tablo.columns:
        raise YuklemeHatasi("kimlikler.csv icinde 'goruntu_id' sutunu yok")
    kimlikler = tablo["goruntu_id"].astype(str)
    clip = np.load(os.path.join(klasor, "vektorler_clip.npy"))
    bio = np.load(os.path.join(klasor, "vektorler_biomedclip.npy"))
    vektorleri_dogrula(kimlikler, clip, bio)

    try:
        with open(os.path.join(klasor, "kayitlar.json"), encoding="utf-8") as f:
            kayitlar = json.load(f)
    except ValueError as e:
        raise YuklemeHatasi(f"kayitlar.json okunamadi: {e}")
    if not isinstance(kayitlar, list) or not all(isinstance(k, dict) for k in kayitlar):
        raise YuklemeHatasi("kayitlar.json bir kayit listesi olmali")
    if len(kayitlar) != len(kimlikler):
        raise YuklemeHatasi(f"kayitlar.json'da {len(kayitlar)} kayit, kimlikler.csv'de "
                            f"{len(kimlikler)} kimlik var")
    izinli = set(KAYIT_ALANLARI) | set(PAYLOAD_DISI)
    for i, (k, kid) in enumerate(zip(kayitlar, kimlikler)):
        eksik = [a for a in KAYIT_ALANLARI if a not in k]
        fazla = [a for a in k if a not in izinli]
        if eksik or fazla:
            raise YuklemeHatasi(f"kayit {i} ({kid}): eksik alan {eksik}, bilinmeyen alan {fazla}")
        if str(k["goruntu_id"]) != kid:
            raise YuklemeHatasi(f"kayit {i}: kayitlar.json'da {k['goruntu_id']}, "
                                f"kimlikler.csv'de {kid}; siralar eslesmiyor")
        if k["kopya_mi"] is not False:
            raise YuklemeHatasi(f"kayit {i} ({kid}): kopya_mi false olmali, gelen {k['kopya_mi']!r}")
    df = pd.DataFrame([{a: k[a] for a in KAYIT_ALANLARI} for k in kayitlar],
                      columns=list(KAYIT_ALANLARI))
    df["goruntu_id"] = kimlikler.to_numpy()
    print("Okundu:", len(df), "kayit, vektorler ve kayit sirasi dogrulandi")
    return df, clip, bio


def _hedef_koleksiyon(c, koleksiyon, alias):
    """Takma adi gercek koleksiyon adina cozer; iki adli vektor yapisini denetler."""
    ad = koleksiyon or alias_hedefleri(c).get(alias)
    if not ad:
        raise YuklemeHatasi(f"'{alias}' takma adi yok; --koleksiyon ile bir koleksiyon ver.")
    if not c.collection_exists(ad):
        raise YuklemeHatasi(f"{ad} koleksiyonu bulunamadi")
    vektorler = c.get_collection(ad).config.params.vectors
    if not isinstance(vektorler, dict) or set(vektorler) != {"clip", "biomedclip"} \
            or any(v.size != BOYUT for v in vektorler.values()):
        raise YuklemeHatasi(f"{ad} koleksiyonunun vektor yapisi beklenenden farkli "
                            f"(clip ve biomedclip, {BOYUT} boyut)")
    return ad


def _yuklenmis_koleksiyonlar(klasor):
    """qdrant_yuklendi.txt'teki 'koleksiyon: <ad>' satirlari (klasor birden cok koleksiyona
    yuklenmis olabilir)."""
    yol = os.path.join(klasor, YUKLENDI)
    if not os.path.isfile(yol):
        return []
    with open(yol, encoding="utf-8") as f:
        return [s.split(":", 1)[1].strip() for s in f.read().splitlines()
                if s.startswith("koleksiyon:")]


def _idler_ozeti(idler):
    return hashlib.sha256("\n".join(idler).encode("utf-8")).hexdigest()


def _yukleniyor_yaz(klasor, ad, idler, onceki):
    """Ilk upsert'ten ONCE yazilir: hangi koleksiyona, hangi kimliklerle (ozet) yukleme basladi."""
    yol = os.path.join(klasor, YUKLENIYOR)
    with open(yol, "w", encoding="utf-8") as f:
        f.write(f"koleksiyon: {ad}\nnokta: {len(idler)}\nonceki: {onceki}\n"
                f"idler_ozeti: {_idler_ozeti(idler)}\n"
                f"zaman: {datetime.now().isoformat(timespec='seconds')}\n")


def _yukleniyor_oku(klasor):
    yol = os.path.join(klasor, YUKLENIYOR)
    if not os.path.isfile(yol):
        return None
    alanlar = {}
    with open(yol, encoding="utf-8") as f:
        for satir in f.read().splitlines():
            if ":" in satir:
                k, v = satir.split(":", 1)
                alanlar[k.strip()] = v.strip()
    return alanlar


def _yukleniyor_sil(klasor):
    try:
        os.remove(os.path.join(klasor, YUKLENIYOR))
    except FileNotFoundError:
        pass
    except OSError as e:
        print(f"UYARI: {YUKLENIYOR} silinemedi ({e}); elle sil.")


def _var_olanlar(c, ad, idler, parca=500):
    var = []
    for b in range(0, len(idler), parca):
        sonuc = c.retrieve(ad, ids=idler[b:b + parca], with_payload=False, with_vectors=False)
        var += [str(p.id) for p in sonuc]
    return var


def ice_aktarma_ekle(c, klasor, koleksiyon=None, alias=ALIAS, kuru=False):
    df, clip, bio = ice_aktarma_oku(klasor)
    ad = _hedef_koleksiyon(c, koleksiyon, alias)
    idler = [str(uuid.uuid5(AD_ALANI, g)) for g in df["goruntu_id"]]

    if os.path.isfile(os.path.join(klasor, YUKLENIYOR)):
        raise YuklemeHatasi(f"{klasor} icin yarim kalmis bir yukleme kaydi var ({YUKLENIYOR}). "
                            f"Once temizle: python -m veritabani.qdrant.yukle --geri-al {klasor}")
    onceki_hedefler = _yuklenmis_koleksiyonlar(klasor)
    if ad in onceki_hedefler:
        raise YuklemeHatasi(f"{klasor} daha once {ad} koleksiyonuna yuklenmis ({YUKLENDI} var), "
                            "tekrar yuklenmez.")
    if onceki_hedefler:     # tam yeniden kurulumdan sonra klasor yeni koleksiyona eklenebilir
        print(f"Bilgi: klasor daha once {', '.join(onceki_hedefler)} koleksiyonuna yuklenmisti; "
              f"{ad} icin yeniden ekleniyor.")

    # Qdrant'ta islem yok: tek bir kimlik bile varsa HICBIR SEY yuklenmez.
    # Bilinen sinir: denetim ile yazma arasinda baska bir surec ayni kimligi eklerse upsert onu ezer
    # ve geri alma onu siler. Tek operatorlu kurulumda kabul edilir (018'deki gibi bilerek
    # birakilan pencere, README'de belirtilmistir).
    var = set(_var_olanlar(c, ad, idler))
    if var:
        ornek = [g for g, i in zip(df["goruntu_id"], idler) if i in var][:5]
        raise YuklemeHatasi(f"{len(var)} kimlik {ad} koleksiyonunda zaten var, hicbir sey "
                            f"yuklenmedi. Ornek: {ornek}")
    onceki = c.count(ad, exact=True).count
    print(f"Hedef: {ad} (simdi {onceki} nokta), eklenecek: {len(df)}, hepsi yeni kimlik")
    if kuru:
        print("KURU CALISMA: hicbir sey yuklenmedi.")
        return

    kayit_listesi = df.to_dict("records")
    try:
        _yukleniyor_yaz(klasor, ad, idler, onceki)
    except OSError as e:
        raise YuklemeHatasi(f"{YUKLENIYOR} yazilamadi ({e}); yukleme baslatilmadi.") from None
    try:
        t0 = time.perf_counter()
        for b in range(0, len(df), 256):
            noktalar = [
                m.PointStruct(
                    id=idler[i],
                    vector={"clip": clip[i].tolist(), "biomedclip": bio[i].tolist()},
                    payload=payload_hazirla(kayit_listesi[i]),
                )
                for i in range(b, min(b + 256, len(df)))
            ]
            c.upsert(ad, points=noktalar, wait=True)
        print("Yukleme: %.1f sn" % (time.perf_counter() - t0))
        sonra = c.count(ad, exact=True).count
        if sonra != onceki + len(df):
            raise RuntimeError(f"Nokta sayisi uyusmuyor: {sonra}, beklenen {onceki + len(df)}")
        ornek_dogrula(c, ad, df, clip, bio)
        print("Ornek noktalar geri okunup dogrulandi")
    except BaseException as e:      # Ctrl+C (KeyboardInterrupt) de geri almayi atlamaz
        print("HATA:", str(e) or type(e).__name__)
        # yalnizca bu yuklemede eklenmis (onceden var olmadigi denetlenmis) noktalari geri al
        try:
            c.delete(ad, points_selector=m.PointIdsList(points=idler), wait=True)
            kalan = c.count(ad, exact=True).count
            print(f"Bu yuklemede eklenen noktalar silindi; koleksiyonda {kalan} nokta var "
                  f"(baslangic: {onceki}).")
            _yukleniyor_sil(klasor)
        except BaseException as e2:     # geri alma sirasinda 2. Ctrl+C de kurtarma komutunu gostersin
            print(f"UYARI: geri alma tamamlanamadi ({str(e2) or type(e2).__name__}). {YUKLENDI} yazilmadi, {YUKLENIYOR} duruyor; "
                  f"temizlemek icin: python -m veritabani.qdrant.yukle --geri-al {klasor} "
                  f"--koleksiyon {ad} --onayla")
        raise

    try:
        with open(os.path.join(klasor, YUKLENDI), "a", encoding="utf-8") as f:
            f.write(f"koleksiyon: {ad}\nnokta: {len(df)}\nonceki: {onceki}\nsonraki: {sonra}\n"
                    f"zaman: {datetime.now().isoformat(timespec='seconds')}\n\n")
    except OSError as e:
        # Basari isareti yazilamadiysa yukleme kaydi KORUNUR: iki isaret de olmazsa klasor
        # ne yeniden yuklenebilir (kimlikler var) ne de geri alinabilir (kayit yok).
        raise YuklemeHatasi(
            f"{len(df)} nokta {ad} koleksiyonuna eklendi ve dogrulandi, ama {YUKLENDI} yazilamadi ({e}). "
            f"{YUKLENIYOR} korunuyor. Klasore yazma iznini duzelt. Yuklemeyi geri almak icin: "
            f"python -m veritabani.qdrant.yukle --geri-al {klasor} --koleksiyon {ad} --onayla . "
            f"Noktalari tutacaksan {YUKLENIYOR} dosyasini elle sil.")
    _yukleniyor_sil(klasor)
    print(f"Tamam: {len(df)} nokta eklendi, {ad} simdi {sonra} nokta.")


def ice_aktarma_geri_al(c, klasor, koleksiyon=None, alias=ALIAS, onayla=False):
    """Yarim kalmis --ekle yuklemesinin noktalarini siler. YALNIZCA klasorde yukleme-basladi
    isareti (qdrant_yukleniyor.txt) varsa ve isaretteki koleksiyon + kimlik ozeti eslesiyorsa
    calisir; hic baslamamis bir yukleme icin ya da kimlikler baska yoldan gelmisse silmez."""
    yol = os.path.join(klasor, "kimlikler.csv")
    if not os.path.isfile(yol):
        raise YuklemeHatasi(f"{yol} bulunamadi")
    tablo = pd.read_csv(yol)
    if "goruntu_id" not in tablo.columns:
        raise YuklemeHatasi("kimlikler.csv icinde 'goruntu_id' sutunu yok")
    isaret = _yukleniyor_oku(klasor)
    if isaret is None:
        raise YuklemeHatasi(f"{klasor} icin baslamis bir yukleme kaydi yok ({YUKLENIYOR} yok): "
                            "geri alinacak bir sey yok. Koleksiyondaki noktalara dokunulmadi.")
    hedef = isaret.get("koleksiyon", "")
    if koleksiyon and koleksiyon != hedef:
        raise YuklemeHatasi(f"yukleme kaydi {hedef} koleksiyonu icin; --koleksiyon {koleksiyon} "
                            "ile uyusmuyor. Dokunulmadi.")
    ad = _hedef_koleksiyon(c, hedef, alias)
    if ad in _yuklenmis_koleksiyonlar(klasor):
        raise YuklemeHatasi(f"{klasor} {ad} koleksiyonuna basariyla yuklenmis ({YUKLENDI} var); "
                            "geri alma yalnizca yarim kalan yuklemeler icindir.")
    idler = [str(uuid.uuid5(AD_ALANI, str(g))) for g in tablo["goruntu_id"]]
    if _idler_ozeti(idler) != isaret.get("idler_ozeti"):
        raise YuklemeHatasi("kimlikler.csv yukleme basladiktan sonra degismis (ozet uyusmuyor); "
                            "guvenli olmadigi icin silinmedi.")
    var = _var_olanlar(c, ad, idler)
    if not var:
        print(f"{ad} icinde bu klasorun hicbir noktasi yok; yukleme kaydi temizleniyor.")
        if onayla:
            _yukleniyor_sil(klasor)
        else:
            print(f"Kaydi silmek icin --onayla ekle.")
        return
    print(f"{ad} icinde bu klasorun {len(var)}/{len(idler)} noktasi var "
          f"(yukleme kaydi: {isaret.get('zaman', '?')}).")
    if not onayla:
        print("Silmek icin --onayla ekle.")
        return
    onceki = c.count(ad, exact=True).count
    c.delete(ad, points_selector=m.PointIdsList(points=var), wait=True)
    sonra = c.count(ad, exact=True).count
    if sonra != onceki - len(var):
        raise RuntimeError(f"Silme sonrasi nokta sayisi tutmuyor: {sonra}, beklenen "
                           f"{onceki - len(var)}")
    _yukleniyor_sil(klasor)
    print(f"{len(var)} nokta silindi; {ad} simdi {sonra} nokta. Klasor yeniden yuklenebilir.")


def main(argv=None):
    ap = argparse.ArgumentParser(description="Vektorleri ve payload'i Qdrant'a yukler.")
    ap.add_argument("klasor", help="kimlikler.csv ve vektorler_*.npy klasoru, orn. veri/gercek "
                                   "(--ekle / --geri-al ile: ice aktarma klasoru)")
    ap.add_argument("ad", nargs="?", help="olusturulacak koleksiyon adi, orn. vakalar_v5 "
                                          "(--ekle / --geri-al ile verilmez)")
    ap.add_argument("--alias", default=ALIAS)
    ap.add_argument("--ust-veri", default=UST_VERI)
    ap.add_argument("--uzerine-yaz", action="store_true",
                    help="ayni adli, takma adla kullanilmayan koleksiyonu silip yeniden kur")
    ap.add_argument("--ekle", action="store_true",
                    help="FR-64: klasoru mevcut koleksiyona ekle (yeni koleksiyon kurmaz)")
    ap.add_argument("--geri-al", action="store_true",
                    help="FR-64: yarim kalan --ekle yuklemesinin noktalarini sil (tikanan klasoru kurtarir)")
    ap.add_argument("--koleksiyon", help="--ekle / --geri-al ile: hedef koleksiyon "
                                         "(bos: takma adin hedefi)")
    ap.add_argument("--kuru", action="store_true",
                    help="--ekle ile: yalniz denetle, hicbir sey yukleme")
    ap.add_argument("--onayla", action="store_true", help="--geri-al ile: silmeyi onayla")
    a = ap.parse_args(argv)
    if a.ekle and a.geri_al:
        ap.error("--ekle ve --geri-al birlikte verilmez")
    if a.ekle or a.geri_al:
        if a.ad or a.uzerine_yaz:
            ap.error("--ekle / --geri-al ile koleksiyon adi ve --uzerine-yaz verilmez")
        if a.kuru and not a.ekle:
            ap.error("--kuru yalniz --ekle ile kullanilir")
        if a.onayla and not a.geri_al:
            ap.error("--onayla yalniz --geri-al ile kullanilir")
    else:
        if not a.ad:
            ap.error("koleksiyon adi gerekli (ya da --ekle / --geri-al kullan)")
        if a.koleksiyon or a.kuru or a.onayla:
            ap.error("--koleksiyon, --kuru ve --onayla yalniz --ekle / --geri-al ile kullanilir")
    load_dotenv()
    c = QdrantClient(url=os.getenv("QDRANT_URL", "http://localhost:6333"),
                     api_key=os.getenv("QDRANT_ANAHTAR"), timeout=600)
    try:
        if a.ekle:
            ice_aktarma_ekle(c, a.klasor, a.koleksiyon, a.alias, a.kuru)
        elif a.geri_al:
            ice_aktarma_geri_al(c, a.klasor, a.koleksiyon, a.alias, a.onayla)
        else:
            yukle(c, a.klasor, a.ad, a.alias, a.ust_veri, a.uzerine_yaz)
    except YuklemeHatasi as e:
        sys.exit(f"HATA: {e}")


if __name__ == "__main__":
    main()
