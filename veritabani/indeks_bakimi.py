
import time

import psycopg

from psycopg import sql
from psycopg.rows import dict_row


def _indeks_bilgileri(con):

    return con.execute("""
        SELECT
            n.nspname AS sema,
            i.relname AS indeks_adi,
            am.amname AS indeks_turu,
            ix.indisvalid AS gecerli,
            ix.indisready AS hazir,
            pg_relation_size(i.oid) AS boyut_bayt,
            pg_relation_filenode(i.oid) AS dosya_kimligi

        FROM pg_index ix

        JOIN pg_class i
            ON i.oid = ix.indexrelid

        JOIN pg_namespace n
            ON n.oid = i.relnamespace

        JOIN pg_am am
            ON am.oid = i.relam

        WHERE ix.indrelid =
              'public.goruntu_vektoru'::regclass

          AND am.amname IN (
              'hnsw',
              'ivfflat'
          )

        ORDER BY i.relname
    """).fetchall()


def _tablo_bilgileri(con):

    return con.execute("""
        SELECT
            COUNT(*) AS vektor_sayisi,

            COUNT(DISTINCT goruntu_id)
                AS goruntu_sayisi,

            pg_relation_size(
                'public.goruntu_vektoru'
            ) AS tablo_boyutu_bayt,

            pg_indexes_size(
                'public.goruntu_vektoru'
            ) AS indeks_boyutu_bayt,

            pg_total_relation_size(
                'public.goruntu_vektoru'
            ) AS toplam_boyut_bayt

        FROM public.goruntu_vektoru
    """).fetchone()


def bakim_durumu(dsn: str) -> dict:

    with psycopg.connect(
        dsn,
        autocommit=True,
        row_factory=dict_row,
        connect_timeout=5
    ) as con:

        return {
            "tablo": _tablo_bilgileri(con),
            "indeksler": _indeks_bilgileri(con)
        }


def vektor_bakimi(
    dsn: str,
    eszamanli: bool = True
) -> dict:

    if not isinstance(dsn, str) or not dsn.strip():
        raise ValueError(
            "Veritabani baglanti bilgisi gerekli."
        )

    if type(eszamanli) is not bool:
        raise ValueError(
            "Eszamanli bakim tercihi boolean olmali."
        )

    baslangic = time.perf_counter()

    with psycopg.connect(
        dsn,
        autocommit=True,
        row_factory=dict_row,
        connect_timeout=5
    ) as con:

        once_tablo = _tablo_bilgileri(con)

        once_indeksler = _indeks_bilgileri(con)

        for indeks in once_indeksler:

            if (
                not indeks["gecerli"]
                or not indeks["hazir"]
            ):

                raise ValueError(
                    "Gecersiz indeks bulundu: "
                    + indeks["indeks_adi"]
                )

        yeniden_olusturulanlar = []

        for indeks in once_indeksler:

            indeks_baslangic = (
                time.perf_counter()
            )

            indeks_adi = sql.Identifier(
                indeks["sema"],
                indeks["indeks_adi"]
            )

            if eszamanli:

                sorgu = sql.SQL(
                    "REINDEX INDEX CONCURRENTLY {}"
                ).format(indeks_adi)

            else:

                sorgu = sql.SQL(
                    "REINDEX INDEX {}"
                ).format(indeks_adi)

            con.execute(sorgu)

            sure = (
                time.perf_counter()
                - indeks_baslangic
            )

            yeniden_olusturulanlar.append({
                "indeks_adi": indeks["indeks_adi"],
                "indeks_turu": indeks["indeks_turu"],
                "sure_s": sure
            })

        vacuum_baslangic = time.perf_counter()

        con.execute("""
            VACUUM (ANALYZE)
            public.goruntu_vektoru
        """)

        vacuum_suresi = (
            time.perf_counter()
            - vacuum_baslangic
        )

        sonra_tablo = _tablo_bilgileri(con)

        sonra_indeksler = _indeks_bilgileri(con)

        if any(
            not i["gecerli"] or not i["hazir"]
            for i in sonra_indeksler
        ):

            raise RuntimeError(
                "Bakim sonrasinda gecersiz indeks bulundu."
            )

        return {
            "eszamanli": eszamanli,

            "once": {
                "tablo": once_tablo,
                "indeksler": once_indeksler
            },

            "sonra": {
                "tablo": sonra_tablo,
                "indeksler": sonra_indeksler
            },

            "yeniden_olusturulanlar":
                yeniden_olusturulanlar,

            "vacuum_analyze": True,

            "vacuum_suresi_s": vacuum_suresi,

            "toplam_sure_s": (
                time.perf_counter()
                - baslangic
            )
        }
