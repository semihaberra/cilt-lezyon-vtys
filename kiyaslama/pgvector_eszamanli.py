# NFR-26, DBR-124: pgvector icin eszamanli istemci olcumu (1/4/16), eszamanlilik.py ile ayni yontem.
# Kullanim:  python kiyaslama/pgvector_eszamanli.py [clip|biomedclip] [--kucuk]
# On kosul: pgvector_olc.py bir kez calismis olmali (hold-out dizileri onbellekte), PostgreSQL acik.
# Her istemci kendi veritabani baglantisini kullanir (baglantilar onceden acilir ve isitilir).
import csv
import os
import queue
import sys
import time
from concurrent.futures import ThreadPoolExecutor

import numpy as np

import calistir as k
import pgvector_olc as po

# (sistem, hnsw.ef_search): Qdrant ile ayni ef=128 + recall ~0,99 veren ef=40 + halfvec
OLCUMLER = (("pg_hnsw_m16", 128), ("pg_hnsw_m16", 40), ("pg_halfvec_hnsw_m16", 128))
ESZAMANLILIK = (1, 4, 16)
TEKRAR = 3
ISINMA = 200
BASLIK_ESZ = ["sistem", "veri", "n", "ef_search", "istemci", "tekrar", "recall_at_10",
              "sorgu_sn", "ort_ms", "p50_ms", "p95_ms", "p99_ms"]


def havuz_kur(sayi, ef, isinma_sorgulari, sql):
    # `sayi` baglanti: indeks zorunlu, ef ayari, hazirlanmis sorgu. Bagimsiz isinma ile.
    havuz = queue.Queue()
    for _ in range(sayi):
        c = po.baglan()
        c.execute("SET enable_seqscan = off")
        c.execute(f"SET hnsw.ef_search = {int(ef)}")
        for q in isinma_sorgulari:
            c.execute(sql, (q,), prepare=True).fetchall()
        havuz.put(c)
    return havuz


def tek_sorgu(havuz, sql, q):
    c = havuz.get()
    try:
        t0 = time.perf_counter()
        satirlar = c.execute(sql, (q,), prepare=True).fetchall()
        ms = (time.perf_counter() - t0) * 1000
    finally:
        havuz.put(c)
    return ms, {r[0] for r in satirlar}


def eszamanli_olc(havuz, sql, sorgu, dogru, es):
    with ThreadPoolExecutor(es) as ex:
        t0 = time.perf_counter()
        sonuc = list(ex.map(lambda q: tek_sorgu(havuz, sql, q), sorgu))
        sure = time.perf_counter() - t0
    ms = np.array([s[0] for s in sonuc])
    rec = float(np.mean([len(ids & set(dg[:k.K].tolist())) / k.K
                         for (_, ids), dg in zip(sonuc, dogru)]))
    return (rec, len(sorgu) / sure, float(ms.mean()), float(np.percentile(ms, 50)),
            float(np.percentile(ms, 95)), float(np.percentile(ms, 99)))


def main(model, kucuk):
    k.VERI = f"{model}_holdout"
    veri, sorgu, dogru = k.holdout_hazirla(model)
    etiket = k.VERI
    if kucuk:
        veri, sorgu = veri[:5000], sorgu[:100]
        dogru = k.dogru_komsular(veri, sorgu)
        etiket += "_kucuk"
    n = len(veri)
    os.makedirs(k.SONUC, exist_ok=True)
    yol = f"{k.SONUC}/pgvector_eszamanlilik_{etiket}_{n}.csv"
    yeni = not os.path.exists(yol)

    c = po.baglan()
    po.vektorleri_yukle(c, veri)
    tablolar = {}
    for sistem in {s for s, _ in OLCUMLER}:
        tablolar[sistem] = po.tablo_kur(c, sistem, n)[0]
        c.execute("SET enable_seqscan = off")
        print(f"{sistem}: tablo ve indeks hazir. plan: {po.plan_kontrol(c, tablolar[sistem], sistem, sorgu[0])}")

    with open(yol, "a", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        if yeni:
            w.writerow(BASLIK_ESZ)
        for sistem, ef in OLCUMLER:
            sql = po.sorgu_sql(tablolar[sistem], sistem)
            for es in ESZAMANLILIK:
                havuz = havuz_kur(es, ef, sorgu[:10], sql)
                # tek bir bagimsiz isinma turu (Qdrant betigiyle ayni: 200 sorgu)
                for q in sorgu[:ISINMA]:
                    tek_sorgu(havuz, sql, q)
                for t in range(1, TEKRAR + 1):
                    rec, qps, ort, p50, p95, p99 = eszamanli_olc(havuz, sql, sorgu, dogru, es)
                    w.writerow([sistem, etiket, n, ef, es, t, round(rec, 4), round(qps, 1),
                                round(ort, 2), round(p50, 2), round(p95, 2), round(p99, 2)])
                    f.flush()
                    print(f"{sistem:20s} ef={ef:3d} istemci={es:2d} tekrar={t}  recall={rec:.3f}  "
                          f"sorgu/sn={qps:6.0f}  ort={ort:5.1f}  p95={p95:5.1f}  p99={p99:5.1f} ms")
                while not havuz.empty():
                    havuz.get().close()
    for t in tablolar.values():
        c.execute(f"DROP TABLE IF EXISTS {t}")
    c.execute(f"DROP TABLE IF EXISTS {po.SEMA}.vek")
    print("CSV:", os.path.abspath(yol))


if __name__ == "__main__":
    argumanlar = [a for a in sys.argv[1:] if not a.startswith("--")]
    main(argumanlar[0] if argumanlar else "clip", "--kucuk" in sys.argv)
