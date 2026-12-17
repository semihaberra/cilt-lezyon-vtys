# FR-54, FR-71, NFR-26, DBR-120 - DBR-128: kiyaslama testlerini tek komutla kosar
# Kullanim:  python kiyaslama/calistir.py             (varsayilan: 100000 yer tutucu vektor)
#            python kiyaslama/calistir.py 100000 500000
#            python kiyaslama/calistir.py gercek      (gercek vektorler, lezyon bazli hold-out)
import csv
import hashlib
import os
import subprocess
import sys
import time
import httpx
import numpy as np
import pandas as pd
from dotenv import load_dotenv
from qdrant_client import QdrantClient, models as m

load_dotenv()
c = QdrantClient(url=os.getenv("QDRANT_URL", "http://127.0.0.1:6333"),
                 api_key=os.getenv("QDRANT_ANAHTAR"), timeout=900,
                 limits=httpx.Limits(max_connections=10,
                                     max_keepalive_connections=10))

TOHUM = 42                  # NFR-26: sabit tohum
DIM = 512
N_SORGU = 1000
K = 10
K_DOGRU = 100
ISINMA = 50
TEKRAR = 3                  # NFR-33: her olcum 3 tekrar
EF_DEGERLERI = (16, 40, 128, 256)
SISTEMLER = ("qdrant", "qdrant_m32", "qdrant_int8", "qdrant_int8_os2", "qdrant_int8_os3",
             "qdrant_int8_disk")   # pgvector, Nehir'in deposu hazir olunca eklenecek
# Buyuk olcekte (>= BUYUK_ESIK vektor) sure ve bellek icin sistem/ef listesi kisaltilir
BUYUK_ESIK = 500_000
SISTEMLER_BUYUK = ("qdrant", "qdrant_int8_os3", "qdrant_int8_disk")
EF_BUYUK = (16, 40, 128)
HNSW_M = {"qdrant_m32": 32}      # varsayilan m=16; ef_construct=64 sabit kalir
OVERSAMPLING = {"qdrant_int8_os2": 2.0, "qdrant_int8_os3": 3.0,
                "qdrant_int8_disk": 3.0}   # disk varyanti os3 ile karsilastirilir
ORIJINAL_DISKTE = {"qdrant_int8_disk"}     # orijinal vektorler diskte, nicelenmis kopya RAM'de


def ilk_var(adaylar):
    # Dosya yeni yolda (veri/vektorler/) ya da eski yolda (veri/gercek/) olabilir
    for y in adaylar:
        if os.path.exists(y):
            return y
    return None


def vektor_dosyasi(model):
    # Dosya yeni yolda (veri/vektorler/) ya da eski yolda (veri/gercek/) olabilir
    return ilk_var([f"veri/vektorler/vektorler_{model}.npy",
                    f"veri/gercek/vektorler_{model}.npy"])   # Semiha'nin dosyalari


MODELLER = ("clip", "biomedclip")
GERCEK_DOSYA = vektor_dosyasi("clip")
KIMLIK_DOSYASI = ilk_var(["veri/vektorler/kimlikler.csv",
                          "veri/gercek/kimlikler.csv"])
UST_VERI = "veri/ust_veri.parquet"
KOPYA_LISTESI = ilk_var(["goruntu_isleme/kopyalar.csv"])   # tek kaynak; yoksa ust_veri'deki kopya_mi
VERI_SENTETIK = "clip" if GERCEK_DOSYA else "rastgele_yer_tutucu"
VERI = VERI_SENTETIK        # "gercek" modunda clip_holdout olur
KLASOR = "veri/kiyaslama"
SONUC = "kiyaslama/sonuclar"
BASLIK = ["sistem", "veri", "n", "ef_search", "tekrar", "recall_at_10",
          "ort_ms", "p95_ms", "p99_ms", "sorgu_sn",
          "olusturma_s", "disk_bayt", "bellek_bayt"]

def konteyner(komut):
    try:
        r = subprocess.run(["docker", "exec", "vtys_qdrant", "sh", "-c", komut],
                           capture_output=True, text=True, timeout=60)
        return r.stdout if r.returncode == 0 else None
    except Exception:
        return None


