
import os
import sys
import json
import uuid
import subprocess
import tempfile

from pathlib import Path

import numpy as np
import pandas as pd
import psycopg

from psycopg import sql
from psycopg.conninfo import make_conninfo

from veritabani.depo import Filtre
from veritabani.pgvector_depo import PgvectorDeposu


def ortam(anahtar, varsayilan=None):

    sonuc = subprocess.run(
        ["docker", "exec", "vtys_postgres", "printenv", anahtar],
        capture_output=True,
        text=True
    )

    return (
        sonuc.stdout.strip()
        if sonuc.returncode == 0
        else varsayilan
    )


def dosyalari_olustur(klasor):

    vektor_klasoru = klasor / "vektorler"
    vektor_klasoru.mkdir()

    def kayit(gid, lid, hid, yas, kopya=False, asil=None):

        return {
            "goruntu_id": gid,
            "lezyon_id": lid,
            "hasta_id": hid,
            "veri_seti": "isic2020",
            "yas": yas,
            "cinsiyet_kod": "female",
            "teshis_kod": "nevus",
            "teshis": "nevus",
            "bolge_kod": "torso",
            "bolge": "govde",
            "dosya_yolu": gid + ".jpg",
            "dosya_var": True,
            "kotu_huylu": False,
            "kopya_mi": kopya,
            "kopya_asil_id": asil
        }

    ust = pd.DataFrame([
        kayit("G3", "L1", "H1", 30, True, "G1"),
        kayit("G2", "L2", "H2", 60),
        kayit("G1", "L1", "H1", 30)
    ])

    ust.to_parquet(
        klasor / "ust_veri.parquet",
        index=False
    )

    kimlikler = pd.DataFrame({
        "sira": [0, 1, 2],
        "goruntu_id": ["G1", "G2", "G3"]
    })

    kimlikler.to_csv(
        vektor_klasoru / "kimlikler.csv",
        index=False
    )

    clip = np.zeros(
        (3, 512),
        dtype=np.float32
    )

    clip[0, 0] = 1
    clip[1, 1] = 1
    clip[2, 0] = 1

    bio = np.zeros(
        (3, 512),
        dtype=np.float32
    )

    bio[0, 1] = 1
    bio[1, 0] = 1
    bio[2, 1] = 1

    for model, vektorler in [
        ("clip", clip),
        ("biomedclip", bio)
    ]:

        np.save(
            vektor_klasoru / f"vektorler_{model}.npy",
            vektorler
        )

        bilgi = {
            "model": model,
            "surum": "test",
            "boyut": 512,
            "goruntu_sayisi": 3,
            "veri_tipi": "float32",
            "normalize": True,
            "benzerlik": "kosinus"
        }

        with (
            vektor_klasoru / f"vektorler_{model}.json"
        ).open("w", encoding="utf-8") as dosya:

            json.dump(bilgi, dosya)

    return kimlikler


def betigi_calistir(klasor, dsn, uygula=False):

    env = os.environ.copy()
    env["POSTGRES_DSN"] = dsn
    env["PYTHONIOENCODING"] = "utf-8"

    komut = [
        sys.executable,
        "-m",
        "veritabani.veri_yukle",
        "--veri",
        str(klasor)
    ]

    if uygula:
        komut.append("--uygula")

    return subprocess.run(
        komut,
        env=env,
        capture_output=True,
        encoding="utf-8"
    )


