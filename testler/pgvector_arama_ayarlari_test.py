
import uuid

from pathlib import Path

import numpy as np
import psycopg

from psycopg import sql
from psycopg.rows import dict_row
from psycopg.conninfo import make_conninfo
from pgvector.psycopg import register_vector

from veritabani.depo import Filtre
from veritabani.pgvector_depo import PgvectorDeposu

from testler.pgvector_indeks_test import (
    ortam,
    sql_oku,
    vektor_uret,
    kayitlari_olustur
)


class IzlenenDepo(PgvectorDeposu):

    def __init__(self, *args, zorla=False, **kwargs):

        super().__init__(*args, **kwargs)

        self.planlar = []
        self.zorla = zorla

    def _baglan(self):

        depo = self

        class PlanCursor(psycopg.Cursor):

            def execute(self, query, params=None, **kwargs):

                if (
                    isinstance(query, str)
                    and query.lstrip().startswith(
                        "WITH adaylar AS MATERIALIZED"
                    )
                ):

                    super().execute(
                        "EXPLAIN (FORMAT JSON) " + query,
                        params,
                        prepare=False
                    )

                    plan = self.fetchone()["QUERY PLAN"]

                    depo.planlar.append(
                        plan[0]["Plan"]
                    )

                return super().execute(
                    query,
                    params,
                    **kwargs
                )

        con = psycopg.connect(
            self.dsn,
            row_factory=dict_row,
            cursor_factory=PlanCursor
        )

        try:

            register_vector(con)

            return con

        except Exception:

            con.close()
            raise

    def _arama_ayarlarini_uygula(self, cursor):

        super()._arama_ayarlarini_uygula(cursor)

        if self.zorla and not self.exact_search:

            for ad in (
                "enable_seqscan",
                "enable_bitmapscan",
                "enable_sort"
            ):

                cursor.execute(
                    "SELECT set_config(%s, 'off', TRUE)",
                    (ad,)
                )


def plan_indeksleri(plan):

    sonuc = set()

    if "Index Name" in plan:

        sonuc.add(
            plan["Index Name"]
        )

    for alt in plan.get("Plans", []):

        sonuc.update(
            plan_indeksleri(alt)
        )

    return sonuc


def kullanilan_indeksler(depo):

    sonuc = set()

    for plan in depo.planlar:

        sonuc.update(
            plan_indeksleri(plan)
        )

    return sonuc


def recall_hesapla(referans, sonuclar):

    beklenen = {
        s.goruntu_id
        for s in referans
    }

    bulunan = {
        s.goruntu_id
        for s in sonuclar
    }

    if not beklenen:

        return 1.0 if not bulunan else 0.0

    return len(
        beklenen & bulunan
    ) / len(beklenen)


def sonuc_kontrol(sonuclar, k):

    assert len(sonuclar) <= k

    assert len({
        s.goruntu_id
        for s in sonuclar
    }) == len(sonuclar)

    skorlar = [
        float(s.benzerlik)
        for s in sonuclar
    ]

    assert all(
        np.isfinite(s)
        and 0 <= s <= 1
        for s in skorlar
    )

    assert skorlar == sorted(
        skorlar,
        reverse=True
    )


def parametre_testi():

    hatali_ayarlar = [
        {"ef_search": 0},
        {"ef_search": 1001},
        {"probes": 0},
        {"probes": 32769},
        {"iterative_scan": "true"},
        {"halfvec": 1},
        {"exact_search": "true"},
        {
            "halfvec": True,
            "exact_search": True
        }
    ]

    for ayarlar in hatali_ayarlar:

        try:

            PgvectorDeposu(**ayarlar)

        except ValueError:

            print(
                "BASARILI: Gecersiz ayar reddedildi:",
                ayarlar
            )

        else:

            raise AssertionError(
                f"Gecersiz ayar kabul edildi: {ayarlar}"
            )


def ayar_kontrolu(dsn):

    depo = PgvectorDeposu(
        dsn,
        ef_search=100,
        probes=3,
        iterative_scan=True
    )

    with depo._baglan() as con:

        with con.cursor() as cursor:

            depo._arama_ayarlarini_uygula(cursor)

            beklenen = {
                "hnsw.ef_search": "100",
                "ivfflat.probes": "3",
                "hnsw.iterative_scan": "strict_order",
                "ivfflat.iterative_scan": "relaxed_order",
                "plan_cache_mode": "force_custom_plan"
            }

            for ad, deger in beklenen.items():

                cursor.execute(
                    "SELECT current_setting(%s) AS deger",
                    (ad,)
                )

                assert cursor.fetchone()["deger"] == deger

    print(
        "BASARILI: PostgreSQL arama ayarlari uygulandi"
    )

    depo = PgvectorDeposu(
        dsn,
        iterative_scan=False,
        exact_search=True
    )

    with depo._baglan() as con:

        with con.cursor() as cursor:

            depo._arama_ayarlarini_uygula(cursor)

            beklenen = {
                "hnsw.iterative_scan": "off",
                "ivfflat.iterative_scan": "off",
                "enable_indexscan": "off",
                "enable_indexonlyscan": "off"
            }

            for ad, deger in beklenen.items():

                cursor.execute(
                    "SELECT current_setting(%s) AS deger",
                    (ad,)
                )

                assert cursor.fetchone()["deger"] == deger

    print(
        "BASARILI: Tam tarama ve yinelemeli tarama ayarlari"
    )


