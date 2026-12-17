# QdrantDeposu birim testi. Docker, gercek Qdrant ve anahtar GEREKMEZ: bellek ici istemci kullanir.
# Calistirma (repo kokunden):  $env:PYTHONPATH = "."; python testler\qdrant_depo_test.py
import logging

import numpy as np
from qdrant_client import QdrantClient, models as m
from qdrant_client.http.exceptions import ResponseHandlingException, UnexpectedResponse

from veritabani.depo import Filtre
from veritabani.qdrant import hata
from veritabani.qdrant.depo import QdrantDeposu, nokta_id

AD = "vakalar_birim_testi"
rng = np.random.default_rng(42)


def birim(seed):
    v = np.random.default_rng(seed).normal(size=512)
    return (v / np.linalg.norm(v)).tolist()


def yakin(v, gurultu, seed):
    x = np.array(v) + gurultu * np.random.default_rng(seed).normal(size=512)
    return (x / np.linalg.norm(x)).tolist()


def kayit(i, **ek):
    k = {"goruntu_id": f"img{i}", "lezyon_id": f"L{i}", "hasta_id": f"H{i}",
         "kotu_huylu": bool(i % 2), "yas": 30 + i, "cinsiyet": "kadin", "cinsiyet_kod": "F",
         "bolge": "kol", "bolge_kod": "arm", "teshis": "nevus", "teshis_kod": "nv",
         "kopya_mi": False,
         "vektorler": {"clip": birim(i), "biomedclip": birim(1000 + i)}}
    k.update(ek)
    return k


def hata_bekle(islev, tur, **alanlar):
    try:
        islev()
    except tur as e:
        for a, v in alanlar.items():
            assert getattr(e, a) == v, (a, getattr(e, a), v)
        return e
    raise AssertionError(f"{tur.__name__} beklenirdi")


def kur():
    c = QdrantClient(":memory:")
    c.create_collection(AD, vectors_config={
        a: m.VectorParams(size=512, distance=m.Distance.COSINE) for a in ("clip", "biomedclip")})
    d = QdrantDeposu(AD, istemci=c)
    # img0..img7 normal; img8 kopya; img9 teshisi bilinmeyen; img10 ile img0 ayni lezyon
    ks = [kayit(i) for i in range(8)]
    ks[1].update(cinsiyet_kod="M", bolge_kod="leg", teshis_kod="mel", yas=70, kotu_huylu=True)
    ks[2].update(cinsiyet_kod="M", yas=55)
    ks.append(kayit(8, kopya_mi=True))
    ks.append(kayit(9, teshis="bilinmiyor", teshis_kod="unknown"))
    ks.append(kayit(10, lezyon_id="L0", hasta_id="H0"))
    ks[-1]["vektorler"]["clip"] = yakin(birim(0), 0.002, 7)   # img0'a cok yakin, ayni lezyon
    assert d.toplu_yukle(ks) == 11
    return d, ks


def test_yukleme_ve_sayim():
    d, ks = kur()
    assert d.say() == 10 and d.say(kopyalar_dahil=True) == 11
    assert d.toplu_yukle(ks[:3]) == 3 and d.say(kopyalar_dahil=True) == 11   # cogalma yok
    k = kayit(50)
    k["yas"] = float("nan")
    d.toplu_yukle([k])
    assert d.c.retrieve(AD, [nokta_id("img50")])[0].payload["yas"] is None   # NaN -> None
    hata_bekle(lambda: d.toplu_yukle([{"lezyon_id": "x", "vektorler": {}}]), ValueError)
    k = kayit(60)
    del k["vektorler"]["biomedclip"]
    hata_bekle(lambda: d.toplu_yukle([k]), ValueError)                       # iki vektor sart
    k = kayit(61)
    k["vektorler"]["clip"] = [0.0] * 10
    hata_bekle(lambda: d.toplu_yukle([k]), ValueError)                       # yanlis boyut
    k = kayit(62)
    k["vektorler"]["bilinmeyen"] = birim(1)
    hata_bekle(lambda: d.toplu_yukle([k]), ValueError)
    k = kayit(63)
    k["vektorler"]["clip"] = [float("nan")] + [0.0] * 511
    hata_bekle(lambda: d.toplu_yukle([k]), ValueError)                       # NaN
    k = kayit(64)
    k["vektorler"]["biomedclip"] = [2.0 * x for x in birim(1)]
    hata_bekle(lambda: d.toplu_yukle([k]), ValueError)                       # birim uzunlukta degil
    hata_bekle(lambda: d.guncelle("img1", vektorler={"clip": [0.0] * 512}), ValueError)  # sifir vektor
    print("1. yukleme/sayim/dogrulama")


