import json
import os

import psycopg

from dotenv import load_dotenv


def postgresql_sorgu_kimlikleri(dsn):

    with psycopg.connect(dsn) as con:

        con.execute("SET TRANSACTION READ ONLY")
        con.execute("SET LOCAL row_security = off")

        satirlar = con.execute("""
            SELECT sorgu_id
            FROM public.sorgu
            WHERE filtreler->>'surum' = 'qdrant'
        """).fetchall()

    return {satir[0] for satir in satirlar}


def qdrant_sorgu_kimlikleri(
    istemci,
    parca=1000
):

    if type(parca) is not int or parca <= 0:
        raise ValueError("Gecersiz parca boyutu.")

    koleksiyon = "sorgu_vektorleri"

    if not istemci.collection_exists(koleksiyon):
        raise ValueError("Sorgu koleksiyonu bulunamadi.")

    kimlikler = set()
    offset = None

    while True:

        noktalar, sonraki = istemci.scroll(
            collection_name=koleksiyon,
            limit=parca,
            offset=offset,
            with_payload=False,
            with_vectors=False
        )

        for nokta in noktalar:

            if type(nokta.id) is not int or nokta.id <= 0:
                raise ValueError("Gecersiz sorgu kimligi.")

            kimlikler.add(nokta.id)

        if sonraki is None:
            break

        if sonraki == offset:
            raise RuntimeError("Qdrant sayfalama ilerlemiyor.")

        offset = sonraki

    return kimlikler


def sorgu_tutarlilik_raporu(
    postgresql_ids,
    qdrant_ids
):

    pg = set(postgresql_ids)
    qd = set(qdrant_ids)

    eksik = sorted(pg - qd)
    sahipsiz = sorted(qd - pg)

    return {
        "postgresql_sayisi": len(pg),
        "qdrant_sayisi": len(qd),
        "eslesen_sayisi": len(pg & qd),
        "eksik": eksik,
        "sahipsiz": sahipsiz,
        "tutarli": not eksik and not sahipsiz
    }


def main():

    from qdrant_client import QdrantClient

    load_dotenv()

    pg_ids = postgresql_sorgu_kimlikleri(
        os.environ["POSTGRES_DSN"]
    )

    istemci = QdrantClient(
        url=os.getenv(
            "QDRANT_URL",
            "http://127.0.0.1:6333"
        ),
        api_key=os.environ["QDRANT_OKUMA_ANAHTARI"]
    )

    try:

        qd_ids = qdrant_sorgu_kimlikleri(
            istemci
        )

        rapor = sorgu_tutarlilik_raporu(
            pg_ids,
            qd_ids
        )

        print(json.dumps(
            rapor,
            ensure_ascii=False,
            indent=2
        ))

    finally:

        istemci.close()


if __name__ == "__main__":
    main()
