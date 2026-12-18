# NFR-26, DBR-124: COK SURECLI eszamanli istemci olcumu (Qdrant ve pgvector, ayni yontem).
# eszamanlilik.py / pgvector_eszamanli.py is parcacigi kullanir; Python GIL'i istemci tarafini
# sinirlayabilir (Qdrant kapsayicisi 4 CPU sinirinin ~%25'ini kullanabildi). Burada her istemci
# AYRI bir Python sureci: GIL yok, her surecin kendi baglantisi var. Sunucu CPU'su da kaydedilir.
# Kullanim:  python kiyaslama/eszamanli_surec.py [clip|biomedclip] [--kucuk] [--sadece qdrant|pgvector]
# On kosul: calistir.py gercek[_biomedclip] ve (pgvector icin) pgvector_olc.py bir kez calismis olmali.
import warnings

warnings.filterwarnings("ignore")      # 'Api key is used with an insecure connection' (yerel http) tekrar tekrar basilmasin

import csv
import math
import multiprocessing as mp
import os
import subprocess
import sys
import threading
import time

import numpy as np
import psycopg
from pgvector.psycopg import register_vector

import calistir as k
import eszamanlilik as ez
import pgvector_olc as po

QDRANT_OLCUMLER = (("qdrant", 128), ("qdrant_int8_os3", 128))
PG_OLCUMLER = (("pg_hnsw_m16", 128), ("pg_hnsw_m16", 40), ("pg_halfvec_hnsw_m16", 128))
ESZAMANLILIK = (1, 4, 16)
TEKRAR = 3
ISINMA = 400
HEDEF_SURE = 10          # her olcum yaklasik bu kadar saniye surer (CPU ornekleri ve sorgu/sn kararli olsun)
EN_FAZLA_TUR = 25
BASLIK = ["sistem", "veri", "n", "ef_search", "istemci", "tekrar", "recall_at_10", "sorgu_sn",
          "ort_ms", "p50_ms", "p95_ms", "p99_ms", "sunucu_cpu_tepe_yuzde", "sunucu_cpu_ort_yuzde",
          "sorgu_tur_sayisi"]

_B = {}                                  # her surecin kendi baglantisi ve ayarlari


def _pg_baglan():
    c = psycopg.connect(host=os.getenv("PG_HOST", "127.0.0.1"), port=int(os.getenv("PG_PORT", "5433")),
                        dbname=os.getenv("PG_VERITABANI", "vtys"), user=os.getenv("PG_KULLANICI", "postgres"),
                        password=os.getenv("PG_SIFRE"), autocommit=True)
    register_vector(c)
    return c


def _init(tip, ayar, bariyer):
    _B.update(tip=tip, bariyer=bariyer)
    if tip == "qdrant":
        _B.update(c=ez.yeni_istemci(), ad=ayar["ad"], ayar=ez.arama_ayari(ayar["sistem"], ayar["ef"]))
    elif tip == "pg":
        c = _pg_baglan()
        c.execute("SET enable_seqscan = off")
        c.execute(f"SET hnsw.ef_search = {int(ayar['ef'])}")
        _B.update(c=c, sql=po.sorgu_sql(ayar["tablo"], ayar["sistem"]))


def _bir(q):
    t = _B["tip"]
    if t == "qdrant":
        r = _B["c"].query_points(_B["ad"], query=q.tolist(), limit=k.K, search_params=_B["ayar"])
        return {p.id for p in r.points}
    if t == "pg":
        return {r[0] for r in _B["c"].execute(_B["sql"], (q,), prepare=True).fetchall()}
    time.sleep(0.002)                    # "sahte": yalniz mekanik test icin
    return {int(q[0])}


def _calis(girdi):
    parca, kez = girdi
    _B["bariyer"].wait(120)              # tum surecler birlikte baslar; her surec tek parca alir
    t0 = time.perf_counter()
    ms, ids = [], []
    for tur_no in range(kez):            # sorgu seti kez kadar tekrarlanir; recall yalniz ilk turdan
        for q in parca:
            a = time.perf_counter()
            r = _bir(q)
            ms.append((time.perf_counter() - a) * 1000)
            if tur_no == 0:
                ids.append(r)
    return t0, time.perf_counter(), ms, ids


def tur(havuz, es, sorgu, dogru, kez=1):
    sonuc = havuz.map(_calis, [(sorgu[i::es], kez) for i in range(es)], chunksize=1)
    sure = max(s[1] for s in sonuc) - min(s[0] for s in sonuc)
    ms = np.concatenate([s[2] for s in sonuc])
    rec = [len(ids & set(dg[:k.K].tolist())) / k.K
           for i, s in enumerate(sonuc) for ids, dg in zip(s[3], dogru[i::es])]
    return (float(np.mean(rec)), len(sorgu) * kez / sure, float(ms.mean()), float(np.percentile(ms, 50)),
            float(np.percentile(ms, 95)), float(np.percentile(ms, 99)))


def cpu_izle(konteyner, dur, ornekler):
    while not dur.is_set():
        try:
            r = subprocess.run(["docker", "stats", konteyner, "--no-stream", "--format", "{{.CPUPerc}}"],
                               capture_output=True, text=True, timeout=30)
            ornekler.append(float(r.stdout.strip().rstrip("%")))
        except Exception:
            pass