def test_ara():
    d, ks = kur()
    r = d.ara(birim(3), "clip", 3, Filtre())
    assert r[0].goruntu_id == "img3" and abs(r[0].benzerlik - 1) < 1e-4 and len(r) == 3
    assert all(x.goruntu_id != "img8" for x in d.ara(birim(8), "clip", 20, Filtre()))  # kopya yok
    d.kopyalari_dahil = True
    assert d.ara(birim(8), "clip", 1, Filtre())[0].goruntu_id == "img8"
    d.kopyalari_dahil = False
    assert d.ara(birim(1003), "biomedclip", 1, Filtre())[0].goruntu_id == "img3"      # 2. model
    s = d.ara(birim(9), "clip", 1, Filtre())[0]
    assert s.teshis == "bilinmiyor" and s.kotu_huylu is True
    print("2. ara: kendisi ilk, kopya haric, iki model")


def test_filtreler():
    d, _ = kur()
    q = birim(0)
    ids = lambda f: {x.goruntu_id for x in d.ara(q, "clip", 50, f)}
    tum = {f"img{i}" for i in (0, 1, 2, 3, 4, 5, 6, 7, 9, 10)}
    assert ids(Filtre()) == tum
    assert ids(Filtre(yas_min=50)) == {"img1", "img2"}
    assert ids(Filtre(yas_max=34)) == {"img0", "img3", "img4"}
    assert ids(Filtre(yas_min=35, yas_max=40)) == {"img5", "img6", "img7", "img9", "img10"}
    assert ids(Filtre(cinsiyet="M")) == {"img1", "img2"}
    assert ids(Filtre(bolge="leg")) == {"img1"}
    assert ids(Filtre(teshisler=["mel"])) == {"img1"}
    assert ids(Filtre(teshisler=["mel", "nv"])) == tum - {"img9"}
    assert ids(Filtre(haric_lezyon="L0")) == tum - {"img0", "img10"}          # FR-06
    assert ids(Filtre(haric_hasta="H0")) == tum - {"img0", "img10"}
    assert ids(Filtre(yalniz_bilinen=True)) == tum - {"img9"}
    assert ids(Filtre(min_benzerlik=0.99)) == {"img0", "img10"}                # FR-26
    assert ids(Filtre(cinsiyet="M", yas_min=60)) == {"img1"}                   # birlesik filtre
    assert ids(Filtre(cinsiyet="X")) == set()
    print("3. filtreler: yas, cinsiyet, bolge, teshis, haric_*, yalniz_bilinen, min_benzerlik")


def test_gruplu_ara():
    d, _ = kur()
    r = d.gruplu_ara(birim(0), "clip", 20, Filtre())
    lez = [x.lezyon_id for x in r]
    assert len(lez) == len(set(lez)) == 9                      # lezyon basina tek sonuc (DBR-93)
    assert [x for x in r if x.lezyon_id == "L0"][0].goruntu_id == "img0"
    assert len(d.gruplu_ara(birim(0), "clip", 3, Filtre())) == 3
    print("4. gruplu_ara: lezyon basina tek sonuc")


def test_guncelle_sil_esitleme():
    d, _ = kur()
    assert d.guncelle("img1", payload={"teshis": "melanoma"})
    assert d.c.retrieve(AD, [nokta_id("img1")])[0].payload["teshis"] == "melanoma"
    assert d.c.retrieve(AD, [nokta_id("img1")])[0].payload["yas"] == 70      # digerleri durur
    yeni = birim(5)
    assert d.guncelle("img1", vektorler={"clip": yeni})
    assert d.ara(yeni, "clip", 3, Filtre())[0].goruntu_id in ("img1", "img5")
    assert d.guncelle("yok") is False
    hata_bekle(lambda: d.guncelle("img1", vektorler={"clip": [0.0] * 3}), ValueError)
    assert d.sil("img2") and d.sil("img2") is False
    assert d.say(kopyalar_dahil=True) == 10
    assert d.kimlikler() == {f"img{i}" for i in range(11) if i != 2}          # kopya dahil
    rap = d.esitleme_raporu([f"img{i}" for i in range(11)] + ["img99"])
    assert rap["eksik"] == ["img2", "img99"] and rap["fazla"] == [] and not rap["tutarli"]
    assert d.esitleme_raporu(d.kimlikler())["tutarli"]
    assert d.kimlikler(kopyalar_dahil=False) == d.kimlikler() - {"img8"}       # ortak arayuz
    hata_bekle(lambda: d.kimlikler(False), TypeError)                         # yalniz anahtar sozcuk
    print("5. guncelle / sil / kimlikler / esitleme_raporu")


