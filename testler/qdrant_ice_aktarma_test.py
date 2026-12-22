# FR-64: ice aktarma klasorunu mevcut koleksiyona ekleme (yukle.ice_aktarma_ekle)
# Bellek ici Qdrant; gercek veri/sunucu gerekmez.
# Calistirma: python testler/qdrant_ice_aktarma_test.py   (repo kokunden, PYTHONPATH=.)
import contextlib
import io
import json
import os
import tempfile
import uuid

import numpy as np
import pandas as pd
from qdrant_client import QdrantClient, models as m

from veritabani.qdrant import yukle as y

rng = np.random.default_rng(7)


def norm(v):
    return (v / np.linalg.norm(v, axis=1, keepdims=True)).astype("float32")


def kayit(i, **ek):
    k = {"goruntu_id": f"ISIC_X{i:03d}", "veri_seti": "isic2020", "dosya_yolu": f"x/{i}.jpg",
         "hasta_id": f"IP_{i}", "lezyon_id": f"IL_{i}", "yas": 45.0 + i, "cinsiyet_kod": "male",
         "bolge_kod": "head/neck", "bolge_orijinal": "head/neck", "teshis_kod": "unknown",
         "teshis_orijinal": "unknown", "kotu_huylu": False, "teshis": "bilinmiyor",
         "bolge": "bas / boyun", "cinsiyet": "erkek", "dosya_var": True,
         "kopya_asil_id": None, "kopya_mi": False, "genislik": 512, "yukseklik": 512}
    k.update(ek)
    return k


def klasor_kur(d, n=5, hazir=True, kayitlar=None, bozma=None):
    kayitlar = kayitlar if kayitlar is not None else [kayit(i) for i in range(n)]
    clip, bio = norm(rng.normal(size=(n, 512))), norm(rng.normal(size=(n, 512)))
    if bozma:
        clip, bio = bozma(clip, bio)
    pd.DataFrame({"sira": range(n), "goruntu_id": [f"ISIC_X{i:03d}" for i in range(n)]}).to_csv(
        f"{d}/kimlikler.csv", index=False)       # ice_aktar.py ayni bicimde 'sira' sutunu yazar
    np.save(f"{d}/vektorler_clip.npy", clip)
    np.save(f"{d}/vektorler_biomedclip.npy", bio)
    with open(f"{d}/kayitlar.json", "w", encoding="utf-8") as f:
        json.dump(kayitlar, f)
    if hazir:
        open(f"{d}/hazir.txt", "w").write("tamam")
    return clip, bio


def koleksiyon_kur(c, ad="v1", mevcut=3):
    c.create_collection(ad, vectors_config={
        "clip": m.VectorParams(size=512, distance=m.Distance.COSINE),
        "biomedclip": m.VectorParams(size=512, distance=m.Distance.COSINE)})
    noktalar = [m.PointStruct(id=str(uuid.uuid5(y.AD_ALANI, f"ISIC_M{i}")),
                              vector={"clip": norm(rng.normal(size=(1, 512)))[0].tolist(),
                                      "biomedclip": norm(rng.normal(size=(1, 512)))[0].tolist()},
                              payload={"goruntu_id": f"ISIC_M{i}", "kopya_mi": False})
                for i in range(mevcut)]
    c.upsert(ad, points=noktalar)
    c.update_collection_aliases(change_aliases_operations=[m.CreateAliasOperation(
        create_alias=m.CreateAlias(collection_name=ad, alias_name="vakalar"))])


def hata_bekle(fonk, parca):
    try:
        fonk()
    except Exception as e:
        assert parca in str(e), f"beklenen '{parca}', gelen: {e}"
        return
    raise AssertionError(f"hata bekleniyordu ({parca})")


def yeni():
    c = QdrantClient(":memory:")
    koleksiyon_kur(c)
    return c


def sayi(c):
    return c.count("v1", exact=True).count