def olcum_calistir(w, f, etiket, n, sistem, ef, tip, ayar, konteyner, sorgu, dogru):
    ctx = mp.get_context("spawn")
    for es in ESZAMANLILIK:
        bariyer = ctx.Barrier(es)
        with ctx.Pool(es, initializer=_init, initargs=(tip, ayar, bariyer)) as havuz:
            _, qps0, *_ = tur(havuz, es, sorgu[:ISINMA], dogru[:ISINMA])     # isinma, kaydedilmez
            kez = int(min(EN_FAZLA_TUR, max(1, math.ceil(HEDEF_SURE * qps0 / len(sorgu)))))
            for t in range(1, TEKRAR + 1):
                dur, cpu = threading.Event(), []
                izleyici = threading.Thread(target=cpu_izle, args=(konteyner, dur, cpu), daemon=True) \
                    if konteyner else None
                if izleyici:
                    izleyici.start()
                rec, qps, ort, p50, p95, p99 = tur(havuz, es, sorgu, dogru, kez)
                dur.set()
                if izleyici:
                    izleyici.join(timeout=35)
                tepe = max(cpu) if cpu else None
                cpu_ort = round(sum(cpu) / len(cpu), 1) if cpu else None
                w.writerow([sistem, etiket, n, ef, es, t, round(rec, 4), round(qps, 1), round(ort, 2),
                            round(p50, 2), round(p95, 2), round(p99, 2), tepe, cpu_ort, kez])
                f.flush()
                print(f"{sistem:20s} ef={ef:3d} istemci={es:2d} tekrar={t}  recall={rec:.3f}  "
                      f"sorgu/sn={qps:6.0f}  ort={ort:5.1f}  p95={p95:6.1f}  p99={p99:6.1f} ms  "
                      f"sunucu CPU tepe/ort={tepe}/{cpu_ort}% (n={len(cpu)})")


def main(model, kucuk, hedef):
    k.VERI = f"{model}_holdout"
    veri, sorgu, dogru = k.holdout_hazirla(model)
    etiket = k.VERI
    if kucuk:
        veri, sorgu = veri[:5000], sorgu[:100]
        dogru = k.dogru_komsular(veri, sorgu)
        etiket += "_kucuk"
    n = len(veri)
    os.makedirs(k.SONUC, exist_ok=True)
    yol = f"{k.SONUC}/eszamanlilik_surec_{etiket}_{n}.csv"
    yeni = not os.path.exists(yol)

    isler, gecici_koleksiyon, c = [], [], None
    if hedef in ("tum", "qdrant"):
        for sistem, ef in QDRANT_OLCUMLER:
            ad, _ = k.koleksiyon_hazirla(sistem, veri)
            gecici_koleksiyon.append(ad)
            isler.append((sistem, ef, "qdrant", {"ad": ad, "sistem": sistem, "ef": ef}, "vtys_qdrant"))
    if hedef in ("tum", "pgvector"):
        c = po.baglan()
        po.vektorleri_yukle(c, veri)
        tablolar = {}
        for sistem in dict.fromkeys(s for s, _ in PG_OLCUMLER):
            tablolar[sistem] = po.tablo_kur(c, sistem, n)[0]
            c.execute("SET enable_seqscan = off")
            print(f"{sistem}: hazir. plan: {po.plan_kontrol(c, tablolar[sistem], sistem, sorgu[0])}")
        for sistem, ef in PG_OLCUMLER:
            isler.append((sistem, ef, "pg", {"tablo": tablolar[sistem], "sistem": sistem, "ef": ef},
                          "vtys_postgres"))

    with open(yol, "a", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        if yeni:
            w.writerow(BASLIK)
        for sistem, ef, tip, ayar, konteyner in isler:
            olcum_calistir(w, f, etiket, n, sistem, ef, tip, ayar, konteyner, sorgu, dogru)
    if c is not None:
        for t in tablolar.values():
            c.execute(f"DROP TABLE IF EXISTS {t}")
        c.execute(f"DROP TABLE IF EXISTS {po.SEMA}.vek")
    if kucuk:
        for ad in gecici_koleksiyon:
            k.c.delete_collection(ad)
    print("CSV:", os.path.abspath(yol))


def mekanik_test():
    # Veritabani olmadan: surec havuzu, bariyer ve zamanlama dogru mu?
    w = csv.writer(sys.stdout)
    rng = np.random.default_rng(1)
    sorgu = rng.random((300, 4)).astype("float32")
    sorgu[:, 0] = np.arange(300)
    dogru = np.tile(np.arange(300)[:, None], (1, 100))
    olcum_calistir(w, sys.stdout, "sahte", 300, "sahte", 0, "sahte", {}, None, sorgu, dogru)


if __name__ == "__main__":
    mp.freeze_support()
    argumanlar = [a for a in sys.argv[1:] if not a.startswith("--")]
    if "--mekanik" in sys.argv:
        mekanik_test()
    else:
        hedef = "tum"
        if "--sadece" in sys.argv:
            hedef = sys.argv[sys.argv.index("--sadece") + 1]
            argumanlar = [a for a in argumanlar if a != hedef]
        main(argumanlar[0] if argumanlar else "clip", "--kucuk" in sys.argv, hedef)
