# ESKI DENEY BETIGI (SENTETIK VERI): rapordaki sonuclar BUNDAN CIKMAZ.
# Bu dosya sahte (rastgele) vektorlerle olcek denemesi yapar. Gercek kiyaslama
# (CLIP, 41.639 hold-out vektor, 1000 sorgu) gercek vektor klasorunden calisir:
#   veri/gercek/kimlikler.csv, vektorler_clip.npy, vektorler_biomedclip.npy
# Gercek vektorlerle yukleme: python -m veritabani.qdrant.yukle (bkz. README).
# FR-53, DBR-117 - DBR-119, NFR-26: kiyaslama test verisi (sabit tohum)
import os
import time
import numpy as np

TOHUM = 42
N_GERCEK = 33126      # gercek vektor dosyasi gelince buradan okunacak
N_SENTETIK = 100_000  # sonra 500_000 ve 1_000_000 denenecek
N_SORGU = 1000
K = 100
DIM = 512
CIKTI = "veri/kiyaslama"

rng = np.random.default_rng(TOHUM)


def normalize(v):
    return v / np.linalg.norm(v, axis=1, keepdims=True)


def gercek_vektorler():
    # GECICI: Semiha'nin vektorler_clip.npy dosyasi gelince bu fonksiyon
    # np.load("veri/vektorler_clip.npy") dondurecek
    return normalize(rng.normal(size=(N_GERCEK, DIM)).astype("float32"))


def sentetik(gercek, n):
    secim = gercek[rng.integers(0, len(gercek), n)]
    v = secim + rng.normal(0, 0.03, secim.shape).astype("float32")
    return normalize(v)


def dogru_komsular(veri, sorgular, k=K, parca=100):
    sonuc = []
    for i in range(0, len(sorgular), parca):
        skor = sorgular[i:i + parca] @ veri.T      # normalize vektorde kosinus = ic carpim
        en_iyi = np.argpartition(-skor, k, axis=1)[:, :k]
        sirali = np.take_along_axis(
            en_iyi, np.argsort(-np.take_along_axis(skor, en_iyi, axis=1), axis=1), axis=1)
        sonuc.append(sirali)
    return np.vstack(sonuc)


if __name__ == "__main__":
    print("UYARI: sentetik (rastgele) vektorler uretiliyor; sonuclar rapora girmez.")
    os.makedirs(CIKTI, exist_ok=True)
    t0 = time.perf_counter()

    gercek = gercek_vektorler()
    veri = sentetik(gercek, N_SENTETIK)
    sorgular = sentetik(gercek, N_SORGU)
    dogru = dogru_komsular(veri, sorgular)

    np.save(f"{CIKTI}/veri_{N_SENTETIK}.npy", veri)
    np.save(f"{CIKTI}/sorgu_{N_SENTETIK}.npy", sorgular)
    np.save(f"{CIKTI}/dogru_{N_SENTETIK}.npy", dogru)

    print("veri:", veri.shape, "sorgu:", sorgular.shape, "dogru:", dogru.shape)
    print("norm kontrolu (1.0 olmali):", float(np.linalg.norm(veri[0])))
    print("sure: %.1f sn" % (time.perf_counter() - t0))