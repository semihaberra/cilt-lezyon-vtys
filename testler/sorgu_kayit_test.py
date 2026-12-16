
import re
import uuid
import subprocess

from contextlib import contextmanager

import numpy as np
import psycopg

from psycopg import sql
from psycopg.conninfo import make_conninfo

from veritabani.depo import Filtre, Sonuc

from veritabani.sorgu_kayit import (
    sorgu_kaydet,
    geri_bildirim_kaydet,
    sonuc_ilgisi_guncelle
)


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


def sql_oku(dosya):

    return subprocess.check_output(
        [
            "git", "show",
            "nehir/erd:veritabani/pgvector/" + dosya
        ],
        encoding="utf-8"
    )


@contextmanager
def oturum(dsn, db_rol, rol, kullanici_id):

    with psycopg.connect(
        dsn,
        autocommit=True
    ) as con:

        with con.transaction():

            con.execute(
                sql.SQL("SET LOCAL ROLE {}").format(
                    sql.Identifier(db_rol)
                )
            )

            con.execute("""
                SELECT set_config(
                    'app.rol', %s, true
                )
            """, (rol,))

            con.execute("""
                SELECT set_config(
                    'app.kullanici_id', %s, true
                )
            """, (str(kullanici_id),))

            yield con


def reddedilmeli(fonksiyon, hata_turu, mesaj):

    try:
        fonksiyon()

    except hata_turu:
        print("BASARILI:", mesaj)

    else:
        raise AssertionError(
            f"Yetkisiz veya hatali islem kabul edildi: {mesaj}"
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

    ek = uuid.uuid4().hex[:8]

    test_db = "vtys_test_" + ek

    roller = {
        "uygulama": "test_uygulama_" + ek,
        "uygulama_giris": "test_giris_" + ek,
        "paylasim_fonksiyon_sahibi": "test_pf_" + ek
    }

    db_rol = roller["uygulama"]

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
                    "003_kisitlar.sql",
                    "005_gorunumler.sql"
                ]:

                    con.execute(sql_oku(dosya))

                guvenlik = sql_oku(
                    "006_guvenlik.sql"
                )

                desen = (
                    r"\b(uygulama_giris|uygulama|"
                    r"paylasim_fonksiyon_sahibi)\b"
                )

                guvenlik = re.sub(
                    desen,
                    lambda m: roller[m.group(0)],
                    guvenlik
                )

                guvenlik = guvenlik.replace(
                    "GRANT CONNECT ON DATABASE vtys",
                    f"GRANT CONNECT ON DATABASE {test_db}"
                )

                con.execute(guvenlik)

                kullanicilar = {}

                for ad, rol in [
                    ("hekim1", "hekim"),
                    ("hekim2", "hekim"),
                    ("hasta1", "hasta"),
                    ("yonetici1", "yonetici")
                ]:

                    sonuc = con.execute("""
                        INSERT INTO kullanici (
                            ad_soyad,
                            eposta,
                            sifre_ozeti,
                            rol,
                            aktif_mi,
                            olusturma_zamani
                        )
                        VALUES (
                            %s, %s, 'test',
                            %s, TRUE, NOW()
                        )
                        RETURNING kullanici_id
                    """, (
                        ad,
                        ad + "@test.local",
                        rol
                    ))

                    kullanicilar[ad] = (
                        sonuc.fetchone()[0]
                    )

                con.execute("""
                    INSERT INTO teshis (
                        teshis_id, ad, kotu_huylu_mu
                    )
                    VALUES (
                        'nevus', 'nevus', FALSE
                    );

                    INSERT INTO lezyon (
                        lezyon_id,
                        kotu_huylu,
                        teshis_id
                    )
                    VALUES
                        ('L1', FALSE, 'nevus'),
                        ('L2', FALSE, 'nevus');

                    INSERT INTO goruntu (
                        goruntu_id,
                        yaklasik_yas,
                        dosya_yolu,
                        veri_seti,
                        cinsiyet_kod,
                        lezyon_id
                    )
                    VALUES
                        (
                            'G1', 30, 'G1.jpg',
                            'ham10000', 'female', 'L1'
                        ),
                        (
                            'G2', 60, 'G2.jpg',
                            'ham10000', 'male', 'L2'
                        );
                """)

            print("BASARILI: Test ortami hazirlandi")

            h1 = kullanicilar["hekim1"]
            h2 = kullanicilar["hekim2"]
            hasta = kullanicilar["hasta1"]
            yonetici = kullanicilar["yonetici1"]

            q = np.zeros(
                512,
                dtype=np.float32
            )

            q[0] = 1

            filtre = Filtre(
                yas_min=20,
                yas_max=70
            )

            sonuclar = [
                Sonuc(
                    goruntu_id="G1",
                    lezyon_id="L1",
                    benzerlik=0.95,
                    teshis="nevus",
                    kotu_huylu=False
                ),
                Sonuc(
                    goruntu_id="G2",
                    lezyon_id="L2",
                    benzerlik=0.85,
                    teshis="nevus",
                    kotu_huylu=False
                )
            ]

            with oturum(
                test_dsn, db_rol, "hekim", h1
            ) as con:

                sorgu_id = sorgu_kaydet(
                    baglanti=con,
                    hekim_id=h1,
                    model="clip",
                    filtre=filtre,
                    sonuclar=sonuclar,
                    yanit_suresi_ms=25.5,
                    k=10,
                    sorgu_vektoru=q,
                    gruplu=True
                )

                kayit = con.execute("""
                    SELECT
                        sonuc_sayisi,
                        sorgu_vektoru IS NOT NULL,
                        filtreler,
                        sorgu_kaynagi
                    FROM sorgu
                    WHERE sorgu_id = %s
                """, (sorgu_id,)).fetchone()

                assert kayit[0] == 2
                assert kayit[1] is True
                assert kayit[2]["model"] == "clip"
                assert kayit[2]["yas_min"] == 20
                assert kayit[2]["yas_max"] == 70
                assert kayit[2]["k"] == 10
                assert kayit[2]["gruplu"] is True
                assert kayit[3] == "yüklenen"

                print("BASARILI: Sorgu kaydetme")

                satirlar = con.execute("""
                    SELECT goruntu_id, sira
                    FROM sorgu_sonucu
                    WHERE sorgu_id = %s
                    ORDER BY sira
                """, (sorgu_id,)).fetchall()

                assert satirlar == [
                    ("G1", 1),
                    ("G2", 2)
                ]

                print("BASARILI: Sonuclari sirali kaydetme")

                gb_id = geri_bildirim_kaydet(
                    con,
                    sorgu_id,
                    h1,
                    True,
                    "Faydali sonuc"
                )

                gb_id2 = geri_bildirim_kaydet(
                    con,
                    sorgu_id,
                    h1,
                    False,
                    "Guncellenen yorum"
                )

                assert gb_id == gb_id2

                kayit = con.execute("""
                    SELECT faydali_mi, yorum
                    FROM geri_bildirim
                    WHERE sorgu_id = %s
                """, (sorgu_id,)).fetchone()

                assert kayit == (
                    False,
                    "Guncellenen yorum"
                )

                print("BASARILI: Geri bildirim ekleme ve guncelleme")

                sonuc_ilgisi_guncelle(
                    con,
                    sorgu_id,
                    h1,
                    "G1",
                    True
                )

                sonuc_ilgisi_guncelle(
                    con,
                    sorgu_id,
                    h1,
                    "G2",
                    False
                )

                ilgiler = con.execute("""
                    SELECT ilgili_mi
                    FROM sorgu_sonucu
                    WHERE sorgu_id = %s
                    ORDER BY sira
                """, (sorgu_id,)).fetchall()

                assert ilgiler == [
                    (True,),
                    (False,)
                ]

                print("BASARILI: Sonuc ilgisi guncelleme")

                qdrant_id = sorgu_kaydet(
                    baglanti=con,
                    hekim_id=h1,
                    model="biomedclip",
                    filtre=filtre,
                    sonuclar=sonuclar,
                    yanit_suresi_ms=15,
                    k=10,
                    kaynak_goruntu_id="G1",
                    surum="qdrant"
                )

                kayit = con.execute("""
                    SELECT
                        sorgu_vektoru IS NULL,
                        kaynak_goruntu_id,
                        sorgu_kaynagi,
                        filtreler
                    FROM sorgu
                    WHERE sorgu_id = %s
                """, (qdrant_id,)).fetchone()

                assert kayit[0] is True
                assert kayit[1] == "G1"
                assert kayit[2] == "veri seti"
                assert kayit[3]["surum"] == "qdrant"

                print("BASARILI: Qdrant iliskisel sorgu kaydi")

            with oturum(
                test_dsn, db_rol, "hekim", h2
            ) as con:

                h2_id = sorgu_kaydet(
                    baglanti=con,
                    hekim_id=h2,
                    model="clip",
                    filtre=Filtre(),
                    sonuclar=[],
                    yanit_suresi_ms=10,
                    k=10,
                    sorgu_vektoru=q
                )

                sayi = con.execute("""
                    SELECT COUNT(*)
                    FROM sorgu
                """).fetchone()[0]

                assert sayi == 1

                print("BASARILI: Sonucsuz sorgu kaydetme")

                sayi = con.execute("""
                    SELECT COUNT(*)
                    FROM sorgu
                    WHERE sorgu_id = %s
                """, (sorgu_id,)).fetchone()[0]

                assert sayi == 0

                sayi = con.execute("""
                    SELECT COUNT(*)
                    FROM sorgu_sonucu
                    WHERE sorgu_id = %s
                """, (sorgu_id,)).fetchone()[0]

                assert sayi == 0

                sayi = con.execute("""
                    SELECT COUNT(*)
                    FROM geri_bildirim
                    WHERE sorgu_id = %s
                """, (sorgu_id,)).fetchone()[0]

                assert sayi == 0

                print("BASARILI: Hekimler arasi RLS izolasyonu")

                sonuc = con.execute("""
                    UPDATE sorgu_sonucu
                    SET ilgili_mi = FALSE
                    WHERE sorgu_id = %s
                """, (sorgu_id,))

                assert sonuc.rowcount == 0

                print("BASARILI: Yetkisiz SQL guncellemesi engellendi")

                reddedilmeli(
                    lambda: geri_bildirim_kaydet(
                        con, sorgu_id, h2, True
                    ),
                    PermissionError,
                    "Baska hekimin geri bildirimine erisim engellendi"
                )

                reddedilmeli(
                    lambda: sonuc_ilgisi_guncelle(
                        con, sorgu_id, h2, "G1", False
                    ),
                    PermissionError,
                    "Baska hekimin sonucuna erisim engellendi"
                )

                reddedilmeli(
                    lambda: geri_bildirim_kaydet(
                        con, sorgu_id, h1, True
                    ),
                    PermissionError,
                    "Farkli hekim kimligi kullanimi engellendi"
                )

                assert h2_id != sorgu_id

            with oturum(
                test_dsn, db_rol, "hasta", hasta
            ) as con:

                sayi = con.execute("""
                    SELECT COUNT(*)
                    FROM sorgu
                """).fetchone()[0]

                assert sayi == 0

                print("BASARILI: Hasta sorgulari goremez")

                reddedilmeli(
                    lambda: sorgu_kaydet(
                        baglanti=con,
                        hekim_id=hasta,
                        model="clip",
                        filtre=Filtre(),
                        sonuclar=[],
                        yanit_suresi_ms=10,
                        k=10,
                        sorgu_vektoru=q
                    ),
                    psycopg.errors.InsufficientPrivilege,
                    "Hasta sorgu olusturamaz"
                )

            with oturum(
                test_dsn,
                db_rol,
                "yonetici",
                yonetici
            ) as con:

                sayi = con.execute("""
                    SELECT COUNT(*)
                    FROM sorgu
                """).fetchone()[0]

                assert sayi == 3

                print("BASARILI: Yonetici sorgulari gorebilir")

            with oturum(
                test_dsn, db_rol, "hekim", h1
            ) as con:

                once = con.execute("""
                    SELECT COUNT(*)
                    FROM sorgu
                """).fetchone()[0]

                hatali_sonuclar = [
                    sonuclar[0],
                    Sonuc(
                        goruntu_id="YOK",
                        lezyon_id="L3",
                        benzerlik=0.80,
                        teshis="nevus",
                        kotu_huylu=False
                    )
                ]

                reddedilmeli(
                    lambda: sorgu_kaydet(
                        baglanti=con,
                        hekim_id=h1,
                        model="clip",
                        filtre=Filtre(),
                        sonuclar=hatali_sonuclar,
                        yanit_suresi_ms=10,
                        k=10,
                        sorgu_vektoru=q
                    ),
                    psycopg.errors.ForeignKeyViolation,
                    "Gecersiz goruntu sonucu reddedildi"
                )

                sonra = con.execute("""
                    SELECT COUNT(*)
                    FROM sorgu
                """).fetchone()[0]

                assert once == sonra

                sayi = con.execute("""
                    SELECT COUNT(*)
                    FROM sorgu_sonucu
                """).fetchone()[0]

                assert sayi == 4

                print("BASARILI: Sorgu ve sonuc rollback kontrolu")

            print("\nTUM SORGU KAYIT TESTLERI BASARILI")

        finally:

            yonetim.execute(
                sql.SQL("DROP DATABASE {}").format(
                    sql.Identifier(test_db)
                )
            )

            for rol in roller.values():

                yonetim.execute(
                    sql.SQL("DROP ROLE IF EXISTS {}").format(
                        sql.Identifier(rol)
                    )
                )

            print("Gecici veritabani ve roller silindi.")


if __name__ == "__main__":
    main()
