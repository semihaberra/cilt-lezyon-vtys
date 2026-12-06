# DBR-100/101: toplu_yukle, guncelle, sil, esitleme_raporu - gecici koleksiyonda dener, sonunda siler
# Calistirma:  $env:PYTHONPATH = "."; python testler\qdrant_yazma_test.py
import numpy as np
from qdrant_client import models as m
from veritabani.depo import Filtre
from veritabani.qdrant.depo import QdrantDeposu, nokta_id

AD = "vakalar_yazma_testi"
d = QdrantDeposu(AD)
if d.c.collection_exists(AD):
    d.c.delete_collection(AD)
d.c.create_collection(AD, vectors_config={
    a: m.VectorParams(size=512, distance=m.Distance.COSINE) for a in ("clip", "biomedclip")})
rng = np.random.default_rng(0)


def vek():
    x = rng.standard_normal(512)
    return (x / np.linalg.norm(x)).tolist()


def kayit(i, kopya=False):
    return {"goruntu_id": f"img{i}", "lezyon_id": f"L{i}", "kotu_huylu": bool(i % 2),
            "yas": float("nan") if i == 3 else float(40 + i), "teshis": "nevus",
            "kopya_mi": kopya, "vektorler": {"clip": vek(), "biomedclip": vek()}}


try:
    ks = [kayit(i, kopya=(i == 9)) for i in range(10)]
    assert d.toplu_yukle(iter(ks), parca=4) == 10
    assert d.say(kopyalar_dahil=True) == 10 and d.say() == 9
    print("1. toplu_yukle: 10 kayit yuklendi, aranabilir 9 (kopya haric)")
    assert d.toplu_yukle(ks[:3]) == 3 and d.say(kopyalar_dahil=True) == 10
    print("2. ayni kayitlar tekrar yuklendi: sayi degismedi (cogalma yok)")
    p = d.c.retrieve(AD, [nokta_id("img3")])[0].payload
    assert p["yas"] is None
    r = d.ara(ks[0]["vektorler"]["clip"], "clip", 3, Filtre())
    assert r[0].goruntu_id == "img0" and all(x.goruntu_id != "img9" for x in r)
    print("3. arama: kendisi ilk sonuc, kopya sonuclarda yok")
    assert d.guncelle("img1", payload={"teshis": "melanoma"})
    assert d.c.retrieve(AD, [nokta_id("img1")])[0].payload["teshis"] == "melanoma"
    yeni = ks[5]["vektorler"]["clip"]
    assert d.guncelle("img1", vektorler={"clip": yeni})
    assert d.ara(yeni, "clip", 1, Filtre())[0].goruntu_id in ("img1", "img5")
    assert d.guncelle("yok") is False
    print("4. guncelle: payload ve vektor degisti, olmayan kayit False")
    assert d.sil("img2") and not d.sil("img2") and d.say(kopyalar_dahil=True) == 9
    print("5. sil: kayit silindi, ikinci silme False")
    rap = d.esitleme_raporu([f"img{i}" for i in range(10)] + ["img99"])
    assert rap["eksik"] == ["img2", "img99"] and rap["fazla"] == [] and not rap["tutarli"]
    assert d.esitleme_raporu(d.kimlikler())["tutarli"]
    print("6. esitleme raporu: eksik", rap["eksik"], "- tutarli kume dogrulandi")
    print("TUM TESTLER GECTI")
finally:
    d.c.delete_collection(AD)
    print("Gecici koleksiyon silindi")
