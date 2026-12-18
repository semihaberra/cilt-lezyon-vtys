import os
import time

from pathlib import Path
from testler.sql_test_yardimci import sql_test_govdesi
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


def qdrant_kontrolu(
    con,
    oturum,
    hekim,
    diger_hekim,
    hasta,
    normal_sonuclar
):

    from qdrant_client import QdrantClient, models as m
    from veritabani.qdrant.depo import QdrantDeposu
    from veritabani.qdrant.sorgu_deposu import SorguDeposu

    oturum("hekim", hekim)

    istemci = QdrantClient(":memory:")

    try:

        istemci.create_collection(
            "rrf_test_vakalari",
            vectors_config={
                ad: m.VectorParams(
                    size=512,
                    distance=m.Distance.COSINE
                )
                for ad in ("clip", "biomedclip")
            }
        )

        vaka_deposu = QdrantDeposu(
            "rrf_test_vakalari",
            istemci=istemci
        )

        sorgu_deposu = SorguDeposu(
            istemci=istemci
        )

        sorgu_deposu.hazirla()

        e0, e1, e2 = np.eye(
            512,
            dtype=np.float32
        )[:3]

        kayitlar = []

        for i, s in enumerate(normal_sonuclar[:6]):

            a = 0.55 + i * 0.05
            b = 0.90 - i * 0.05

            kayitlar.append({
                "goruntu_id": s.goruntu_id,
                "lezyon_id": s.lezyon_id,
                "teshis": s.teshis,
                "kotu_huylu": s.kotu_huylu,
                "kopya_mi": False,
                "vektorler": {
                    "clip": (
                        a * e0
                        + np.sqrt(1 - a*a) * e2
                    ).tolist(),
                    "biomedclip": (
                        b * e1
                        + np.sqrt(1 - b*b) * e2
                    ).tolist()
                }
            })

        assert vaka_deposu.toplu_yukle(kayitlar) == 6

        filtre = Filtre()

        qdrant_ids = []

        def vektor_oku(sorgu_id, model):

            kayit = sorgu_deposu.oku(sorgu_id)

            if kayit is None:
                return None

            return kayit["vektorler"].get(model)

        for gruplu in (False, True):

            sonuclar = rrf_ara(
                vaka_deposu,
                e0,
                e1,
                4,
                filtre,
                rrf_k=30,
                aday_sayisi=6,
                gruplu=gruplu
            )

            assert sonuclar

            sorgu_id = rrf_sorgu_kaydet(
                baglanti=con,
                hekim_id=hekim,
                filtre=filtre,
                sonuclar=sonuclar,
                yanit_suresi_ms=20,
                k=4,
                clip_vektoru=e0,
                biomedclip_vektoru=e1,
                rrf_k=30,
                aday_sayisi=6,
                gruplu=gruplu,
                surum="qdrant",
                qdrant_sorgu_deposu=sorgu_deposu
            )

            qdrant_ids.append(sorgu_id)

            kayit = sorgu_deposu.oku(sorgu_id)

            assert kayit is not None
            assert set(kayit["vektorler"]) == {
                "clip", "biomedclip"
            }

            assert kayit["payload"]["sorgu_id"] == sorgu_id
            assert kayit["payload"]["kullanici_id"] == hekim

            assert np.allclose(
                kayit["vektorler"]["clip"], e0
            )

            assert np.allclose(
                kayit["vektorler"]["biomedclip"], e1
            )

            print("BASARILI: Qdrant iki vektor tek sorgu kimligi")

            satir = con.execute("""
                SELECT
                    sorgu_vektoru IS NULL AS clip_bos,
                    sorgu_vektoru_biomedclip IS NULL AS bio_bos
                FROM sorgu
                WHERE sorgu_id = %s
            """, (sorgu_id,)).fetchone()

            assert satir["clip_bos"]
            assert satir["bio_bos"]

            print("BASARILI: PostgreSQL vektor sutunlari bos")

            detay = sorgu_detayi(con, sorgu_id, hekim)

            assert [
                s["goruntu_id"]
                for s in detay["sonuclar"]
            ] == kimlikler(sonuclar)

            for eski, yeni in zip(
                sonuclar, detay["sonuclar"]
            ):

                assert np.isclose(
                    eski.rrf_skoru,
                    yeni["rrf_skoru"]
                )

                assert eski.clip_sirasi == yeni["clip_sirasi"]

                assert (
                    eski.biomedclip_sirasi
                    == yeni["biomedclip_sirasi"]
                )

            print("BASARILI: Qdrant RRF sonuc kayitlari")

            bilgi = yeniden_arama_bilgisi(
                con,
                sorgu_id,
                hekim,
                vektor_oku
            )

            assert bilgi["surum"] == "qdrant"
            assert bilgi["model"] == "rrf"
            assert bilgi["rrf_k"] == 30
            assert bilgi["aday_sayisi"] == 6
            assert bilgi["gruplu"] == gruplu

            assert np.allclose(
                bilgi["clip_vektoru"], e0
            )

            assert np.allclose(
                bilgi["biomedclip_vektoru"], e1
            )

            tekrar = yeniden_ara(
                con,
                sorgu_id,
                hekim,
                {"qdrant": vaka_deposu},
                vektor_oku
            )

            assert kimlikler(
                tekrar["sonuclar"]
            ) == kimlikler(sonuclar)

            if gruplu:

                lezyonlar = [
                    s.sonuc.lezyon_id
                    for s in tekrar["sonuclar"]
                ]

                assert len(lezyonlar) == len(set(lezyonlar))

            print(
                "BASARILI: Qdrant RRF yeniden arama",
                "gruplu=", gruplu
            )

        def yasak_okuma(*args):

            raise AssertionError(
                "Yetkisiz Qdrant okuma cagrisi."
            )

        for rol, kimlik in (
            ("hekim", diger_hekim),
            ("hasta", hasta)
        ):

            oturum(rol, kimlik)

            for sorgu_id in qdrant_ids:

                reddedilmeli(
                    lambda: yeniden_arama_bilgisi(
                        con,
                        sorgu_id,
                        kimlik,
                        yasak_okuma
                    )
                )

            print("BASARILI: Yetkisiz Qdrant erisimi engellendi", rol)

        oturum("hekim", hekim)

        onceki_pg = len(
            gecmis_sorgular(con, hekim)
        )

        onceki_qdrant = sorgu_deposu.say()

        class BozukSorguDeposu:

            def __init__(self):
                self.sorgu_id = None

            def kaydet(self, sorgu_id, *args, **kwargs):

                self.sorgu_id = sorgu_id

                sorgu_deposu.kaydet(
                    sorgu_id, *args, **kwargs
                )

                raise RuntimeError(
                    "Yapay Qdrant yazma hatasi"
                )

            def sil(self, sorgu_id):

                sorgu_deposu.sil(sorgu_id)

        bozuk = BozukSorguDeposu()

        try:

            rrf_sorgu_kaydet(
                baglanti=con,
                hekim_id=hekim,
                filtre=filtre,
                sonuclar=[],
                yanit_suresi_ms=10,
                k=4,
                clip_vektoru=e0,
                biomedclip_vektoru=e1,
                surum="qdrant",
                qdrant_sorgu_deposu=bozuk
            )

        except RuntimeError as hata:

            assert str(hata) == "Yapay Qdrant yazma hatasi"

        else:

            raise AssertionError(
                "Qdrant yazma hatasi bekleniyordu."
            )

        assert bozuk.sorgu_id is not None

        assert len(
            gecmis_sorgular(con, hekim)
        ) == onceki_pg

        assert sorgu_deposu.say() == onceki_qdrant

        assert sorgu_deposu.oku(bozuk.sorgu_id) is None

        print("BASARILI: Qdrant hatasinda PostgreSQL rollback")
        print("BASARILI: Kismen yazilan Qdrant kaydi temizlendi")

        print("TUM QDRANT RRF ENTEGRASYON TESTLERI BASARILI")

    finally:

        istemci.close()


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
        / "014_rrf_sorgu_kayitlari.sql"
    ).read_text(encoding="utf-8-sig")
    sql_betigi = sql_test_govdesi(sql_betigi)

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

            rrf_kurulu = con.execute("""
                SELECT EXISTS (
                    SELECT 1
                    FROM information_schema.columns
                    WHERE table_schema = 'public'
                      AND table_name = 'sorgu'
                      AND column_name = 'sorgu_vektoru_biomedclip'
                ) AS kurulu
            """).fetchone()["kurulu"]

            if not rrf_kurulu:
                con.execute(sql_betigi)
                print("BASARILI: 014 gecici olarak uygulandi")
            else:
                print("BASARILI: Mevcut 014 semasi kullaniliyor")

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

            with con.transaction(force_rollback=True):

                assert yeniden_arama_bilgisi(
                    con, normal_id, hekim
                )["sorgu_turu"] == "goruntu"

                print("BASARILI: Eski goruntu sorgulariyla uyumluluk")

                parametreler = dict(
                    baglanti=con,
                    hekim_id=hekim,
                    model="clip",
                    filtre=filtre,
                    sonuclar=normal_sonuclar,
                    yanit_suresi_ms=100,
                    k=10,
                    sorgu_vektoru=clip,
                    sorgu_turu="metin"
                )

                metin_id = sorgu_kaydet(**parametreler)

                detay = sorgu_detayi(con, metin_id, hekim)

                assert detay["sorgu"]["filtreler"]["sorgu_turu"] == "metin"
                assert detay["sorgu"]["kaynak_goruntu_id"] is None

                print("BASARILI: Metin sorgusu kaydi")

                tekrar = yeniden_ara(
                    con, metin_id, hekim, {"pgvector": depo}
                )

                assert tekrar["sorgu_turu"] == "metin"

                assert [
                    s.goruntu_id for s in tekrar["sonuclar"]
                ] == [
                    s.goruntu_id for s in normal_sonuclar
                ]

                print("BASARILI: Metin sorgusunun yeniden calistirilmasi")

                qdrant_id = sorgu_kaydet(**(
                    parametreler | {
                        "surum": "qdrant",
                        "sorgu_vektoru": None
                    }
                ))

                assert con.execute("""
                    SELECT sorgu_vektoru IS NULL AS bos
                    FROM sorgu
                    WHERE sorgu_id = %s
                """, (qdrant_id,)).fetchone()["bos"]

                bilgi = yeniden_arama_bilgisi(
                    con, qdrant_id, hekim,
                    lambda sid, model: clip
                )

                assert bilgi["sorgu_turu"] == "metin"
                assert bilgi["surum"] == "qdrant"
                assert bilgi["model"] == "clip"

                print("BASARILI: Qdrant metin sorgusu kayit sozlesmesi")

                for hatali in (
                    {"sorgu_turu": "gecersiz"},
                    {"model": "biomedclip"},
                    {"kaynak_goruntu_id": gid}
                ):
                    try:
                        sorgu_kaydet(**(parametreler | hatali))
                    except ValueError:
                        pass
                    else:
                        raise AssertionError("Hatali metin sorgusu kabul edildi")

                print("BASARILI: Hatali metin sorgulari reddedildi")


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

            import sys

            if "--qdrant" in sys.argv:

                qdrant_kontrolu(
                    con,
                    oturum,
                    hekim,
                    diger_hekim,
                    hasta,
                    normal_sonuclar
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