def test_1_basarili():
    c = yeni()
    with tempfile.TemporaryDirectory() as d:
        klasor_kur(d)
        y.ice_aktarma_ekle(c, d)
        assert sayi(c) == 8
        assert os.path.isfile(f"{d}/qdrant_yuklendi.txt")
        assert not os.path.exists(f"{d}/qdrant_yukleniyor.txt"), "basarida gecici kayit silinir"
        pid = str(uuid.uuid5(y.AD_ALANI, "ISIC_X002"))
        p = c.retrieve("v1", ids=[pid], with_payload=True)[0].payload
        assert p["yas"] == 47 and isinstance(p["yas"], int) and p["kopya_mi"] is False
        assert p["kopya_asil_id"] is None and "genislik" not in p and "yukseklik" not in p
        # ayni klasor ikinci kez yuklenmez
        hata_bekle(lambda: y.ice_aktarma_ekle(c, d), "daha once v1 koleksiyonuna yuklenmis")
        assert sayi(c) == 8
    print("1 basarili ekleme, payload ve isaret dosyasi: tamam")


def test_2_hazir_yok_ve_dogrulanmadi():
    c = yeni()
    with tempfile.TemporaryDirectory() as d:
        klasor_kur(d, hazir=False)
        hata_bekle(lambda: y.ice_aktarma_ekle(c, d), "hazir.txt yok")
        open(f"{d}/hazir.txt", "w").write("x")
        open(f"{d}/DOGRULANMADI.txt", "w").write("x")
        hata_bekle(lambda: y.ice_aktarma_ekle(c, d), "DOGRULANMADI.txt")
        assert sayi(c) == 3
    print("2 hazir.txt yok / DOGRULANMADI.txt var -> yuklenmiyor: tamam")


def test_3_var_olan_kimlik_hicbir_sey_yuklemez():
    c = yeni()
    with tempfile.TemporaryDirectory() as d:
        # 5 kayittan biri koleksiyonda zaten var (ISIC_M0)
        kayitlar = [kayit(i) for i in range(5)]
        kayitlar[3] = kayit(3, goruntu_id="ISIC_M0")
        klasor_kur(d, kayitlar=kayitlar)
        pd.DataFrame({"goruntu_id": [k["goruntu_id"] for k in kayitlar]}).to_csv(
            f"{d}/kimlikler.csv", index=False)
        hata_bekle(lambda: y.ice_aktarma_ekle(c, d), "zaten var")
        assert sayi(c) == 3, "kismen yukleme olmamali"
        assert not os.path.exists(f"{d}/qdrant_yuklendi.txt")
        assert not os.path.exists(f"{d}/qdrant_yukleniyor.txt"), "baslamayan yuklemede kayit yazilmaz"
    print("3 bir kimlik bile varsa hicbir sey yuklenmiyor: tamam")


def test_4_kayit_ve_vektor_denetimleri():
    c = yeni()
    for ad, kur, parca in [
        ("sira", lambda d: klasor_kur(d, kayitlar=[kayit(i) for i in (1, 0, 2, 3, 4)]),
         "siralar eslesmiyor"),
        ("sayi", lambda d: klasor_kur(d, kayitlar=[kayit(i) for i in range(4)]),
         "kayitlar.json'da 4 kayit"),
        ("eksik_alan", lambda d: klasor_kur(d, kayitlar=[
            {k: v for k, v in kayit(i).items() if k != "bolge_kod"} for i in range(5)]),
         "eksik alan"),
        ("bilinmeyen_alan", lambda d: klasor_kur(d, kayitlar=[kayit(i, ekstra=1) for i in range(5)]),
         "bilinmeyen alan"),
        ("kopya_mi", lambda d: klasor_kur(d, kayitlar=[kayit(i, kopya_mi=True) for i in range(5)]),
         "kopya_mi false olmali"),
        ("nan", lambda d: klasor_kur(d, bozma=lambda a, b: (np.where(
            np.arange(5)[:, None] == 2, np.nan, a).astype("float32"), b)), "NaN"),
        ("norm", lambda d: klasor_kur(d, bozma=lambda a, b: (a * 2, b)), "birim uzunlukta degil"),
    ]:
        with tempfile.TemporaryDirectory() as d:
            kur(d)
            hata_bekle(lambda: y.ice_aktarma_ekle(c, d), parca)
        assert sayi(c) == 3, ad
    print("4 sira / sayi / alan / kopya_mi / NaN / norm denetimleri: tamam")


class YarimBozan:
    """upsert'in ikinci grubunda hata verir (ya da Ctrl+C simule eder); gercek istemciye iletir."""
    def __init__(self, c, hata=None, silme_hata=False):
        self.c, self.n = c, 0
        self.hata = hata or ConnectionError("baglanti koptu")
        self.silme_hata = silme_hata

    def delete(self, *a, **k):
        if self.silme_hata:
            raise (self.silme_hata if isinstance(self.silme_hata, BaseException)
                   else ConnectionError("silme basarisiz"))
        return self.c.delete(*a, **k)

    def __getattr__(self, ad):
        return getattr(self.c, ad)

    def upsert(self, *a, **k):
        self.n += 1
        if self.n == 2:
            raise self.hata
        return self.c.upsert(*a, **k)


