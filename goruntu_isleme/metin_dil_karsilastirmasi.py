"""
Metin araması: Türkçe ve İngilizce sorguların karşılaştırılması (FR-29, DBR-98)

OpenAI CLIP'in metin kodlayıcısı İngilizce metinle eğitildi. Bu betik aynı
teşhisler için İngilizce ve Türkçe sorguların ilk k sonucundaki isabeti
ölçer ve veri setindeki taban oranla karşılaştırır.

Ölçütler (kopyalar hariç, aranabilir görüntüler üzerinde):
    isabet@k : ilk k sonuçtan hedef teşhise ait olanların oranı
    kat@k    : isabet@k / taban oran  (1 = rastgele seçimle aynı)

Veri dengesiz olduğu için (bilinmiyor %62,5, nevüs %27,9) düz isabet
yanıltıcıdır; asıl karşılaştırma kat değeriyle yapılır.

Arama, uygulamanın kullanacağı yoldan yapılır: hekim oturumu (RLS),
veritabani.metin_arama.metinle_ara ve goruntu_isleme.modeller.metin_vektoru.

Çalıştırma (proje kök klasöründen; POSTGRES_UYGULAMA_DSN tanımlı olmalı):
    python -m goruntu_isleme.metin_dil_karsilastirmasi
Çıktı: ekrana tablo + veri/metin_dil_karsilastirmasi.csv
"""

import csv
from collections import Counter
from pathlib import Path

from dotenv import load_dotenv

from veritabani.depo import Filtre
from veritabani.metin_arama import metinle_ara
from veritabani.oturumlu_pgvector_depo import OturumluPgvectorDeposu


load_dotenv()

K_DEGERLERI = (10, 50)
CIKTI = Path("veri") / "metin_dil_karsilastirmasi.csv"
DILLER = ("en", "tr_cumle", "tr_kisa")

# Anahtarlar veritabanındaki teşhis adlarıyla birebir aynı olmalı.
# Yalnızca en az 100 aranabilir görüntüsü olan teşhisler alındı.
SORGULAR = {
    "melanom": {
        "en": "a dermoscopy image of a melanoma",
        "tr_cumle": "melanomun dermoskopi görüntüsü",
        "tr_kisa": "melanom",
    },
    "nevüs": {
        "en": "a dermoscopy image of a melanocytic nevus",
        "tr_cumle": "melanositik nevüsün dermoskopi görüntüsü",
        "tr_kisa": "nevüs",
    },
    "iyi huylu keratoz benzeri lezyon": {
        "en": "a dermoscopy image of a benign keratosis",
        "tr_cumle": "iyi huylu keratozun dermoskopi görüntüsü",
        "tr_kisa": "iyi huylu keratoz",
    },
    "bazal hücreli karsinom": {
        "en": "a dermoscopy image of a basal cell carcinoma",
        "tr_cumle": "bazal hücreli karsinomun dermoskopi görüntüsü",
        "tr_kisa": "bazal hücreli karsinom",
    },
    "aktinik keratoz / intraepitelyal karsinom": {
        "en": "a dermoscopy image of an actinic keratosis",
        "tr_cumle": "aktinik keratozun dermoskopi görüntüsü",
        "tr_kisa": "aktinik keratoz",
    },
    "vasküler lezyon": {
        "en": "a dermoscopy image of a vascular lesion",
        "tr_cumle": "vasküler lezyonun dermoskopi görüntüsü",
        "tr_kisa": "vasküler lezyon",
    },
    "dermatofibrom": {
        "en": "a dermoscopy image of a dermatofibroma",
        "tr_cumle": "dermatofibromun dermoskopi görüntüsü",
        "tr_kisa": "dermatofibrom",
    },
}


def taban_oranlari(depo) -> dict[str, float]:
    """Aranabilir (kopya olmayan) görüntülerde her teşhisin oranı."""
    with depo._baglan() as con:
        satirlar = con.execute("""
            SELECT t.ad, count(*) AS sayi
            FROM public.goruntu g
            JOIN public.lezyon l ON l.lezyon_id = g.lezyon_id
            JOIN public.teshis t ON t.teshis_id = l.teshis_id
            WHERE NOT g.kopya_mi
            GROUP BY t.ad
        """).fetchall()

    toplam = sum(s["sayi"] for s in satirlar)
    return {s["ad"]: s["sayi"] / toplam for s in satirlar}


def main():
    depo = OturumluPgvectorDeposu(1, "hekim")
    taban = taban_oranlari(depo)

    eksik = [t for t in SORGULAR if t not in taban]
    if eksik:
        raise SystemExit(f"HATA: Veritabanında olmayan teşhis adları: {eksik}")

    k_en_buyuk = max(K_DEGERLERI)
    satirlar = []

    for teshis, sorgular in SORGULAR.items():
        for dil in DILLER:
            metin = sorgular[dil]
            sonuclar = metinle_ara(depo, metin, k_en_buyuk, Filtre())
            gelen = [s.teshis for s in sonuclar]

            satir = {
                "teshis": teshis,
                "dil": dil,
                "sorgu": metin,
                "taban_oran": round(taban[teshis], 4),
            }
            for k in K_DEGERLERI:
                isabet = sum(1 for t in gelen[:k] if t == teshis) / k
                satir[f"isabet@{k}"] = round(isabet, 3)
                satir[f"kat@{k}"] = round(isabet / taban[teshis], 2)

            en_sik, adet = Counter(gelen).most_common(1)[0]
            satir["en_sik_sonuc"] = f"{en_sik} ({adet}/{k_en_buyuk})"
            satirlar.append(satir)

    # --- Ayrıntılı tablo ---
    print()
    print(f"{'teşhis':<26} {'dil':<9} {'taban':>6} {'is@10':>6} {'is@50':>6} {'kat@50':>7}  en sık sonuç")
    print("-" * 100)
    for s in satirlar:
        print(
            f"{s['teshis'][:26]:<26} {s['dil']:<9} "
            f"{s['taban_oran']:>6.3f} {s['isabet@10']:>6.2f} {s['isabet@50']:>6.2f} "
            f"{s['kat@50']:>7.2f}  {s['en_sik_sonuc']}"
        )

    # --- Dil bazında özet ---
    print()
    print("Dil bazında özet (7 teşhis):")
    print(f"{'dil':<9} {'ort. isabet@50':>15} {'ort. kat@50':>12} {'kat@50 > 1 olan':>16}")
    for dil in DILLER:
        d = [s for s in satirlar if s["dil"] == dil]
        ort_isabet = sum(s["isabet@50"] for s in d) / len(d)
        ort_kat = sum(s["kat@50"] for s in d) / len(d)
        rastgeleden_iyi = sum(1 for s in d if s["kat@50"] > 1)
        print(f"{dil:<9} {ort_isabet:>15.3f} {ort_kat:>12.2f} {rastgeleden_iyi:>12}/{len(d)}")

    CIKTI.parent.mkdir(parents=True, exist_ok=True)
    with CIKTI.open("w", newline="", encoding="utf-8-sig") as dosya:
        yazici = csv.DictWriter(dosya, fieldnames=list(satirlar[0].keys()), delimiter=";")
        yazici.writeheader()
        yazici.writerows(satirlar)
    print(f"\nAyrıntılar: {CIKTI}")


if __name__ == "__main__":
    main()