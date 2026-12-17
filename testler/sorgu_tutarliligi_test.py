from qdrant_client import QdrantClient, models as m

from veritabani.sorgu_tutarliligi import (
    qdrant_sorgu_kimlikleri,
    sorgu_tutarlilik_raporu
)


def main():

    istemci = QdrantClient(":memory:")

    try:

        istemci.create_collection(
            "sorgu_vektorleri",
            vectors_config=m.VectorParams(
                size=1,
                distance=m.Distance.COSINE
            )
        )

        assert qdrant_sorgu_kimlikleri(istemci) == set()

        assert sorgu_tutarlilik_raporu(
            set(), set()
        )["tutarli"]

        print("BASARILI: Bos koleksiyon")

        istemci.upsert(
            collection_name="sorgu_vektorleri",
            points=[
                m.PointStruct(
                    id=i,
                    vector=[1.0]
                )
                for i in (1, 2, 3, 4)
            ]
        )

        qd = qdrant_sorgu_kimlikleri(
            istemci,
            parca=1
        )

        assert qd == {1, 2, 3, 4}

        print("BASARILI: Parcalara ayrilmis kimlik okuma")

        rapor = sorgu_tutarlilik_raporu(
            {1, 2, 3, 4},
            qd
        )

        assert rapor["tutarli"]
        assert rapor["eslesen_sayisi"] == 4

        print("BASARILI: Tam tutarlilik")

        rapor = sorgu_tutarlilik_raporu(
            {1, 2, 3, 4, 5},
            qd
        )

        assert rapor["eksik"] == [5]
        assert rapor["sahipsiz"] == []

        print("BASARILI: Eksik Qdrant kaydi")

        rapor = sorgu_tutarlilik_raporu(
            {1, 2, 3},
            qd
        )

        assert rapor["eksik"] == []
        assert rapor["sahipsiz"] == [4]

        print("BASARILI: Sahipsiz Qdrant kaydi")

        rapor = sorgu_tutarlilik_raporu(
            {1, 2, 5, 6},
            qd
        )

        assert not rapor["tutarli"]
        assert rapor["eksik"] == [5, 6]
        assert rapor["sahipsiz"] == [3, 4]
        assert rapor["eslesen_sayisi"] == 2

        print("BASARILI: Sayilar esit olsa da kimlik farki bulundu")

        assert qdrant_sorgu_kimlikleri(
            istemci
        ) == {1, 2, 3, 4}

        print("BASARILI: Kayitlar degistirilmedi")

    finally:

        istemci.close()

    print("TUM SORGU TUTARLILIK TESTLERI BASARILI")


if __name__ == "__main__":
    main()
