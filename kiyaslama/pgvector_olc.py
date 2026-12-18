# NFR-26, DBR-118/119: pgvector olcumu, Qdrant ile AYNI hold-out veri, ayni sorgular, ayni dogru cevaplarla.
# Kullanim:  python kiyaslama/pgvector_olc.py [clip|biomedclip] [--kucuk]
#   --kucuk : 5000 vektor ve 100 sorguyla hizli deneme (sonuc ayri dosyaya yazilir)
# On kosul: `python kiyaslama/calistir.py gercek[_biomedclip]` bir kez calismis olmali
#           (hold-out dizileri veri/kiyaslama/ altina kaydedilir), PostgreSQL kapsayicisi acik olmali.
# Gereksinim: pip install "psycopg[binary]" pgvector
# Veritabaninda yalniz `kiyas` semasini kullanir; baska tabloya dokunmaz.
import csv
import os
import re
import sys
import time

import numpy as np
import psycopg
from dotenv import load_dotenv
from pgvector.psycopg import register_vector

import calistir as k            # hold-out hazirlama, sabitler, CSV basligi ortak

load_dotenv()

SEMA = "kiyas"
K10 = k.K
ISINMA = k.ISINMA
TEKRAR = k.TEKRAR
EF = k.EF_DEGERLERI                       # hnsw.ef_search degerleri (Qdrant ile ayni)
PROBES = (1, 5, 10, 20, 40)               # ivfflat.probes degerleri
# sistem -> (sutun tipi, indeks tanimi, ayar degiskeni, ayar degerleri)
SISTEMLER = {
    "pg_tam":              ("vector",  None, None, (0,)),
    "pg_hnsw_m16":         ("vector",  ("hnsw", "m = 16, ef_construction = 64"), "hnsw.ef_search", EF),
    "pg_hnsw_m8":          ("vector",  ("hnsw", "m = 8, ef_construction = 64"), "hnsw.ef_search", EF),
    "pg_hnsw_m32":         ("vector",  ("hnsw", "m = 32, ef_construction = 64"), "hnsw.ef_search", EF),
    "pg_halfvec_hnsw_m16": ("halfvec", ("hnsw", "m = 16, ef_construction = 64"), "hnsw.ef_search", EF),
    "pg_ivfflat":          ("vector",  ("ivfflat", None), "ivfflat.probes", PROBES),   # lists = karekok(N)
}


def baglan():
    c = psycopg.connect(
        host=os.getenv("PG_HOST", "127.0.0.1"), port=int(os.getenv("PG_PORT", "5433")),
        dbname=os.getenv("PG_VERITABANI", "vtys"), user=os.getenv("PG_KULLANICI", "postgres"),
        password=os.getenv("PG_SIFRE"), autocommit=True)
    c.execute("CREATE EXTENSION IF NOT EXISTS vector")
    register_vector(c)
    c.execute(f"CREATE SCHEMA IF NOT EXISTS {SEMA}")
    c.execute("SET maintenance_work_mem = '1GB'")
    return c


def ayarlari_yaz(c):
    # Ortak kosullarin belgesi: raporda ve Nehir'le karsilastirmada ayni degerler gorunsun
    for ad in ("shared_buffers", "work_mem", "maintenance_work_mem",
               "max_parallel_maintenance_workers", "max_parallel_workers_per_gather",
               "effective_cache_size"):
        print(f"  {ad} = {c.execute('SHOW ' + ad).fetchone()[0]}")
    surum = c.execute("SELECT extversion FROM pg_extension WHERE extname = 'vector'").fetchone()[0]
    print(f"  pgvector surumu = {surum}")


def vektorleri_yukle(c, veri):
    # Tek kaynak tablo; her sistem bunun kopyasindan kendi tablosunu kurar
    c.execute(f"DROP TABLE IF EXISTS {SEMA}.vek")
    c.execute(f"CREATE TABLE {SEMA}.vek (id int NOT NULL, v vector({k.DIM}) NOT NULL)")
    t0 = time.perf_counter()
    with c.cursor() as cur:
        with cur.copy(f"COPY {SEMA}.vek (id, v) FROM STDIN (FORMAT BINARY)") as cp:
            cp.set_types(["int4", "vector"])
            for i, satir in enumerate(veri):
                cp.write_row((i, satir))
    return time.perf_counter() - t0


def tablo_kur(c, sistem, n):
    tip, indeks, _, _ = SISTEMLER[sistem]
    t = f"{SEMA}.t_{sistem}"
    c.execute(f"DROP TABLE IF EXISTS {t}")
    t0 = time.perf_counter()
    donus = f"v::halfvec({k.DIM})" if tip == "halfvec" else "v"
    c.execute(f"CREATE TABLE {t} AS SELECT id, {donus} AS v FROM {SEMA}.vek")
    t_tablo = time.perf_counter() - t0
    t_indeks = 0.0
    if indeks:
        yontem, secenek = indeks
        if yontem == "ivfflat":
            secenek = f"lists = {max(10, int(round(n ** 0.5)))}"
        ops = "halfvec_cosine_ops" if tip == "halfvec" else "vector_cosine_ops"
        t0 = time.perf_counter()
        c.execute(f"CREATE INDEX ON {t} USING {yontem} (v {ops}) WITH ({secenek})")
        t_indeks = time.perf_counter() - t0
    c.execute(f"VACUUM ANALYZE {t}")
    return t, t_tablo, t_indeks


