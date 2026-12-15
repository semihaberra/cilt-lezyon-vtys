"""
Metin araması: Türkçe ve İngilizce sorguların karşılaştırılması (FR-29, DBR-98)

OpenAI CLIP'in metin kodlayıcısı İngilizce metinle eğitildi. Bu betik aynı
teşhisler için İngilizce ve Türkçe sorguların ilk k sonucundaki isabeti
ölçer ve taban oranla karşılaştırır.

İki kapsamda ölçülür:
    bilinen : yalnızca teşhisi bilinen vakalar arasında arama
              (Filtre.yalniz_bilinen). Rapor 2.1.4 ve DBR-71: "sınıf bazlı
              başarı ölçümleri yalnızca teşhisi bilinen vakalar üzerinden
              yapılır". Asıl sonuç budur.
    tum     : tüm aranabilir vakalar (kopyalar hariç); hekimin filtresiz
              aramada göreceği tablo.

Ölçütler:
    isabet@k : ilk k sonuçtan hedef teşhise ait olanların oranı
    kat@k    : isabet@k / taban oran  (1 = rastgele seçimle aynı)
Taban oran, her kapsamda o kapsamdaki görüntüler üzerinden hesaplanır.

Arama, uygulamanın kullanacağı yoldan yapılır: hekim oturumu (RLS),
veritabani.metin_arama.metinle_ara ve goruntu_isleme.modeller.metin_vektoru.

Çalıştırma (proje kök klasöründen; POSTGRES_UYGULAMA_DSN tanımlı olmalı):
    python -m goruntu_isleme.metin_dil_karsilastirmasi
Çıktı: ekrana tablolar + veri/metin_dil_karsilastirmasi.csv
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
BILINMIYOR = "bilinmiyor"

# kapsam adı -> (arama filtresi, taban orana "bilinmiyor" dahil mi)
KAPSAMLAR = {
    "bilinen": (Filtre(yalniz_bilinen=True), False),
    "tum": (Filtre(), True),
}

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


def teshis_sayilari(depo) -> dict[str, int]:
    """Aranabilir (kopya olmayan) görüntülerde her teşhisin görüntü sayısı."""
    with depo._baglan() as con:
        satirlar = con.execute("""
            SELECT t.ad, count(*) AS sayi
            FROM public.goruntu g
            JOIN public.lezyon l ON l.lezyon_id = g.lezyon_id
            JOIN public.teshis t ON t.teshis_id = l.teshis_id
            WHERE NOT g.kopya_mi
            GROUP BY t.ad
        """).fetchall()
    return {s["ad"]: s["sayi"] for s in satirlar}


def taban_oranlari(sayilar: dict[str, int], bilinmiyor_dahil: bool) -> dict[str, float]:
    kapsam = {
        ad: sayi for ad, sayi in sayilar.items()
        if bilinmiyor_dahil or ad != BILINMIYOR
    }
    toplam = sum(kapsam.values())
    return {ad: sayi / toplam for ad, sayi in kapsam.items()}


def olc(depo, kapsam: str, filtre, taban: dict[str, float]) -> list[dict]:
    k_en_buyuk = max(K_DEGERLERI)
    satirlar = []

    for teshis, sorgular in SORGULAR.items():
        for dil in DILLER:
            metin = sorgular[dil]
            sonuclar = metinle_ara(depo, metin, k_en_buyuk, filtre)
            gelen = [s.teshis for s in sonuclar]

            satir = {
                "kapsam": kapsam,
                "teshis": teshis,
                "dil": dil,
                "sorgu": metin,
                "sonuc_sayisi": len(gelen),
                "taban_oran": round(taban[teshis], 4),
                "bilinmiyor_sayisi": sum(1 for t in gelen if t == BILINMIYOR),
            }
            for k in K_DEGERLERI:
                ilk = gelen[:k]
                isabet = sum(1 for t in ilk if t == teshis) / k
                satir[f"isabet_sayisi@{k}"] = sum(1 for t in ilk if t == teshis)
                satir[f"isabet@{k}"] = round(isabet, 3)
                satir[f"kat@{k}"] = round(isabet / taban[teshis], 2)

            en_sik, adet = Counter(gelen).most_common(1)[0]
            satir["en_sik_sonuc"] = f"{en_sik} ({adet}/{len(gelen)})"
            satirlar.append(satir)

    return satirlar


def tablo_yazdir(kapsam: str, satirlar: list[dict]):
    k = max(K_DEGERLERI)
    print()
    print(f"=== Kapsam: {kapsam} ===")
    print(
        f"{'teşhis':<26} {'dil':<9} {'taban':>6} {'is@10':>6} "
        f"{'is@50':>6} {'n@50':>5} {'kat@50':>7}  en sık sonuç"
    )
    print("-" * 104)
    for s in satirlar:
        print(
            f"{s['teshis'][:26]:<26} {s['dil']:<9} "
            f"{s['taban_oran']:>6.3f} {s['isabet@10']:>6.2f} {s['isabet@50']:>6.2f} "
            f"{s[f'isabet_sayisi@{k}']:>5} {s['kat@50']:>7.2f}  {s['en_sik_sonuc']}"
        )

    print()
    print(f"Dil bazında özet ({len(SORGULAR)} teşhis, kapsam: {kapsam}):")
    print(f"{'dil':<9} {'ort. isabet@50':>15} {'ort. kat@50':>12} {'kat@50 > 1 olan':>16}")
    for dil in DILLER:
        d = [s for s in satirlar if s["dil"] == dil]
        ort_isabet = sum(s["isabet@50"] for s in d) / len(d)
        ort_kat = sum(s["kat@50"] for s in d) / len(d)
        rastgeleden_iyi = sum(1 for s in d if s["kat@50"] > 1)
        print(f"{dil:<9} {ort_isabet:>15.3f} {ort_kat:>12.2f} {rastgeleden_iyi:>12}/{len(d)}")


def main():
    depo = OturumluPgvectorDeposu(1, "hekim")
    sayilar = teshis_sayilari(depo)

    eksik = [t for t in SORGULAR if t not in sayilar]
    if eksik:
        raise SystemExit(f"HATA: Veritabanında olmayan teşhis adları: {eksik}")

    tum_satirlar = []
    for kapsam, (filtre, bilinmiyor_dahil) in KAPSAMLAR.items():
        taban = taban_oranlari(sayilar, bilinmiyor_dahil)
        satirlar = olc(depo, kapsam, filtre, taban)

        # Filtre gerçekten uygulandı mı: "bilinen" kapsamında hiç bilinmiyor
        # sonuç gelmemeli. Gelirse ölçüm geçersizdir.
        if not bilinmiyor_dahil:
            sizan = sum(s["bilinmiyor_sayisi"] for s in satirlar)
            if sizan:
                raise SystemExit(
                    f"HATA: yalniz_bilinen filtresine rağmen {sizan} bilinmiyor sonuç geldi."
                )

        tablo_yazdir(kapsam, satirlar)
        tum_satirlar.extend(satirlar)

    CIKTI.parent.mkdir(parents=True, exist_ok=True)
    with CIKTI.open("w", newline="", encoding="utf-8-sig") as dosya:
        yazici = csv.DictWriter(
            dosya, fieldnames=list(tum_satirlar[0].keys()), delimiter=";"
        )
        yazici.writeheader()
        yazici.writerows(tum_satirlar)
    print(f"\nAyrıntılar: {CIKTI}")


if __name__ == "__main__":
    main()