# veritabani/qdrant/yukle.py testleri: bellek ici Qdrant, gercek veri/sunucu gerekmez
# Calistirma: python testler/yukle_test.py   (repo kokunden, PYTHONPATH=.)
import os
import tempfile

import numpy as np
import pandas as pd
from qdrant_client import QdrantClient

from veritabani.qdrant import yukle as y

N = 30


def norm(v):
    return (v / np.linalg.norm(v, axis=1, keepdims=True)).astype("float32")


def veri_kur(klasor, n=N, bozma=None):
    rng = np.random.default_rng(1)
    kim = [f"ISIC_{i:04d}" for i in range(n)]
    clip, bio = norm(rng.normal(size=(n, 512))), norm(rng.normal(size=(n, 512)))
    if bozma:
        clip, bio, kim = bozma(clip, bio, kim)
    os.makedirs(klasor, exist_ok=True)
    pd.DataFrame({"goruntu_id": kim}).to_csv(f"{klasor}/kimlikler.csv", index=False)
    np.save(f"{klasor}/vektorler_clip.npy", clip)
    np.save(f"{klasor}/vektorler_biomedclip.npy", bio)
    ust = pd.DataFrame({"goruntu_id": [f"ISIC_{i:04d}" for i in range(N)],
                        "yas": np.arange(N) % 90, "kopya_mi": [False] * N,
                        "kotu_huylu": [i % 2 == 0 for i in range(N)]})
    ust.to_parquet(f"{klasor}/ust.parquet")
    return f"{klasor}/ust.parquet"


def hata_bekle(fonk, parca):
    try:
        fonk()
    except Exception as e:
        assert parca in str(e), f"beklenen '{parca}', gelen: {e}"
        return
    raise AssertionError(f"hata bekleniyordu ({parca})")


class Vekil:
    """Gercek istemciyi sarar; secilen cagrilari bozar."""
    def __init__(self, c, alias_sonra_hata=False, alias_once_hata=False, alias_okuma_hata=False):
        self.c, self.sonra, self.once, self.okuma = c, alias_sonra_hata, alias_once_hata, alias_okuma_hata
        self.alias_cagrildi = False

    def __getattr__(self, ad):
        return getattr(self.c, ad)

    def update_collection_aliases(self, **kw):
        self.alias_cagrildi = True
        if self.once:
            raise ConnectionError("alias istegi gitmedi")
        r = self.c.update_collection_aliases(**kw)
        if self.sonra:
            raise TimeoutError("yanit gelmedi ama islem yapildi")
        return r

    def get_aliases(self):
        if self.okuma and self.alias_cagrildi:
            raise ConnectionError("alias okunamadi")
        return self.c.get_aliases()


def test_basarili():
    with tempfile.TemporaryDirectory() as d:
        ust = veri_kur(d)
        c = QdrantClient(":memory:")
        y.yukle(c, d, "v1", ust_veri_yolu=ust)
        assert y.alias_hedefleri(c)["vakalar"] == "v1"
        assert c.count("v1", exact=True).count == N
        # ikinci surum: alias yeni koleksiyona gecer, eskisi durur
        y.yukle(c, d, "v2", ust_veri_yolu=ust)
        assert y.alias_hedefleri(c)["vakalar"] == "v2" and c.collection_exists("v1")
    print("ok: basarili yukleme ve alias gecisi")


def test_var_olan_korunur():
    with tempfile.TemporaryDirectory() as d:
        ust = veri_kur(d)
        c = QdrantClient(":memory:")
        y.yukle(c, d, "v1", ust_veri_yolu=ust)
        hata_bekle(lambda: y.yukle(c, d, "v1", ust_veri_yolu=ust), "silinmez")
        c.create_collection("eski", vectors_config={"clip": y.m.VectorParams(size=4, distance=y.m.Distance.COSINE)})
        hata_bekle(lambda: y.yukle(c, d, "eski", ust_veri_yolu=ust), "uzerine yazilmadi")
        assert c.collection_exists("eski") and y.alias_hedefleri(c)["vakalar"] == "v1"
        # alias'li koleksiyon --uzerine-yaz ile bile silinmez
        hata_bekle(lambda: y.yukle(c, d, "v1", ust_veri_yolu=ust, uzerine_yaz=True), "silinmez")
        y.yukle(c, d, "eski", ust_veri_yolu=ust, uzerine_yaz=True)
        assert c.count("eski", exact=True).count == N
    print("ok: var olan koleksiyon korunuyor")