def sorgu_sql(tablo, sistem):
    tip = SISTEMLER[sistem][0]
    q = f"%s::halfvec({k.DIM})" if tip == "halfvec" else "%s"
    return f"SELECT id FROM {tablo} ORDER BY v <=> {q} LIMIT {K10}"


def plan_kontrol(c, tablo, sistem, q):
    # Indeks gercekten kullaniliyor mu? (RLS ya da planlayici yuzunden kullanilmayabilir)
    # EXPLAIN parametre almadigi icin sorgu vektoru metin olarak gomulur
    sabit = "'[" + ",".join(f"{x:.6f}" for x in q) + "]'"
    plan = c.execute("EXPLAIN " + sorgu_sql(tablo, sistem) % sabit).fetchall()
    metin = " | ".join(r[0].strip() for r in plan[:3])
    metin = re.sub(r"'\[[^\]]*\]'", "'[...]'", metin)       # uzun sorgu vektorunu kisalt
    beklenen = SISTEMLER[sistem][1]
    if beklenen and "Index Scan" not in metin:
        print(f"  UYARI: {sistem} indeks kullanmiyor! Plan: {metin}")
    return metin


def olc(c, sql, sorgu, dogru):
    for q in sorgu[:ISINMA]:
        c.execute(sql, (q,), prepare=True).fetchall()
    sureler, recaller = [], []
    for q, dg in zip(sorgu, dogru):
        t0 = time.perf_counter()
        satirlar = c.execute(sql, (q,), prepare=True).fetchall()
        sureler.append((time.perf_counter() - t0) * 1000)
        recaller.append(len({r[0] for r in satirlar} & set(dg[:K10].tolist())) / K10)
    s = np.array(sureler)
    return (float(np.mean(recaller)), float(s.mean()), float(np.percentile(s, 95)),
            float(np.percentile(s, 99)), float(1000 / s.mean()))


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
    yol = f"{k.SONUC}/pgvector_{etiket}_{n}.csv"
    biten = k.biten_olcumler(yol)
    yeni = not os.path.exists(yol)

    c = baglan()
    print("PostgreSQL ayarlari:")
    ayarlari_yaz(c)
    t_yukle = None
    with open(yol, "a", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        if yeni:
            w.writerow(k.BASLIK)       # ef_search sutunu: HNSW'de ef_search, ivfflat'ta probes
        for sistem, (tip, indeks, ayar, degerler) in SISTEMLER.items():
            bekleyen = [(d, t) for d in degerler for t in range(1, TEKRAR + 1)
                        if (sistem, d, t) not in biten]
            if not bekleyen:
                continue
            if t_yukle is None:
                t_yukle = vektorleri_yukle(c, veri)
                print(f"{n} vektor yuklendi ({t_yukle:.1f} sn)")
            tablo, t_tablo, t_indeks = tablo_kur(c, sistem, n)
            # Indeksli sistemlerde planlayici kararina birakilmaz: indeks zorunlu (olcum, indeksi olcer).
            # Tam tarama (pg_tam) planlayicinin kendi secimiyle calisir.
            c.execute("SET enable_seqscan = " + ("off" if indeks else "on"))
            olusturma = t_yukle + t_tablo + t_indeks
            toplam = c.execute("SELECT pg_total_relation_size(%s::regclass)", (tablo,)).fetchone()[0]
            print(f"{sistem}: tablo {t_tablo:.1f} sn, indeks {t_indeks:.1f} sn, "
                  f"toplam disk {toplam / 1e6:.1f} MB")
            sql = sorgu_sql(tablo, sistem)
            print("  plan:", plan_kontrol(c, tablo, sistem, sorgu[0]))
            for d, t in bekleyen:
                if ayar:
                    c.execute(f"SET {ayar} = {int(d)}")
                rec, ort, p95, p99, qps = olc(c, sql, sorgu, dogru)
                w.writerow([sistem, etiket, n, d, t, round(rec, 4), round(ort, 2),
                            round(p95, 2), round(p99, 2), round(qps, 1),
                            round(olusturma, 1), toplam, None])
                f.flush()
                print(f"{sistem:20s} param={d:4d} tekrar={t}  recall={rec:.3f}  ort={ort:.1f} ms  "
                      f"p95={p95:.1f} ms  p99={p99:.1f} ms  sorgu/sn={qps:.0f}")
            c.execute(f"DROP TABLE IF EXISTS {tablo}")
    c.execute(f"DROP TABLE IF EXISTS {SEMA}.vek")
    print("CSV:", os.path.abspath(yol))


if __name__ == "__main__":
    argumanlar = [a for a in sys.argv[1:] if not a.startswith("--")]
    main(argumanlar[0] if argumanlar else "clip", "--kucuk" in sys.argv)
