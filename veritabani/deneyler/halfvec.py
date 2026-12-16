import os
import time
import random
import json
import numpy as np
import pandas as pd
import psycopg

from pgvector.psycopg import register_vector

rng = random.Random(42)
kayitlar = []
ozetler = []

with psycopg.connect(
    os.environ["POSTGRES_DSN"],
    autocommit=True
) as con:

    register_vector(con)

    con.execute("SET maintenance_work_mem = '256MB'")
    con.execute("SET max_parallel_maintenance_workers = 0")
    con.execute("SET hnsw.ef_search = 64")
    con.execute("SET hnsw.iterative_scan = strict_order")
    con.execute("SET jit = off")

    con.execute("""
        CREATE TEMP TABLE vector_deney AS
        SELECT g.goruntu_id,
               g.lezyon_id,
               l.hasta_id,
               v.vektor::vector(512) AS vektor
        FROM goruntu_vektoru v
        JOIN goruntu g USING (goruntu_id)
        JOIN lezyon l USING (lezyon_id)
        JOIN model m USING (model_id)
        WHERE m.ad = 'clip'
          AND NOT g.kopya_mi
    """)

    con.execute("""
        CREATE TEMP TABLE halfvec_deney AS
        SELECT goruntu_id,
               lezyon_id,
               hasta_id,
               vektor::halfvec(512) AS vektor
        FROM vector_deney
    """)

    con.execute("ANALYZE vector_deney")
    con.execute("ANALYZE halfvec_deney")

    kimlikler = [
        r[0] for r in con.execute("""
            SELECT goruntu_id
            FROM vector_deney
            ORDER BY goruntu_id
        """)
    ]

    assert len(kimlikler) == 42705

    sorgular = rng.sample(kimlikler, 20)
    kaynaklar = {}

    def sorgu(tablo, tur):
        return f"""
            SELECT goruntu_id
            FROM {tablo}
            WHERE lezyon_id <> %s
              AND (%s::text IS NULL
                   OR hasta_id IS DISTINCT FROM %s::text)
            ORDER BY vektor <=> %s::vector::{tur}(512)
            LIMIT 10
        """

    for gid in sorgular:

        lezyon, hasta, vektor = con.execute("""
            SELECT lezyon_id, hasta_id, vektor
            FROM vector_deney
            WHERE goruntu_id = %s
        """, (gid,)).fetchone()

        parametreler = (lezyon, hasta, hasta, vektor)

        dogru = {
            r[0] for r in con.execute(
                sorgu("vector_deney", "vector"),
                parametreler
            )
        }

        assert len(dogru) == 10

        kaynaklar[gid] = (parametreler, dogru)

    print("Test tablolari: 42705 kayit", flush=True)
    print("Tam arama sonuclari hazir.", flush=True)

    for tur in ("vector", "halfvec"):

        tablo = f"{tur}_deney"
        indeks = f"{tur}_deney_idx"
        sql = sorgu(tablo, tur)

        tablo_mb = con.execute(f"""
            SELECT pg_table_size(
                'pg_temp.{tablo}'::regclass
            )
        """).fetchone()[0] / (1024 ** 2)

        tam_recall = []

        for gid in sorgular:
            parametreler, dogru = kaynaklar[gid]

            bulunan = {
                r[0] for r in con.execute(
                    sql, parametreler
                )
            }

            tam_recall.append(
                len(dogru & bulunan) / 10
            )

        print(
            f"\n{tur} indeksi olusturuluyor...",
            flush=True
        )

        baslangic = time.perf_counter()

        con.execute(f"""
            CREATE INDEX {indeks}
            ON {tablo}
            USING hnsw (vektor {tur}_cosine_ops)
            WITH (m = 16, ef_construction = 64)
        """)

        olusturma = time.perf_counter() - baslangic

        indeks_mb = con.execute(f"""
            SELECT pg_relation_size(
                'pg_temp.{indeks}'::regclass
            )
        """).fetchone()[0] / (1024 ** 2)

        for gid in sorgular:

            parametreler, _ = kaynaklar[gid]

            plan = con.execute(
                "EXPLAIN (FORMAT JSON) " + sql,
                parametreler
            ).fetchone()[0]

            assert indeks in json.dumps(plan)

            con.execute(sql, parametreler).fetchall()

        grup = []

        for tekrar in range(1, 4):

            sira = sorgular.copy()
            rng.shuffle(sira)

            for gid in sira:

                parametreler, dogru = kaynaklar[gid]

                baslangic = time.perf_counter()

                sonuc = con.execute(
                    sql, parametreler
                ).fetchall()

                sure = (
                    time.perf_counter() - baslangic
                ) * 1000

                bulunan = {r[0] for r in sonuc}

                kayit = {
                    "tur": tur,
                    "sorgu_id": gid,
                    "tekrar": tekrar,
                    "sure_ms": sure,
                    "recall10": len(dogru & bulunan) / 10,
                    "sonuc_sayisi": len(sonuc)
                }

                kayitlar.append(kayit)
                grup.append(kayit)

        df = pd.DataFrame(grup)

        ozetler.append({
            "tur": tur,
            "tablo_mb": tablo_mb,
            "indeks_mb": indeks_mb,
            "toplam_mb": tablo_mb + indeks_mb,
            "olusturma_sn": olusturma,
            "ortalama_ms": df.sure_ms.mean(),
            "p95_ms": np.percentile(df.sure_ms, 95),
            "tam_arama_recall10": np.mean(tam_recall),
            "indeksli_recall10": df.recall10.mean(),
            "tam_sonuc_orani": (
                df.sonuc_sayisi == 10
            ).mean()
        })

        print(tur, "tamamlandi.", flush=True)

pd.DataFrame(kayitlar).to_csv(
    "veri/halfvec_deney.csv",
    index=False
)

pd.DataFrame(ozetler).to_csv(
    "veri/halfvec_ozet.csv",
    index=False
)

print("\nHALFVEC DENEY SONUCLARI")
print(pd.DataFrame(ozetler).round(4).to_string(index=False))

print("\nDeney tamamlandi.")
print("Gecici tablolar kaldirildi.")
print("Mevcut veritabani korundu.")
