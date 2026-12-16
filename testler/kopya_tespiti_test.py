
import uuid

from pathlib import Path

import numpy as np
import psycopg

from psycopg import sql
from psycopg.conninfo import make_conninfo
from pgvector.psycopg import register_vector

from veritabani.pgvector_depo import PgvectorDeposu

from veritabani.kopya_tespiti import (
    olasi_kopyalar,
    olasi_kopya_ornek,
    uzaklik_matrisi,
    kopya_sorgu_plani
)

from testler.pgvector_indeks_test import (
    ortam,
    sql_oku,
    vektor_uret,
    kayitlari_olustur
)


class IndeksTestDeposu(PgvectorDeposu):

    def _arama_ayarlarini_uygula(
        self,
        cursor
    ):

        super()._arama_ayarlarini_uygula(
            cursor
        )

        for ad in (
            "enable_seqscan",
            "enable_bitmapscan",
            "enable_sort"
        ):

            cursor.execute(
                "SELECT set_config(%s, 'off', TRUE)",
                (ad,)
            )


def reddedilmeli(
    fonksiyon,
    mesaj
):

    try:

        fonksiyon()

    except ValueError:

        print("BASARILI:", mesaj)

    else:

        raise AssertionError(mesaj)


def ciftler(sonuclar):

    return {
        frozenset((
            s["goruntu_id_1"],
            s["goruntu_id_2"]
        ))
        for s in sonuclar
    }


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

    indeks_sql = Path(
        "veritabani/pgvector/010_vektor_indeksleri.sql"
    ).read_text(
        encoding="utf-8-sig"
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

                con.execute(indeks_sql)

                rng = np.random.default_rng(
                    42
                )

                clip = vektor_uret(
                    rng,
                    1000
                )

                bio = vektor_uret(
                    rng,
                    1000
                )

                e0, e1, e2, e3, e4 = np.eye(
                    512,
                    dtype=np.float32
                )[:5]

                clip[:6] = np.stack([
                    e0,
                    e0,
                    0.999 * e0
                    + np.sqrt(
                        1 - 0.999 ** 2
                    ) * e1,
                    e2,
                    e2,
                    e3
                ])

                bio[:6] = np.stack([
                    e0,
                    e1,
                    e2,
                    e3,
                    e4,
                    e1
                ])

                kayitlar = list(
                    kayitlari_olustur(
                        clip,
                        bio
                    )
                )

                kayitlar[1]["kopya_mi"] = True

                kayitlar[1]["kopya_asil_id"] = (
                    kayitlar[0]["goruntu_id"]
                )

                g0, g1, g2, g3, g4, g5 = [
                    k["goruntu_id"]
                    for k in kayitlar[:6]
                ]

                depo = PgvectorDeposu(
                    test_dsn,
                    exact_search=True
                )

                assert depo.toplu_yukle(
                    kayitlar
                ) == 1000

                con.execute(
                    "VACUUM ANALYZE"
                )

                print(
                    "BASARILI: Test ortami hazirlandi"
                )

                yeni_beklenen = {
                    frozenset((g0, g2)),
                    frozenset((g1, g2)),
                    frozenset((g3, g4))
                }

                sonuclar = olasi_kopyalar(
                    depo,
                    model="clip",
                    esik=0.99
                )

                assert ciftler(
                    sonuclar
                ) == yeni_beklenen

                print(
                    "BASARILI: Yeni kopya adaylari bulundu"
                )

                assert len(sonuclar) == 3

                assert all(
                    s["goruntu_id_1"]
                    != s["goruntu_id_2"]
                    for s in sonuclar
                )

                assert len(
                    ciftler(sonuclar)
                ) == len(sonuclar)

                print(
                    "BASARILI: Kendisi ve tekrarlanan ciftler haric tutuldu"
                )

                assert all(
                    s["benzerlik"] >= 0.99
                    and s["bilinen_kopya"] is False
                    for s in sonuclar
                )

                print(
                    "BASARILI: Benzerlik esigi kontrolu"
                )

                tum_kopyalar = olasi_kopyalar(
                    depo,
                    model="clip",
                    esik=0.99,
                    bilinenleri_dahil=True
                )

                assert ciftler(
                    tum_kopyalar
                ) == yeni_beklenen | {
                    frozenset((g0, g1))
                }

                bilinen = [
                    s
                    for s in tum_kopyalar
                    if s["bilinen_kopya"]
                ]

                assert ciftler(
                    bilinen
                ) == {
                    frozenset((g0, g1))
                }

                print(
                    "BASARILI: Bilinen kopyalar ayri belirlendi"
                )

                yuksek_esik = olasi_kopyalar(
                    depo,
                    model="clip",
                    esik=0.9999
                )

                assert ciftler(
                    yuksek_esik
                ) == {
                    frozenset((g3, g4))
                }

                print(
                    "BASARILI: Degisen benzerlik esigi"
                )

                bio_kopyalar = olasi_kopyalar(
                    depo,
                    model="biomedclip",
                    esik=0.99
                )

                assert ciftler(
                    bio_kopyalar
                ) == {
                    frozenset((g1, g5))
                }

                print(
                    "BASARILI: BiomedCLIP model secimi"
                )

                ortak = depo.olasi_kopyalar()

                ortak_beklenen = {
                    frozenset((g0, g2)),
                    frozenset((g3, g4))
                }

                assert {
                    frozenset((s["goruntu_a"], s["goruntu_b"]))
                    for s in ortak
                } == ortak_beklenen

                assert len(ortak) == 2

                print("BASARILI: Ortak kopya adaylari")

                lezyonlar = {
                    k["goruntu_id"]: k["lezyon_id"]
                    for k in kayitlar
                }

                for s in ortak:

                    assert set(s) == {
                        "goruntu_a",
                        "goruntu_b",
                        "benzerlik",
                        "ayni_lezyon"
                    }

                    assert s["goruntu_a"] < s["goruntu_b"]

                    assert s["benzerlik"] >= 0.99

                    assert s["ayni_lezyon"] == (
                        lezyonlar[s["goruntu_a"]]
                        == lezyonlar[s["goruntu_b"]]
                    )

                    assert g1 not in (
                        s["goruntu_a"],
                        s["goruntu_b"]
                    )

                print("BASARILI: Ortak sonuc bicimi ve ayni lezyon bilgisi")
                print("BASARILI: Isaretli kopyalar tamamen haric tutuldu")

                assert depo.olasi_kopyalar(
                    model="biomedclip"
                ) == []

                print("BASARILI: Ortak BiomedCLIP kopya filtresi")

                yuksek = depo.olasi_kopyalar(
                    esik=0.9999
                )

                assert {
                    frozenset((s["goruntu_a"], s["goruntu_b"]))
                    for s in yuksek
                } == {frozenset((g3, g4))}

                print("BASARILI: Ortak benzerlik esigi")

                reddedilmeli(
                    lambda: depo.olasi_kopyalar(esik=1.5),
                    "Ortak metotta gecersiz esik reddedildi"
                )

                reddedilmeli(
                    lambda: depo.olasi_kopyalar(komsu_sayisi=0),
                    "Ortak metotta gecersiz komsu sayisi reddedildi"
                )

                from veritabani.pgvector_guvenli_depo import (
                    GuvenliPgvectorDeposu
                )

                guvenli = GuvenliPgvectorDeposu(
                    test_dsn,
                    exact_search=True
                )

                assert guvenli.olasi_kopyalar() == ortak

                print("BASARILI: Guvenli depo ortak kopya metodu")

                tum = {
                    k["goruntu_id"]
                    for k in kayitlar
                }

                assert depo.kimlikler() == tum
                assert depo.goruntu_kimlikleri() == tum

                assert depo.kimlikler(
                    kopyalar_dahil=False
                ) == tum - {g1}

                assert depo.goruntu_kimlikleri(
                    kopyalar_dahil=False
                ) == tum - {g1}

                assert depo.say() == 999
                assert depo.say(True) == 1000

                print("BASARILI: Kimlik ve sayim uyumu")
                print("ORTAK DEPO TESTLERI BASARILI")

                ornek1 = olasi_kopya_ornek(
                    depo,
                    ornek_sayisi=100,
                    tohum=42
                )

                ornek2 = olasi_kopya_ornek(
                    depo,
                    ornek_sayisi=100,
                    tohum=42
                )

                assert ornek1 == ornek2

                assert ciftler(
                    ornek1
                ).issubset(
                    yeni_beklenen
                )

                print(
                    "BASARILI: Sabit tohumlu ornekleme"
                )

                tam_ornek = olasi_kopya_ornek(
                    depo,
                    ornek_sayisi=1000
                )

                assert ciftler(
                    tam_ornek
                ) == yeni_beklenen

                print(
                    "BASARILI: Tam arsiv ve ornekleme uyumu"
                )

                kimlikler = [
                    g0, g1, g2,
                    g3, g4, g5
                ]

                matris = uzaklik_matrisi(
                    depo,
                    kimlikler,
                    model="clip"
                )

                assert matris.shape == (
                    6, 6
                )

                assert np.allclose(
                    matris,
                    matris.T,
                    atol=1e-6
                )

                assert np.allclose(
                    np.diag(matris),
                    0,
                    atol=1e-6
                )

                print(
                    "BASARILI: Matris boyutu ve simetri"
                )

                assert np.isclose(
                    matris[0, 1],
                    0,
                    atol=1e-6
                )

                assert np.isclose(
                    matris[0, 2],
                    0.001,
                    atol=1e-6
                )

                assert np.isclose(
                    matris[0, 3],
                    1,
                    atol=1e-6
                )

                print(
                    "BASARILI: Bilinen kosinus uzakliklari"
                )

                v = clip[:6].astype(
                    np.float64
                )

                v = v / np.linalg.norm(
                    v,
                    axis=1,
                    keepdims=True
                )

                beklenen_matris = (
                    1 - v @ v.T
                )

                assert np.allclose(
                    matris,
                    beklenen_matris,
                    atol=1e-6
                )

                print(
                    "BASARILI: Matris NumPy ile dogrulandi"
                )

                bio_matris = uzaklik_matrisi(
                    depo,
                    kimlikler,
                    model="biomedclip"
                )

                assert np.isclose(
                    bio_matris[1, 5],
                    0,
                    atol=1e-6
                )

                assert np.isclose(
                    bio_matris[0, 1],
                    1,
                    atol=1e-6
                )

                print(
                    "BASARILI: BiomedCLIP uzaklik matrisi"
                )

                ters = uzaklik_matrisi(
                    depo,
                    kimlikler[::-1]
                )

                assert np.allclose(
                    ters,
                    matris[::-1, ::-1]
                )

                print(
                    "BASARILI: Goruntu kimligi sirasi korundu"
                )

                reddedilmeli(
                    lambda: olasi_kopyalar(
                        depo,
                        esik=1.5
                    ),
                    "Gecersiz esik reddedildi"
                )

                reddedilmeli(
                    lambda: olasi_kopyalar(
                        depo,
                        komsu_sayisi=0
                    ),
                    "Gecersiz komsu sayisi reddedildi"
                )

                reddedilmeli(
                    lambda: olasi_kopya_ornek(
                        depo,
                        ornek_sayisi=0
                    ),
                    "Gecersiz ornek sayisi reddedildi"
                )

                reddedilmeli(
                    lambda: uzaklik_matrisi(
                        depo,
                        []
                    ),
                    "Bos matris istegi reddedildi"
                )

                reddedilmeli(
                    lambda: uzaklik_matrisi(
                        depo,
                        [g0, g0]
                    ),
                    "Tekrarlanan matris kimligi reddedildi"
                )

                reddedilmeli(
                    lambda: uzaklik_matrisi(
                        depo,
                        [
                            g0,
                            "olmayan_goruntu"
                        ]
                    ),
                    "Eksik goruntu reddedildi"
                )

                reddedilmeli(
                    lambda: uzaklik_matrisi(
                        depo,
                        [
                            g0
                        ],
                        model="gecersiz_model"
                    ),
                    "Gecersiz model reddedildi"
                )

                reddedilmeli(
                    lambda: uzaklik_matrisi(
                        depo,
                        [
                            str(i)
                            for i in range(201)
                        ]
                    ),
                    "Matris boyutu siniri kontrolu"
                )

                indeks_adi = con.execute("""
                    SELECT public.vektor_indeksi_olustur(
                        'clip',
                        'hnsw',
                        16,
                        64,
                        4
                    )
                """).fetchone()[0]

                try:

                    indeksli_depo = PgvectorDeposu(
                        test_dsn,
                        ef_search=100,
                        iterative_scan=True
                    )

                    plan = kopya_sorgu_plani(
                        indeksli_depo,
                        model="clip",
                        ornek_sayisi=20,
                        esik=0.99
                    )

                    if indeks_adi not in plan:

                        print(
                            "BILGI: Dogal planda "
                            "HNSW secilmedi."
                        )

                        indeksli_depo = IndeksTestDeposu(
                            test_dsn,
                            ef_search=100,
                            iterative_scan=True
                        )

                        plan = kopya_sorgu_plani(
                            indeksli_depo,
                            model="clip",
                            ornek_sayisi=20,
                            esik=0.99
                        )

                    print(
                        "\nKopya sorgu plani:"
                    )

                    print(plan)

                    if indeks_adi in plan:

                        print(
                            "BASARILI: LATERAL JOIN "
                            "HNSW indeksini kullandi"
                        )

                    else:

                        print(
                            "UYARI: HNSW kullanimi "
                            "dogrulanamadi"
                        )

                    indeksli_sonuclar = (
                        olasi_kopyalar(
                            indeksli_depo,
                            model="clip",
                            esik=0.99
                        )
                    )

                    bulunan = ciftler(
                        indeksli_sonuclar
                    )

                    assert bulunan.issubset(
                        yeni_beklenen
                    )

                    recall = len(
                        bulunan & yeni_beklenen
                    ) / len(yeni_beklenen)

                    print(
                        f"Kopya adayi Recall: {recall:.2f}"
                    )

                    print(
                        "BASARILI: Indeksli kopya "
                        "adaylarinin dogrulugu"
                    )

                finally:

                    con.execute("""
                        SELECT public.vektor_indeksi_sil(
                            'clip',
                            'hnsw'
                        )
                    """)

                assert depo.say() == 999
                assert depo.say(True) == 1000

                assert con.execute("""
                    SELECT COUNT(*)
                    FROM goruntu_vektoru
                """).fetchone()[0] == 2000

                assert con.execute("""
                    SELECT COUNT(*)
                    FROM goruntu
                    WHERE kopya_mi = TRUE
                """).fetchone()[0] == 1

                print(
                    "BASARILI: Veriler ve kopya "
                    "isaretleri degistirilmedi"
                )

                print(
                    "\nTUM ZORUNLU KOPYA VE "
                    "MATRIS TESTLERI BASARILI"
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