def bellek():
    # Qdrant surecinin kendi bellegi + bellege eslenen dosya sayfalari (bayt)
    cikti = konteyner("grep -E '^(anon|file_mapped) ' /sys/fs/cgroup/memory.stat")
    if not cikti:
        return None
    return sum(int(s.split()[1]) for s in cikti.splitlines() if s.strip())


def disk(ad):
    cikti = konteyner(f"du -sb /qdrant/storage/collections/{ad}")
    return int(cikti.split()[0]) if cikti else None

def kopya_maskesi(ids, ust):
    # Tek kaynak goruntu_isleme/kopyalar.csv (yoksa ust_veri.parquet'teki kopya_mi)
    if KOPYA_LISTESI:
        kopyalar = set(pd.read_csv(KOPYA_LISTESI)["goruntu_id"])
        return np.array([g in kopyalar for g in ids], dtype=bool)
    return ust.loc[ids, "kopya_mi"].to_numpy(dtype=bool)


def kopya_ozeti():
    # Kopya listesi degisince onbellekteki hold-out dosyalari gecersiz sayilir
    if not KOPYA_LISTESI:
        return "parquet"
    ids = sorted(pd.read_csv(KOPYA_LISTESI)["goruntu_id"])
    return hashlib.sha1("|".join(ids).encode()).hexdigest()[:8]


def normalize(v):
    return v / np.linalg.norm(v, axis=1, keepdims=True)


def gercek_vektorler():
    if GERCEK_DOSYA:
        v = np.load(GERCEK_DOSYA).astype("float32")
        kim = pd.read_csv(KIMLIK_DOSYASI)["goruntu_id"]
        ust = pd.read_parquet(UST_VERI).set_index("goruntu_id")
        kopya = kopya_maskesi(kim, ust)
        print(f"Gercek vektor: {len(v)} -> kopyalar haric {int((~kopya).sum())}")
        return v[~kopya]
    rng = np.random.default_rng(TOHUM)
    return normalize(rng.standard_normal((33126, DIM), dtype=np.float32))


def holdout_ayir(v, kim, ust, n_sorgu=N_SORGU, tohum=TOHUM):
    # Lezyon bazli hold-out (DBR-118): sorgu lezyonlarinin TUM goruntuleri veriden
    # cikarilir, boylece sorgunun ayni lezyondan kardesi sonuclara sizmaz.
    # v: (N, DIM) vektorler, kim: goruntu_id sirasi, ust: ust_veri (goruntu_id indeksli)
    ust = ust.loc[kim]
    kopya = kopya_maskesi(ust.index, ust)
    v, ust = normalize(v[~kopya].astype("float32")), ust[~kopya]
    lez = ust["lezyon_id"].astype(object).to_numpy().copy()
    bos = pd.isna(lez)
    lez[bos] = ust.index.to_numpy()[bos]           # lezyon_id yoksa goruntu kendi lezyonu
    lez = np.array([str(x) for x in lez])
    benzersiz = np.unique(lez)                     # sirali -> tohumla tekrarlanabilir
    rng = np.random.default_rng(tohum)
    secilen = rng.choice(benzersiz, n_sorgu, replace=False)
    ilk = pd.Series(np.arange(len(lez))).groupby(lez).first()   # lezyonun ilk goruntusu
    sorgu_i = ilk.loc[secilen].to_numpy()
    veri_maske = ~np.isin(lez, secilen)
    print(f"Hold-out: {len(v)} kopyasiz goruntu, {len(benzersiz)} lezyon -> "
          f"{n_sorgu} sorgu lezyonu cikarildi, veride {int(veri_maske.sum())} kaldi")
    return v[veri_maske], v[sorgu_i]


def dogru_komsular(veri, sorgu, k=K_DOGRU, parca=100):
    # Dogru sonuc kumesi: kaba kuvvet, veritabanlarindan bagimsiz (DBR-119)
    sonuc = []
    for i in range(0, len(sorgu), parca):
        skor = sorgu[i:i + parca] @ veri.T          # normalize vektorde kosinus = ic carpim
        en = np.argpartition(-skor, k, axis=1)[:, :k]
        sira = np.argsort(-np.take_along_axis(skor, en, axis=1), axis=1)
        sonuc.append(np.take_along_axis(en, sira, axis=1))
    return np.vstack(sonuc)