def test_5_yarim_kalirsa_geri_alinir():
    c = yeni()
    with tempfile.TemporaryDirectory() as d:
        klasor_kur(d, n=300)  # 256 + 44 -> iki grup
        hata_bekle(lambda: y.ice_aktarma_ekle(YarimBozan(c), d), "baglanti koptu")
        assert sayi(c) == 3, "yalniz bu yuklemenin noktalari silinmeli, eskiler kalmali"
        assert not os.path.exists(f"{d}/qdrant_yuklendi.txt")
        assert not os.path.exists(f"{d}/qdrant_yukleniyor.txt"), "basarili geri alma kaydi siler"
        # sorun giderilince ayni klasor yuklenebilir
        y.ice_aktarma_ekle(c, d)
        assert sayi(c) == 303
    print("5 yarim kalan yukleme geri aliniyor, mevcut noktalar korunuyor: tamam")


def test_6_kuru_ve_hedef_denetimi():
    c = yeni()
    with tempfile.TemporaryDirectory() as d:
        klasor_kur(d)
        y.ice_aktarma_ekle(c, d, kuru=True)
        assert sayi(c) == 3 and not os.path.exists(f"{d}/qdrant_yuklendi.txt")
        hata_bekle(lambda: y.ice_aktarma_ekle(c, d, koleksiyon="yok"), "bulunamadi")
        c.create_collection("tek", vectors_config=m.VectorParams(size=512,
                                                                 distance=m.Distance.COSINE))
        hata_bekle(lambda: y.ice_aktarma_ekle(c, d, koleksiyon="tek"), "vektor yapisi")
        y.ice_aktarma_ekle(c, d, koleksiyon="v1")  # acik ad da calisir
        assert sayi(c) == 8
    print("6 --kuru, olmayan koleksiyon, yanlis vektor yapisi, acik ad: tamam")


def test_7_ctrl_c_geri_alir():
    c = yeni()
    with tempfile.TemporaryDirectory() as d:
        klasor_kur(d, n=300)
        cikti = io.StringIO()
        try:
            with contextlib.redirect_stdout(cikti):
                y.ice_aktarma_ekle(YarimBozan(c, hata=KeyboardInterrupt()), d)
        except KeyboardInterrupt:
            pass
        else:
            raise AssertionError("KeyboardInterrupt yukari iletilmeli")
        assert "HATA: KeyboardInterrupt" in cikti.getvalue(), cikti.getvalue()   # bos mesaj yok
        assert sayi(c) == 3, "Ctrl+C sonrasi eklenen noktalar silinmeli"
        assert not os.path.exists(f"{d}/qdrant_yuklendi.txt")
        assert not os.path.exists(f"{d}/qdrant_yukleniyor.txt")
        y.ice_aktarma_ekle(c, d)                   # klasor tikanmadi
        assert sayi(c) == 303
    print("7 Ctrl+C yuklemeyi geri aliyor, klasor tikanmiyor: tamam")


def test_8_geri_al_kurtarma_yolu():
    c = yeni()
    with tempfile.TemporaryDirectory() as d:
        klasor_kur(d, n=300)
        # geri alma da basarisiz olursa noktalar kalir; mesaj --geri-al komutunu gostermeli
        hata_bekle(lambda: y.ice_aktarma_ekle(YarimBozan(c, silme_hata=True), d), "baglanti koptu")
        assert sayi(c) == 3 + 256, "ilk grup yazilmis, silinememis olmali"
        assert os.path.exists(f"{d}/qdrant_yukleniyor.txt"), "geri alma olmadiysa kayit kalir"
        # yarim kalmis yukleme kaydi varken yeniden yukleme reddedilir (tikanma)
        hata_bekle(lambda: y.ice_aktarma_ekle(c, d), "yarim kalmis")
        # onaysiz --geri-al silmez
        y.ice_aktarma_geri_al(c, d)
        assert sayi(c) == 3 + 256
        # onayli --geri-al yalnizca bu klasorun noktalarini siler
        y.ice_aktarma_geri_al(c, d, onayla=True)
        assert sayi(c) == 3
        assert not os.path.exists(f"{d}/qdrant_yukleniyor.txt")
        y.ice_aktarma_ekle(c, d)
        assert sayi(c) == 303
        # basariyla yuklenmis klasor geri alinmaz (kayit zaten yok)
        hata_bekle(lambda: y.ice_aktarma_geri_al(c, d, onayla=True), "baslamis bir yukleme kaydi yok")
        assert sayi(c) == 303
    print("8 --geri-al: onaysiz silmez, onayla ile yalniz klasorun noktalarini siler: tamam")


