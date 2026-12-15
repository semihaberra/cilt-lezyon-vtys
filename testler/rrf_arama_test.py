
import uuid
import math

import numpy as np
import psycopg

from psycopg import sql
from psycopg.conninfo import make_conninfo
from pgvector.psycopg import register_vector

from veritabani.depo import Filtre
from veritabani.pgvector_depo import PgvectorDeposu

from veritabani.rrf_arama import (
    rrf_ara,
    rrf_birlestir
)

from testler.pgvector_indeks_test import (
    ortam,
    sql_oku,
    kayitlari_olustur
)


def reddedilmeli(fonksiyon, mesaj):

    try:
        fonksiyon()

    except ValueError:
        print("BASARILI:", mesaj)

    else:
        raise AssertionError(mesaj)


def vektor_olustur(benzerlik):

    v = np.zeros(
        512,
        dtype=np.float32
    )

    v[0] = benzerlik

    v[1] = np.sqrt(
        1 - benzerlik ** 2
    )

    return v


def kimlikler(sonuclar):

    return [
        s.sonuc.goruntu_id
        for s in sonuclar
    ]


def main():

    dsn = make_conninfo(
        host="127.0.0.1",
        port=5433,
        dbname="vtys",
        user=ortam(
            "POSTGRES_USER",
            "postgres"
        ),
        password=ortam(
            "POSTGRES_PASSWORD",
            ""
        ),
        connect_timeout=5
    )

    test_db = (
        "vtys_test_"
        + uuid.uuid4().hex[:8]
    )

    with psycopg.connect(
        dsn,
        autocommit=True
    ) as yonetim:

        yonetim.execute(
            sql.SQL(
                "CREATE DATABASE {}"
            ).format(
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

                con.execute(
                    "CREATE EXTENSION vector"
                )

                register_vector(con)

                con.execute(
                    sql_oku("002_tablolar.sql")
                )

                con.execute(
                    sql_oku("003_kisitlar.sql")
                )

                con.execute("""
                    INSERT INTO model (
                        model_id,
                        ad,
                        surum,
                        vektor_boyutu
                    )
                    VALUES
                        (11, 'clip', 'test', 512),
                        (22, 'biomedclip', 'test', 512)
                """)

                clip = np.stack([
                    vektor_olustur(0.95),
                    vektor_olustur(0.90),
                    vektor_olustur(0.80),
                    vektor_olustur(0.70)
                ])

                biomedclip = np.stack([
                    vektor_olustur(0.80),
                    vektor_olustur(0.95),
                    vektor_olustur(0.90),
                    vektor_olustur(0.70)
                ])

                q = vektor_olustur(1.0)

                kayitlar = list(
                    kayitlari_olustur(
                        clip,
                        biomedclip
                    )
                )

                kayitlar[1]["lezyon_id"] = (
                    kayitlar[0]["lezyon_id"]
                )

                a, b, c, d = [
                    kayit["goruntu_id"]
                    for kayit in kayitlar
                ]

                depo = PgvectorDeposu(
                    test_dsn,
                    exact_search=True
                )

                assert depo.toplu_yukle(
                    kayitlar
                ) == 4

                print(
                    "BASARILI: Test ortami hazirlandi"
                )

                filtre = Filtre()

                clip_sonuclari = depo.ara(
                    q,
                    "clip",
                    10,
                    filtre
                )

                biomedclip_sonuclari = depo.ara(
                    q,
                    "biomedclip",
                    10,
                    filtre
                )

                assert [
                    s.goruntu_id
                    for s in clip_sonuclari
                ] == [a, b, c, d]

                assert [
                    s.goruntu_id
                    for s in biomedclip_sonuclari
                ] == [b, c, a, d]

                print(
                    "BASARILI: Iki modelin ayri arama siralari"
                )

                sonuclar = rrf_birlestir(
                    clip_sonuclari,
                    biomedclip_sonuclari,
                    k=4
                )

                assert kimlikler(
                    sonuclar
                ) == [b, a, c, d]

                print(
                    "BASARILI: RRF birlesik siralama"
                )

                ilk = sonuclar[0]

                beklenen_skor = (
                    1 / 62
                    + 1 / 61
                )

                assert math.isclose(
                    ilk.rrf_skoru,
                    beklenen_skor,
                    rel_tol=1e-9
                )

                assert ilk.clip_sirasi == 2

                assert ilk.biomedclip_sirasi == 1

                print(
                    "BASARILI: RRF matematiksel skor kontrolu"
                )

                assert np.isclose(
                    ilk.clip_benzerlik,
                    0.90
                )

                assert np.isclose(
                    ilk.biomedclip_benzerlik,
                    0.95
                )

                assert np.isclose(
                    ilk.sonuc.benzerlik,
                    0.90
                )

                print(
                    "BASARILI: Model benzerlik skorlari korundu"
                )

                otomatik = rrf_ara(
                    depo,
                    q,
                    q,
                    4,
                    filtre
                )

                assert kimlikler(
                    otomatik
                ) == [b, a, c, d]

                print(
                    "BASARILI: PostgreSQL uzerinden RRF aramasi"
                )

                ilk_iki = rrf_ara(
                    depo,
                    q,
                    q,
                    2,
                    filtre
                )

                assert kimlikler(
                    ilk_iki
                ) == [b, a]

                print(
                    "BASARILI: Sonuc sayisi siniri"
                )

                gruplu = rrf_ara(
                    depo,
                    q,
                    q,
                    4,
                    filtre,
                    gruplu=True
                )

                assert kimlikler(
                    gruplu
                ) == [b, c, d]

                assert len({
                    s.sonuc.lezyon_id
                    for s in gruplu
                }) == 3

                print(
                    "BASARILI: Lezyon bazinda gruplu RRF"
                )

                esikli = rrf_ara(
                    depo,
                    q,
                    q,
                    4,
                    Filtre(
                        min_benzerlik=0.92
                    )
                )

                assert kimlikler(
                    esikli
                ) == [a, b]

                assert esikli[0].clip_sirasi == 1

                assert esikli[0].biomedclip_sirasi is None

                assert esikli[0].biomedclip_benzerlik is None

                assert esikli[1].clip_sirasi is None

                assert esikli[1].biomedclip_sirasi == 1

                print(
                    "BASARILI: Tek modelde bulunan adaylar ve esik filtresi"
                )

                haric = rrf_ara(
                    depo,
                    q,
                    q,
                    4,
                    Filtre(
                        haric_lezyon=(
                            kayitlar[0]["lezyon_id"]
                        )
                    )
                )

                assert set(
                    kimlikler(haric)
                ) == {c, d}

                print(
                    "BASARILI: Lezyon haric tutma filtresi"
                )

                bos = rrf_ara(
                    depo,
                    q,
                    q,
                    4,
                    Filtre(
                        yas_min=110
                    )
                )

                assert bos == []

                print(
                    "BASARILI: Sonucsuz RRF aramasi"
                )

                tek_model = rrf_birlestir(
                    clip_sonuclari,
                    [],
                    k=4
                )

                assert kimlikler(
                    tek_model
                ) == [a, b, c, d]

                print(
                    "BASARILI: Tek modelin bos liste dondurmesi"
                )

                farkli_sabit = rrf_birlestir(
                    clip_sonuclari,
                    biomedclip_sonuclari,
                    k=4,
                    rrf_k=10
                )

                assert math.isclose(
                    farkli_sabit[0].rrf_skoru,
                    1 / 11 + 1 / 12,
                    rel_tol=1e-9
                )

                print(
                    "BASARILI: RRF sabiti degistirilebiliyor"
                )

                reddedilmeli(
                    lambda: rrf_birlestir(
                        clip_sonuclari,
                        biomedclip_sonuclari,
                        k=0
                    ),
                    "Gecersiz sonuc sayisi reddedildi"
                )

                reddedilmeli(
                    lambda: rrf_birlestir(
                        clip_sonuclari,
                        biomedclip_sonuclari,
                        rrf_k=0
                    ),
                    "Gecersiz RRF sabiti reddedildi"
                )

                reddedilmeli(
                    lambda: rrf_birlestir(
                        clip_sonuclari,
                        biomedclip_sonuclari,
                        gruplu=1
                    ),
                    "Gecersiz gruplama ayari reddedildi"
                )

                reddedilmeli(
                    lambda: rrf_ara(
                        depo,
                        q,
                        q,
                        10,
                        filtre,
                        aday_sayisi=5
                    ),
                    "Gecersiz aday sayisi reddedildi"
                )

                reddedilmeli(
                    lambda: rrf_birlestir(
                        [
                            clip_sonuclari[0],
                            clip_sonuclari[0]
                        ],
                        biomedclip_sonuclari
                    ),
                    "Tekrarlanan aday reddedildi"
                )

                assert depo.say() == 4

                print(
                    "BASARILI: Aramalar veri kaybina yol acmadi"
                )

                print(
                    "\nTUM RRF ARAMA TESTLERI BASARILI"
                )

        finally:

            yonetim.execute(
                sql.SQL(
                    "DROP DATABASE {}"
                ).format(
                    sql.Identifier(test_db)
                )
            )

            print(
                "Gecici test veritabani silindi."
            )


if __name__ == "__main__":
    main()
