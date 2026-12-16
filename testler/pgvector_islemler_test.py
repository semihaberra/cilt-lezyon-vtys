
import uuid

import numpy as np
import psycopg

from psycopg import sql
from psycopg.conninfo import make_conninfo
from pgvector.psycopg import register_vector

from veritabani.depo import Filtre
from veritabani.pgvector_depo import PgvectorDeposu

from veritabani.sorgu_kayit import sorgu_kaydet
from veritabani.sorgu_gecmisi import sorgu_detayi

from testler.pgvector_indeks_test import (
    ortam,
    sql_oku,
    kayitlari_olustur
)


def reddedilmeli(fonksiyon, hata, mesaj):

    try:
        fonksiyon()

    except hata:
        print("BASARILI:", mesaj)

    else:
        raise AssertionError(mesaj)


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
                        'hekim@test.local',
                        'test',
                        'hekim',
                        TRUE,
                        NOW()
                    )
                    RETURNING kullanici_id
                """).fetchone()[0]

                e0, e1, e2, e3 = np.eye(
                    512,
                    dtype=np.float32
                )[:4]

                clip = np.stack([
                    e0,
                    0.8 * e0 + 0.6 * e1,
                    e0,
                    0.6 * e0 + 0.8 * e2
                ])

                biomedclip = np.stack([
                    e1,
                    e2,
                    e3,
                    e0
                ])

                kayitlar = list(
                    kayitlari_olustur(
                        clip,
                        biomedclip
                    )
                )

                kayitlar[1]["lezyon_id"] = (
                    kayitlar[0]["lezyon_id"]
                )

                kayitlar[2]["kopya_mi"] = True

                kayitlar[2]["kopya_asil_id"] = (
                    kayitlar[0]["goruntu_id"]
                )

                g0 = kayitlar[0]["goruntu_id"]
                g1 = kayitlar[1]["goruntu_id"]
                g2 = kayitlar[2]["goruntu_id"]
                g3 = kayitlar[3]["goruntu_id"]

                tum_kimlikler = {
                    g0, g1, g2, g3
                }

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

                assert np.allclose(
                    depo.vektor_oku(g0, "clip"),
                    e0
                )

                assert np.allclose(
                    depo.vektor_oku(
                        g0,
                        "biomedclip"
                    ),
                    e1
                )

                print(
                    "BASARILI: Iki modelin vektoru okundu"
                )

                assert np.allclose(
                    depo.vektor_oku(g0, "CLIP"),
                    e0
                )

                print(
                    "BASARILI: Model adi buyuk kucuk harf kontrolu"
                )

                assert depo.vektor_oku(
                    "olmayan_goruntu",
                    "clip"
                ) is None

                print(
                    "BASARILI: Olmayan vektor kontrolu"
                )

                kaynak = depo.kaynak_goruntu_oku(
                    g0,
                    "clip"
                )

                assert kaynak["goruntu_id"] == g0

                assert kaynak["lezyon_id"] == (
                    kayitlar[0]["lezyon_id"]
                )

                assert kaynak["hasta_id"] is None
                assert kaynak["kopya_mi"] is False

                assert np.allclose(
                    kaynak["vektor"],
                    e0
                )

                print(
                    "BASARILI: Kaynak goruntu bilgileri"
                )

                filtre = Filtre(
                    haric_lezyon=kaynak["lezyon_id"]
                )

                sonuclar = depo.ara(
                    kaynak["vektor"],
                    "clip",
                    10,
                    filtre
                )

                assert [
                    s.goruntu_id
                    for s in sonuclar
                ] == [g3]

                print(
                    "BASARILI: Kaynak lezyon ve kopyalar haric tutuldu"
                )

                with con.transaction():

                    con.execute("""
                        SELECT set_config(
                            'app.rol',
                            'hekim',
                            TRUE
                        )
                    """)

                    con.execute("""
                        SELECT set_config(
                            'app.kullanici_id',
                            %s,
                            TRUE
                        )
                    """, (str(hekim_id),))

                    sorgu_id = sorgu_kaydet(
                        baglanti=con,
                        hekim_id=hekim_id,
                        model="clip",
                        filtre=filtre,
                        sonuclar=sonuclar,
                        yanit_suresi_ms=10,
                        k=10,
                        sorgu_vektoru=e0,
                        kaynak_goruntu_id=g0
                    )

                print(
                    "BASARILI: Gecmis sorgu kaydi olusturuldu"
                )

                assert depo.kimlikler() == tum_kimlikler

                assert depo.kimlikler(
                    "clip"
                ) == tum_kimlikler

                assert depo.kimlikler(
                    "biomedclip"
                ) == tum_kimlikler

                assert depo.goruntu_kimlikleri() == (
                    tum_kimlikler
                )

                assert depo.say() == 3
                assert depo.say(True) == 4

                print(
                    "BASARILI: Goruntu ve model kimlikleri"
                )

                assert depo.guncelle(
                    g0,
                    vektorler={
                        "clip": e3
                    }
                ) is True

                assert np.allclose(
                    depo.vektor_oku(g0, "clip"),
                    e3
                )

                assert np.allclose(
                    depo.vektor_oku(
                        g0,
                        "biomedclip"
                    ),
                    e1
                )

                print(
                    "BASARILI: Tek model vektoru guncellendi"
                )

                assert depo.guncelle(
                    g0,
                    vektorler={
                        "clip": e2,
                        "biomedclip": e3
                    }
                ) is True

                assert np.allclose(
                    depo.vektor_oku(g0, "clip"),
                    e2
                )

                assert np.allclose(
                    depo.vektor_oku(
                        g0,
                        "biomedclip"
                    ),
                    e3
                )

                print(
                    "BASARILI: Iki model birlikte guncellendi"
                )

                assert depo.guncelle(
                    "olmayan_goruntu",
                    vektorler={
                        "clip": e0
                    }
                ) is False

                print(
                    "BASARILI: Olmayan goruntu guncellenmedi"
                )

                reddedilmeli(
                    lambda: depo.vektor_oku(
                        g0,
                        "gecersiz_model"
                    ),
                    ValueError,
                    "Gecersiz model reddedildi"
                )

                reddedilmeli(
                    lambda: depo.guncelle(
                        g0,
                        vektorler={
                            "clip": [1, 2, 3]
                        }
                    ),
                    ValueError,
                    "Gecersiz vektor boyutu reddedildi"
                )

                reddedilmeli(
                    lambda: depo.guncelle(
                        g0,
                        vektorler={
                            "clip": np.zeros(512)
                        }
                    ),
                    ValueError,
                    "Sifir vektor reddedildi"
                )

                reddedilmeli(
                    lambda: depo.guncelle(
                        g0,
                        vektorler={
                            "clip": e0 * 2
                        }
                    ),
                    ValueError,
                    "Normalize olmayan vektor reddedildi"
                )

                nan_vektor = e0.copy()
                nan_vektor[0] = np.nan

                reddedilmeli(
                    lambda: depo.guncelle(
                        g0,
                        vektorler={
                            "clip": nan_vektor
                        }
                    ),
                    ValueError,
                    "NaN iceren vektor reddedildi"
                )

                reddedilmeli(
                    lambda: depo.guncelle(
                        g0,
                        vektorler={
                            "clip": e0,
                            "CLIP": e1
                        }
                    ),
                    ValueError,
                    "Tekrarlanan model reddedildi"
                )

                reddedilmeli(
                    lambda: depo.guncelle(
                        g0,
                        payload={
                            "yas": 50
                        }
                    ),
                    ValueError,
                    "Yetkisiz ust veri degisikligi reddedildi"
                )

                reddedilmeli(
                    lambda: depo.guncelle(
                        g0,
                        vektorler={}
                    ),
                    ValueError,
                    "Bos vektor guncellemesi reddedildi"
                )

                reddedilmeli(
                    lambda: depo.guncelle(
                        g0,
                        vektorler={
                            "clip": e0,
                            "biomedclip": [1, 2, 3]
                        }
                    ),
                    ValueError,
                    "Hatali ikinci vektor reddedildi"
                )

                assert np.allclose(
                    depo.vektor_oku(g0, "clip"),
                    e2
                )

                assert np.allclose(
                    depo.vektor_oku(
                        g0,
                        "biomedclip"
                    ),
                    e3
                )

                print(
                    "BASARILI: Hatali guncelleme veriyi degistirmedi"
                )

                con.execute("""
                    CREATE FUNCTION test_guncelleme_hatasi()
                    RETURNS TRIGGER
                    LANGUAGE plpgsql
                    AS $$
                    BEGIN

                        IF NEW.model_id = 22 THEN

                            RAISE EXCEPTION
                                'Test icin olusturulan hata';

                        END IF;

                        RETURN NEW;

                    END;
                    $$;
                """)

                con.execute("""
                    CREATE TRIGGER trg_test_guncelleme
                    BEFORE UPDATE ON goruntu_vektoru
                    FOR EACH ROW
                    EXECUTE FUNCTION
                        test_guncelleme_hatasi()
                """)

                try:

                    reddedilmeli(
                        lambda: depo.guncelle(
                            g0,
                            vektorler={
                                "clip": e0,
                                "biomedclip": e1
                            }
                        ),
                        psycopg.Error,
                        "Ikinci modelde veritabani hatasi yakalandi"
                    )

                    assert np.allclose(
                        depo.vektor_oku(g0, "clip"),
                        e2
                    )

                    assert np.allclose(
                        depo.vektor_oku(
                            g0,
                            "biomedclip"
                        ),
                        e3
                    )

                    print(
                        "BASARILI: Iki model guncelleme rollback"
                    )

                finally:

                    con.execute("""
                        DROP TRIGGER trg_test_guncelleme
                        ON goruntu_vektoru
                    """)

                    con.execute("""
                        DROP FUNCTION test_guncelleme_hatasi()
                    """)

                assert depo.sil(
                    g0,
                    "clip"
                ) is True

                assert depo.vektor_oku(
                    g0,
                    "clip"
                ) is None

                assert np.allclose(
                    depo.vektor_oku(
                        g0,
                        "biomedclip"
                    ),
                    e3
                )

                assert g0 not in depo.kimlikler(
                    "clip"
                )

                assert g0 in depo.kimlikler(
                    "biomedclip"
                )

                assert g0 in depo.kimlikler()

                print(
                    "BASARILI: Tek model vektoru silindi"
                )

                assert depo.sil(
                    g0,
                    "clip"
                ) is False

                assert depo.sil(
                    "olmayan_goruntu"
                ) is False

                print(
                    "BASARILI: Olmayan vektor silme kontrolu"
                )

                assert depo.guncelle(
                    g0,
                    vektorler={
                        "clip": e0
                    }
                ) is True

                assert np.allclose(
                    depo.vektor_oku(g0, "clip"),
                    e0
                )

                print(
                    "BASARILI: Silinen vektor yeniden eklendi"
                )

                assert depo.sil(g0) is True

                assert depo.vektor_oku(
                    g0,
                    "clip"
                ) is None

                assert depo.vektor_oku(
                    g0,
                    "biomedclip"
                ) is None

                assert g0 not in depo.kimlikler()

                assert g0 in depo.goruntu_kimlikleri()

                assert depo.say() == 2

                print(
                    "BASARILI: Tum model vektorleri silindi"
                )

                assert depo.kaynak_goruntu_oku(
                    g0,
                    "clip"
                ) is None

                print(
                    "BASARILI: Vektorsuz kaynak goruntu kontrolu"
                )

                kopya = con.execute("""
                    SELECT
                        kopya_mi,
                        kopya_asil_id
                    FROM goruntu
                    WHERE goruntu_id = %s
                """, (g2,)).fetchone()

                assert kopya == (True, g0)

                print(
                    "BASARILI: Kopya goruntu iliskisi korundu"
                )

                assert depo.sil(g3) is True

                with con.transaction():

                    con.execute("""
                        SELECT set_config(
                            'app.rol',
                            'hekim',
                            TRUE
                        )
                    """)

                    con.execute("""
                        SELECT set_config(
                            'app.kullanici_id',
                            %s,
                            TRUE
                        )
                    """, (str(hekim_id),))

                    detay = sorgu_detayi(
                        con,
                        sorgu_id,
                        hekim_id
                    )

                    assert detay["sorgu"][
                        "kaynak_goruntu_id"
                    ] == g0

                    assert detay["sorgu"][
                        "sonuc_sayisi"
                    ] == 1

                    assert detay["sonuclar"][0][
                        "goruntu_id"
                    ] == g3

                print(
                    "BASARILI: Gecmis sorgu ve sonuc kayitlari korundu"
                )

                assert depo.guncelle(
                    g0,
                    vektorler={
                        "clip": e0,
                        "biomedclip": e1
                    }
                ) is True

                assert depo.guncelle(
                    g3,
                    vektorler={
                        "clip": clip[3],
                        "biomedclip": biomedclip[3]
                    }
                ) is True

                assert depo.kimlikler(
                    "clip"
                ) == tum_kimlikler

                assert depo.kimlikler(
                    "biomedclip"
                ) == tum_kimlikler

                assert depo.say() == 3
                assert depo.say(True) == 4

                print(
                    "BASARILI: Tum vektorler yeniden olusturuldu"
                )

                goruntu_sayisi = con.execute("""
                    SELECT COUNT(*)
                    FROM goruntu
                """).fetchone()[0]

                vektor_sayisi = con.execute("""
                    SELECT COUNT(*)
                    FROM goruntu_vektoru
                """).fetchone()[0]

                assert goruntu_sayisi == 4
                assert vektor_sayisi == 8

                print(
                    "BASARILI: Nihai veri butunlugu kontrolu"
                )

                print(
                    "\nTUM VEKTOR ISLEM TESTLERI BASARILI"
                )

        finally:

            yonetim.execute(
                sql.SQL("DROP DATABASE {}").format(
                    sql.Identifier(test_db)
                )
            )

            print(
                "Gecici test veritabani silindi."
            )


if __name__ == "__main__":
    main()
