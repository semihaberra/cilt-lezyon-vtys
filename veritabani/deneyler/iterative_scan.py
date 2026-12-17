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

with psycopg.connect(
    os.environ["POSTGRES_DSN"],
    autocommit=True
) as con:

    register_vector(con)

    con.execute("SET maintenance_work_mem = '256MB'")
    con.execute("SET max_parallel_maintenance_workers = 0")
    con.execute("SET hnsw.ef_search = 40")
    con.execute("SET jit = off")

    con.execute("""
        CREATE TEMP TABLE filtre_deney AS
        SELECT g.goruntu_id,
               g.lezyon_id,
               l.hasta_id,
               g.cinsiyet_kod,
               g.yaklasik_yas AS yas,
               l.bolge_id,
               l.teshis_id,
               v.vektor
        FROM goruntu_vektoru v
        JOIN goruntu g USING (goruntu_id)
        JOIN lezyon l USING (lezyon_id)
        JOIN model m USING (model_id)
        WHERE m.ad = 'clip'
          AND NOT g.kopya_mi
    """)

    con.execute("ANALYZE filtre_deney")

    toplam = con.execute(
        "SELECT COUNT(*) FROM filtre_deney"
    ).fetchone()[0]

    assert toplam == 42705

    cinsiyet, n1 = con.execute("""
        SELECT cinsiyet_kod, COUNT(*)
        FROM filtre_deney
        WHERE cinsiyet_kod IS NOT NULL
        GROUP BY cinsiyet_kod
        ORDER BY ABS(COUNT(*) - %s), cinsiyet_kod
        LIMIT 1
    """, (round(toplam * 0.50),)).fetchone()

    bolge, n2 = con.execute("""
        SELECT bolge_id, COUNT(*)
        FROM filtre_deney
        WHERE bolge_id IS NOT NULL
        GROUP BY bolge_id
        ORDER BY ABS(COUNT(*) - %s), bolge_id
        LIMIT 1
    """, (round(toplam * 0.10),)).fetchone()

    b, t, yas, n3 = con.execute("""
        SELECT bolge_id,
               teshis_id,
               FLOOR(yas / 20)::int * 20 AS yas_alt,
               COUNT(*)
        FROM filtre_deney
        WHERE bolge_id IS NOT NULL
          AND yas IS NOT NULL
        GROUP BY bolge_id, teshis_id, yas_alt
        HAVING COUNT(*) >= 100
        ORDER BY ABS(COUNT(*) - %s),
                 bolge_id, teshis_id, yas_alt
        LIMIT 1
    """, (round(toplam * 0.01),)).fetchone()

    filtreler = [
        (
            "cinsiyet",
            "cinsiyet_kod = %s",
            (cinsiyet,),
            n1
        ),
        (
            "bolge",
            "bolge_id = %s",
            (bolge,),
            n2
        ),
        (
            "birlesik",
            "bolge_id = %s AND teshis_id = %s AND yas >= %s AND yas < %s",
            (b, t, yas, yas + 20),
            n3
        )
    ]

    kimlikler = [
        r[0] for r in con.execute("""
            SELECT goruntu_id
            FROM filtre_deney
            ORDER BY goruntu_id
        """)
    ]

    sorgular = rng.sample(kimlikler, 20)
    kaynaklar = {}

    for ad, kosul, param, adet in filtreler:

        print(
            f"Filtre: {ad} | "
            f"Degerler: {param} | "
            f"Kayit: {adet} | "
            f"Secicilik: %{adet/toplam*100:.2f}",
            flush=True
        )

        sql = f"""
            SELECT goruntu_id
            FROM filtre_deney
            WHERE ({kosul})
              AND lezyon_id <> %s
              AND (%s::text IS NULL
                   OR hasta_id IS DISTINCT FROM %s::text)
            ORDER BY vektor <=> %s
            LIMIT 10
        """

        for gid in sorgular:

            lezyon, hasta, vektor = con.execute("""
                SELECT lezyon_id, hasta_id, vektor
                FROM filtre_deney
                WHERE goruntu_id = %s
            """, (gid,)).fetchone()

            p = param + (lezyon, hasta, hasta, vektor)

            dogru = {
                r[0] for r in con.execute(sql, p)
            }

            assert len(dogru) == 10

            kaynaklar[(ad, gid)] = (
                sql, p, dogru, adet
            )

    print("Tam arama sonuclari hazir.", flush=True)

    con.execute("""
        CREATE INDEX filtre_deney_idx
        ON filtre_deney
        USING hnsw (vektor vector_cosine_ops)
        WITH (m = 16, ef_construction = 64)
    """)

    for ad, _, _, _ in filtreler:

        for mod in ("off", "strict_order"):

            con.execute(
                f"SET hnsw.iterative_scan = {mod}"
            )

            planlar = {}

            for gid in sorgular:

                sql, p, _, _ = kaynaklar[(ad, gid)]

                plan = con.execute(
                    "EXPLAIN (FORMAT JSON) " + sql, p
                ).fetchone()[0]

                planlar[gid] = (
                    "filtre_deney_idx" in json.dumps(plan)
                )

                con.execute(sql, p).fetchall()

            for tekrar in range(1, 4):

                sira = sorgular.copy()
                rng.shuffle(sira)

                for gid in sira:

                    sql, p, dogru, adet = kaynaklar[(ad, gid)]

                    baslangic = time.perf_counter()
                    sonuc = con.execute(sql, p).fetchall()
                    sure = (
                        time.perf_counter() - baslangic
                    ) * 1000

                    bulunan = {r[0] for r in sonuc}

                    kayitlar.append({
                        "filtre": ad,
                        "secicilik": adet / toplam,
                        "iterative_scan": mod,
                        "sorgu_id": gid,
                        "tekrar": tekrar,
                        "sure_ms": sure,
                        "recall10": len(dogru & bulunan) / 10,
                        "sonuc_sayisi": len(sonuc),
                        "indeks_kullanildi": planlar[gid]
                    })

            print(ad, mod, "tamamlandi.", flush=True)

df = pd.DataFrame(kayitlar)

df.to_csv("veri/iterative_scan_deney.csv", index=False)

ozetler = []

for (filtre, mod), grup in df.groupby(
    ["filtre", "iterative_scan"]
):
    ozetler.append({
        "filtre": filtre,
        "secicilik_yuzde": grup.secicilik.iloc[0] * 100,
        "iterative_scan": mod,
        "ortalama_ms": grup.sure_ms.mean(),
        "p95_ms": np.percentile(grup.sure_ms, 95),
        "recall10": grup.recall10.mean(),
        "ortalama_sonuc": grup.sonuc_sayisi.mean(),
        "eksik_sonuc_orani": (
            grup.sonuc_sayisi < 10
        ).mean(),
        "indeks_kullanim_orani": (
            grup.indeks_kullanildi.mean()
        )
    })

ozet = pd.DataFrame(ozetler)

ozet.to_csv("veri/iterative_scan_ozet.csv", index=False)

print("\nITERATIVE SCAN DENEY SONUCLARI")
print(ozet.round(4).to_string(index=False))
print("\nDeney tamamlandi.")
print("Mevcut veritabani korundu.")