def main():

    dsn = make_conninfo(
        host="127.0.0.1",
        port=5433,
        dbname="vtys",
        user=ortam("POSTGRES_USER", "postgres"),
        password=ortam("POSTGRES_PASSWORD", ""),
        connect_timeout=5
    )

    test_db = "vtys_test_" + uuid.uuid4().hex[:8]

    with psycopg.connect(
        dsn,
        autocommit=True
    ) as yonetim:

        yonetim.execute(
            sql.SQL("CREATE DATABASE {}").format(
                sql.Identifier(test_db)
            )
        )

        try:

            test_dsn = make_conninfo(
                dsn,
                dbname=test_db
            )

            with psycopg.connect(
                test_dsn,
                autocommit=True
            ) as con:

                con.execute("CREATE EXTENSION vector")

                for dosya in [
                    "002_tablolar.sql",
                    "003_kisitlar.sql"
                ]:

                    betik = subprocess.check_output(
                        [
                            "git",
                            "show",
                            "nehir/erd:veritabani/pgvector/" + dosya
                        ],
                        encoding="utf-8"
                    )

                    con.execute(betik)

            depo = PgvectorDeposu(test_dsn)

            with tempfile.TemporaryDirectory() as gecici:

                klasor = Path(gecici)

                kimlikler = dosyalari_olustur(
                    klasor
                )

                print("BASARILI: Yapay dosyalar olusturuldu")

                sonuc = betigi_calistir(
                    klasor,
                    test_dsn
                )

                assert sonuc.returncode == 0, sonuc.stderr

                print("BASARILI: Dosya kontrolleri")

                assert depo.say(True) == 0

                with depo._baglan() as con:

                    with con.cursor() as cur:

                        cur.execute("""
                            SELECT COUNT(*) AS sayi
                            FROM model
                        """)

                        assert cur.fetchone()["sayi"] == 0

                print("BASARILI: Uygula olmadan veri yazilmadi")

                hatali = kimlikler.copy()
                hatali.loc[1, "sira"] = 5

                kimlik_yolu = (
                    klasor / "vektorler" / "kimlikler.csv"
                )

                hatali.to_csv(
                    kimlik_yolu,
                    index=False
                )

                sonuc = betigi_calistir(
                    klasor,
                    test_dsn
                )

                assert sonuc.returncode != 0
                assert "Vektor siralamasi hatali" in sonuc.stderr

                print("BASARILI: Hatali vektor sirasi reddedildi")

                kimlikler.to_csv(
                    kimlik_yolu,
                    index=False
                )

                sonuc = betigi_calistir(
                    klasor,
                    test_dsn,
                    uygula=True
                )

                assert sonuc.returncode == 0, sonuc.stderr

                print("BASARILI: Otomatik veri yukleme")

                assert depo.say() == 2
                assert depo.say(True) == 3

                print("BASARILI: Goruntu sayilari")

                with depo._baglan() as con:

                    with con.cursor() as cur:

                        cur.execute("""
                            SELECT COUNT(*) AS sayi
                            FROM model
                        """)

                        assert cur.fetchone()["sayi"] == 2

                        cur.execute("""
                            SELECT COUNT(*) AS sayi
                            FROM goruntu_vektoru
                        """)

                        assert cur.fetchone()["sayi"] == 6

                print("BASARILI: Model ve vektor sayilari")

                q = np.zeros(
                    512,
                    dtype=np.float32
                )

                q[0] = 1

                clip_sonuc = depo.ara(
                    q,
                    "clip",
                    1,
                    Filtre()
                )

                bio_sonuc = depo.ara(
                    q,
                    "biomedclip",
                    1,
                    Filtre()
                )

                assert clip_sonuc[0].goruntu_id == "G1"
                assert bio_sonuc[0].goruntu_id == "G2"

                print("BASARILI: Goruntu ve vektor eslesmesi")

                sonuc = betigi_calistir(
                    klasor,
                    test_dsn,
                    uygula=True
                )

                assert sonuc.returncode == 0, sonuc.stderr
                assert depo.say(True) == 3

                with depo._baglan() as con:

                    with con.cursor() as cur:

                        cur.execute("""
                            SELECT COUNT(*) AS sayi
                            FROM goruntu_vektoru
                        """)

                        assert cur.fetchone()["sayi"] == 6

                print("BASARILI: Tekrar yukleme")

            print("\nTUM YUKLEME TESTLERI BASARILI")

        finally:

            yonetim.execute(
                sql.SQL("DROP DATABASE {}").format(
                    sql.Identifier(test_db)
                )
            )

            print("Gecici test veritabani silindi.")


if __name__ == "__main__":
    main()
