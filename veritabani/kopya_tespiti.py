
import math

import numpy as np

from veritabani.pgvector_depo import PgvectorDeposu


def _kopya_tara(
    depo: PgvectorDeposu,
    model: str = "clip",
    esik: float = 0.99,
    komsu_sayisi: int = 10,
    ornek_sayisi: int | None = None,
    tohum: int = 42,
    bilinenleri_dahil: bool = False,
    plan: bool = False,
    kopyasiz: bool = False
):

    if (
        not math.isfinite(esik)
        or not 0 <= esik <= 1
    ):
        raise ValueError(
            "Benzerlik esigi 0-1 arasinda olmali."
        )

    if (
        type(komsu_sayisi) is not int
        or komsu_sayisi <= 0
    ):
        raise ValueError(
            "Komsu sayisi pozitif olmali."
        )

    if ornek_sayisi is not None:

        if (
            type(ornek_sayisi) is not int
            or ornek_sayisi <= 0
        ):
            raise ValueError(
                "Ornek sayisi pozitif olmali."
            )

    if type(tohum) is not int:
        raise ValueError(
            "Tohum tam sayi olmali."
        )

    if type(bilinenleri_dahil) is not bool:
        raise ValueError(
            "Kopya tercihi boolean olmali."
        )

    if depo.halfvec:
        raise ValueError(
            "Kopya tespitinde tam hassasiyetli "
            "vektorler kullanilmalidir."
        )

    with depo._baglan() as con:

        with con.cursor() as cursor:

            depo._arama_ayarlarini_uygula(
                cursor
            )

            model_bilgisi = depo._model_bilgisi(
                cursor,
                model
            )

            model_id = int(
                model_bilgisi["model_id"]
            )

            if ornek_sayisi is None:

                siralama = "v.goruntu_id"

            else:

                siralama = """
                    MD5(
                        v.goruntu_id
                        || ':'
                        || %(tohum)s::TEXT
                    ),
                    v.goruntu_id
                """

            ortak_sutun = ", BOOL_OR(ayni_lezyon) AS ayni_lezyon" if kopyasiz else ""

            sorgu = f"""
                WITH kaynaklar AS MATERIALIZED (

                    SELECT
                        v.goruntu_id,
                        v.vektor,
                        g.lezyon_id,
                        COALESCE(
                            g.kopya_asil_id,
                            g.goruntu_id
                        ) AS asil_id

                    FROM goruntu_vektoru v

                    JOIN goruntu g
                        ON g.goruntu_id = v.goruntu_id

                    WHERE v.model_id = {model_id}
                      AND (%(kopyasiz)s = FALSE OR g.kopya_mi = FALSE)

                    ORDER BY {siralama}

                    LIMIT %(ornek_sayisi)s

                ),

                adaylar AS (

                    SELECT

                        LEAST(
                            kaynak.goruntu_id,
                            komsu.goruntu_id
                        ) AS goruntu_id_1,

                        GREATEST(
                            kaynak.goruntu_id,
                            komsu.goruntu_id
                        ) AS goruntu_id_2,

                        komsu.uzaklik,
                        (kaynak.lezyon_id = komsu.lezyon_id) AS ayni_lezyon,

                        (
                            kaynak.asil_id
                            = komsu.asil_id
                        ) AS bilinen_kopya

                    FROM kaynaklar kaynak

                    CROSS JOIN LATERAL (

                        SELECT
                            v2.goruntu_id,
                            g2.lezyon_id,

                            v2.vektor <=> kaynak.vektor
                                AS uzaklik,

                            COALESCE(
                                g2.kopya_asil_id,
                                g2.goruntu_id
                            ) AS asil_id

                        FROM goruntu_vektoru v2

                        JOIN goruntu g2
                            ON g2.goruntu_id =
                               v2.goruntu_id

                        WHERE v2.model_id = {model_id}
                          AND (%(kopyasiz)s = FALSE OR g2.kopya_mi = FALSE)

                          AND v2.goruntu_id
                              <> kaynak.goruntu_id

                          AND (
                              %(bilinenleri_dahil)s

                              OR COALESCE(
                                  g2.kopya_asil_id,
                                  g2.goruntu_id
                              ) <> kaynak.asil_id
                          )

                        ORDER BY
                            v2.vektor <=> kaynak.vektor

                        LIMIT %(komsu_sayisi)s

                    ) komsu

                    WHERE komsu.uzaklik
                          <= 1.0 - %(esik)s

                )

                SELECT
                    goruntu_id_1,
                    goruntu_id_2,
                    MIN(uzaklik) AS uzaklik,

                    1.0 - MIN(uzaklik)
                        AS benzerlik,

                    bilinen_kopya{ortak_sutun}

                FROM adaylar

                GROUP BY
                    goruntu_id_1,
                    goruntu_id_2,
                    bilinen_kopya

                ORDER BY
                    benzerlik DESC,
                    goruntu_id_1,
                    goruntu_id_2
            """

            parametreler = {
                "esik": float(esik),
                "komsu_sayisi": komsu_sayisi,
                "ornek_sayisi": ornek_sayisi,
                "tohum": tohum,
                "bilinenleri_dahil": bilinenleri_dahil,
                "kopyasiz": kopyasiz
            }

            if plan:

                cursor.execute(
                    "EXPLAIN (ANALYZE, BUFFERS) "
                    + sorgu,
                    parametreler,
                    prepare=False
                )

                return "\n".join(
                    satir["QUERY PLAN"]
                    for satir in cursor.fetchall()
                )

            cursor.execute(
                sorgu,
                parametreler,
                prepare=False
            )

            return cursor.fetchall()