def test_9_yeni_koleksiyona_yeniden_ekleme():
    c = yeni()
    with tempfile.TemporaryDirectory() as d:
        klasor_kur(d)
        y.ice_aktarma_ekle(c, d)
        # tam yeniden kurulum: yeni koleksiyon (icinde bu klasor yok)
        c.create_collection("v2", vectors_config={
            "clip": m.VectorParams(size=512, distance=m.Distance.COSINE),
            "biomedclip": m.VectorParams(size=512, distance=m.Distance.COSINE)})
        hata_bekle(lambda: y.ice_aktarma_ekle(c, d, koleksiyon="v1"), "daha once v1")
        y.ice_aktarma_ekle(c, d, koleksiyon="v2")
        assert c.count("v2", exact=True).count == 5
        assert y._yuklenmis_koleksiyonlar(d) == ["v1", "v2"]
        hata_bekle(lambda: y.ice_aktarma_ekle(c, d, koleksiyon="v2"), "daha once v2")
    print("9 isaret dosyasi baska koleksiyona yeniden eklemeyi engellemiyor: tamam")


def test_10_geri_alirken_ikinci_ctrl_c():
    c = yeni()
    with tempfile.TemporaryDirectory() as d:
        klasor_kur(d, n=300)
        cikti = io.StringIO()
        try:
            with contextlib.redirect_stdout(cikti):
                y.ice_aktarma_ekle(YarimBozan(c, silme_hata=KeyboardInterrupt()), d)
        except ConnectionError:
            pass            # asil hata yukari iletilir, ikinci Ctrl+C onu ezmez
        else:
            raise AssertionError("asil hata yukari iletilmeli")
        assert "--geri-al" in cikti.getvalue() and "KeyboardInterrupt" in cikti.getvalue(), \
            cikti.getvalue()
        assert sayi(c) == 3 + 256        # silinemedi, kurtarma komutu gosterildi
        y.ice_aktarma_geri_al(c, d, onayla=True)
        assert sayi(c) == 3
    print("10 geri alma sirasinda 2. Ctrl+C kurtarma komutunu gosteriyor: tamam")


def test_11_kaydi_olmayan_yukleme_icin_geri_al_silmez():
    """Nehir'in notu: hic baslamamis (kaydi olmayan) bir yukleme icin mevcut noktalar silinemez."""
    c = yeni()
    with tempfile.TemporaryDirectory() as d, tempfile.TemporaryDirectory() as k:
        klasor_kur(d)
        y.ice_aktarma_ekle(c, d)                      # kimlikler baska yoldan gelmis gibi koleksiyonda
        assert sayi(c) == 8
        for ad in ("kimlikler.csv", "vektorler_clip.npy", "vektorler_biomedclip.npy",
                   "kayitlar.json", "hazir.txt"):     # ayni kimlikler, yukleme kaydi YOK
            open(f"{k}/{ad}", "wb").write(open(f"{d}/{ad}", "rb").read())
        hata_bekle(lambda: y.ice_aktarma_geri_al(c, k, onayla=True),
                   "baslamis bir yukleme kaydi yok")
        assert sayi(c) == 8, "kaydi olmayan klasor icin hicbir nokta silinmemeli"
    print("11 yukleme kaydi olmayan klasor icin --geri-al hicbir sey silmiyor: tamam")


