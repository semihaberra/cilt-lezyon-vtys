import os
import time
import random
import secrets
import subprocess
import numpy as np
import pandas as pd
import psycopg

from pgvector.psycopg import register_vector

def docker(*args, env=None):
    return subprocess.run(
        ["docker", *args],
        check=True,
        capture_output=True,
        text=True,
        env=env
    ).stdout.strip()

imaj = docker(
    "inspect", "--format", "{{.Image}}", "vtys_postgres"
)

with psycopg.connect(os.environ["POSTGRES_DSN"]) as con:
    register_vector(con)

    kayitlar = con.execute("""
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
        ORDER BY g.goruntu_id
    """).fetchall()

assert len(kayitlar) == 42705

rng = random.Random(42)
sorgular = rng.sample(kayitlar, 20)
ozetler = []
ham_kayitlar = []

sql = """
    SELECT goruntu_id
    FROM deney
    WHERE lezyon_id <> %s
      AND (%s::text IS NULL
           OR hasta_id IS DISTINCT FROM %s::text)
    ORDER BY vektor <=> %s
    LIMIT 10
"""

print("Test verisi:", len(kayitlar), flush=True)

for mb in [128, 256, 512]:

    ad = f"vtys_bellek_{mb}_{secrets.token_hex(4)}"
    sifre = secrets.token_hex(24)

    env = os.environ.copy()
    env["POSTGRES_PASSWORD"] = sifre

    print(
        f"\nshared_buffers={mb} MB",
        flush=True
    )

    try:
        docker(
            "run", "-d",
            "--name", ad,
            "--memory", "1536m",
            "--shm-size", "256m",
            "-p", "127.0.0.1::5432",
            "-e", "POSTGRES_PASSWORD",
            imaj,
            "-c", f"shared_buffers={mb}MB",
            "-c", "maintenance_work_mem=128MB",
            "-c", "work_mem=4MB",
            "-c", "max_parallel_maintenance_workers=0",
            "-c", "jit=off",
            env=env
        )

        port = int(
            docker("port", ad, "5432/tcp").rsplit(":", 1)[1]
        )

        con = None

        for _ in range(60):
            try:
                con = psycopg.connect(
                    host="127.0.0.1",
                    port=port,
                    dbname="postgres",
                    user="postgres",
                    password=sifre,
                    connect_timeout=2,
                    autocommit=True
                )
                break
            except psycopg.OperationalError:
                time.sleep(1)

        if con is None:
            raise RuntimeError("Deney sunucusu baslatilamadi.")

        with con:
            con.execute("CREATE EXTENSION IF NOT EXISTS vector")
            register_vector(con)

            ayar = con.execute(
                "SHOW shared_buffers"
            ).fetchone()[0]

            print("Aktif ayar:", ayar)

            con.execute("""
                CREATE TABLE deney (
                    goruntu_id text,
                    lezyon_id text,
                    hasta_id text,
                    vektor vector(512)
                )
            """)

            with con.cursor().copy("""
                COPY deney
                FROM STDIN WITH (FORMAT BINARY)
            """) as cp:

                cp.set_types([
                    "text", "text", "text", "vector"
                ])

                for kayit in kayitlar:
                    cp.write_row(kayit)

            con.execute("VACUUM ANALYZE deney")
            con.execute("SET hnsw.ef_search = 64")
            con.execute("SET hnsw.iterative_scan = strict_order")

            olusturma_sureleri = []

            for tekrar in range(1, 4):

                baslangic = time.perf_counter()

                con.execute("""
                    CREATE INDEX deney_idx
                    ON deney
                    USING hnsw (vektor vector_cosine_ops)
                    WITH (m=16, ef_construction=64)
                """)

                sure = time.perf_counter() - baslangic
                olusturma_sureleri.append(sure)

                print(
                    f"Indeks tekrar {tekrar}: {sure:.2f} sn",
                    flush=True
                )

                if tekrar != 3:
                    con.execute("DROP INDEX deney_idx")

            for gid, lezyon, hasta, vektor in sorgular:
                con.execute(
                    sql, (lezyon, hasta, hasta, vektor)
                ).fetchall()

            grup = []

            for tekrar in range(1, 4):

                sira = sorgular.copy()
                random.Random(42 + tekrar).shuffle(sira)

                for gid, lezyon, hasta, vektor in sira:

                    p = (lezyon, hasta, hasta, vektor)

                    baslangic = time.perf_counter()

                    sonuc = con.execute(sql, p).fetchall()

                    sure = (
                        time.perf_counter() - baslangic
                    ) * 1000

                    plan = con.execute(
                        "EXPLAIN (FORMAT JSON) " + sql, p
                    ).fetchone()[0]

                    kayit = {
                        "shared_buffers_mb": mb,
                        "tekrar": tekrar,
                        "sorgu_id": gid,
                        "sure_ms": sure,
                        "sonuc_sayisi": len(sonuc),
                        "indeks_kullanildi": "deney_idx" in str(plan)
                    }

                    grup.append(kayit)
                    ham_kayitlar.append(kayit)

            df = pd.DataFrame(grup)

            ozetler.append({
                "shared_buffers_mb": mb,
                "olusturma_ortalama_sn": np.mean(
                    olusturma_sureleri
                ),
                "olusturma_std_sn": np.std(
                    olusturma_sureleri, ddof=1
                ),
                "ortalama_ms": df.sure_ms.mean(),
                "p95_ms": np.percentile(df.sure_ms, 95),
                "ortalama_sonuc": df.sonuc_sayisi.mean(),
                "indeks_kullanim_orani": df.indeks_kullanildi.mean()
            })

            pd.DataFrame(ozetler).to_csv(
                "veri/shared_buffers_ozet.csv",
                index=False
            )

            pd.DataFrame(ham_kayitlar).to_csv(
                "veri/shared_buffers_deney.csv",
                index=False
            )

            print(f"{mb} MB tamamlandi.", flush=True)

    finally:
        subprocess.run(
            ["docker", "rm", "-f", "-v", ad],
            capture_output=True
        )

print("\nSHARED BUFFERS DENEY SONUCLARI")
print(
    pd.DataFrame(ozetler).round(4).to_string(index=False)
)

print("\nDeney tamamlandi.")
print("Asil PostgreSQL konteyneri degistirilmedi.")
