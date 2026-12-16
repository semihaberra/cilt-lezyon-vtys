
import uuid

from pathlib import Path
from unittest.mock import patch

import numpy as np
import psycopg

from psycopg import sql
from psycopg.conninfo import make_conninfo

from veritabani.depo import Filtre
from veritabani.pgvector_depo import PgvectorDeposu

from veritabani.pgvector_guvenli_depo import (
    GuvenliPgvectorDeposu
)

from veritabani.hata_yonetimi import (
    VeritabaniHatasi,
    hata_kaydet
)

from testler.pgvector_indeks_test import (
    ortam,
    sql_oku,
    kayitlari_olustur
)


def hata_bekle(
    fonksiyon,
    kod,
    deneme_sayisi
):

    try:

        fonksiyon()

    except VeritabaniHatasi as hata:

        assert hata.hata_kodu == kod

        assert (
            hata.deneme_sayisi
            == deneme_sayisi
        )

        return hata

    raise AssertionError(
        "Beklenen hata olusmadi."
    )


def yetki_hatasi_bekle(
    dsn,
    sorgu,
    mesaj
):

    try:

        with psycopg.connect(dsn) as con:

            con.execute(sorgu)

    except psycopg.errors.InsufficientPrivilege:

        print("BASARILI:", mesaj)

    else:

        raise AssertionError(mesaj)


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

    ek = uuid.uuid4().hex[:8]

    test_db = "vtys_test_" + ek

    test_rol = "vtys_hata_yazici_" + ek

    yetki_sql = Path(
        "veritabani/pgvector/011_hata_kayit_yetkileri.sql"
    ).read_text(
        encoding="utf-8-sig"
    )

    yetki_sql = yetki_sql.replace(
        "vtys_hata_yazici",
        test_rol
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

            hata_dsn = make_conninfo(
                test_dsn,
                options=f"-c role={test_rol}"
            )

            with psycopg.connect(
                test_dsn,
                autocommit=True
            ) as con:

                con.execute(
                    "CREATE EXTENSION vector"
                )

                con.execute(
                    sql_oku("002_tablolar.sql")
                )

                con.execute(
                    sql_oku("003_kisitlar.sql")
                )

                con.execute(yetki_sql)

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

                hekim_id = con.execute("""
                    INSERT INTO kullanici (
                        ad_soyad,
                        eposta,
                        sifre_ozeti,
                        rol,
                        aktif_mi,
                        olusturma_zamani
                    )
                    VALUES (
                        'Test Hekim',
                        'test@test.local',
                        'test',
                        'hekim',
                        TRUE,
                        NOW()
                    )
                    RETURNING kullanici_id
                """).fetchone()[0]

                e0, e1, e2 = np.eye(
                    512,
                    dtype=np.float32
                )[:3]

                clip = np.stack([
                    e0, e1, e2
                ])

                bio = np.stack([
                    e2, e0, e1
                ])

                kayitlar = list(
                    kayitlari_olustur(
                        clip,
                        bio
                    )
                )

                gid = kayitlar[0][
                    "goruntu_id"
                ]

                normal_depo = PgvectorDeposu(
                    test_dsn,
                    exact_search=True
                )

                assert normal_depo.toplu_yukle(
                    kayitlar
                ) == 3

                beklemeler = []

                depo = GuvenliPgvectorDeposu(
                    test_dsn,
                    kullanici_id=hekim_id,
                    hata_dsn=hata_dsn,
                    bekle=beklemeler.append,
                    exact_search=True
                )

                def hata_sayisi():

                    return con.execute("""
                        SELECT COUNT(*)
                        FROM hata_kaydi
                    """).fetchone()[0]

                print(
                    "BASARILI: Test ortami hazirlandi"
                )

                with psycopg.connect(
                    hata_dsn
                ) as hata_con:

                    assert hata_con.execute("""
                        SELECT current_user
                    """).fetchone()[0] == test_rol

                print(
                    "BASARILI: Sinirli hata kayit rolu"
                )

                assert hata_kaydet(
                    islem_adi="yetki_testi",
                    hata_kodu="23505",
                    mesaj="Test hata kaydi.",
                    kullanici_id=hekim_id,
                    dsn=hata_dsn
                )

                assert hata_sayisi() == 1

                print(
                    "BASARILI: Sinirli rol hata kaydi yazabiliyor"
                )

                yetki_hatasi_bekle(
                    hata_dsn,
                    "SELECT * FROM hata_kaydi",
                    "Hata kayitlarini okuma engellendi"
                )

                yetki_hatasi_bekle(
                    hata_dsn,
                    "UPDATE hata_kaydi SET mesaj = 'test'",
                    "Hata kayitlarini guncelleme engellendi"
                )

                yetki_hatasi_bekle(
                    hata_dsn,
                    "DELETE FROM hata_kaydi",
                    "Hata kayitlarini silme engellendi"
                )

                yetki_hatasi_bekle(
                    hata_dsn,
                    "SELECT * FROM kullanici",
                    "Kullanici bilgilerini okuma engellendi"
                )

                yetki_hatasi_bekle(
                    hata_dsn,
                    "SELECT * FROM goruntu_vektoru",
                    "Klinik vektorleri okuma engellendi"
                )

                assert depo.say() == 3

                assert depo.kimlikler() == (
                    normal_depo.kimlikler()
                )

                assert depo.goruntu_kimlikleri() == (
                    normal_depo.goruntu_kimlikleri()
                )

                assert np.allclose(
                    depo.vektor_oku(gid, "clip"),
                    e0
                )

                assert depo.kaynak_goruntu_oku(
                    gid,
                    "clip"
                )["goruntu_id"] == gid

                assert depo.secenekler(
                    "teshis_kod",
                    "teshis"
                ) == normal_depo.secenekler(
                    "teshis_kod",
                    "teshis"
                )

                print(
                    "BASARILI: Guvenli okuma islemleri"
                )

                filtre = Filtre()

                assert depo.ara(
                    e0,
                    "clip",
                    3,
                    filtre
                ) == normal_depo.ara(
                    e0,
                    "clip",
                    3,
                    filtre
                )

                assert depo.gruplu_ara(
                    e0,
                    "clip",
                    3,
                    filtre
                ) == normal_depo.gruplu_ara(
                    e0,
                    "clip",
                    3,
                    filtre
                )

                print(
                    "BASARILI: Guvenli normal ve gruplu arama"
                )

                asil_baglan = depo._baglan

                denemeler = []

                def gecici_hata():

                    denemeler.append(1)

                    if len(denemeler) < 3:

                        raise psycopg.OperationalError(
                            "Test baglanti kesintisi"
                        )

                    return asil_baglan()

                onceki = hata_sayisi()

                with patch.object(
                    depo,
                    "_baglan",
                    side_effect=gecici_hata
                ):

                    assert depo.say() == 3

                assert len(denemeler) == 3

                assert beklemeler == [1, 2]

                assert (
                    hata_sayisi()
                    == onceki + 2
                )

                print(
                    "BASARILI: Okuma islemi ucuncu denemede basarili"
                )

                beklemeler.clear()

                onceki = hata_sayisi()

                with patch.object(
                    depo,
                    "_baglan",
                    side_effect=psycopg.OperationalError(
                        "Test baglanti kesintisi"
                    )
                ) as baglan:

                    hata = hata_bekle(
                        lambda: depo.ara(
                            e0,
                            "clip",
                            3,
                            filtre
                        ),
                        "08000",
                        3
                    )

                    assert baglan.call_count == 3

                assert hata.kaydedildi

                assert beklemeler == [1, 2]

                assert (
                    hata_sayisi()
                    == onceki + 3
                )

                print(
                    "BASARILI: Arama islemi en fazla uc kez denendi"
                )

                beklemeler.clear()

                onceki = hata_sayisi()

                with patch.object(
                    depo,
                    "_baglan",
                    side_effect=psycopg.OperationalError(
                        "Test baglanti kesintisi"
                    )
                ) as baglan:

                    hata = hata_bekle(
                        lambda: depo.guncelle(
                            gid,
                            vektorler={
                                "clip": e1
                            }
                        ),
                        "08000",
                        1
                    )

                    assert baglan.call_count == 1

                assert hata.kaydedildi

                assert beklemeler == []

                assert (
                    hata_sayisi()
                    == onceki + 1
                )

                assert np.allclose(
                    depo.vektor_oku(gid, "clip"),
                    e0
                )

                print(
                    "BASARILI: Yazma islemi otomatik tekrar edilmedi"
                )

                assert depo.guncelle(
                    gid,
                    vektorler={
                        "clip": e1
                    }
                )

                assert np.allclose(
                    depo.vektor_oku(gid, "clip"),
                    e1
                )

                assert depo.sil(
                    gid,
                    "clip"
                )

                assert depo.vektor_oku(
                    gid,
                    "clip"
                ) is None

                assert depo.guncelle(
                    gid,
                    vektorler={
                        "clip": e0
                    }
                )

                print(
                    "BASARILI: Guvenli guncelleme silme ve yeniden ekleme"
                )

                assert depo.toplu_yukle(
                    kayitlar
                ) == 3

                print(
                    "BASARILI: Guvenli toplu yukleme"
                )

                onceki = hata_sayisi()

                def gecersiz_sql():

                    with psycopg.connect(
                        test_dsn
                    ) as baglanti:

                        baglanti.execute("""
                            INSERT INTO model (
                                model_id,
                                ad,
                                surum,
                                vektor_boyutu
                            )
                            VALUES (
                                11,
                                'clip',
                                'test',
                                512
                            )
                        """)

                hata = hata_bekle(
                    lambda: depo.guvenli_islem(
                        gecersiz_sql,
                        "model_ekleme"
                    ),
                    "23505",
                    1
                )

                assert hata.kaydedildi

                assert (
                    hata_sayisi()
                    == onceki + 1
                )

                print(
                    "BASARILI: Gercek SQL hatasi sinirli rolle kaydedildi"
                )

                kayit = con.execute("""
                    SELECT
                        islem_adi,
                        hata_kodu,
                        kullanici_id
                    FROM hata_kaydi
                    ORDER BY hata_id DESC
                    LIMIT 1
                """).fetchone()

                assert kayit == (
                    "model_ekleme",
                    "23505",
                    hekim_id
                )

                print(
                    "BASARILI: Islem kullanici ve SQLSTATE bilgileri"
                )

                assert depo.say() == 3

                assert con.execute("""
                    SELECT COUNT(*)
                    FROM goruntu_vektoru
                """).fetchone()[0] == 6

                print(
                    "BASARILI: Nihai veri butunlugu"
                )

                from veritabani.qdrant_hata_entegrasyonu import (
                    qdrant_hata_kaydet,
                    HATA_MESAJLARI
                )

                onceki = hata_sayisi()

                for kod, mesaj in HATA_MESAJLARI.items():

                    assert qdrant_hata_kaydet(
                        {
                            "islem_adi": "ara",
                            "kaynak_veritabani": "qdrant",
                            "hata_kodu": kod,
                            "mesaj": "GIZLI_TEST_BILGISI",
                            "kullanici_id": hekim_id
                        },
                        dsn=hata_dsn
                    )

                    kayit = con.execute("""
                        SELECT
                            islem_adi,
                            kaynak_veritabani,
                            hata_kodu,
                            mesaj,
                            kullanici_id
                        FROM hata_kaydi
                        ORDER BY hata_id DESC
                        LIMIT 1
                    """).fetchone()

                    assert kayit == (
                        "ara",
                        "qdrant",
                        kod,
                        mesaj,
                        hekim_id
                    )

                    print("BASARILI: Qdrant hata kaydi", kod)

                assert hata_sayisi() == onceki + 5

                print("BASARILI: Ham hata bilgisi kaydedilmedi")

                assert qdrant_hata_kaydet(
                    {
                        "islem_adi": "ara",
                        "kaynak_veritabani": "qdrant",
                        "hata_kodu": "QDRANT_BAGLANTI",
                        "mesaj": "Test",
                        "kullanici_id": None
                    },
                    dsn=hata_dsn
                )

                assert con.execute("""
                    SELECT kullanici_id
                    FROM hata_kaydi
                    ORDER BY hata_id DESC
                    LIMIT 1
                """).fetchone()[0] is None

                print("BASARILI: Oturumsuz Qdrant hata kaydi")

                assert qdrant_hata_kaydet(
                    {
                        "islem_adi": "ara",
                        "kaynak_veritabani": "qdrant",
                        "hata_kodu": "BILINMEYEN_KOD"
                    },
                    dsn=hata_dsn
                )

                assert con.execute("""
                    SELECT hata_kodu
                    FROM hata_kaydi
                    ORDER BY hata_id DESC
                    LIMIT 1
                """).fetchone()[0] == "QDRANT_BEKLENMEYEN"

                print("BASARILI: Bilinmeyen Qdrant hata kodu")

                import sys

                if "--qdrant" in sys.argv:

                    from qdrant_client.http.exceptions import (
                        UnexpectedResponse,
                        ResponseHandlingException
                    )

                    from veritabani.qdrant import hata as qh
                    from veritabani.qdrant.depo import QdrantDeposu

                    from veritabani.qdrant_hata_entegrasyonu import (
                        qdrant_hata_yazicisini_ayarla
                    )

                    class BozukIstemci:

                        def __init__(self, hata):
                            self.hata = hata
                            self.deneme = 0

                        def query_points(self, *args, **kwargs):
                            self.deneme += 1
                            raise self.hata

                    def qdrant_hatasi_bekle(istemci, kod):

                        q_depo = QdrantDeposu(
                            "test_koleksiyon",
                            istemci=istemci
                        )

                        try:
                            q_depo.ara(e0, "clip", 3, Filtre())

                        except qh.DepoHatasi as hata:
                            assert hata.kod == kod
                            assert hata.islem == "ara"

                        else:
                            raise AssertionError(
                                "Qdrant hatasi bekleniyordu."
                            )

                    oturum = {"kullanici_id": hekim_id}

                    qdrant_hata_yazicisini_ayarla(
                        lambda: oturum["kullanici_id"],
                        dsn=hata_dsn
                    )

                    try:

                        onceki = hata_sayisi()

                        istemci = BozukIstemci(
                            UnexpectedResponse(
                                401,
                                "Test",
                                b"GIZLI_TEST_BILGISI",
                                None
                            )
                        )

                        qdrant_hatasi_bekle(
                            istemci,
                            qh.YETKI
                        )

                        assert istemci.deneme == 1
                        assert hata_sayisi() == onceki + 1

                        kayit = con.execute("""
                            SELECT kaynak_veritabani,
                                   hata_kodu,
                                   mesaj,
                                   kullanici_id
                            FROM hata_kaydi
                            ORDER BY hata_id DESC
                            LIMIT 1
                        """).fetchone()

                        assert kayit == (
                            "qdrant",
                            qh.YETKI,
                            HATA_MESAJLARI[qh.YETKI],
                            hekim_id
                        )

                        print("BASARILI: Gercek Qdrant callback")

                        oturum["kullanici_id"] = None

                        istemci = BozukIstemci(
                            ResponseHandlingException(
                                "Test baglanti hatasi"
                            )
                        )

                        qdrant_hatasi_bekle(
                            istemci,
                            qh.BAGLANTI
                        )

                        assert istemci.deneme == 3
                        assert hata_sayisi() == onceki + 2

                        kayit = con.execute("""
                            SELECT hata_kodu, kullanici_id
                            FROM hata_kaydi
                            ORDER BY hata_id DESC
                            LIMIT 1
                        """).fetchone()

                        assert kayit == (qh.BAGLANTI, None)

                        print("BASARILI: Uc deneme sonrasi tek hata kaydi")
                        print("BASARILI: Guncel oturum kimligi")

                        with patch(
                            "veritabani.qdrant_hata_entegrasyonu.hata_kaydet",
                            return_value=False
                        ):

                            istemci = BozukIstemci(
                                UnexpectedResponse(
                                    404, "Test", b"", None
                                )
                            )

                            qdrant_hatasi_bekle(
                                istemci,
                                qh.KOLEKSIYON_YOK
                            )

                        assert hata_sayisi() == onceki + 2

                        print("BASARILI: Kayit basarisiz olsa da asil hata korundu")

                    finally:

                        qh.kayit_yazicisini_ayarla(
                            None,
                            lambda: None
                        )

                    print("GERCEK QDRANT CALLBACK TESTLERI BASARILI")

                print("QDRANT HATA ENTEGRASYON TESTLERI BASARILI")

                print(
                    "\nTUM HATA ENTEGRASYON TESTLERI BASARILI"
                )

        finally:

            yonetim.execute(
                sql.SQL(
                    "DROP DATABASE {}"
                ).format(
                    sql.Identifier(test_db)
                )
            )

            yonetim.execute(
                sql.SQL(
                    "DROP ROLE IF EXISTS {}"
                ).format(
                    sql.Identifier(test_rol)
                )
            )

            print(
                "Gecici veritabani ve rol silindi."
            )


if __name__ == "__main__":
    main()
