
import json
import time

import numpy as np

from dataclasses import fields
from psycopg.rows import dict_row

from veritabani.depo import Filtre
from veritabani.pgvector_depo import PgvectorDeposu
from veritabani.sorgu_gecmisi import sorgu_detayi


def oneri_vektoru(vektorler):

    v = np.asarray(
        vektorler,
        dtype=np.float64
    )

    if (
        v.ndim != 2
        or v.shape[0] == 0
        or v.shape[1] != 512
    ):
        raise ValueError(
            "En az bir adet 512 boyutlu vektor gerekli."
        )

    if not np.isfinite(v).all():
        raise ValueError(
            "Gecersiz vektor degeri."
        )

    normlar = np.linalg.norm(
        v,
        axis=1
    )

    if not np.allclose(
        normlar,
        1.0,
        atol=1e-3
    ):
        raise ValueError(
            "Vektorler normalize olmalidir."
        )

    ortalama = np.mean(
        v,
        axis=0
    )

    norm = np.linalg.norm(
        ortalama
    )

    if not np.isfinite(norm) or norm <= 1e-8:
        raise ValueError(
            "Gecerli bir oneri vektoru olusturulamadi."
        )

    return (
        ortalama / norm
    ).astype(np.float32)


def oneri_bilgisi(
    baglanti,
    sorgu_id: int,
    hekim_id: int
) -> dict:

    with baglanti.transaction():

        detay = sorgu_detayi(
            baglanti,
            sorgu_id,
            hekim_id
        )

        sorgu = detay["sorgu"]
        ayarlar = sorgu["filtreler"]

        if not isinstance(ayarlar, dict):
            raise ValueError(
                "Sorgu ayarlari bulunamadi."
            )

        model = ayarlar.get("model")
        surum = ayarlar.get("surum")
        k = ayarlar.get("k")
        gruplu = ayarlar.get("gruplu", False)

        if surum != "pgvector":
            raise ValueError(
                "Bu fonksiyon pgvector surumune aittir."
            )

        if model not in ("clip", "biomedclip"):
            raise ValueError(
                "Gecersiz veya desteklenmeyen model."
            )

        if type(k) is not int or k <= 0:
            raise ValueError(
                "Gecersiz sonuc sayisi."
            )

        if type(gruplu) is not bool:
            raise ValueError(
                "Gecersiz gruplama ayari."
            )

        filtre_alanlari = {
            f.name
            for f in fields(Filtre)
        }

        filtre = Filtre(**{
            ad: deger
            for ad, deger in ayarlar.items()
            if ad in filtre_alanlari
        })

        ilgili_kimlikler = [
            sonuc["goruntu_id"]
            for sonuc in detay["sonuclar"]
            if sonuc["ilgili_mi"] is True
        ]

        if not ilgili_kimlikler:
            raise ValueError(
                "En az bir sonuc ilgili olarak "
                "isaretlenmelidir."
            )

        with baglanti.cursor(
            row_factory=dict_row
        ) as cursor:

            cursor.execute("""
                SELECT model_id, vektor_boyutu
                FROM model
                WHERE LOWER(ad) = LOWER(%s)
            """, (model,))

            modeller = cursor.fetchall()

            if (
                len(modeller) != 1
                or modeller[0]["vektor_boyutu"] != 512
            ):
                raise ValueError(
                    "Model bulunamadi veya uyumsuz."
                )

            model_id = modeller[0]["model_id"]

            cursor.execute("""
                SELECT
                    goruntu_id,
                    vektor::TEXT AS vektor
                FROM goruntu_vektoru
                WHERE model_id = %s
                  AND goruntu_id = ANY(%s)
            """, (
                model_id,
                ilgili_kimlikler
            ))

            satirlar = cursor.fetchall()

        vektorler = {
            satir["goruntu_id"]: json.loads(
                satir["vektor"]
            )
            for satir in satirlar
        }

        eksikler = [
            gid
            for gid in ilgili_kimlikler
            if gid not in vektorler
        ]

        if eksikler:
            raise ValueError(
                "Ilgili goruntulerin vektoru eksik: "
                + ", ".join(eksikler)
            )

        yeni_vektor = oneri_vektoru([
            vektorler[gid]
            for gid in ilgili_kimlikler
        ])

        return {
            "eski_sorgu_id": sorgu_id,
            "hekim_id": hekim_id,
            "model": model,
            "surum": surum,
            "k": k,
            "gruplu": gruplu,
            "filtre": filtre,
            "vektor": yeni_vektor,
            "ilgili_goruntuler": ilgili_kimlikler
        }


def oneri_ara(
    baglanti,
    sorgu_id: int,
    hekim_id: int,
    depo: PgvectorDeposu
) -> dict:

    bilgi = oneri_bilgisi(
        baglanti,
        sorgu_id,
        hekim_id
    )

    baslangic = time.perf_counter()

    if bilgi["gruplu"]:

        sonuclar = depo.gruplu_ara(
            bilgi["vektor"],
            bilgi["model"],
            bilgi["k"],
            bilgi["filtre"]
        )

    else:

        sonuclar = depo.ara(
            bilgi["vektor"],
            bilgi["model"],
            bilgi["k"],
            bilgi["filtre"]
        )

    sure = (
        time.perf_counter() - baslangic
    ) * 1000

    return {
        **bilgi,
        "sonuclar": sonuclar,
        "yanit_suresi_ms": sure
    }
