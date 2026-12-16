import os
import json
import numpy as np
import pandas as pd
import psycopg

kayitlar = []
planlar = {}

sorgular = {
    "yas": """
        SELECT COUNT(*)
        FROM deney_goruntu
        WHERE yaklasik_yas BETWEEN 60 AND 79
    """,
    "goruntu_cinsiyet": """
        SELECT COUNT(*)
        FROM deney_goruntu
        WHERE cinsiyet_kod = 'male'
    """,
    "hasta_cinsiyet": """
        SELECT COUNT(*)
        FROM deney_hasta
        WHERE cinsiyet = 'male'
    """,
    "bolge": """
        SELECT COUNT(*)
        FROM deney_lezyon
        WHERE bolge_id = 'head/neck'
    """,
    "teshis": """
        SELECT COUNT(*)
        FROM deney_lezyon
        WHERE teshis_id = 'melanoma'
    """,
    "bolge_teshis": """
        SELECT COUNT(*)
        FROM deney_lezyon
        WHERE bolge_id = 'torso'
          AND teshis_id = 'melanoma'
    """
}

def taramalari_bul(plan):
    sonuc = []

    if "Scan" in plan.get("Node Type", ""):
        ad = plan["Node Type"]

        if "Index Name" in plan:
            ad += " " + plan["Index Name"]

        sonuc.append(ad)

    for alt in plan.get("Plans", []):
        sonuc.extend(taramalari_bul(alt))

    return sonuc

with psycopg.connect(
    os.environ["POSTGRES_DSN"],
    autocommit=True
) as con:

    con.execute("SET jit = off")
    con.execute("SET work_mem = '4MB'")

    con.execute("""
        CREATE TEMP TABLE deney_goruntu AS
        SELECT * FROM goruntu
    """)

    con.execute("""
        CREATE TEMP TABLE deney_lezyon AS
        SELECT * FROM lezyon
    """)

    con.execute("""
        CREATE TEMP TABLE deney_hasta AS
        SELECT * FROM kaynak_hasta
    """)

    for tablo in (
        "deney_goruntu",
        "deney_lezyon",
        "deney_hasta"
    ):
        con.execute(f"VACUUM ANALYZE {tablo}")

        adet = con.execute(
            f"SELECT COUNT(*) FROM {tablo}"
        ).fetchone()[0]

        print(tablo, ":", adet)

    referans = {
        ad: con.execute(sql).fetchone()[0]
        for ad, sql in sorgular.items()
    }

    for durum in (
        "indekssiz",
        "tek_sutunlu",
        "bilesik"
    ):

        if durum == "tek_sutunlu":

            con.execute("""
                CREATE INDEX deney_yas_idx
                ON deney_goruntu(yaklasik_yas)
            """)

            con.execute("""
                CREATE INDEX deney_goruntu_cinsiyet_idx
                ON deney_goruntu(cinsiyet_kod)
            """)

            con.execute("""
                CREATE INDEX deney_hasta_cinsiyet_idx
                ON deney_hasta(cinsiyet)
            """)

            con.execute("""
                CREATE INDEX deney_bolge_idx
                ON deney_lezyon(bolge_id)
            """)

            con.execute("""
                CREATE INDEX deney_teshis_idx
                ON deney_lezyon(teshis_id)
            """)

        if durum == "bilesik":

            con.execute("""
                CREATE INDEX deney_bolge_teshis_idx
                ON deney_lezyon(bolge_id, teshis_id)
            """)

        print("\nDurum:", durum, flush=True)

        for ad, sql in sorgular.items():

            assert con.execute(
                sql
            ).fetchone()[0] == referans[ad]

            con.execute(sql).fetchall()

            for tekrar in range(1, 21):

                sonuc = con.execute(
                    "EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) "
                    + sql
                ).fetchone()[0][0]

                plan = sonuc["Plan"]

                taramalar = ", ".join(
                    taramalari_bul(plan)
                )

                kayitlar.append({
                    "durum": durum,
                    "sorgu": ad,
                    "tekrar": tekrar,
                    "sure_ms": sonuc["Execution Time"],
                    "kayit_sayisi": referans[ad],
                    "tarama": taramalar
                })

                if tekrar == 1:
                    planlar[f"{durum}_{ad}"] = sonuc

            print(ad, "tamamlandi.", flush=True)

df = pd.DataFrame(kayitlar)

ozet = df.groupby(
    ["sorgu", "durum"]
).agg(
    ortalama_ms=("sure_ms", "mean"),
    p95_ms=("sure_ms", lambda x: np.percentile(x, 95)),
    kayit_sayisi=("kayit_sayisi", "first"),
    tarama=("tarama", lambda x: " | ".join(sorted(set(x))))
).reset_index()

df.to_csv("veri/btree_deney.csv", index=False)
ozet.to_csv("veri/btree_ozet.csv", index=False)

with open(
    "veri/btree_sorgu_planlari.json",
    "w",
    encoding="utf-8"
) as f:
    json.dump(planlar, f, indent=2)

print("\nBTREE DENEY SONUCLARI")
print(ozet.round(4).to_string(index=False))

print("\nDeney tamamlandi.")
print("Gecici tablolar kaldirildi.")
print("Mevcut veritabani korundu.")