def test_12_kayit_denetimleri():
    c = yeni()
    with tempfile.TemporaryDirectory() as d:
        klasor_kur(d, n=300)
        hata_bekle(lambda: y.ice_aktarma_ekle(YarimBozan(c, silme_hata=True), d), "baglanti koptu")
        assert sayi(c) == 3 + 256
        # baska koleksiyon adi kayitla uyusmuyor
        hata_bekle(lambda: y.ice_aktarma_geri_al(c, d, koleksiyon="v2", onayla=True), "uyusmuyor")
        # kimlikler yukleme basladiktan sonra degismis
        orijinal = open(f"{d}/kimlikler.csv", encoding="utf-8").read()
        open(f"{d}/kimlikler.csv", "w", encoding="utf-8").write(
            orijinal.replace("ISIC_X001", "ISIC_ZZZ"))
        hata_bekle(lambda: y.ice_aktarma_geri_al(c, d, onayla=True), "ozet uyusmuyor")
        assert sayi(c) == 3 + 256
        open(f"{d}/kimlikler.csv", "w", encoding="utf-8").write(orijinal)
        y.ice_aktarma_geri_al(c, d, onayla=True)       # kayit varken ve ozet tutarken silinir
        assert sayi(c) == 3
    # kayit var ama hic nokta yok (ilk upsert'ten once kesilme): geri al yalniz kaydi temizler
    with tempfile.TemporaryDirectory() as d:
        klasor_kur(d)
        idler = [str(uuid.uuid5(y.AD_ALANI, f"ISIC_X{i:03d}")) for i in range(5)]
        y._yukleniyor_yaz(d, "v1", idler, 3)
        hata_bekle(lambda: y.ice_aktarma_ekle(c, d), "yarim kalmis")
        hata_bekle(lambda: y.ice_aktarma_ekle(c, d, kuru=True), "yarim kalmis")
        y.ice_aktarma_geri_al(c, d, onayla=True)
        assert not os.path.exists(f"{d}/qdrant_yukleniyor.txt") and sayi(c) == 3
        y.ice_aktarma_ekle(c, d)
        assert sayi(c) == 8 and not os.path.exists(f"{d}/qdrant_yukleniyor.txt")
    print("12 kayit/ozet/koleksiyon denetimleri ve kayit-var-nokta-yok durumu: tamam")


def test_13_basari_isareti_yazilamazsa_kayit_korunur():
    import builtins
    c = yeni()
    with tempfile.TemporaryDirectory() as d:
        klasor_kur(d)
        gercek_open = builtins.open

        def bozuk_open(dosya, mod="r", *a, **k):
            if str(dosya).endswith("qdrant_yuklendi.txt") and "a" in mod:
                raise PermissionError("yazma izni yok")
            return gercek_open(dosya, mod, *a, **k)

        builtins.open = bozuk_open
        try:
            hata_bekle(lambda: y.ice_aktarma_ekle(c, d), "yazilamadi")
        finally:
            builtins.open = gercek_open
        # noktalar yuklendi ve kalir, yukleme kaydi korunur, basari isareti yok
        assert sayi(c) == 8
        assert os.path.exists(f"{d}/qdrant_yukleniyor.txt")
        assert not os.path.exists(f"{d}/qdrant_yuklendi.txt")
        # yeniden ekleme reddedilir, ama geri alma artik calisir (kurtarma yolu)
        hata_bekle(lambda: y.ice_aktarma_ekle(c, d), "yarim kalmis")
        y.ice_aktarma_geri_al(c, d, onayla=True)
        assert sayi(c) == 3 and not os.path.exists(f"{d}/qdrant_yukleniyor.txt")
        y.ice_aktarma_ekle(c, d)
        assert sayi(c) == 8 and os.path.exists(f"{d}/qdrant_yuklendi.txt")
        assert not os.path.exists(f"{d}/qdrant_yukleniyor.txt")
    print("13 basari isareti yazilamazsa yukleme kaydi korunur, geri alma calisir: tamam")


if __name__ == "__main__":
    for t in (test_1_basarili, test_2_hazir_yok_ve_dogrulanmadi, test_3_var_olan_kimlik_hicbir_sey_yuklemez,
              test_4_kayit_ve_vektor_denetimleri, test_5_yarim_kalirsa_geri_alinir,
              test_6_kuru_ve_hedef_denetimi, test_7_ctrl_c_geri_alir,
              test_8_geri_al_kurtarma_yolu, test_9_yeni_koleksiyona_yeniden_ekleme,
              test_10_geri_alirken_ikinci_ctrl_c,
              test_11_kaydi_olmayan_yukleme_icin_geri_al_silmez, test_12_kayit_denetimleri,
              test_13_basari_isareti_yazilamazsa_kayit_korunur):
        t()
    print("TUM TESTLER GECTI")
