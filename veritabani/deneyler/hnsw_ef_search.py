import os
import time
import random
import numpy as np
import pandas as pd
import psycopg

from veritabani.depo import Filtre
from veritabani.pgvector_depo import PgvectorDeposu

dsn = os.environ["POSTGRES_DSN"]
ayarlar = [16, 40, 64, 128, 256]
rng = random.Random(42)

with psycopg.connect(dsn) as con:
    kimlikler = [
        r[0] for r in con.execute("""
            SELECT goruntu_id
            FROM goruntu
            WHERE NOT kopya_mi
            ORDER BY goruntu_id
        """)
    ]

assert len(kimlikler) == 42705

sorgular = rng.sample(kimlikler, 20)

tam = PgvectorDeposu(dsn, exact_search=True)

depolar = {
    ef: PgvectorDeposu(
        dsn,
        ef_search=ef,
        iterative_scan=True
    )
    for ef in ayarlar
}

kayitlar = []

for model in ["clip", "biomedclip"]:
    print("\nModel:", model, flush=True)

    kaynak = tam.kaynak_goruntu_oku(sorgular[0], model)
    for depo in depolar.values():
        depo.ara(
            kaynak["vektor"], model, 10,
            Filtre(haric_lezyon=kaynak["lezyon_id"])
        )

    for i, gid in enumerate(sorgular, 1):
        kaynak = tam.kaynak_goruntu_oku(gid, model)
        vektor = kaynak["vektor"]

        filtre = Filtre(
            haric_lezyon=kaynak["lezyon_id"],
            haric_hasta=kaynak["hasta_id"]
        )

        dogru = tam.ara(vektor, model, 10, filtre)
        dogru_id = {s.goruntu_id for s in dogru}

        assert len(dogru_id) == 10

        sira = ayarlar.copy()
        rng.shuffle(sira)

        for ef in sira:
            baslangic = time.perf_counter()
            sonuc = depolar[ef].ara(
                vektor, model, 10, filtre
            )
            sure = (time.perf_counter() - baslangic) * 1000

            sonuc_id = {s.goruntu_id for s in sonuc}
            recall = len(dogru_id & sonuc_id) / 10

            kayitlar.append({
                "model": model,
                "sorgu_id": gid,
                "m": 16,
                "ef_construction": 64,
                "ef_search": ef,
                "sure_ms": sure,
                "recall10": recall,
                "sonuc_sayisi": len(sonuc)
            })

        print(f"{i}/20 tamamlandi", flush=True)

df = pd.DataFrame(kayitlar)

df.to_csv(
    "veri/hnsw_on_deney.csv",
    index=False
)

print("\nHNSW DENEY SONUCLARI")

for (model, ef), grup in df.groupby(
    ["model", "ef_search"]
):
    print(
        f"{model:12s} "
        f"ef={ef:3d} "
        f"ortalama={grup.sure_ms.mean():.2f} ms "
        f"p95={np.percentile(grup.sure_ms, 95):.2f} ms "
        f"recall={grup.recall10.mean():.3f} "
        f"tam_sonuc={(grup.sonuc_sayisi == 10).sum()}/20"
    )

print("\nSonuclar veri/hnsw_on_deney.csv dosyasina yazildi.")
