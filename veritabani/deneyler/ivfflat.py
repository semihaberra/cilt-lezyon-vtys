import os
import time
import random
import json
import numpy as np
import pandas as pd
import psycopg

from pgvector.psycopg import register_vector

lists_ayarlar = [43, 207]
probes_ayarlar = [1, 5, 10, 20, 40]

rng = random.Random(42)
kayitlar = []
ozetler = []

sql = """
    SELECT goruntu_id
    FROM ivfflat_deney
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
    con.execute("SET ivfflat.iterative_scan = off")
    con.execute("SET jit = off")

    con.execute("""
        CREATE TEMP TABLE ivfflat_deney (
            goruntu_id text,
            lezyon_id text,
            hasta_id text,
            vektor vector(512)
        )
    """)

    con.execute("""
        INSERT INTO ivfflat_deney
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

    con.execute("ANALYZE ivfflat_deney")

    kimlikler = [
        r[0] for r in con.execute("""
            SELECT goruntu_id
            FROM ivfflat_deney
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
            FROM ivfflat_deney
            WHERE goruntu_id = %s
        """, (gid,)).fetchone()

        parametreler = (lezyon, hasta, hasta, vektor)

        dogru = {
            r[0] for r in con.execute(sql, parametreler)
        }

        assert len(dogru) == 10

        kaynaklar[gid] = (parametreler, dogru)

    print("Tam arama sonuclari hazir.", flush=True)

    for lists in lists_ayarlar:

        print(
            f"\nIndeks olusturuluyor: lists={lists}",
            flush=True
        )

        baslangic = time.perf_counter()

        con.execute(f"""
            CREATE INDEX ivfflat_deney_idx
            ON ivfflat_deney
            USING ivfflat (vektor vector_cosine_ops)
            WITH (lists = {lists})
        """)

        olusturma = time.perf_counter() - baslangic

        boyut = con.execute("""
            SELECT pg_relation_size(
                'pg_temp.ivfflat_deney_idx'::regclass
            )
        """).fetchone()[0] / (1024 ** 2)

        print(
            f"Olusturma: {olusturma:.2f} sn | "
            f"Boyut: {boyut:.2f} MB",
            flush=True
        )

        for probes in probes_ayarlar:

            con.execute(f"SET ivfflat.probes = {probes}")

            plan_sonuclari = {}

            for gid in sorgular:

                parametreler, _ = kaynaklar[gid]

                plan = con.execute(
                    "EXPLAIN (FORMAT JSON) " + sql,
                    parametreler
                ).fetchone()[0]

                plan_sonuclari[gid] = (
                    "ivfflat_deney_idx" in json.dumps(plan)
                )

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
                        "lists": lists,
                        "probes": probes,
                        "sorgu_id": gid,
                        "tekrar": tekrar,
                        "sure_ms": sure,
                        "recall10": recall,
                        "sonuc_sayisi": len(sonuc),
                        "indeks_kullanildi": plan_sonuclari[gid],
                        "indeks_mb": boyut,
                        "olusturma_sn": olusturma
                    }

                    kayitlar.append(kayit)
                    grup.append(kayit)

            df = pd.DataFrame(grup)

            ozet = {
                "lists": lists,
                "probes": probes,
                "olusturma_sn": olusturma,
                "indeks_mb": boyut,
                "ortalama_ms": df.sure_ms.mean(),
                "p95_ms": np.percentile(df.sure_ms, 95),
                "recall10": df.recall10.mean(),
                "tam_sonuc_orani": (
                    df.sonuc_sayisi == 10
                ).mean(),
                "indeks_kullanim_orani": (
                    df.indeks_kullanildi.mean()
                )
            }

            ozetler.append(ozet)

            print(
                f"lists={lists:3d} "
                f"probes={probes:2d} | "
                f"Ortalama: {ozet['ortalama_ms']:.3f} ms | "
                f"Recall: {ozet['recall10']:.3f} | "
                f"Indeks: {ozet['indeks_kullanim_orani']:.2f}",
                flush=True
            )

            pd.DataFrame(kayitlar).to_csv(
                "veri/ivfflat_deney.csv",
                index=False
            )

            pd.DataFrame(ozetler).to_csv(
                "veri/ivfflat_ozet.csv",
                index=False
            )

        con.execute("DROP INDEX pg_temp.ivfflat_deney_idx")

print("\nIVFFLAT DENEY SONUCLARI")

print(
    pd.DataFrame(ozetler).round(4).to_string(index=False)
)

print("\nDeney tamamlandi.")
print("Gecici tablo kaldirildi.")
print("Mevcut veritabani indeksleri korundu.")
