import os
import time

from pathlib import Path
from uuid import uuid4
from contextlib import contextmanager

import numpy as np
import psycopg

from psycopg.rows import dict_row
from pgvector.psycopg import register_vector

from veritabani.depo import Filtre
from veritabani.pgvector_depo import PgvectorDeposu
from veritabani.rrf_arama import rrf_ara
from veritabani.rrf_kayit import rrf_sorgu_kaydet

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


class TestDeposu(PgvectorDeposu):

    def __init__(self, con):

        super().__init__(
            exact_search=True
        )

        self.con = con

    @contextmanager
    def _baglan(self):

        yield self.con


def kimlikler(sonuclar):

    return [
        s.sonuc.goruntu_id
        for s in sonuclar
    ]


def reddedilmeli(fonksiyon):

    try:
        fonksiyon()
    except PermissionError:
        return

    raise AssertionError(
        "Yetkisiz erisim kabul edildi."
    )


def main():

    taban = (
        1000000000
        + uuid4().int % 500000000
    )

    hekim = taban
    diger_hekim = taban + 1
    hasta = taban + 2

    sql_betigi = (
        Path(__file__).resolve().parents[1]
        / "veritabani"
        / "pgvector"
        / "012_rrf_sorgu_kayitlari.sql"
    ).read_text(encoding="utf-8-sig")

    with psycopg.connect(
        os.environ["POSTGRES_DSN"],
        row_factory=dict_row
    ) as con:

        try:

            con.execute(
                "SET LOCAL lock_timeout = '5s'"
            )

            con.execute(
                "SET LOCAL statement_timeout = '60s'"
            )

            con.execute(sql_betigi)

            register_vector(con)

            for kimlik, rol in (
                (hekim, "hekim"),
                (diger_hekim, "hekim"),
                (hasta, "hasta")
            ):

                con.execute("""
                    INSERT INTO kullanici (
                        kullanici_id,
                        ad_soyad,
                        eposta,
                        sifre_ozeti,
                        rol,
                        aktif_mi,
                        olusturma_zamani
                    )
                    VALUES (
                        %s, 'RRF Gecmis Testi',
                        %s, %s, %s, TRUE, NOW()
                    )
                """, (
                    kimlik,
                    f"rrf-{kimlik}@test.invalid",
                    uuid4().hex,
                    rol
                ))

            con.execute("SET LOCAL ROLE uygulama")

            def oturum(rol, kimlik):

                con.execute("""
                    SELECT
                        set_config('app.rol', %s, true),
                        set_config(
                            'app.kullanici_id', %s, true
                        )
                """, (rol, str(kimlik)))

            oturum("hekim", hekim)

            depo = TestDeposu(con)

            kaynak = con.execute("""
                SELECT
                    g.goruntu_id,
                    g.lezyon_id,
                    l.hasta_id
                FROM goruntu g
                JOIN lezyon l
                    ON g.lezyon_id = l.lezyon_id
                WHERE NOT g.kopya_mi
                ORDER BY g.goruntu_id
                LIMIT 1
            """).fetchone()

            assert kaynak is not None

            gid = kaynak["goruntu_id"]

            clip = np.asarray(
                depo.vektor_oku(gid, "clip"),
                dtype=np.float32
            )

            bio = np.asarray(
                depo.vektor_oku(gid, "biomedclip"),
                dtype=np.float32
            )

            filtre = Filtre(
                haric_lezyon=kaynak["lezyon_id"],
                haric_hasta=kaynak["hasta_id"]
            )

            sorgu_ids = []

            for gruplu in (False, True):

                baslangic = time.perf_counter()

                sonuclar = rrf_ara(
                    depo,
                    clip,
                    bio,
                    10,
                    filtre,
                    rrf_k=30,
                    aday_sayisi=60,
                    gruplu=gruplu
                )

                sure = (
                    time.perf_counter() - baslangic
                ) * 1000

                assert len(sonuclar) == 10

                sorgu_id = rrf_sorgu_kaydet(
                    baglanti=con,
                    hekim_id=hekim,
                    filtre=filtre,
                    sonuclar=sonuclar,
                    yanit_suresi_ms=sure,
                    k=10,
                    clip_vektoru=clip,
                    biomedclip_vektoru=bio,
                    kaynak_goruntu_id=gid,
                    rrf_k=30,
                    aday_sayisi=60,
                    gruplu=gruplu
                )

                sorgu_ids.append(sorgu_id)

                detay = sorgu_detayi(
                    con,
                    sorgu_id,
                    hekim
                )

                assert [
                    s["goruntu_id"]
                    for s in detay["sonuclar"]
                ] == kimlikler(sonuclar)

                for eski, yeni in zip(
                    sonuclar,
                    detay["sonuclar"]
                ):

                    assert np.isclose(
                        eski.rrf_skoru,
                        yeni["rrf_skoru"]
                    )

                    assert (
                        eski.clip_sirasi
                        == yeni["clip_sirasi"]
                    )

                    assert (
                        eski.biomedclip_sirasi
                        == yeni["biomedclip_sirasi"]
                    )

                    assert (
                        eski.clip_benzerlik
                        == yeni["clip_benzerlik"]
                    )

                    assert (
                        eski.biomedclip_benzerlik
                        == yeni["biomedclip_benzerlik"]
                    )

                print(
                    "BASARILI: RRF detaylari",
                    "gruplu=", gruplu
                )

                bilgi = yeniden_arama_bilgisi(
                    con,
                    sorgu_id,
                    hekim
                )

                assert bilgi["model"] == "rrf"
                assert bilgi["surum"] == "pgvector"
                assert bilgi["rrf_k"] == 30
                assert bilgi["aday_sayisi"] == 60
                assert bilgi["k"] == 10
                assert bilgi["gruplu"] == gruplu
                assert bilgi["filtre"] == filtre
                assert bilgi["kaynak_goruntu_id"] == gid

                assert np.allclose(
                    bilgi["clip_vektoru"],
                    clip / np.linalg.norm(clip),
                    atol=1e-6
                )

                assert np.allclose(
                    bilgi["biomedclip_vektoru"],
                    bio / np.linalg.norm(bio),
                    atol=1e-6
                )

                print(
                    "BASARILI: RRF parametreleri ve vektorleri",
                    "gruplu=", gruplu
                )

                tekrar = yeniden_ara(
                    con,
                    sorgu_id,
                    hekim,
                    {"pgvector": depo}
                )

                assert kimlikler(
                    tekrar["sonuclar"]
                ) == kimlikler(sonuclar)

                assert tekrar["yanit_suresi_ms"] >= 0

                if gruplu:

                    assert len({
                        s.sonuc.lezyon_id
                        for s in tekrar["sonuclar"]
                    }) == 10

                print(
                    "BASARILI: RRF yeniden arama",
                    "gruplu=", gruplu
                )

            normal_sonuclar = depo.ara(
                clip,
                "clip",
                10,
                filtre
            )

            normal_id = sorgu_kaydet(
                baglanti=con,
                hekim_id=hekim,
                model="clip",
                filtre=filtre,
                sonuclar=normal_sonuclar,
                yanit_suresi_ms=100,
                k=10,
                sorgu_vektoru=clip,
                kaynak_goruntu_id=gid
            )

            tekrar = yeniden_ara(
                con,
                normal_id,
                hekim,
                {"pgvector": depo}
            )

            assert [
                s.goruntu_id
                for s in tekrar["sonuclar"]
            ] == [
                s.goruntu_id
                for s in normal_sonuclar
            ]

            print(
                "BASARILI: Tek modelli arama uyumlulugu"
            )

            gecmis = gecmis_sorgular(
                con,
                hekim
            )

            assert {
                s["sorgu_id"]
                for s in gecmis
            } == {
                normal_id,
                *sorgu_ids
            }

            print(
                "BASARILI: Gecmis listesinde normal ve RRF sorgulari"
            )

            detay = sorgu_detayi(
                con,
                sorgu_ids[0],
                hekim
            )

            ilk_gid = detay["sonuclar"][0]["goruntu_id"]

            geri_bildirim_kaydet(
                con,
                sorgu_ids[0],
                hekim,
                True,
                "RRF testi"
            )

            sonuc_ilgisi_guncelle(
                con,
                sorgu_ids[0],
                hekim,
                ilk_gid,
                True
            )

            detay = sorgu_detayi(
                con,
                sorgu_ids[0],
                hekim
            )

            assert detay["geri_bildirim"]["faydali_mi"] is True

            assert detay["sonuclar"][0]["ilgili_mi"] is True

            print(
                "BASARILI: RRF geri bildirim uyumlulugu"
            )

            assert len(
                gecmis_sorgular(con, hekim)
            ) == 3

            print(
                "BASARILI: Yeniden arama eski kayitlari degistirmedi"
            )

            for rol, kimlik in (
                ("hekim", diger_hekim),
                ("hasta", hasta)
            ):

                oturum(rol, kimlik)

                for sorgu_id in sorgu_ids:

                    reddedilmeli(
                        lambda: sorgu_detayi(
                            con,
                            sorgu_id,
                            kimlik
                        )
                    )

                    reddedilmeli(
                        lambda: yeniden_arama_bilgisi(
                            con,
                            sorgu_id,
                            kimlik
                        )
                    )

                print(
                    "BASARILI: Yetkisiz RRF erisimi engellendi",
                    rol
                )

        finally:

            con.rollback()

            print(
                "ROLLBACK: Gecici sema ve kayitlar geri alindi."
            )

        assert con.execute("""
            SELECT COUNT(*) AS sayi
            FROM kullanici
            WHERE kullanici_id BETWEEN %s AND %s
        """, (
            taban,
            taban + 2
        )).fetchone()["sayi"] == 0

        print(
            "BASARILI: Gecici kullanicilar kalici degil"
        )

    print("\nTUM RRF GECMIS TESTLERI BASARILI")


if __name__ == "__main__":
    main()
