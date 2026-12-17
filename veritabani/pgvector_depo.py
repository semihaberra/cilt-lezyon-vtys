
import os

import psycopg
import numpy as np
import pandas as pd

from dotenv import load_dotenv
from pgvector.psycopg import register_vector
from psycopg.rows import dict_row
from typing import Any, Iterable, Sequence

from veritabani.depo import VakaDeposu, Filtre, Sonuc
from veritabani.pgvector_islemler import PgvectorIslemleri


load_dotenv()


class PgvectorDeposu(PgvectorIslemleri, VakaDeposu):

    def __init__(
        self,
        dsn: str | None = None,
        *,
        ef_search: int = 40,
        probes: int = 10,
        iterative_scan: bool = True,
        halfvec: bool = False,
        exact_search: bool = False
    ):

        if type(ef_search) is not int or not 1 <= ef_search <= 1000:
            raise ValueError("Gecersiz ef_search degeri.")

        if type(probes) is not int or not 1 <= probes <= 32768:
            raise ValueError("Gecersiz probes degeri.")

        if not all(type(v) is bool for v in (
            iterative_scan, halfvec, exact_search
        )):
            raise ValueError("Arama ayarlari boolean olmali.")

        if halfvec and exact_search:
            raise ValueError(
                "Tam hassasiyetli aramada halfvec kullanilamaz."
            )

        self.dsn = dsn or os.getenv("POSTGRES_DSN")
        self.kopyalari_dahil = False
        self.ef_search = ef_search
        self.probes = probes
        self.iterative_scan = iterative_scan
        self.halfvec = halfvec
        self.exact_search = exact_search

    def _baglan(self):

        baglanti = psycopg.connect(
            self.dsn or "",
            row_factory=dict_row
        )

        try:
            register_vector(baglanti)
            return baglanti

        except Exception:
            baglanti.close()
            raise

    def _arama_ayarlarini_uygula(self, cursor):

        ayarlar = {
            "hnsw.ef_search": str(self.ef_search),
            "ivfflat.probes": str(self.probes),
            "hnsw.iterative_scan": (
                "strict_order"
                if self.iterative_scan
                else "off"
            ),
            "ivfflat.iterative_scan": (
                "relaxed_order"
                if self.iterative_scan
                else "off"
            ),
            "plan_cache_mode": "force_custom_plan"
        }

        if self.exact_search:

            ayarlar.update({
                "enable_indexscan": "off",
                "enable_indexonlyscan": "off"
            })

        for ad, deger in ayarlar.items():

            cursor.execute(
                "SELECT set_config(%s, %s, TRUE)",
                (ad, deger)
            )

    def _ara(
        self,
        vektor: Sequence[float],
        model: str,
        k: int,
        filtre: Filtre,
        gruplu: bool = False
    ) -> list[Sonuc]:

        if k <= 0:
            raise ValueError("Sonuc sayisi pozitif olmalidir.")

        q = np.asarray(vektor, dtype=np.float32)

        if q.ndim != 1 or not np.all(np.isfinite(q)):
            raise ValueError("Gecersiz sorgu vektoru.")

        norm = np.linalg.norm(q)

        if norm == 0 or not np.isfinite(norm):
            raise ValueError("Gecersiz vektor uzunlugu.")

        q = q / norm

        with self._baglan() as baglanti:
            with baglanti.cursor() as cursor:

                self._arama_ayarlarini_uygula(cursor)

                cursor.execute("""
                    SELECT model_id, vektor_boyutu
                    FROM model
                    WHERE LOWER(ad) = LOWER(%s)
                """, (model,))

                modeller = cursor.fetchall()

                if len(modeller) != 1:
                    raise ValueError(
                        f"Model bulunamadi veya belirsiz: {model}"
                    )

                model_bilgisi = modeller[0]

                if len(q) != model_bilgisi["vektor_boyutu"]:
                    raise ValueError("Vektor boyutu uyumsuz.")

                if self.halfvec and len(q) != 512:
                    raise ValueError("Halfvec boyutu 512 olmali.")

                kosullar = [
                    "v.model_id = %(model_id)s"
                ]

                parametreler = {
                    "q": q,
                    "model_id": model_bilgisi["model_id"],
                    "k": k
                }

                if not self.kopyalari_dahil:
                    kosullar.append("g.kopya_mi = FALSE")

                if filtre.yas_min is not None:

                    kosullar.append(
                        "g.yaklasik_yas >= %(yas_min)s"
                    )

                    parametreler["yas_min"] = filtre.yas_min

                if filtre.yas_max is not None:

                    kosullar.append(
                        "g.yaklasik_yas <= %(yas_max)s"
                    )

                    parametreler["yas_max"] = filtre.yas_max

                if filtre.cinsiyet:

                    cinsiyet = (
                        filtre.cinsiyet.strip()
                        .lower()
                        .replace("ı", "i")
                    )

                    cinsiyet_sozlugu = {
                        "erkek": "male",
                        "kadin": "female",
                        "male": "male",
                        "female": "female"
                    }

                    if cinsiyet in ["bilinmiyor", "unknown"]:

                        kosullar.append(
                            "g.cinsiyet_kod IS NULL"
                        )

                    elif cinsiyet in cinsiyet_sozlugu:

                        kosullar.append(
                            "g.cinsiyet_kod = %(cinsiyet)s"
                        )

                        parametreler["cinsiyet"] = (
                            cinsiyet_sozlugu[cinsiyet]
                        )

                    elif cinsiyet not in ["hepsi", "all"]:

                        raise ValueError(
                            "Gecersiz cinsiyet filtresi."
                        )

                if filtre.bolge:

                    kosullar.append(
                        "(b.bolge_id = %(bolge)s "
                        "OR b.ad = %(bolge)s)"
                    )

                    parametreler["bolge"] = filtre.bolge

                if filtre.teshisler:

                    kosullar.append(
                        "(t.teshis_id = ANY(%(teshisler)s) "
                        "OR t.ad = ANY(%(teshisler)s))"
                    )

                    parametreler["teshisler"] = filtre.teshisler

                if filtre.yalniz_bilinen:

                    kosullar.append(
                        "t.teshis_id <> %(bilinmeyen_teshis)s"
                    )

                    parametreler["bilinmeyen_teshis"] = "unknown"

                if filtre.haric_lezyon:

                    kosullar.append(
                        "l.lezyon_id <> %(haric_lezyon)s"
                    )

                    parametreler["haric_lezyon"] = (
                        filtre.haric_lezyon
                    )

                if filtre.haric_hasta:

                    kosullar.append(
                        "l.hasta_id IS DISTINCT FROM %(haric_hasta)s"
                    )

                    parametreler["haric_hasta"] = filtre.haric_hasta

                esik = (
                    filtre.min_benzerlik
                    if filtre.min_benzerlik is not None
                    else 0.0
                )

                if not 0 <= esik <= 1:

                    raise ValueError(
                        "Benzerlik esigi 0-1 arasinda olmali."
                    )

                kosullar.append(
                    "(v.vektor <=> %(q)s) <= 1 - %(min_benzerlik)s"
                )

                parametreler["min_benzerlik"] = esik

                where_sql = " AND ".join(kosullar)

                if self.halfvec:

                    uzaklik_sql = (
                        "v.vektor::halfvec(512) "
                        "<=> %(q)s::halfvec(512)"
                    )

                else:

                    uzaklik_sql = "v.vektor <=> %(q)s"

                temel_sorgu = f"""
                    SELECT
                        g.goruntu_id,
                        l.lezyon_id,
                        1 - (v.vektor <=> %(q)s) AS benzerlik,
                        t.ad AS teshis,
                        l.kotu_huylu,
                        g.yaklasik_yas::DOUBLE PRECISION AS yas,
                        CASE g.cinsiyet_kod
                            WHEN 'male' THEN 'erkek'
                            WHEN 'female' THEN 'kadın'
                            ELSE 'bilinmiyor'
                        END AS cinsiyet,
                        COALESCE(b.ad, 'bilinmiyor') AS bolge,
                        g.dosya_yolu

                    FROM goruntu_vektoru v

                    JOIN goruntu g
                        ON v.goruntu_id = g.goruntu_id

                    JOIN lezyon l
                        ON g.lezyon_id = l.lezyon_id

                    JOIN teshis t
                        ON l.teshis_id = t.teshis_id

                    LEFT JOIN anatomik_bolge b
                        ON l.bolge_id = b.bolge_id

                    WHERE {where_sql}

                    ORDER BY {uzaklik_sql}
                """

                if gruplu:

                    parametreler["aday_limit"] = max(50, k * 5)

                    sorgu = f"""
                        WITH adaylar AS MATERIALIZED (
                            {temel_sorgu}
                            LIMIT %(aday_limit)s
                        ),
                        tekil_lezyonlar AS (
                            SELECT DISTINCT ON (lezyon_id) *
                            FROM adaylar
                            ORDER BY
                                lezyon_id,
                                benzerlik DESC,
                                goruntu_id
                        )
                        SELECT *
                        FROM tekil_lezyonlar
                        ORDER BY benzerlik DESC, goruntu_id
                        LIMIT %(k)s
                    """

                else:

                    parametreler["aday_limit"] = (
                        max(50, k * 5)
                        if self.halfvec
                        else k
                    )

                    sorgu = f"""
                        WITH adaylar AS MATERIALIZED (
                            {temel_sorgu}
                            LIMIT %(aday_limit)s
                        )
                        SELECT *
                        FROM adaylar
                        ORDER BY benzerlik DESC, goruntu_id
                        LIMIT %(k)s
                    """

                cursor.execute(
                    sorgu,
                    parametreler,
                    prepare=False
                )

                satirlar = cursor.fetchall()

                if gruplu and len(satirlar) < k:

                    parametreler["aday_limit"] = None

                    cursor.execute(
                        sorgu,
                        parametreler,
                        prepare=False
                    )

                    satirlar = cursor.fetchall()

                return [
                    Sonuc(**satir)
                    for satir in satirlar
                ]

    def ara(
        self,
        vektor: Sequence[float],
        model: str,
        k: int,
        filtre: Filtre
    ) -> list[Sonuc]:

        return self._ara(
            vektor, model, k, filtre,
            gruplu=False
        )

    def gruplu_ara(
        self,
        vektor: Sequence[float],
        model: str,
        k: int,
        filtre: Filtre
    ) -> list[Sonuc]:

        return self._ara(
            vektor, model, k, filtre,
            gruplu=True
        )

    def olasi_kopyalar(
        self,
        model: str = "clip",
        esik: float = 0.99,
        *,
        komsu_sayisi: int = 10
    ) -> list[dict]:

        from veritabani.kopya_tespiti import ortak_olasi_kopyalar

        return ortak_olasi_kopyalar(
            self,
            model=model,
            esik=esik,
            komsu_sayisi=komsu_sayisi
        )

    def say(self, kopyalar_dahil: bool = False) -> int:

        with self._baglan() as baglanti:
            with baglanti.cursor() as cursor:

                cursor.execute("""
                    SELECT COUNT(DISTINCT g.goruntu_id) AS sayi
                    FROM goruntu g
                    JOIN goruntu_vektoru v
                        ON g.goruntu_id = v.goruntu_id
                    WHERE (%s OR g.kopya_mi = FALSE)
                """, (kopyalar_dahil,))

                return cursor.fetchone()["sayi"]

    def secenekler(
        self,
        kod_sutunu: str,
        ad_sutunu: str
    ) -> dict[str, str]:

        sorgular = {
            ("cinsiyet_kod", "cinsiyet"): """
                SELECT DISTINCT
                    g.cinsiyet_kod AS kod,
                    CASE g.cinsiyet_kod
                        WHEN 'male' THEN 'erkek'
                        WHEN 'female' THEN 'kadın'
                    END AS ad
                FROM goruntu g
                WHERE (%s OR g.kopya_mi = FALSE)
                  AND g.cinsiyet_kod IN ('male', 'female')
                ORDER BY ad, kod
            """,

            ("bolge_kod", "bolge"): """
                SELECT DISTINCT
                    b.bolge_id AS kod,
                    b.ad AS ad
                FROM goruntu g
                JOIN lezyon l
                    ON g.lezyon_id = l.lezyon_id
                JOIN anatomik_bolge b
                    ON l.bolge_id = b.bolge_id
                WHERE (%s OR g.kopya_mi = FALSE)
                ORDER BY ad, kod
            """,

            ("teshis_kod", "teshis"): """
                SELECT DISTINCT
                    t.teshis_id AS kod,
                    t.ad AS ad
                FROM goruntu g
                JOIN lezyon l
                    ON g.lezyon_id = l.lezyon_id
                JOIN teshis t
                    ON l.teshis_id = t.teshis_id
                WHERE (%s OR g.kopya_mi = FALSE)
                ORDER BY ad, kod
            """
        }

        sorgu = sorgular.get((kod_sutunu, ad_sutunu))

        if sorgu is None:
            raise ValueError("Gecersiz filtre secenegi.")

        with self._baglan() as baglanti:
            with baglanti.cursor() as cursor:

                cursor.execute(
                    sorgu,
                    (self.kopyalari_dahil,)
                )

                return {
                    satir["kod"]: satir["ad"]
                    for satir in cursor.fetchall()
                }

    @staticmethod
    def _temiz(deger):

        if deger is None or pd.isna(deger):
            return None

        if hasattr(deger, "item"):
            deger = deger.item()

        if isinstance(deger, str):

            deger = deger.strip()

            if not deger:
                return None

        return deger

    @staticmethod
    def _biriktir(tablo, kimlik, degerler):

        if kimlik not in tablo:

            tablo[kimlik] = degerler
            return

        eski = tablo[kimlik]
        yeni = []

        for a, b in zip(eski, degerler):

            if a is not None and b is not None and a != b:

                raise ValueError(
                    f"Celiskili ust veri: {kimlik}"
                )

            yeni.append(a if a is not None else b)

        tablo[kimlik] = tuple(yeni)

    @staticmethod
    def _tablo_yukle(cursor, tablo, sutunlar, kayitlar, yalnizca_yeni=False):

        if not kayitlar:
            return

        gecici = f"_yukle_{tablo}"
        alanlar = ", ".join(sutunlar)
        pk = sutunlar[0]

        # yalnizca_yeni (FR-64 ice aktarma): ON CONFLICT yok; var olan kimlik
        # benzersizlik hatasi (23505) verir ve islem tumuyle geri alinir.
        # Denetim ile yazma arasinda ayni kimlik eklenmisse ustune yazilmaz.
        cakisma = "" if yalnizca_yeni else f"ON CONFLICT ({pk}) DO NOTHING"

        cursor.execute(f"""
            CREATE TEMP TABLE {gecici}
            ON COMMIT DROP AS
            SELECT {alanlar}
            FROM {tablo}
            WITH NO DATA
        """)

        with cursor.copy(f"""
            COPY {gecici} ({alanlar})
            FROM STDIN
        """) as copy:

            for kimlik, degerler in kayitlar.items():

                copy.write_row((kimlik, *degerler))

        cursor.execute(f"""
            INSERT INTO {tablo} ({alanlar})
            SELECT {alanlar}
            FROM {gecici}
            WHERE TRUE
            {cakisma}
        """)

        eski_alanlar = ", ".join(
            f"t.{s}" for s in sutunlar[1:]
        )

        yeni_alanlar = ", ".join(
            f"g.{s}" for s in sutunlar[1:]
        )

        cursor.execute(f"""
            SELECT g.{pk} AS kimlik
            FROM {gecici} g
            JOIN {tablo} t
                ON t.{pk} = g.{pk}
            WHERE ROW({eski_alanlar})
                IS DISTINCT FROM ROW({yeni_alanlar})
            LIMIT 1
        """)

        celiski = cursor.fetchone()

        if celiski:

            raise ValueError(
                f"{tablo} tablosunda celiski: "
                f"{celiski['kimlik']}"
            )

    def toplu_yukle(
        self,
        kayitlar: Iterable[Any],
        *,
        yalnizca_yeni: bool = False
    ) -> int:

        hastalar = {}
        teshisler = {}
        bolgeler = {}
        lezyonlar = {}
        goruntuler = {}

        with self._baglan() as baglanti:
            with baglanti.cursor() as cursor:

                cursor.execute("""
                    SELECT model_id, ad, vektor_boyutu
                    FROM model
                    WHERE LOWER(ad) IN ('clip', 'biomedclip')
                """)

                model_satirlari = cursor.fetchall()

                modeller = {
                    m["ad"].lower(): m
                    for m in model_satirlari
                }

                if (
                    len(model_satirlari) != 2
                    or set(modeller) != {"clip", "biomedclip"}
                ):

                    raise ValueError(
                        "CLIP ve BiomedCLIP modelleri "
                        "once model tablosuna eklenmelidir."
                    )

                cursor.execute("""
                    CREATE TEMP TABLE _yukle_vektor (
                        goruntu_id VARCHAR(255),
                        model_id INTEGER,
                        vektor VECTOR(512)
                    ) ON COMMIT DROP
                """)

                with cursor.copy("""
                    COPY _yukle_vektor
                        (goruntu_id, model_id, vektor)
                    FROM STDIN WITH (FORMAT BINARY)
                """) as copy:

                    copy.set_types([
                        "varchar",
                        "int4",
                        "vector"
                    ])

                    for kayit in kayitlar:

                        veri = {
                            k: self._temiz(v)
                            for k, v in kayit.items()
                            if k != "vektorler"
                        }

                        gid = veri.get("goruntu_id")
                        lid = veri.get("lezyon_id")
                        hid = veri.get("hasta_id")
                        tid = veri.get("teshis_kod")
                        bid = veri.get("bolge_kod")
                        kaynak = veri.get("veri_seti")
                        yas = veri.get("yas")
                        cinsiyet = veri.get("cinsiyet_kod")
                        yol = veri.get("dosya_yolu")
                        kotu_huylu = veri.get("kotu_huylu")
                        kopya_mi = veri.get("kopya_mi")
                        asil_id = veri.get("kopya_asil_id")

                        if not all([
                            gid, lid, tid, kaynak, yol,
                            veri.get("teshis")
                        ]):

                            raise ValueError(
                                f"Eksik zorunlu alan: {gid}"
                            )

                        if gid in goruntuler:

                            raise ValueError(
                                f"Tekrarlanan goruntu: {gid}"
                            )

                        if kaynak not in [
                            "isic2020", "ham10000"
                        ]:

                            raise ValueError(
                                f"Gecersiz veri seti: {gid}"
                            )

                        if kaynak == "isic2020" and not hid:

                            raise ValueError(
                                f"Hasta kimligi eksik: {gid}"
                            )

                        if yas is not None:

                            yas = float(yas)

                            if not 0 <= yas <= 120:

                                raise ValueError(
                                    f"Gecersiz yas: {gid}"
                                )

                        if cinsiyet in [
                            "unknown", "bilinmiyor"
                        ]:

                            cinsiyet = None

                        if cinsiyet not in [
                            None, "male", "female"
                        ]:

                            raise ValueError(
                                f"Gecersiz cinsiyet: {gid}"
                            )

                        if not isinstance(kotu_huylu, bool):

                            raise ValueError(
                                f"Gecersiz kotu huylu bilgisi: {gid}"
                            )

                        if not isinstance(kopya_mi, bool):

                            raise ValueError(
                                f"Gecersiz kopya bilgisi: {gid}"
                            )

                        if (
                            (kopya_mi and not asil_id)
                            or (not kopya_mi and asil_id)
                            or asil_id == gid
                        ):

                            raise ValueError(
                                f"Gecersiz kopya eslesmesi: {gid}"
                            )

                        if (
                            "dosya_var" in veri
                            and veri["dosya_var"] is not True
                        ):

                            raise ValueError(
                                f"Goruntu dosyasi eksik: {gid}"
                            )

                        if hid:

                            self._biriktir(
                                hastalar,
                                hid,
                                (cinsiyet, kaynak)
                            )

                        self._biriktir(
                            teshisler,
                            tid,
                            (
                                veri["teshis"],
                                kotu_huylu
                            )
                        )

                        if bid:

                            if not veri.get("bolge"):

                                raise ValueError(
                                    f"Bolge adi eksik: {gid}"
                                )

                            self._biriktir(
                                bolgeler,
                                bid,
                                (veri["bolge"],)
                            )

                        self._biriktir(
                            lezyonlar,
                            lid,
                            (
                                kotu_huylu,
                                hid,
                                tid,
                                bid
                            )
                        )

                        goruntuler[gid] = (
                            yas,
                            yol,
                            kaynak,
                            cinsiyet,
                            veri.get("genislik"),
                            veri.get("yukseklik"),
                            lid,
                            kopya_mi,
                            asil_id
                        )

                        vektorler = kayit.get("vektorler") or {}

                        if set(vektorler) != set(modeller):

                            raise ValueError(
                                f"Iki modelin vektoru gerekli: {gid}"
                            )

                        for ad, vektor in vektorler.items():

                            v = np.asarray(
                                vektor,
                                dtype=np.float32
                            )

                            boyut = modeller[ad]["vektor_boyutu"]

                            if (
                                v.shape != (boyut,)
                                or not np.all(np.isfinite(v))
                            ):

                                raise ValueError(
                                    f"Gecersiz vektor: {gid}/{ad}"
                                )

                            if not np.isclose(
                                np.linalg.norm(v),
                                1.0,
                                atol=1e-3
                            ):

                                raise ValueError(
                                    f"Normalize olmayan vektor: "
                                    f"{gid}/{ad}"
                                )

                            copy.write_row((
                                gid,
                                modeller[ad]["model_id"],
                                v
                            ))

                self._tablo_yukle(
                    cursor,
                    "kaynak_hasta",
                    [
                        "hasta_id",
                        "cinsiyet",
                        "kaynak_veri_seti"
                    ],
                    hastalar
                )

                self._tablo_yukle(
                    cursor,
                    "teshis",
                    [
                        "teshis_id",
                        "ad",
                        "kotu_huylu_mu"
                    ],
                    teshisler
                )

                self._tablo_yukle(
                    cursor,
                    "anatomik_bolge",
                    [
                        "bolge_id",
                        "ad"
                    ],
                    bolgeler
                )

                self._tablo_yukle(
                    cursor,
                    "lezyon",
                    [
                        "lezyon_id",
                        "kotu_huylu",
                        "hasta_id",
                        "teshis_id",
                        "bolge_id"
                    ],
                    lezyonlar
                )

                self._tablo_yukle(
                    cursor,
                    "goruntu",
                    [
                        "goruntu_id",
                        "yaklasik_yas",
                        "dosya_yolu",
                        "veri_seti",
                        "cinsiyet_kod",
                        "genislik",
                        "yukseklik",
                        "lezyon_id",
                        "kopya_mi",
                        "kopya_asil_id"
                    ],
                    goruntuler,
                    yalnizca_yeni=yalnizca_yeni
                )

                if goruntuler:

                    cursor.execute("""
                        SELECT g.goruntu_id
                        FROM _yukle_goruntu g
                        LEFT JOIN goruntu a
                            ON g.kopya_asil_id = a.goruntu_id
                        WHERE g.kopya_mi
                            AND (
                                a.goruntu_id IS NULL
                                OR a.kopya_mi
                            )
                        LIMIT 1
                    """)

                    if cursor.fetchone():

                        raise ValueError(
                            "Gecersiz asil goruntu kaydi."
                        )

                vektor_cakisma = (
                    "" if yalnizca_yeni else
                    "ON CONFLICT (goruntu_id, model_id) DO UPDATE SET "
                    "vektor = EXCLUDED.vektor, olusturma = CURRENT_TIMESTAMP"
                )

                cursor.execute(f"""
                    INSERT INTO goruntu_vektoru (
                        goruntu_id,
                        model_id,
                        vektor
                    )
                    SELECT
                        goruntu_id,
                        model_id,
                        vektor
                    FROM _yukle_vektor
                    WHERE TRUE
                    {vektor_cakisma}
                """)

        return len(goruntuler)
