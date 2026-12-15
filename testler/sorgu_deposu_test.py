# SorguDeposu testi. Gercek Qdrant'ta gecici koleksiyon kullanmaz, sorgu_vektorleri'ne
# test kimligi (999999) yazar ve siler. Bellek ici istemciyle de calisir.
import sys
import numpy as np
from qdrant_client import QdrantClient
from veritabani.qdrant.sorgu_deposu import SorguDeposu, AD

TEST_ID = 999999


def birim(seed):
    v = np.random.default_rng(seed).normal(size=512)
    return (v / np.linalg.norm(v)).tolist()


def main(istemci=None):
    d = SorguDeposu(istemci)
    d.hazirla()
    onceki = d.say()
    clip, bio = birim(1), birim(2)

    d.kaydet(TEST_ID, {"clip": clip, "biomedclip": bio}, kullanici_id=3)
    o = d.oku(TEST_ID)
    assert set(o["vektorler"]) == {"clip", "biomedclip"}, o["vektorler"].keys()
    assert np.allclose(o["vektorler"]["clip"], clip, atol=1e-6)
    assert np.allclose(o["vektorler"]["biomedclip"], bio, atol=1e-6)
    assert o["payload"]["modeller"] == ["biomedclip", "clip"]
    assert o["payload"]["kullanici_id"] == 3

    d.kaydet(TEST_ID, {"clip": clip})            # ustune yazar, tek vektor
    o = d.oku(TEST_ID)
    assert o["payload"]["modeller"] == ["clip"]
    assert d.say() == onceki + 1                 # cogalmadi

    for kotu in ({}, {"clip": [0.0] * 10}, {"bilinmeyen": clip}):
        try:
            d.kaydet(TEST_ID, kotu)
        except ValueError:
            pass
        else:
            raise AssertionError(f"ValueError beklenirdi: {list(kotu)}")

    d.sil(TEST_ID)
    assert d.oku(TEST_ID) is None
    assert d.say() == onceki
    print("Sorgu deposu testi tamam.")


if __name__ == "__main__":
    main()
