import os
import time
import random
import json
import numpy as np
import pandas as pd
import psycopg

from pgvector.psycopg import register_vector

ayarlar = [
    (16, 64),
    (8, 64),
    (32, 64),
    (16, 128),
    (16, 256)
]

rng = random.Random(42)
kayitlar = []
ozetler = []

sql = """
    SELECT goruntu_id
    FROM hnsw_deney
    WHERE lezyon_id <> %s
      AND (%s::text IS NULL
           OR hasta_id IS DISTINCT FROM %s::text)
    ORDER BY vektor <=> %s
    LIMIT 10
"""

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
        CREATE TEMP TABLE hnsw_deney (
            goruntu_id text,
            lezyon_id text,
            hasta_id text,
            vektor vector(512)
        )
    """)

    con.execute("""
        INSERT INTO hnsw_deney
        SELECT g.goruntu_id,
               g.lezyon_id,
               l.hasta_id,
               v.vektor
        FROM goruntu_vektoru v
        JOIN goruntu g USING (goruntu_id)
        JOIN lezyon l USING (lezyon_id)
        JOIN model m USING (model_id)
        WHERE m.ad = 'clip'
          AND NOT g.kopya_mi
    """)

    con.execute("ANALYZE hnsw_deney")

    kimlikler = [
        r[0] for r in con.execute("""
            SELECT goruntu_id
            FROM hnsw_deney
            ORDER BY goruntu_id
        """)
    ]

    assert len(kimlikler) == 42705

    print("Test tablosu:", len(kimlikler), flush=True)

    sorgular = rng.sample(kimlikler, 20)
    kaynaklar = {}

    for gid in sorgular:
        lezyon, hasta, vektor = con.execute("""
            SELECT lezyon_id, hasta_id, vektor
            FROM hnsw_deney
            WHERE goruntu_id = %s
        """, (gid,)).fetchone()

        parametreler = (lezyon, hasta, hasta, vektor)

        dogru = {
            r[0] for r in con.execute(sql, parametreler)
        }

        assert len(dogru) == 10

        kaynaklar[gid] = (parametreler, dogru)

    print("Tam arama sonuclari hazir.", flush=True)

    for m, ef in ayarlar:

        print(
            f"\nIndeks olusturuluyor: m={m}, ef={ef}",
            flush=True
        )

        baslangic = time.perf_counter()

        con.execute(f"""
            CREATE INDEX hnsw_deney_idx
            ON hnsw_deney
            USING hnsw (vektor vector_cosine_ops)
            WITH (m = {m}, ef_construction = {ef})
        """)

        olusturma = time.perf_counter() - baslangic

        boyut = con.execute("""
            SELECT pg_relation_size(
                'pg_temp.hnsw_deney_idx'::regclass
            )
        """).fetchone()[0] / (1024 ** 2)

        for gid in sorgular:
            parametreler, _ = kaynaklar[gid]

            plan = con.execute(
                "EXPLAIN (FORMAT JSON) " + sql,
                parametreler
            ).fetchone()[0]

            assert "hnsw_deney_idx" in json.dumps(plan)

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
                recall = len(dogru & bulunan) / 10

                kayit = {
                    "model": "clip",
                    "m": m,
                    "ef_construction": ef,
                    "ef_search": 64,
                    "sorgu_id": gid,
                    "tekrar": tekrar,
                    "sure_ms": sure,
                    "recall10": recall,
                    "sonuc_sayisi": len(sonuc),
                    "indeks_mb": boyut,
                    "olusturma_sn": olusturma
                }

                kayitlar.append(kayit)
                grup.append(kayit)

        df = pd.DataFrame(grup)

        ozet = {
            "m": m,
            "ef_construction": ef,
            "ef_search": 64,
            "olusturma_sn": olusturma,
            "indeks_mb": boyut,
            "ortalama_ms": df.sure_ms.mean(),
            "p95_ms": np.percentile(df.sure_ms, 95),
            "recall10": df.recall10.mean(),
            "tam_sonuc_orani": (
                df.sonuc_sayisi == 10
            ).mean()
        }

        ozetler.append(ozet)

        print(
            f"Olusturma: {olusturma:.2f} sn | "
            f"Boyut: {boyut:.2f} MB | "
            f"Ortalama: {ozet['ortalama_ms']:.3f} ms | "
            f"Recall: {ozet['recall10']:.3f}",
            flush=True
        )

        pd.DataFrame(kayitlar).to_csv(
            "veri/hnsw_yapi_deney.csv",
            index=False
        )

        pd.DataFrame(ozetler).to_csv(
            "veri/hnsw_yapi_ozet.csv",
            index=False
        )

        con.execute("DROP INDEX pg_temp.hnsw_deney_idx")

print("\nHNSW YAPI DENEYI SONUCLARI")

print(
    pd.DataFrame(ozetler).round(4).to_string(index=False)
)

print("\nDeney tamamlandi.")
print("Gecici tablo kaldirildi.")
print("Mevcut veritabani indeksleri korundu.")