def holdout_hazirla(model="clip"):
    yol = f"{KLASOR}/{VERI}_{kopya_ozeti()}"
    adlar = ("veri", "sorgu", "dogru")
    if all(os.path.exists(f"{yol}_{a}.npy") for a in adlar):
        return [np.load(f"{yol}_{a}.npy") for a in adlar]
    dosya = vektor_dosyasi(model)
    if not dosya:
        sys.exit(f"Gercek vektor dosyasi bulunamadi (veri/vektorler/vektorler_{model}.npy)")
    v = np.load(dosya)
    kim = pd.read_csv(KIMLIK_DOSYASI)["goruntu_id"]
    ust = pd.read_parquet(UST_VERI).set_index("goruntu_id")
    veri, sorgu = holdout_ayir(v, kim, ust)
    dogru = dogru_komsular(veri, sorgu)
    os.makedirs(KLASOR, exist_ok=True)
    for a, x in zip(adlar, (veri, sorgu, dogru)):
        np.save(f"{yol}_{a}.npy", x)
    return veri, sorgu, dogru


def veri_hazirla(n):
    if n == "gercek" or n.startswith("gercek_"):
        return holdout_hazirla(n.split("_", 1)[1] if "_" in n else "clip")
    n = int(n)
    yol = f"{KLASOR}/{VERI}_{n}"
    adlar = ("veri", "sorgu", "dogru")
    if all(os.path.exists(f"{yol}_{a}.npy") for a in adlar):
        return [np.load(f"{yol}_{a}.npy") for a in adlar]
    rng = np.random.default_rng(TOHUM)
    g = gercek_vektorler()

    def sentetik(adet):
        s = g[rng.integers(0, len(g), adet)]
        gurultu = rng.standard_normal(s.shape, dtype=np.float32) * np.float32(0.03)
        return normalize(s + gurultu)

    veri, sorgu = sentetik(n), sentetik(N_SORGU)
    dogru = dogru_komsular(veri, sorgu)
    os.makedirs(KLASOR, exist_ok=True)
    for a, v in zip(adlar, (veri, sorgu, dogru)):
        np.save(f"{yol}_{a}.npy", v)
    print(f"Test verisi uretildi: {n} vektor, {N_SORGU} sorgu")
    return veri, sorgu, dogru

def ozet(veri):
    # Veri degisirse ad degissin, eski koleksiyon yeniden kullanilmasin
    return hashlib.sha1(np.ascontiguousarray(veri).data).hexdigest()[:8]

def koleksiyon_hazirla(sistem, veri):
    ad = (f"kiyas_{VERI}_{len(veri)}_{ozet(veri)}"
          + ("_int8" if sistem.startswith("qdrant_int8") else "")
          + ("_m32" if sistem == "qdrant_m32" else "")
          + ("_disk" if sistem in ORIJINAL_DISKTE else ""))
    if c.collection_exists(ad):
        if c.count(ad, exact=True).count == len(veri):
            return ad, None
        c.delete_collection(ad)
    kuantum = None
    if sistem.startswith("qdrant_int8"):      # DBR-113 (oversampling varyantlari ayni koleksiyonu kullanir)
        kuantum = m.ScalarQuantization(scalar=m.ScalarQuantizationConfig(
            type=m.ScalarType.INT8, always_ram=True))
    c.create_collection(
        ad,
        vectors_config=m.VectorParams(size=DIM, distance=m.Distance.COSINE,
                                      on_disk=sistem in ORIJINAL_DISKTE),
        hnsw_config=m.HnswConfigDiff(m=HNSW_M.get(sistem, 16), ef_construct=64),
        optimizers_config=m.OptimizersConfigDiff(indexing_threshold=0),
        quantization_config=kuantum,
    )
    t0 = time.perf_counter()
    c.upload_collection(ad, vectors=veri, ids=range(len(veri)), batch_size=256)
    c.update_collection(ad, optimizers_config=m.OptimizersConfigDiff(indexing_threshold=20000))
    while c.get_collection(ad).status != m.CollectionStatus.GREEN:
        time.sleep(2)
    sure = time.perf_counter() - t0
    print(f"{ad}: yuklendi ve indekslendi ({sure:.0f} sn)")
    return ad, sure


