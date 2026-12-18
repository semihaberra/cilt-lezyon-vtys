import os

import psycopg

from dotenv import load_dotenv
from pgvector.psycopg import register_vector
from psycopg.rows import tuple_row


load_dotenv()


def uygulama_dsn(dsn=None):

    deger = dsn or os.getenv("POSTGRES_UYGULAMA_DSN")

    if not deger or not deger.strip():
        raise ValueError(
            "POSTGRES_UYGULAMA_DSN tanimlanmamis."
        )

    return deger


def oturum_dogrula(kullanici_id, rol):

    if type(kullanici_id) is not int:
        raise ValueError("Kullanici kimligi tam sayi olmali.")

    if not 1 <= kullanici_id <= 2147483647:
        raise ValueError("Gecersiz kullanici kimligi.")

    if rol not in ("hekim", "hasta", "yonetici"):
        raise ValueError("Gecersiz kullanici rolu.")


def uygulama_baglantisi(
    kullanici_id,
    rol,
    *,
    dsn=None,
    row_factory=tuple_row,
    vektor=False
):

    oturum_dogrula(kullanici_id, rol)

    baglanti = psycopg.connect(
        uygulama_dsn(dsn),
        autocommit=False,
        row_factory=tuple_row
    )

    try:

        sonuc = baglanti.execute("""
            SELECT
                session_user,
                current_user,
                r.rolsuper,
                r.rolbypassrls,
                r.rolcreatedb,
                r.rolcreaterole,
                r.rolreplication
            FROM pg_catalog.pg_roles r
            WHERE r.rolname = session_user
        """).fetchone()

        if sonuc is None:
            raise PermissionError(
                "Veritabani kullanicisi dogrulanamadi."
            )

        if (
            sonuc[0] != "uygulama_giris"
            or sonuc[1] != "uygulama_giris"
            or any(sonuc[2:])
        ):
            raise PermissionError(
                "Kisitli uygulama baglantisi gerekli."
            )

        baglanti.execute(
            "SET LOCAL ROLE uygulama"
        )

        baglanti.execute("""
            SET LOCAL search_path =
                pg_catalog, public, pg_temp
        """)

        baglanti.execute("""
            SELECT
                set_config(
                    'app.kullanici_id', %s, true
                ),
                set_config(
                    'app.rol', %s, true
                )
        """, (
            str(kullanici_id),
            rol
        ))

        if vektor:
            register_vector(baglanti)

        baglanti.row_factory = row_factory

        return baglanti

    except Exception:

        baglanti.close()
        raise
