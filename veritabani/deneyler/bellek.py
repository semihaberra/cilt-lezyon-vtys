import os
import time
import random
import numpy as np
import pandas as pd
import psycopg

from pgvector.psycopg import register_vector

rng = random.Random(42)
indeks_kayitlari = []
sorgu_kayitlari = []

sql = """
    SELECT goruntu_id
    FROM bellek_deney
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

    con.execute("SET max_parallel_maintenance_workers = 0")
    con.execute("SET hnsw.ef_search = 64")
    con.execute("SET hnsw.iterative_scan = strict_order")
    con.execute("SET jit = off")

    con.execute("""
        CREATE TEMP TABLE bellek_deney AS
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

    con.execute("ANALYZE bellek_deney")

    kimlikler = [
        r[0] for r in con.execute("""
            SELECT goruntu_id
            FROM bellek_deney
            ORDER BY goruntu_id
        """)
    ]

    assert len(kimlikler) == 42705

    sorgular = rng.sample(kimlikler, 20)
    kaynaklar = {}

    for gid in sorgular:

        lezyon, hasta, vektor = con.execute("""
            SELECT lezyon_id, hasta_id, vektor
            FROM bellek_deney
            WHERE goruntu_id = %s
        """, (gid,)).fetchone()

        kaynaklar[gid] = (
            lezyon, hasta, hasta, vektor
        )

    def indeks_olustur():

        con.execute("""
            CREATE INDEX bellek_deney_idx
            ON bellek_deney
            USING hnsw (vektor vector_cosine_ops)
            WITH (m = 16, ef_construction = 64)
        """)

    for tekrar in range(1, 4):

        ayarlar = [64, 128, 256]
        rng.shuffle(ayarlar)

        for mb in ayarlar:

            con.execute(
                f"SET maintenance_work_mem = '{mb}MB'"
            )

            print(
                f"maintenance_work_mem={mb} MB "
                f"tekrar={tekrar}",
                flush=True
            )

            baslangic = time.perf_counter()
            indeks_olustur()
            sure = time.perf_counter() - baslangic

            boyut = con.execute("""
                SELECT pg_relation_size(
                    'pg_temp.bellek_deney_idx'::regclass
                )
            """).fetchone()[0] / (1024 ** 2)

            indeks_kayitlari.append({
                "maintenance_work_mem_mb": mb,
                "tekrar": tekrar,
                "olusturma_sn": sure,
                "indeks_mb": boyut
            })

            print(
                f"Olusturma: {sure:.2f} sn",
                flush=True
            )

            con.execute(
                "DROP INDEX pg_temp.bellek_deney_idx"
            )

    pd.DataFrame(indeks_kayitlari).to_csv(
        "veri/maintenance_work_mem_deney.csv",
        index=False
    )

    con.execute("SET maintenance_work_mem = '256MB'")
    indeks_olustur()

    for mb in [4, 16, 64]:

        con.execute(f"SET work_mem = '{mb}MB'")

        for gid in sorgular:
            con.execute(
                sql, kaynaklar[gid]
            ).fetchall()

        for tekrar in range(1, 4):

            sira = sorgular.copy()
            rng.shuffle(sira)

            for gid in sira:

                baslangic = time.perf_counter()

                sonuc = con.execute(
                    sql, kaynaklar[gid]
                ).fetchall()

                sure = (
                    time.perf_counter() - baslangic
                ) * 1000

                sorgu_kayitlari.append({
                    "work_mem_mb": mb,
                    "tekrar": tekrar,
                    "sorgu_id": gid,
                    "sure_ms": sure,
                    "sonuc_sayisi": len(sonuc)
                })

        print(f"work_mem={mb} MB tamamlandi.", flush=True)

indeks_df = pd.DataFrame(indeks_kayitlari)
sorgu_df = pd.DataFrame(sorgu_kayitlari)

sorgu_df.to_csv(
    "veri/work_mem_deney.csv",
    index=False
)

indeks_ozet = indeks_df.groupby(
    "maintenance_work_mem_mb"
).agg(
    ortalama_sn=("olusturma_sn", "mean"),
    std_sn=("olusturma_sn", "std"),
    indeks_mb=("indeks_mb", "mean")
)

sorgu_ozet = sorgu_df.groupby(
    "work_mem_mb"
).agg(
    ortalama_ms=("sure_ms", "mean"),
    p95_ms=("sure_ms", lambda x: np.percentile(x, 95)),
    ortalama_sonuc=("sonuc_sayisi", "mean")
)

indeks_ozet.to_csv("veri/maintenance_work_mem_ozet.csv")
sorgu_ozet.to_csv("veri/work_mem_ozet.csv")

print("\nMAINTENANCE WORK MEM SONUCLARI")
print(indeks_ozet.round(4).to_string())

print("\nWORK MEM SONUCLARI")
print(sorgu_ozet.round(4).to_string())

print("\nDeney tamamlandi.")
print("Gecici tablo kaldirildi.")
print("Kalici veritabani ayarlari degistirilmedi.")