def test_olasi_kopyalar():
    d, _ = kur()
    c = d.olasi_kopyalar("clip", esik=0.99)
    assert [(x["goruntu_a"], x["goruntu_b"]) for x in c] == [("img0", "img10")]
    assert c[0]["ayni_lezyon"] is True and c[0]["benzerlik"] >= 0.99
    assert d.olasi_kopyalar("clip", esik=0.9999999) == []
    assert all("img8" not in (x["goruntu_a"], x["goruntu_b"]) for x in d.olasi_kopyalar("clip", 0.0))
    assert [(a["goruntu_a"], a["goruntu_b"]) for a in d.olasi_kopyalar("clip", 0.99, komsu_sayisi=1)] \
        == [("img0", "img10")]                                                # tek komsu yeter
    hata_bekle(lambda: d.olasi_kopyalar("clip", 0.99, 5), TypeError)         # komsu_sayisi anahtar sozcuk
    print("6. olasi_kopyalar: ciftler, kopya_mi haric, esik, komsu_sayisi")


class _Bozuk:
    def __init__(self, hata):
        self.hata = hata

    def query_points(self, *a, **k):
        raise self.hata


def test_hata_esleme():
    logging.getLogger("qdrant_depo").setLevel(logging.CRITICAL)   # beklenen hatalarin gunlugu sessiz
    kayitlar = []
    hata.kayit_yazicisini_ayarla(kayitlar.append, lambda: 7)
    try:
        for kod, beklenen in ((401, hata.YETKI), (404, hata.KOLEKSIYON_YOK),
                              (400, hata.GECERSIZ_ISTEK), (500, hata.BEKLENMEYEN)):
            d = QdrantDeposu(AD, istemci=_Bozuk(UnexpectedResponse(kod, "x", b"", None)))
            hata_bekle(lambda: d.ara(birim(1), "clip", 1, Filtre()), hata.DepoHatasi, kod=beklenen)
        assert [k["hata_kodu"] for k in kayitlar] == [hata.YETKI, hata.KOLEKSIYON_YOK,
                                                      hata.GECERSIZ_ISTEK, hata.BEKLENMEYEN]
        assert kayitlar[0]["kullanici_id"] == 7 and kayitlar[0]["kaynak_veritabani"] == "qdrant"
        # baglanti hatasi: 3 deneme sonra DepoHatasi (bekleme ~3 sn)
        kayitlar.clear()
        d = QdrantDeposu(AD, istemci=_Bozuk(ResponseHandlingException("kapali")))
        hata_bekle(lambda: d.ara(birim(1), "clip", 1, Filtre()), hata.DepoHatasi, kod=hata.BAGLANTI)
        assert len(kayitlar) == 1 and kayitlar[0]["hata_kodu"] == hata.BAGLANTI
        # kayit yazici bozuksa asil hata yine iletilir
        hata.kayit_yazicisini_ayarla(lambda k: 1 / 0)
        d = QdrantDeposu(AD, istemci=_Bozuk(UnexpectedResponse(401, "x", b"", None)))
        hata_bekle(lambda: d.ara(birim(1), "clip", 1, Filtre()), hata.DepoHatasi, kod=hata.YETKI)
    finally:
        hata.kayit_yazicisini_ayarla(None)
    print("7. hata eslemesi: 401/404/400/500, baglanti (3 deneme), kayit yazici")