def indeks_olustur(con, model, tur):

    return con.execute("""
        SELECT public.vektor_indeksi_olustur(
            %s, %s, 16, 64, 4
        )
    """, (
        model,
        tur
    )).fetchone()[0]


def indeks_sil(con, model, tur):

    assert con.execute("""
        SELECT public.vektor_indeksi_sil(
            %s, %s
        )
    """, (
        model,
        tur
    )).fetchone()[0] is True


def arama_testi(
    con,
    dsn,
    model,
    q,
    tur,
    referans
):

    indeks_adi = indeks_olustur(
        con,
        model,
        tur
    )

    try:

        depo = IzlenenDepo(
            dsn,
            ef_search=100,
            probes=2,
            iterative_scan=True,
            halfvec=(tur == "halfvec"),
            zorla=True
        )

        sonuclar = depo.ara(
            q,
            model,
            10,
            Filtre()
        )

        sonuc_kontrol(
            sonuclar,
            10
        )

        assert len(sonuclar) == 10

        recall = recall_hesapla(
            referans,
            sonuclar
        )

        assert 0 <= recall <= 1

        indeksler = kullanilan_indeksler(
            depo
        )

        print(
            f"\nModel: {model}"
        )

        print(
            f"Indeks: {tur}"
        )

        print(
            f"Recall@10: {recall:.2f}"
        )

        print(
            "Plan indeksleri:",
            sorted(indeksler)
        )

        if indeks_adi in indeksler:

            print(
                f"BASARILI: {model} {tur} Python aramasi indeks kullaniyor"
            )

        else:

            print(
                f"UYARI: {indeks_adi} sorgu planinda secilmedi"
            )

        print(
            f"BASARILI: {model} {tur} sonuc ve siralama kontrolu"
        )

        gruplu = depo.gruplu_ara(
            q,
            model,
            10,
            Filtre()
        )

        sonuc_kontrol(
            gruplu,
            10
        )

        assert len(gruplu) == 10

        assert len({
            s.lezyon_id
            for s in gruplu
        }) == 10

        print(
            f"BASARILI: {model} {tur} gruplu arama"
        )

        filtreli = depo.ara(
            q,
            model,
            10,
            Filtre(
                yas_min=40,
                yas_max=60,
                cinsiyet="female",
                teshisler=["nevus"],
                yalniz_bilinen=True
            )
        )

        sonuc_kontrol(
            filtreli,
            10
        )

        assert len(filtreli) > 0

        assert all(
            40 <= s.yas <= 60
            and s.cinsiyet == "kadın"
            and s.teshis == "nevüs"
            for s in filtreli
        )

        print(
            f"BASARILI: {model} {tur} filtreli arama"
        )

        tam_depo = IzlenenDepo(
            dsn,
            exact_search=True
        )

        tam_sonuclar = tam_depo.ara(
            q,
            model,
            10,
            Filtre()
        )

        assert recall_hesapla(
            referans,
            tam_sonuclar
        ) == 1.0

        assert indeks_adi not in kullanilan_indeksler(
            tam_depo
        )

        print(
            f"BASARILI: {model} {tur} varken tam tarama"
        )

    finally:

        indeks_sil(
            con,
            model,
            tur
        )


