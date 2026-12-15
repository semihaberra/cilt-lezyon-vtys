
import uuid

import numpy as np
import psycopg

from contextlib import contextmanager
from psycopg import sql
from psycopg.conninfo import make_conninfo
from pgvector.psycopg import register_vector

from veritabani.depo import Filtre
from veritabani.pgvector_depo import PgvectorDeposu

from veritabani.sorgu_kayit import (
    sorgu_kaydet,
    sonuc_ilgisi_guncelle
)

from veritabani.sorgu_gecmisi import sorgu_detayi

from veritabani.oneri_arama import (
    oneri_vektoru,
    oneri_bilgisi,
    oneri_ara
)

from testler.pgvector_indeks_test import (
    ortam,
    sql_oku,
    kayitlari_olustur
)


@contextmanager
def oturum(con, hekim_id, rol="hekim"):

    with con.transaction():

        con.execute(
            "SELECT set_config('app.rol', %s, TRUE)",
            (rol,)
        )

        con.execute(
            "SELECT set_config('app.kullanici_id', %s, TRUE)",
            (str(hekim_id),)
        )

        yield


def reddedilmeli(fonksiyon, hata, mesaj):

    try:

        fonksiyon()

    except hata:

        print("BASARILI:", mesaj)

    else:

        raise AssertionError(mesaj)


def hekim_olustur(con, eposta):

    return con.execute("""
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
            %s,
            'test',
            'hekim',
            TRUE,
            NOW()
        )
        RETURNING kullanici_id
    """, (eposta,)).fetchone()[0]


