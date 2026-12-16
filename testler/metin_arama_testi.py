import argparse

import numpy as np

from veritabani.depo import Filtre

from veritabani.metin_arama import (
    metinle_ara,
    metin_sorgu_vektoru
)

from veritabani.oturumlu_pgvector_depo import (
    OturumluPgvectorDeposu
)


def reddedilmeli(islem, hata_turu, mesaj):

    try:
        islem()
    except hata_turu:
        print("BASARILI:", mesaj)
    else:
        raise AssertionError(mesaj)


def kontrollu_test():

    depo = OturumluPgvectorDeposu(1, "hekim")

    with depo._baglan() as con:

        kayit = con.execute("""
            SELECT v.goruntu_id
            FROM public.goruntu_vektoru v
            JOIN public.model m
                ON m.model_id = v.model_id
            JOIN public.goruntu g
                ON g.goruntu_id = v.goruntu_id
            WHERE LOWER(m.ad) = 'clip'
              AND NOT g.kopya_mi
            LIMIT 1
        """).fetchone()

        assert kayit is not None

    vektor = depo.vektor_oku(
        kayit["goruntu_id"],
        "clip"
    )

    def kodlayici(model, metin):

        assert model == "clip"
        assert metin == "dark irregular lesion"

        return vektor * 3

    q = metin_sorgu_vektoru(
        "  dark irregular lesion  ",
        kodlayici=kodlayici
    )

    assert q.shape == (512,)
    assert q.dtype == np.float32
    assert np.isclose(np.linalg.norm(q), 1.0)

    print("BASARILI: Metin vektoru normalizasyonu")

    sonuclar = metinle_ara(
        depo,
        "dark irregular lesion",
        5,
        kodlayici=kodlayici
    )

    assert len(sonuclar) == 5

    print("BASARILI: Metin arama baglantisi")

    gruplu = metinle_ara(
        depo,
        "dark irregular lesion",
        5,
        gruplu=True,
        kodlayici=kodlayici
    )

    assert len(gruplu) == 5
    assert len({s.lezyon_id for s in gruplu}) == 5

    print("BASARILI: Gruplu metin arama")

    for metin in ("", "   ", None, 123):

        reddedilmeli(
            lambda: metin_sorgu_vektoru(
                metin,
                kodlayici=kodlayici
            ),
            ValueError,
            "Gecersiz metin reddedildi"
        )

    for hatali in (
        np.zeros(512),
        np.ones(511),
        np.full(512, np.nan),
        np.full(512, np.inf)
    ):

        reddedilmeli(
            lambda: metin_sorgu_vektoru(
                "test",
                kodlayici=lambda model, metin: hatali
            ),
            ValueError,
            "Gecersiz vektor reddedildi"
        )

    for k in (0, -1, True, 2.5):

        reddedilmeli(
            lambda: metinle_ara(
                depo,
                "dark irregular lesion",
                k,
                kodlayici=kodlayici
            ),
            ValueError,
            "Gecersiz k reddedildi"
        )

    reddedilmeli(
        lambda: metinle_ara(
            depo,
            "dark irregular lesion",
            5,
            gruplu="evet",
            kodlayici=kodlayici
        ),
        ValueError,
        "Gecersiz gruplama reddedildi"
    )

    hasta = OturumluPgvectorDeposu(1, "hasta")

    for gruplu in (False, True):

        reddedilmeli(
            lambda: metinle_ara(
                hasta,
                "dark irregular lesion",
                5,
                gruplu=gruplu,
                kodlayici=kodlayici
            ),
            PermissionError,
            f"Hasta metin aramasi reddedildi: gruplu={gruplu}"
        )

    reddedilmeli(
        lambda: hasta.ara(
            vektor,
            "clip",
            5,
            Filtre()
        ),
        PermissionError,
        "Hasta goruntu aramasi reddedildi"
    )

    reddedilmeli(
        lambda: hasta.gruplu_ara(
            vektor,
            "clip",
            5,
            Filtre()
        ),
        PermissionError,
        "Hasta gruplu goruntu aramasi reddedildi"
    )

    print("\nKONTROLLU METIN ARAMA TESTLERI BASARILI")


def gercek_test():

    depo = OturumluPgvectorDeposu(1, "hekim")

    metin = "a dermoscopy image of a melanoma"

    vektor = metin_sorgu_vektoru(metin)

    assert vektor.shape == (512,)
    assert np.all(np.isfinite(vektor))
    assert np.isclose(np.linalg.norm(vektor), 1.0)

    print("BASARILI: Gercek CLIP metin vektoru")

    sonuclar = metinle_ara(
        depo,
        metin,
        5,
        Filtre()
    )

    assert len(sonuclar) == 5

    print("BASARILI: Gercek CLIP metin aramasi")

    gruplu = metinle_ara(
        depo,
        metin,
        5,
        Filtre(),
        gruplu=True
    )

    assert len(gruplu) == 5
    assert len({s.lezyon_id for s in gruplu}) == 5

    print("BASARILI: Gercek CLIP gruplu arama")

    for sonuc in sonuclar:

        print(
            sonuc.goruntu_id,
            sonuc.teshis,
            sonuc.benzerlik
        )

    print("\nGERCEK CLIP METIN ARAMA TESTLERI BASARILI")


def main():

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--gercek",
        action="store_true"
    )

    args = parser.parse_args()

    kontrollu_test()

    if args.gercek:
        gercek_test()
    else:
        print("Gercek CLIP testi calistirilmadi.")


if __name__ == "__main__":

    main()