def test_bozuk_vektorler():
    def nan(clip, bio, kim):
        bio[7, 3] = np.nan
        return clip, bio, kim

    def norm_bozuk_ortada(clip, bio, kim):
        clip[12] *= 3          # ilk vektor saglam, ortadaki bozuk (eski kontrol kacirirdi)
        return clip, bio, kim

    def boyut(clip, bio, kim):
        return clip[:, :256], bio, kim

    def tekrar(clip, bio, kim):
        kim[5] = kim[4]
        return clip, bio, kim

    def sayi(clip, bio, kim):
        return clip[:-1], bio, kim

    for bozma, parca in ((nan, "NaN"), (norm_bozuk_ortada, "birim uzunlukta degil"),
                         (boyut, "beklenen (N, 512)"), (tekrar, "tekrarli"),
                         (sayi, "vektor var")):
        with tempfile.TemporaryDirectory() as d:
            ust = veri_kur(d, bozma=bozma)
            c = QdrantClient(":memory:")
            hata_bekle(lambda: y.yukle(c, d, "v1", ust_veri_yolu=ust), parca)
            assert not c.collection_exists("v1"), "bozuk veriyle koleksiyon olusmamali"
    print("ok: vektor basina dogrulama (NaN, norm, boyut, tekrar, sayi)")


def test_ust_veride_eksik_kimlik():
    with tempfile.TemporaryDirectory() as d:
        ust = veri_kur(d)
        pd.read_parquet(ust).iloc[:-2].to_parquet(ust)
        c = QdrantClient(":memory:")
        hata_bekle(lambda: y.yukle(c, d, "v1", ust_veri_yolu=ust), "ust veride yok")
    print("ok: ust veride olmayan kimlik reddediliyor")


def _iki_surum(d, ust, **vekil_ayar):
    c = QdrantClient(":memory:")
    y.yukle(c, d, "v1", ust_veri_yolu=ust)
    return c, Vekil(c, **vekil_ayar)


def test_alias_hatalari():
    with tempfile.TemporaryDirectory() as d:
        ust = veri_kur(d)
        # a) istek hic gitmedi: yeni koleksiyon silinir, alias eskide kalir
        c, v = _iki_surum(d, ust, alias_once_hata=True)
        hata_bekle(lambda: y.yukle(v, d, "v2", ust_veri_yolu=ust), "gitmedi")
        assert not c.collection_exists("v2") and y.alias_hedefleri(c)["vakalar"] == "v1"
        # b) islem yapildi ama yanit gelmedi: ALIAS ARTIK v2 -> v2 SILINMEMELI
        c, v = _iki_surum(d, ust, alias_sonra_hata=True)
        hata_bekle(lambda: y.yukle(v, d, "v2", ust_veri_yolu=ust), "yanit gelmedi")
        assert c.collection_exists("v2") and y.alias_hedefleri(c)["vakalar"] == "v2"
        # c) sonuc belirsiz ve alias okunamiyor: hicbir sey silinmez
        c, v = _iki_surum(d, ust, alias_sonra_hata=True, alias_okuma_hata=True)
        hata_bekle(lambda: y.yukle(v, d, "v2", ust_veri_yolu=ust), "yanit gelmedi")
        assert c.collection_exists("v2") and c.collection_exists("v1")
    print("ok: alias adimi hatalarinda aktif koleksiyon silinmiyor")


if __name__ == "__main__":
    test_basarili()
    test_var_olan_korunur()
    test_bozuk_vektorler()
    test_ust_veride_eksik_kimlik()
    test_alias_hatalari()
    print("TUM TESTLER GECTI")
