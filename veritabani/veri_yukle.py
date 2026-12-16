
import argparse
import json
import os

from pathlib import Path

import numpy as np
import pandas as pd

from dotenv import load_dotenv
from veritabani.pgvector_depo import PgvectorDeposu


load_dotenv()

MODELLER = ("clip", "biomedclip")
VEKTOR_BOYUTU = 512


def dosyalari_kontrol_et(veri_klasoru, vektor_klasoru):

    dosyalar = [
        veri_klasoru / "ust_veri.parquet",
        vektor_klasoru / "kimlikler.csv"
    ]

    for model in MODELLER:
        dosyalar.extend([
            vektor_klasoru / f"vektorler_{model}.npy",
            vektor_klasoru / f"vektorler_{model}.json"
        ])

    eksikler = [
        str(dosya)
        for dosya in dosyalar
        if not dosya.is_file()
    ]

    if eksikler:
        raise FileNotFoundError(
            "Eksik dosyalar:\n" + "\n".join(eksikler)
        )


def ust_veriyi_oku(veri_klasoru, vektor_klasoru):

    ust = pd.read_parquet(
        veri_klasoru / "ust_veri.parquet"
    )

    kimlikler = pd.read_csv(
        vektor_klasoru / "kimlikler.csv",
        dtype={"goruntu_id": "string"}
    )

    gerekli_sutunlar = [
        "goruntu_id",
        "lezyon_id",
        "hasta_id",
        "veri_seti",
        "yas",
        "cinsiyet_kod",
        "teshis_kod",
        "teshis",
        "bolge_kod",
        "bolge",
        "dosya_yolu",
        "dosya_var",
        "kotu_huylu",
        "kopya_mi",
        "kopya_asil_id"
    ]

    eksikler = [
        sutun for sutun in gerekli_sutunlar
        if sutun not in ust.columns
    ]

    if eksikler:
        raise ValueError(
            f"Eksik ust veri sutunlari: {eksikler}"
        )

    if not {"sira", "goruntu_id"}.issubset(kimlikler.columns):
        raise ValueError(
            "Kimlik dosyasinin sutunlari eksik."
        )

    if len(ust) == 0 or len(kimlikler) == 0:
        raise ValueError("Veri dosyalari bos.")

    ust["goruntu_id"] = ust["goruntu_id"].astype("string")

    for tablo in [ust, kimlikler]:

        ids = tablo["goruntu_id"]

        if ids.isna().any() or ids.str.strip().eq("").any():
            raise ValueError("Bos goruntu kimligi var.")

        if ids.duplicated().any():
            raise ValueError("Tekrarlanan goruntu kimligi var.")

    sira = pd.to_numeric(
        kimlikler["sira"],
        errors="coerce"
    ).to_numpy()

    if not np.array_equal(
        sira,
        np.arange(len(kimlikler))
    ):
        raise ValueError("Vektor siralamasi hatali.")

    ids = kimlikler["goruntu_id"].tolist()

    ust = ust.set_index(
        "goruntu_id",
        drop=False
    )

    eksik = set(ids) - set(ust.index)
    fazla = set(ust.index) - set(ids)

    if eksik or fazla:
        raise ValueError(
            f"Kimlik uyumsuzlugu: "
            f"{len(eksik)} eksik, "
            f"{len(fazla)} fazla kayit."
        )

    ust = ust.loc[ids].reset_index(drop=True)

    if not ust["dosya_var"].eq(True).fillna(False).all():
        raise ValueError("Eksik goruntu dosyasi var.")

    return ust


