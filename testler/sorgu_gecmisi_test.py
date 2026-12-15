
import re
import uuid

import numpy as np
import psycopg

from psycopg import sql
from psycopg.conninfo import make_conninfo

from veritabani.depo import Filtre
from veritabani.pgvector_depo import PgvectorDeposu

from veritabani.sorgu_kayit import (
    sorgu_kaydet,
    geri_bildirim_kaydet,
    sonuc_ilgisi_guncelle
)

from veritabani.sorgu_gecmisi import (
    gecmis_sorgular,
    sorgu_detayi,
    yeniden_arama_bilgisi,
    yeniden_ara
)

from testler.sorgu_kayit_test import (
    ortam,
    sql_oku,
    oturum,
    reddedilmeli
)


class TestPgvectorDeposu(PgvectorDeposu):

    def __init__(self, dsn, db_rol, hekim_id):

        super().__init__(dsn)

        self.db_rol = db_rol
        self.hekim_id = hekim_id

    def _baglan(self):

        con = super()._baglan()

        try:

            con.execute(
                sql.SQL("SET LOCAL ROLE {}").format(
                    sql.Identifier(self.db_rol)
                )
            )

            con.execute("""
                SELECT set_config(
                    'app.rol', 'hekim', true
                )
            """)

            con.execute("""
                SELECT set_config(
                    'app.kullanici_id', %s, true
                )
            """, (str(self.hekim_id),))

            return con

        except Exception:

            con.close()
            raise