def test_hata_gunlugunde_ham_ayrinti_yok():
    import io
    tampon = io.StringIO()
    isleyici = logging.StreamHandler(tampon)
    gunluk = logging.getLogger("qdrant_depo")
    gunluk.addHandler(isleyici)
    gunluk.setLevel(logging.ERROR)
    kayitlar = []
    hata.kayit_yazicisini_ayarla(kayitlar.append)
    try:
        for e in (UnexpectedResponse(401, "x", b"GIZLI-ANAHTAR-abc123", None),
                  ResponseHandlingException("GIZLI-ANAHTAR-abc123")):
            d = QdrantDeposu(AD, istemci=_Bozuk(e))
            hata_bekle(lambda: d.ara(birim(1), "clip", 1, Filtre()), hata.DepoHatasi)
        hata.kayit_yazicisini_ayarla(lambda k: (_ for _ in ()).throw(RuntimeError("GIZLI-ANAHTAR-abc123")))
        d = QdrantDeposu(AD, istemci=_Bozuk(UnexpectedResponse(401, "x", b"GIZLI-ANAHTAR-abc123", None)))
        hata_bekle(lambda: d.ara(birim(1), "clip", 1, Filtre()), hata.DepoHatasi)
    finally:
        hata.kayit_yazicisini_ayarla(None)
        gunluk.removeHandler(isleyici)
    assert tampon.getvalue().strip() != ""                       # gunluk yazildi
    assert "GIZLI" not in tampon.getvalue()                      # ham ayrinti yok
    assert all("GIZLI" not in k["mesaj"] for k in kayitlar)      # HataKaydi'na da yok
    assert "HTTP 401" in kayitlar[0]["mesaj"]
    import traceback
    try:
        QdrantDeposu(AD, istemci=_Bozuk(UnexpectedResponse(401, "x", b"GIZLI-ANAHTAR-abc123", None))
                     ).ara(birim(1), "clip", 1, Filtre())
    except hata.DepoHatasi as e:
        assert "GIZLI" not in "".join(traceback.format_exception(e))   # yakalanmayan hatada da yok
    print("8. hata gunlugu ve HataKaydi: ham yanit/ayrinti yazilmiyor")


def test_okuma_anahtari():
    import os
    from veritabani.qdrant import depo as modul
    yakalanan = {}

    class Sahte:
        def __init__(self, **k):
            yakalanan.update(k)

    eski_istemci, eski_env = modul.QdrantClient, dict(os.environ)
    modul.QdrantClient = Sahte
    try:
        os.environ["QDRANT_ANAHTAR"] = "yazma"
        os.environ["QDRANT_OKUMA_ANAHTARI"] = "okuma"
        QdrantDeposu()
        assert yakalanan["api_key"] == "yazma"                    # varsayilan degismedi
        QdrantDeposu(salt_okuma=True)
        assert yakalanan["api_key"] == "okuma"
        del os.environ["QDRANT_OKUMA_ANAHTARI"]
        hata_bekle(lambda: QdrantDeposu(salt_okuma=True), ValueError)   # sessizce yazmaya dusmez
    finally:
        modul.QdrantClient = eski_istemci
        os.environ.clear()
        os.environ.update(eski_env)
    print("9. salt_okuma: okuma anahtari kullanilir, tanimli degilse hata")


def test_rrf_yerlesik():
    d, ks = kur()
    q = {a: ks[3]["vektorler"][a] for a in ("clip", "biomedclip")}

    def python_rrf(f, k=5, aday=8, rrf_k=60):                    # referans: Python'da birlestirme
        puan = {}
        for a in q:
            for i, s in enumerate(d.ara(q[a], a, aday, f), 1):
                puan[s.goruntu_id] = puan.get(s.goruntu_id, 0) + 1 / (rrf_k + i)
        return [g for g, _ in sorted(puan.items(), key=lambda x: -x[1])[:k]]

    for f in (Filtre(), Filtre(cinsiyet="M"), Filtre(haric_lezyon="L3"), Filtre(yalniz_bilinen=True)):
        yer = [x.goruntu_id for x in d.rrf_ara_yerlesik(q, 5, f, aday=8)]
        assert yer == python_rrf(f), (f, yer, python_rrf(f))     # ayni siralama
    r = d.rrf_ara_yerlesik(q, 5, Filtre(), aday=8)
    assert r[0].goruntu_id == "img3" and all(x.goruntu_id != "img8" for x in r)   # kopya yok
    assert [x.benzerlik for x in r] == sorted((x.benzerlik for x in r), reverse=True)
    assert d.rrf_ara_yerlesik({"clip": q["clip"]}, 3, Filtre())[0].goruntu_id == "img3"  # tek model
    hata_bekle(lambda: d.rrf_ara_yerlesik({"bilinmeyen": q["clip"]}, 3, Filtre()), ValueError)
    hata_bekle(lambda: d.rrf_ara_yerlesik({}, 3, Filtre()), ValueError)
    print("10. rrf_ara_yerlesik: filtre prefetch'te, siralama Python RRF ile ayni, kopya yok")


def main():
    for t in (test_yukleme_ve_sayim, test_ara, test_filtreler, test_gruplu_ara,
              test_guncelle_sil_esitleme, test_olasi_kopyalar, test_hata_esleme,
              test_hata_gunlugunde_ham_ayrinti_yok, test_okuma_anahtari, test_rrf_yerlesik):
        t()
    print("TUM TESTLER GECTI")


if __name__ == "__main__":
    main()