def main():

    e0, e1, e2, e3 = np.eye(
        512,
        dtype=np.float32
    )[:4]

    beklenen = (
        e0 + e1
    ) / np.sqrt(2)

    assert np.allclose(
        oneri_vektoru([e0, e1]),
        beklenen
    )

    print(
        "BASARILI: Ortalama ve normalizasyon"
    )

    assert np.allclose(
        oneri_vektoru([e0]),
        e0
    )

    print(
        "BASARILI: Tek ilgili vektor"
    )

    reddedilmeli(
        lambda: oneri_vektoru([]),
        ValueError,
        "Bos vektor listesi reddedildi"
    )

    reddedilmeli(
        lambda: oneri_vektoru([[1, 2, 3]]),
        ValueError,
        "Gecersiz vektor boyutu reddedildi"
    )

    reddedilmeli(
        lambda: oneri_vektoru([e0 * 2]),
        ValueError,
        "Normalize olmayan vektor reddedildi"
    )

    reddedilmeli(
        lambda: oneri_vektoru([e0, -e0]),
        ValueError,
        "Sifir ortalama vektoru reddedildi"
    )

    nan_vektor = e0.copy()
    nan_vektor[0] = np.nan

    reddedilmeli(
        lambda: oneri_vektoru([nan_vektor]),
        ValueError,
        "NaN iceren vektor reddedildi"
    )

    dsn = make_conninfo(
        host="127.0.0.1",
        port=5433,
        dbname="vtys",
        user=ortam("POSTGRES_USER", "postgres"),
        password=ortam("POSTGRES_PASSWORD", ""),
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

                hekim1 = hekim_olustur(
                    con,
                    "hekim1@test.local"
                )

                hekim2 = hekim_olustur(
                    con,
                    "hekim2@test.local"
                )

                clip = np.stack([
                    e0, e1, e2, e3
                ])

                biomedclip = np.stack([
                    e2, e3, e0, e1
                ])

                kayitlar = list(
                    kayitlari_olustur(
                        clip,
                        biomedclip
                    )
                )

                g0, g1, g2, g3 = [
                    k["goruntu_id"]
                    for k in kayitlar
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

                q = (
                    e0 + e1 + e2 + e3
                ) / 2

                filtre = Filtre(
                    yas_min=30,
                    yas_max=33,
                    min_benzerlik=0.0,
                    yalniz_bilinen=True
                )

                ilk_sonuclar = depo.ara(
                    q,
                    "clip",
                    4,
                    filtre
                )

                assert len(ilk_sonuclar) == 4

                with oturum(con, hekim1):

                    sorgu_id = sorgu_kaydet(
                        baglanti=con,
                        hekim_id=hekim1,
                        model="clip",
                        filtre=filtre,
                        sonuclar=ilk_sonuclar,
                        yanit_suresi_ms=10,
                        k=4,
                        sorgu_vektoru=q
                    )

                    reddedilmeli(
                        lambda: oneri_bilgisi(
                            con,
                            sorgu_id,
                            hekim1
                        ),
                        ValueError,
                        "Ilgili sonuc yoksa oneri engellendi"
                    )

                    sonuc_ilgisi_guncelle(
                        con,
                        sorgu_id,
                        hekim1,
                        g0,
                        True
                    )

                    sonuc_ilgisi_guncelle(
                        con,
                        sorgu_id,
                        hekim1,
                        g1,
                        True
                    )

                    sonuc_ilgisi_guncelle(
                        con,
                        sorgu_id,
                        hekim1,
                        g2,
                        False
                    )

                    bilgi = oneri_bilgisi(
                        con,
                        sorgu_id,
                        hekim1
                    )

                    assert set(
                        bilgi["ilgili_goruntuler"]
                    ) == {g0, g1}

                    assert np.allclose(
                        bilgi["vektor"],
                        beklenen
                    )

                    print(
                        "BASARILI: Yalnizca ilgili vektorler kullanildi"
                    )

                    assert bilgi["model"] == "clip"
                    assert bilgi["k"] == 4
                    assert bilgi["filtre"] == filtre

                    print(
                        "BASARILI: Eski model ve filtreler korundu"
                    )

                    oneri = oneri_ara(
                        con,
                        sorgu_id,
                        hekim1,
                        depo
                    )

                    assert {
                        s.goruntu_id
                        for s in oneri["sonuclar"][:2]
                    } == {g0, g1}

                    assert oneri[
                        "yanit_suresi_ms"
                    ] >= 0

                    print(
                        "BASARILI: Geri bildirimle yeniden arama"
                    )

                    eski = sorgu_detayi(
                        con,
                        sorgu_id,
                        hekim1
                    )

                    assert [
                        s["goruntu_id"]
                        for s in eski["sonuclar"]
                    ] == [
                        s.goruntu_id
                        for s in ilk_sonuclar
                    ]

                    print(
                        "BASARILI: Eski sorgu sonuclari degistirilmedi"
                    )

                    bio_sonuclar = depo.gruplu_ara(
                        q,
                        "biomedclip",
                        4,
                        filtre
                    )

                    bio_sorgu = sorgu_kaydet(
                        baglanti=con,
                        hekim_id=hekim1,
                        model="biomedclip",
                        filtre=filtre,
                        sonuclar=bio_sonuclar,
                        yanit_suresi_ms=10,
                        k=4,
                        sorgu_vektoru=q,
                        gruplu=True
                    )

                    for gid in (g0, g1):

                        sonuc_ilgisi_guncelle(
                            con,
                            bio_sorgu,
                            hekim1,
                            gid,
                            True
                        )

                    bio_oneri = oneri_ara(
                        con,
                        bio_sorgu,
                        hekim1,
                        depo
                    )

                    assert np.allclose(
                        bio_oneri["vektor"],
                        (e2 + e3) / np.sqrt(2)
                    )

                    assert bio_oneri["model"] == (
                        "biomedclip"
                    )

                    assert bio_oneri["gruplu"] is True

                    assert {
                        s.goruntu_id
                        for s in bio_oneri["sonuclar"][:2]
                    } == {g0, g1}

                    assert len({
                        s.lezyon_id
                        for s in bio_oneri["sonuclar"]
                    }) == len(bio_oneri["sonuclar"])

                    print(
                        "BASARILI: BiomedCLIP ve gruplu oneri aramasi"
                    )

                    qdrant_sorgu = sorgu_kaydet(
                        baglanti=con,
                        hekim_id=hekim1,
                        model="clip",
                        filtre=filtre,
                        sonuclar=ilk_sonuclar,
                        yanit_suresi_ms=10,
                        k=4,
                        surum="qdrant"
                    )

                    reddedilmeli(
                        lambda: oneri_bilgisi(
                            con,
                            qdrant_sorgu,
                            hekim1
                        ),
                        ValueError,
                        "Qdrant sorgusu pgvector onerisine alinmadi"
                    )

                with oturum(con, hekim2):

                    reddedilmeli(
                        lambda: oneri_ara(
                            con,
                            sorgu_id,
                            hekim2,
                            depo
                        ),
                        PermissionError,
                        "Baska hekimin sorgusuyla oneri engellendi"
                    )

                    reddedilmeli(
                        lambda: oneri_bilgisi(
                            con,
                            sorgu_id,
                            hekim1
                        ),
                        PermissionError,
                        "Sahte hekim kimligi reddedildi"
                    )

                with oturum(
                    con,
                    hekim1,
                    rol="hasta"
                ):

                    reddedilmeli(
                        lambda: oneri_bilgisi(
                            con,
                            sorgu_id,
                            hekim1
                        ),
                        PermissionError,
                        "Hasta rolu oneri aramasi yapamaz"
                    )

                assert depo.sil(
                    g0,
                    "clip"
                ) is True

                try:

                    with oturum(con, hekim1):

                        reddedilmeli(
                            lambda: oneri_bilgisi(
                                con,
                                sorgu_id,
                                hekim1
                            ),
                            ValueError,
                            "Eksik ilgili vektor reddedildi"
                        )

                finally:

                    assert depo.guncelle(
                        g0,
                        vektorler={"clip": e0}
                    ) is True

                assert depo.say() == 4

                sorgu_sayisi = con.execute("""
                    SELECT COUNT(*)
                    FROM sorgu
                """).fetchone()[0]

                assert sorgu_sayisi == 3

                print(
                    "BASARILI: Veri ve sorgu kayitlari korundu"
                )

                print(
                    "\nTUM ONERI ARAMA TESTLERI BASARILI"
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