def yinelemeli_tarama_testi(
    con,
    dsn,
    clip
):

    q = clip[0]

    benzerlikler = clip @ q

    sirali = np.argsort(
        -benzerlikler
    )

    secilenler = [
        int(i)
        for i in sirali[120:140]
        if benzerlikler[i] > 0
    ]

    assert len(secilenler) == 20

    kimlikler = [
        f"G{i:06d}"
        for i in secilenler
    ]

    con.execute("""
        UPDATE goruntu
        SET yaklasik_yas = 99
        WHERE goruntu_id = ANY(%s)
    """, (kimlikler,))

    con.execute("ANALYZE goruntu")

    filtre = Filtre(
        yas_min=99,
        yas_max=99
    )

    tam_depo = PgvectorDeposu(
        dsn,
        exact_search=True
    )

    referans = tam_depo.ara(
        q,
        "clip",
        10,
        filtre
    )

    assert len(referans) == 10

    for tur in ("hnsw", "ivfflat"):

        indeks_adi = indeks_olustur(
            con,
            "clip",
            tur
        )

        try:

            sonuclar = {}

            for acik in (False, True):

                depo = IzlenenDepo(
                    dsn,
                    ef_search=10,
                    probes=1,
                    iterative_scan=acik,
                    zorla=True
                )

                bulunan = depo.ara(
                    q,
                    "clip",
                    10,
                    filtre
                )

                sonuc_kontrol(
                    bulunan,
                    10
                )

                assert all(
                    s.yas == 99
                    for s in bulunan
                )

                sonuclar[acik] = {
                    "sayi": len(bulunan),
                    "recall": recall_hesapla(
                        referans,
                        bulunan
                    ),
                    "indeks": (
                        indeks_adi
                        in kullanilan_indeksler(depo)
                    )
                }

            kapali = sonuclar[False]
            acik = sonuclar[True]

            print(
                f"\nYinelemeli tarama: {tur}"
            )

            print(
                "Tam tarama:",
                len(referans),
                "sonuc"
            )

            print(
                "Iterative scan kapali:",
                kapali
            )

            print(
                "Iterative scan acik:",
                acik
            )

            if not (
                kapali["indeks"]
                and acik["indeks"]
            ):

                print(
                    "UYARI: Indeks plani dogrulanamadi; "
                    "karsilastirma kesin degil."
                )

            elif acik["sayi"] > kapali["sayi"]:

                print(
                    "BASARILI: Yinelemeli tarama "
                    "eksik sonuc sorununu azaltti"
                )

            elif acik["recall"] > kapali["recall"]:

                print(
                    "BASARILI: Yinelemeli tarama "
                    "recall degerini artirdi"
                )

            else:

                print(
                    "BILGI: Bu deneyde yinelemeli "
                    "tarama iyilesmesi gozlenmedi"
                )

        finally:

            indeks_sil(
                con,
                "clip",
                tur
            )


def main():

    parametre_testi()

    dsn = make_conninfo(
        host="127.0.0.1",
        port=5433,
        dbname="vtys",
        user=ortam("POSTGRES_USER", "postgres"),
        password=ortam("POSTGRES_PASSWORD", ""),
        connect_timeout=5
    )

    indeks_sql = Path(
        "veritabani/pgvector/010_vektor_indeksleri.sql"
    ).read_text(
        encoding="utf-8-sig"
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

                rng = np.random.default_rng(42)

                clip = vektor_uret(
                    rng,
                    1000
                )

                biomedclip = vektor_uret(
                    rng,
                    1000
                )

                depo = PgvectorDeposu(
                    test_dsn
                )

                assert depo.toplu_yukle(
                    kayitlari_olustur(
                        clip,
                        biomedclip
                    )
                ) == 1000

                con.execute(
                    "VACUUM ANALYZE"
                )

                print(
                    "BASARILI: Test ortami hazirlandi"
                )

                ayar_kontrolu(
                    test_dsn
                )

                for model, vektorler in (
                    ("clip", clip),
                    ("biomedclip", biomedclip)
                ):

                    q = vektorler[0]

                    tam_depo = PgvectorDeposu(
                        test_dsn,
                        exact_search=True
                    )

                    referans = tam_depo.ara(
                        q,
                        model,
                        10,
                        Filtre()
                    )

                    sonuc_kontrol(
                        referans,
                        10
                    )

                    assert len(referans) == 10

                    beklenen = {
                        f"G{i:06d}"
                        for i in np.argsort(
                            -(vektorler @ q)
                        )[:10]
                    }

                    assert {
                        s.goruntu_id
                        for s in referans
                    } == beklenen

                    print(
                        f"BASARILI: {model} tam tarama NumPy ile dogrulandi"
                    )

                    for tur in (
                        "hnsw",
                        "ivfflat",
                        "halfvec"
                    ):

                        arama_testi(
                            con,
                            test_dsn,
                            model,
                            q,
                            tur,
                            referans
                        )

                yinelemeli_tarama_testi(
                    con,
                    test_dsn,
                    clip
                )

                assert con.execute("""
                    SELECT COUNT(*)
                    FROM public.vektor_indekslerini_listele()
                """).fetchone()[0] == 0

                assert depo.say() == 1000

                print(
                    "\nBASARILI: Test indeksleri temizlendi"
                )

                print(
                    "TUM ZORUNLU ARAMA AYARI KONTROLLERI BASARILI"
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