def olc(ad, ef, sorgu, dogru, sistem):
    ayar = m.SearchParams(hnsw_ef=ef)
    if sistem.startswith("qdrant_int8"):
        ayar = m.SearchParams(hnsw_ef=ef, quantization=m.QuantizationSearchParams(
            rescore=True, oversampling=OVERSAMPLING.get(sistem)))
    for q in sorgu[:ISINMA]:                          # isinma (sicak olcum)
        c.query_points(ad, query=q.tolist(), limit=K, search_params=ayar)
    sureler, recaller = [], []
    for q, dg in zip(sorgu, dogru):
        t0 = time.perf_counter()
        r = c.query_points(ad, query=q.tolist(), limit=K, search_params=ayar)
        sureler.append((time.perf_counter() - t0) * 1000)
        recaller.append(len({p.id for p in r.points} & set(dg[:K].tolist())) / K)
    sureler = np.array(sureler)
    return (float(np.mean(recaller)), float(sureler.mean()),
            float(np.percentile(sureler, 95)), float(np.percentile(sureler, 99)),
            float(1000 / sureler.mean()))


def biten_olcumler(yol):
    if not os.path.exists(yol):
        return set()
    with open(yol, encoding="utf-8") as f:
        return {(r["sistem"], int(r["ef_search"]), int(r["tekrar"]))
                for r in csv.DictReader(f)}


def calistir(n):
    veri, sorgu, dogru = veri_hazirla(n)
    n = len(veri)                                     # gercek modda veri sayisi
    os.makedirs(SONUC, exist_ok=True)
    buyuk = n >= BUYUK_ESIK
    sistemler = SISTEMLER_BUYUK if buyuk else SISTEMLER
    efler = EF_BUYUK if buyuk else EF_DEGERLERI
    yol = f"{SONUC}/kiyaslama_{VERI}_{n}.csv"
    biten = biten_olcumler(yol)                       # kaldigi yerden devam
    yeni = not os.path.exists(yol)
    with open(yol, "a", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        if yeni:
            w.writerow(BASLIK)
        for sistem in sistemler:
            ad = None
            olusturma = disk_b = bellek_b = None
            taban = bellek()                          # koleksiyon kurulmadan once
            for ef in efler:
                for t in range(1, TEKRAR + 1):
                    if (sistem, ef, t) in biten:
                        continue
                    if ad is None:
                        ad, olusturma = koleksiyon_hazirla(sistem, veri)
                    rec, ort, p95, p99, qps = olc(ad, ef, sorgu, dogru, sistem)
                    simdi = bellek()
                    # bellek farki yalniz bu calistirmada yeni kurulan koleksiyon icin anlamli
                    if (olusturma is not None and bellek_b is None
                            and taban is not None and simdi is not None):
                        bellek_b = simdi - taban
                    if disk_b is None:
                        disk_b = disk(ad)                 # sorgulardan sonra, gecici dosyalar temizlenince
                    w.writerow([sistem, VERI, n, ef, t, round(rec, 4), round(ort, 2),
                                round(p95, 2), round(p99, 2), round(qps, 1),
                                None if olusturma is None else round(olusturma, 1),
                                disk_b, bellek_b])
                    f.flush()                         # her olcum hemen diske yazilir
                    print(f"{sistem:12s} ef={ef:4d} tekrar={t}  recall={rec:.3f}  "
                          f"ort={ort:.1f} ms  p95={p95:.1f} ms  p99={p99:.1f} ms  "
                          f"sorgu/sn={qps:.0f}")
    print("CSV:", os.path.abspath(yol))


if __name__ == "__main__":
    for arg in sys.argv[1:] or ["100000"]:
        if arg.startswith("gercek"):
            VERI = (arg.partition("_")[2] or "clip") + "_holdout"   # clip_holdout / biomedclip_holdout
        else:
            VERI = VERI_SENTETIK
        calistir(arg)
    subprocess.run([sys.executable, "kiyaslama/grafik.py"], check=False)