def vektorleri_oku(vektor_klasoru, goruntu_sayisi):

    vektorler = {}
    model_bilgileri = {}

    for model in MODELLER:

        v = np.load(
            vektor_klasoru / f"vektorler_{model}.npy",
            mmap_mode="r",
            allow_pickle=False
        )

        beklenen = (
            goruntu_sayisi,
            VEKTOR_BOYUTU
        )

        if v.shape != beklenen:
            raise ValueError(
                f"{model} boyut hatasi: "
                f"{v.shape}, beklenen {beklenen}"
            )

        if v.dtype != np.float32:
            raise ValueError(
                f"{model} veri tipi float32 olmali."
            )

        for baslangic in range(0, len(v), 1000):

            parca = v[baslangic:baslangic + 1000]

            if not np.isfinite(parca).all():
                raise ValueError(
                    f"{model} gecersiz vektor iceriyor."
                )

            normlar = np.linalg.norm(
                parca,
                axis=1
            )

            if not np.allclose(
                normlar,
                1.0,
                atol=1e-3
            ):
                raise ValueError(
                    f"{model} normalize edilmemis."
                )

        bilgi_yolu = (
            vektor_klasoru / f"vektorler_{model}.json"
        )

        with bilgi_yolu.open(
            "r",
            encoding="utf-8"
        ) as dosya:

            bilgi = json.load(dosya)

        if bilgi.get("model") != model:
            raise ValueError("Model adi uyumsuz.")

        if bilgi.get("boyut") != VEKTOR_BOYUTU:
            raise ValueError("Model boyutu uyumsuz.")

        if bilgi.get("goruntu_sayisi") != goruntu_sayisi:
            raise ValueError("Model goruntu sayisi uyumsuz.")

        if bilgi.get("normalize") is not True:
            raise ValueError("Model normalize edilmemis.")

        surum = bilgi.get("surum")

        if not isinstance(surum, str) or not surum.strip():
            raise ValueError("Model surumu eksik.")

        vektorler[model] = v
        model_bilgileri[model] = bilgi

        print(
            f"{model}: {v.shape}, "
            f"surum: {surum}"
        )

    return vektorler, model_bilgileri


def modelleri_hazirla(depo, model_bilgileri):

    with depo._baglan() as baglanti:
        with baglanti.cursor() as cursor:

            cursor.execute("""
                LOCK TABLE model
                IN SHARE ROW EXCLUSIVE MODE
            """)

            for ad, bilgi in model_bilgileri.items():

                cursor.execute("""
                    SELECT model_id, surum, vektor_boyutu
                    FROM model
                    WHERE LOWER(ad) = %s
                """, (ad,))

                kayitlar = cursor.fetchall()

                if len(kayitlar) > 1:
                    raise ValueError(
                        f"Tekrarlanan model: {ad}"
                    )

                if kayitlar:

                    kayit = kayitlar[0]

                    if (
                        kayit["surum"] != bilgi["surum"]
                        or kayit["vektor_boyutu"] != bilgi["boyut"]
                    ):
                        raise ValueError(
                            f"Mevcut model uyumsuz: {ad}"
                        )

                else:

                    cursor.execute("""
                        INSERT INTO model (
                            ad,
                            surum,
                            vektor_boyutu
                        )
                        VALUES (%s, %s, %s)
                    """, (
                        ad,
                        bilgi["surum"],
                        bilgi["boyut"]
                    ))


def kayitlari_olustur(ust, vektorler):

    for i, satir in enumerate(
        ust.to_dict("records")
    ):

        satir["vektorler"] = {
            model: vektorler[model][i]
            for model in MODELLER
        }

        yield satir


def main():

    parser = argparse.ArgumentParser(
        description="PostgreSQL toplu veri yukleme"
    )

    parser.add_argument(
        "--veri",
        type=Path,
        default=Path("veri")
    )

    parser.add_argument(
        "--vektor-klasoru",
        type=Path,
        default=None
    )

    parser.add_argument(
        "--uygula",
        action="store_true"
    )

    args = parser.parse_args()

    veri_klasoru = args.veri

    vektor_klasoru = (
        args.vektor_klasoru
        or veri_klasoru / "vektorler"
    )

    dosyalari_kontrol_et(
        veri_klasoru,
        vektor_klasoru
    )

    ust = ust_veriyi_oku(
        veri_klasoru,
        vektor_klasoru
    )

    vektorler, model_bilgileri = vektorleri_oku(
        vektor_klasoru,
        len(ust)
    )

    print("Toplam goruntu:", len(ust))
    print(
        "Toplam vektor:",
        len(ust) * len(MODELLER)
    )

    print("Dosya kontrolleri basarili.")

    if not args.uygula:
        print("Veritabanina yazma yapilmadi.")
        return

    dsn = os.getenv("POSTGRES_DSN")

    if not dsn:
        raise ValueError(
            "POSTGRES_DSN tanimlanmamis."
        )

    depo = PgvectorDeposu(dsn)

    modelleri_hazirla(
        depo,
        model_bilgileri
    )

    yuklenen = depo.toplu_yukle(
        kayitlari_olustur(
            ust,
            vektorler
        )
    )

    print("Yuklenen goruntu:", yuklenen)

    print(
        "Aranabilir goruntu:",
        depo.say()
    )

    print(
        "Toplam vektorlu goruntu:",
        depo.say(True)
    )


if __name__ == "__main__":

    try:
        main()

    except (ValueError, OSError) as hata:
        raise SystemExit(
            f"HATA: {hata}"
        )