class SahteQdrantDeposu:

    def __init__(self, sonuclar):

        self.sonuclar = sonuclar
        self.cagrilar = []

    def ara(self, vektor, model, k, filtre):

        self.cagrilar.append({
            "vektor": vektor,
            "model": model,
            "k": k,
            "filtre": filtre,
            "gruplu": False
        })

        return self.sonuclar

    def gruplu_ara(self, vektor, model, k, filtre):

        self.cagrilar.append({
            "vektor": vektor,
            "model": model,
            "k": k,
            "filtre": filtre,
            "gruplu": True
        })

        return self.sonuclar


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

                    con.execute(
                        sql_oku(dosya)
                    )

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

                    kayit = con.execute("""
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
                        kayit.fetchone()[0]
                    )

                con.execute("""
                    INSERT INTO model (
                        ad,
                        surum,
                        vektor_boyutu
                    )
                    VALUES
                        ('clip', 'test', 512),
                        ('biomedclip', 'test', 512)
                """)

            h1 = kullanicilar["hekim1"]
            h2 = kullanicilar["hekim2"]
            hasta = kullanicilar["hasta1"]
            admin = kullanicilar["yonetici1"]

            q = np.zeros(
                512,
                dtype=np.float32
            )

            q[0] = 1

            v2 = np.zeros(
                512,
                dtype=np.float32
            )

            v2[0] = 0.8
            v2[1] = 0.6

            v3 = np.zeros(
                512,
                dtype=np.float32
            )

            v3[0] = 0.6
            v3[1] = 0.8

            def kayit(
                gid,
                lid,
                teshis_kod,
                teshis,
                vektor
            ):

                return {
                    "goruntu_id": gid,
                    "lezyon_id": lid,
                    "hasta_id": "H" + lid,
                    "veri_seti": "isic2020",
                    "yas": 35,
                    "cinsiyet_kod": "female",
                    "teshis_kod": teshis_kod,
                    "teshis": teshis,
                    "bolge_kod": "torso",
                    "bolge": "gövde",
                    "dosya_yolu": gid + ".jpg",
                    "dosya_var": True,
                    "kotu_huylu": False,
                    "kopya_mi": False,
                    "kopya_asil_id": None,
                    "vektorler": {
                        "clip": vektor,
                        "biomedclip": vektor
                    }
                }

            yukleme_deposu = PgvectorDeposu(
                test_dsn
            )

            yukleme_deposu.toplu_yukle([
                kayit(
                    "G1", "L1",
                    "nevus", "nevüs", q
                ),
                kayit(
                    "G2", "L1",
                    "nevus", "nevüs", v2
                ),
                kayit(
                    "G3", "L2",
                    "unknown", "bilinmiyor", q
                ),
                kayit(
                    "G4", "L3",
                    "nevus", "nevüs", v3
                )
            ])

            depo = TestPgvectorDeposu(
                test_dsn,
                db_rol,
                h1
            )

            filtre = Filtre(
                yas_min=20,
                yas_max=60,
                cinsiyet="female",
                bolge="torso",
                teshisler=["nevus"],
                min_benzerlik=0.5,
                yalniz_bilinen=True
            )

            normal_sonuclar = depo.ara(
                q,
                "clip",
                10,
                filtre
            )

            gruplu_sonuclar = depo.gruplu_ara(
                q,
                "clip",
                10,
                filtre
            )

            assert [
                s.goruntu_id
                for s in normal_sonuclar
            ] == ["G1", "G2", "G4"]

            assert [
                s.goruntu_id
                for s in gruplu_sonuclar
            ] == ["G1", "G4"]

            print("BASARILI: Test ortami hazirlandi")

            with oturum(
                test_dsn,
                db_rol,
                "hekim",
                h1
            ) as con:

                normal_id = sorgu_kaydet(
                    baglanti=con,
                    hekim_id=h1,
                    model="clip",
                    filtre=filtre,
                    sonuclar=normal_sonuclar,
                    yanit_suresi_ms=25,
                    k=10,
                    sorgu_vektoru=q
                )

                gruplu_id = sorgu_kaydet(
                    baglanti=con,
                    hekim_id=h1,
                    model="clip",
                    filtre=filtre,
                    sonuclar=gruplu_sonuclar,
                    yanit_suresi_ms=30,
                    k=10,
                    sorgu_vektoru=q,
                    gruplu=True
                )

                qdrant_id = sorgu_kaydet(
                    baglanti=con,
                    hekim_id=h1,
                    model="biomedclip",
                    filtre=filtre,
                    sonuclar=gruplu_sonuclar,
                    yanit_suresi_ms=15,
                    k=10,
                    surum="qdrant",
                    gruplu=True
                )

                geri_bildirim_kaydet(
                    con,
                    normal_id,
                    h1,
                    True,
                    "Faydali arama"
                )

                sonuc_ilgisi_guncelle(
                    con,
                    normal_id,
                    h1,
                    "G1",
                    True
                )

            with oturum(
                test_dsn,
                db_rol,
                "hekim",
                h2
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

            with oturum(
                test_dsn,
                db_rol,
                "hekim",
                h1
            ) as con:

                gecmis = gecmis_sorgular(
                    con,
                    h1
                )

                assert [
                    s["sorgu_id"]
                    for s in gecmis
                ] == [
                    qdrant_id,
                    gruplu_id,
                    normal_id
                ]

                print(
                    "BASARILI: Gecmis sorgularin siralanmasi"
                )

                sayfa = gecmis_sorgular(
                    con,
                    h1,
                    limit=1,
                    offset=1
                )

                assert len(sayfa) == 1
                assert sayfa[0]["sorgu_id"] == gruplu_id

                print(
                    "BASARILI: Gecmis sorgu sayfalama"
                )

                detay = sorgu_detayi(
                    con,
                    normal_id,
                    h1
                )

                assert detay["sorgu"]["sonuc_sayisi"] == 3

                assert [
                    s["goruntu_id"]
                    for s in detay["sonuclar"]
                ] == ["G1", "G2", "G4"]

                assert [
                    s["sira"]
                    for s in detay["sonuclar"]
                ] == [1, 2, 3]

                assert detay["sonuclar"][0]["teshis"] == "nevüs"

                print(
                    "BASARILI: Sorgu detaylari ve eski sonuclar"
                )

                assert detay["geri_bildirim"]["faydali_mi"] is True

                assert (
                    detay["geri_bildirim"]["yorum"]
                    == "Faydali arama"
                )

                assert (
                    detay["sonuclar"][0]["ilgili_mi"]
                    is True
                )

                print(
                    "BASARILI: Geri bildirim ve sonuc ilgisi okuma"
                )

                bilgi = yeniden_arama_bilgisi(
                    con,
                    normal_id,
                    h1
                )

                assert bilgi["model"] == "clip"
                assert bilgi["k"] == 10
                assert bilgi["surum"] == "pgvector"
                assert bilgi["gruplu"] is False
                assert bilgi["filtre"] == filtre

                assert np.allclose(
                    bilgi["vektor"],
                    q
                )

                print(
                    "BASARILI: Model, vektor ve filtrelerin okunmasi"
                )

                sonuc = yeniden_ara(
                    con,
                    normal_id,
                    h1,
                    {"pgvector": depo}
                )

                assert [
                    s.goruntu_id
                    for s in sonuc["sonuclar"]
                ] == ["G1", "G2", "G4"]

                assert sonuc["yanit_suresi_ms"] >= 0

                print(
                    "BASARILI: Normal sorguyu yeniden calistirma"
                )

                sonuc = yeniden_ara(
                    con,
                    gruplu_id,
                    h1,
                    {"pgvector": depo}
                )

                assert [
                    s.goruntu_id
                    for s in sonuc["sonuclar"]
                ] == ["G1", "G4"]

                assert sonuc["gruplu"] is True

                print(
                    "BASARILI: Gruplu sorguyu yeniden calistirma"
                )

                qdrant_cagrilari = []

                def qdrant_vektor_oku(sorgu_id, model):

                    qdrant_cagrilari.append(
                        (sorgu_id, model)
                    )

                    return q.tolist()

                bilgi = yeniden_arama_bilgisi(
                    con,
                    qdrant_id,
                    h1,
                    qdrant_vektor_oku
                )

                assert bilgi["surum"] == "qdrant"
                assert bilgi["model"] == "biomedclip"
                assert bilgi["filtre"] == filtre

                assert qdrant_cagrilari == [
                    (qdrant_id, "biomedclip")
                ]

                assert np.allclose(
                    bilgi["vektor"],
                    q
                )

                print(
                    "BASARILI: Qdrant vektor okuma baglantisi"
                )

                sahte_qdrant = SahteQdrantDeposu(
                    gruplu_sonuclar
                )

                sonuc = yeniden_ara(
                    con,
                    qdrant_id,
                    h1,
                    {"qdrant": sahte_qdrant},
                    qdrant_vektor_oku
                )

                assert len(sonuc["sonuclar"]) == 2
                assert len(sahte_qdrant.cagrilar) == 1

                cagri = sahte_qdrant.cagrilar[0]

                assert cagri["model"] == "biomedclip"
                assert cagri["k"] == 10
                assert cagri["filtre"] == filtre
                assert cagri["gruplu"] is True

                assert np.allclose(
                    cagri["vektor"],
                    q
                )

                print(
                    "BASARILI: Qdrant yeniden arama yonlendirmesi"
                )

                reddedilmeli(
                    lambda: yeniden_arama_bilgisi(
                        con,
                        qdrant_id,
                        h1
                    ),
                    ValueError,
                    "Eksik Qdrant okuma fonksiyonu reddedildi"
                )

                reddedilmeli(
                    lambda: yeniden_arama_bilgisi(
                        con,
                        qdrant_id,
                        h1,
                        lambda sorgu_id, model: None
                    ),
                    ValueError,
                    "Eksik Qdrant vektoru reddedildi"
                )

                reddedilmeli(
                    lambda: yeniden_arama_bilgisi(
                        con,
                        qdrant_id,
                        h1,
                        lambda sorgu_id, model: [1, 2, 3]
                    ),
                    ValueError,
                    "Gecersiz vektor boyutu reddedildi"
                )

                reddedilmeli(
                    lambda: yeniden_ara(
                        con,
                        normal_id,
                        h1,
                        {}
                    ),
                    ValueError,
                    "Eksik vaka deposu reddedildi"
                )

                reddedilmeli(
                    lambda: gecmis_sorgular(
                        con,
                        h1,
                        limit=0
                    ),
                    ValueError,
                    "Gecersiz sayfalama reddedildi"
                )

                assert len(
                    gecmis_sorgular(con, h1)
                ) == 3

                print(
                    "BASARILI: Eski sorgular degistirilmedi"
                )

            with oturum(
                test_dsn,
                db_rol,
                "hekim",
                h2
            ) as con:

                gecmis = gecmis_sorgular(
                    con,
                    h2
                )

                assert len(gecmis) == 1
                assert gecmis[0]["sorgu_id"] == h2_id

                print(
                    "BASARILI: Hekimler arasi gecmis izolasyonu"
                )

                reddedilmeli(
                    lambda: sorgu_detayi(
                        con,
                        normal_id,
                        h2
                    ),
                    PermissionError,
                    "Baska hekimin sorgu detayina erisim engellendi"
                )

                reddedilmeli(
                    lambda: yeniden_arama_bilgisi(
                        con,
                        normal_id,
                        h2
                    ),
                    PermissionError,
                    "Baska hekimin sorgu vektorune erisim engellendi"
                )

                reddedilmeli(
                    lambda: gecmis_sorgular(
                        con,
                        h1
                    ),
                    PermissionError,
                    "Farkli hekim kimligi kullanimi engellendi"
                )

                yetkisiz_cagrilar = []

                def yetkisiz_qdrant_oku(sorgu_id, model):

                    yetkisiz_cagrilar.append(sorgu_id)

                    return q.tolist()

                reddedilmeli(
                    lambda: yeniden_arama_bilgisi(
                        con,
                        qdrant_id,
                        h2,
                        yetkisiz_qdrant_oku
                    ),
                    PermissionError,
                    "Yetkisiz Qdrant vektor erisimi engellendi"
                )

                assert yetkisiz_cagrilar == []

                print(
                    "BASARILI: Yetkisiz Qdrant fonksiyonu cagrilmadi"
                )

            with oturum(
                test_dsn,
                db_rol,
                "hasta",
                hasta
            ) as con:

                reddedilmeli(
                    lambda: gecmis_sorgular(
                        con,
                        hasta
                    ),
                    PermissionError,
                    "Hasta sorgu gecmisine erisemez"
                )

            with oturum(
                test_dsn,
                db_rol,
                "yonetici",
                admin
            ) as con:

                reddedilmeli(
                    lambda: gecmis_sorgular(
                        con,
                        admin
                    ),
                    PermissionError,
                    "Hekime ozel fonksiyon rol kontrolu"
                )

            print("\nTUM SORGU GECMISI TESTLERI BASARILI")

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