def olasi_kopyalar(
    depo: PgvectorDeposu,
    model: str = "clip",
    esik: float = 0.99,
    komsu_sayisi: int = 10,
    bilinenleri_dahil: bool = False
) -> list[dict]:

    return _kopya_tara(
        depo,
        model=model,
        esik=esik,
        komsu_sayisi=komsu_sayisi,
        bilinenleri_dahil=bilinenleri_dahil
    )


def olasi_kopya_ornek(
    depo: PgvectorDeposu,
    model: str = "clip",
    ornek_sayisi: int = 100,
    esik: float = 0.99,
    komsu_sayisi: int = 10,
    tohum: int = 42,
    bilinenleri_dahil: bool = False
) -> list[dict]:

    return _kopya_tara(
        depo,
        model=model,
        esik=esik,
        komsu_sayisi=komsu_sayisi,
        ornek_sayisi=ornek_sayisi,
        tohum=tohum,
        bilinenleri_dahil=bilinenleri_dahil
    )


def kopya_sorgu_plani(
    depo: PgvectorDeposu,
    **ayarlar
) -> str:

    return _kopya_tara(
        depo,
        **ayarlar,
        plan=True
    )


def uzaklik_matrisi(
    depo: PgvectorDeposu,
    goruntu_kimlikleri: list[str],
    model: str = "clip"
) -> np.ndarray:

    kimlikler = list(
        goruntu_kimlikleri
    )

    n = len(kimlikler)

    if not 1 <= n <= 200:
        raise ValueError(
            "Matris icin 1-200 goruntu gerekli."
        )

    if any(
        not isinstance(gid, str)
        or not gid.strip()
        for gid in kimlikler
    ):
        raise ValueError(
            "Gecersiz goruntu kimligi."
        )

    if len(set(kimlikler)) != n:
        raise ValueError(
            "Tekrarlanan goruntu kimligi."
        )

    with depo._baglan() as con:

        with con.cursor() as cursor:

            bilgi = depo._model_bilgisi(
                cursor,
                model
            )

            cursor.execute("""
                WITH secilenler AS MATERIALIZED (

                    SELECT
                        ids.sira,
                        ids.goruntu_id,
                        v.vektor

                    FROM UNNEST(%s::VARCHAR[])

                    WITH ORDINALITY
                        AS ids(goruntu_id, sira)

                    LEFT JOIN goruntu_vektoru v

                        ON v.goruntu_id =
                           ids.goruntu_id

                       AND v.model_id = %s
                )

                SELECT
                    a.sira AS satir,
                    b.sira AS sutun,

                    a.goruntu_id AS goruntu_id_1,
                    b.goruntu_id AS goruntu_id_2,

                    a.vektor <=> b.vektor
                        AS uzaklik

                FROM secilenler a

                CROSS JOIN secilenler b

                ORDER BY
                    a.sira,
                    b.sira
            """, (
                kimlikler,
                bilgi["model_id"]
            ))

            matris = np.empty(
                (n, n),
                dtype=np.float64
            )

            for satir in cursor.fetchall():

                if satir["uzaklik"] is None:
                    raise ValueError(
                        "Goruntu vektoru eksik: "
                        f"{satir['goruntu_id_1']} / "
                        f"{satir['goruntu_id_2']}"
                    )

                i = satir["satir"] - 1
                j = satir["sutun"] - 1

                matris[i, j] = (
                    satir["uzaklik"]
                )

            return matris


def ortak_olasi_kopyalar(
    depo: PgvectorDeposu,
    model: str = "clip",
    esik: float = 0.99,
    *,
    komsu_sayisi: int = 10
) -> list[dict]:

    satirlar = _kopya_tara(
        depo,
        model=model,
        esik=esik,
        komsu_sayisi=komsu_sayisi,
        kopyasiz=True
    )

    return [
        {
            "goruntu_a": satir["goruntu_id_1"],
            "goruntu_b": satir["goruntu_id_2"],
            "benzerlik": float(satir["benzerlik"]),
            "ayni_lezyon": bool(satir["ayni_lezyon"])
        }
        for satir in satirlar
    ]
