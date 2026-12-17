
import argparse
import pandas as pd
from pathlib import Path

dosya_yolu = Path("veri/ust_veri.parquet")
kopya_yolu = Path("goruntu_isleme/kopyalar.csv")
parser = argparse.ArgumentParser()
parser.add_argument(
    "--rapor",
    type=Path,
    default=Path("veri/dogrulama_raporu.csv")
)
rapor_yolu = parser.parse_args().rapor

if not dosya_yolu.is_file():
    print("HATA: ust_veri.parquet bulunamadi!")
    raise SystemExit(1)

if not kopya_yolu.is_file():
    print("HATA: Kopya goruntu listesi bulunamadi!")
    raise SystemExit(1)

try:
    veri = pd.read_parquet(dosya_yolu)
    kopyalar = pd.read_csv(kopya_yolu, dtype="string")
except Exception as hata:
    print("Dosya okunamadi:", hata)
    raise SystemExit(1)

veri = veri.reset_index(drop=True)

gerekli_sutunlar = [
    "goruntu_id",
    "veri_seti",
    "hasta_id",
    "lezyon_id",
    "yas",
    "cinsiyet_kod",
    "bolge_kod",
    "teshis_kod",
    "dosya_yolu",
    "dosya_var",
    "kotu_huylu",
    "kopya_mi",
    "kopya_asil_id"
]

eksik_sutunlar = [
    sutun for sutun in gerekli_sutunlar
    if sutun not in veri.columns
]

if eksik_sutunlar:
    print("HATA: Eksik sutunlar:", eksik_sutunlar)
    raise SystemExit(1)


def metin_hazirla(sutun):
    sonuc = veri[sutun].astype("string").str.strip()
    sonuc = sonuc.mask(sonuc.eq("").fillna(False))
    return sonuc


goruntu = metin_hazirla("goruntu_id")
kaynak = metin_hazirla("veri_seti").str.lower()
hasta = metin_hazirla("hasta_id")
lezyon = metin_hazirla("lezyon_id")
cinsiyet = metin_hazirla("cinsiyet_kod").str.lower()
bolge = metin_hazirla("bolge_kod")
teshis = metin_hazirla("teshis_kod")
gorsel_yolu = metin_hazirla("dosya_yolu")

rapor = []


def sorun_ekle(kosul, alan, aciklama, tur):
    kosul = pd.Series(
        kosul, index=veri.index
    ).fillna(False).astype(bool)

    for i in veri.index[kosul]:
        rapor.append({
            "kayit_no": int(i) + 1,
            "veri_seti": kaynak.loc[i],
            "goruntu_id": goruntu.loc[i],
            "lezyon_id": lezyon.loc[i],
            "alan": alan,
            "sorun": aciklama,
            "tur": tur
        })


sorun_ekle(
    goruntu.isna(),
    "goruntu_id",
    "Goruntu kimligi eksik",
    "HATA"
)

sorun_ekle(
    goruntu.notna() & goruntu.duplicated(keep=False),
    "goruntu_id",
    "Tekrarlanan goruntu kimligi",
    "HATA"
)

sorun_ekle(
    lezyon.isna(),
    "lezyon_id",
    "Lezyon kimligi eksik",
    "HATA"
)

gecerli_kaynaklar = ["isic2020", "ham10000"]

sorun_ekle(
    kaynak.isna() | ~kaynak.isin(gecerli_kaynaklar),
    "veri_seti",
    "Gecersiz veri seti",
    "HATA"
)

sorun_ekle(
    (kaynak == "isic2020") & hasta.isna(),
    "hasta_id",
    "ISIC hasta kimligi eksik",
    "HATA"
)

yas_metin = veri["yas"].astype("string").str.strip()

yas_eksik = (
    veri["yas"].isna()
    | yas_metin.eq("").fillna(False)
)

yas = pd.to_numeric(veri["yas"], errors="coerce")

yas_gecersiz = (
    ~yas_eksik
    & (yas.isna() | (yas < 0) | (yas > 120))
)

sorun_ekle(
    yas_eksik,
    "yas",
    "Yas bilgisi eksik",
    "UYARI"
)

sorun_ekle(
    yas_gecersiz,
    "yas",
    "Gecersiz yas degeri",
    "HATA"
)

gecerli_cinsiyetler = ["male", "female", "unknown"]

sorun_ekle(
    cinsiyet.isna(),
    "cinsiyet_kod",
    "Cinsiyet bilgisi eksik",
    "UYARI"
)

sorun_ekle(
    cinsiyet.notna()
    & ~cinsiyet.isin(gecerli_cinsiyetler),
    "cinsiyet_kod",
    "Gecersiz cinsiyet kodu",
    "HATA"
)

sorun_ekle(
    bolge.isna(),
    "bolge_kod",
    "Anatomik bolge eksik",
    "UYARI"
)

sorun_ekle(
    teshis.isna(),
    "teshis_kod",
    "Teshis kodu eksik",
    "HATA"
)

sorun_ekle(
    gorsel_yolu.isna(),
    "dosya_yolu",
    "Goruntu dosya yolu eksik",
    "HATA"
)

sorun_ekle(
    ~veri["dosya_var"].eq(True).fillna(False),
    "dosya_var",
    "Goruntu dosyasi mevcut olarak isaretlenmemis",
    "HATA"
)

kontrol = pd.DataFrame({
    "veri_seti": kaynak,
    "lezyon_id": lezyon,
    "hasta_id": hasta,
    "teshis_kod": teshis,
    "bolge_kod": bolge
})

gruplar = kontrol.groupby(
    ["veri_seti", "lezyon_id"],
    dropna=True
)

for alan, aciklama, tur in [
    (
        "hasta_id",
        "Ayni lezyonda farkli hasta kimligi",
        "HATA"
    ),
    (
        "teshis_kod",
        "Ayni lezyonda farkli teshis",
        "HATA"
    ),
    (
        "bolge_kod",
        "Ayni lezyonda farkli anatomik bolge",
        "UYARI"
    )
]:
    celiski = (
        gruplar[alan]
        .transform("nunique")
        .gt(1)
        .fillna(False)
    )

    sorun_ekle(
        celiski,
        alan,
        aciklama,
        tur
    )

ortak_kimlik = (
    kontrol.groupby("lezyon_id", dropna=True)["veri_seti"]
    .transform("nunique")
    .gt(1)
    .fillna(False)
)

sorun_ekle(
    ortak_kimlik,
    "lezyon_id",
    "Iki veri setinde ayni lezyon kimligi",
    "HATA"
)


kopya_sutunlari = ["goruntu_id", "asil_id", "kaynak"]

if any(sutun not in kopyalar.columns for sutun in kopya_sutunlari):
    print("HATA: Kopya listesinin sutunlari eksik!")
    raise SystemExit(1)

kopyalar = kopyalar[kopya_sutunlari].copy()

for sutun in kopya_sutunlari:
    kopyalar[sutun] = kopyalar[sutun].str.strip()

if kopyalar.isna().any().any() or kopyalar.eq("").any().any():
    raise SystemExit("HATA: Kopya listesinde bos alan var.")

if kopyalar["goruntu_id"].duplicated().any():
    raise SystemExit("HATA: Tekrarlanan kopya kimligi var.")

if kopyalar["asil_id"].isin(kopyalar["goruntu_id"]).any():
    raise SystemExit("HATA: Kopya zinciri bulundu.")

if not kopyalar["kaynak"].isin(
    ["isic_listesi", "vektor_taramasi"]
).all():
    raise SystemExit("HATA: Gecersiz kopya kaynagi.")

beklenen_asil = goruntu.map(
    kopyalar.set_index("goruntu_id")["asil_id"]
)

gercek_asil = metin_hazirla("kopya_asil_id")

sorun_ekle(
    ~veri["kopya_mi"].eq(
        beklenen_asil.notna()
    ).fillna(False),
    "kopya_mi",
    "Ortak listeyle kopya isareti uyumsuz",
    "HATA"
)

sorun_ekle(
    gercek_asil.fillna("") != beklenen_asil.fillna(""),
    "kopya_asil_id",
    "Ortak listeyle asil goruntu kimligi uyumsuz",
    "HATA"
)

kopyalar = kopyalar.rename(columns={
    "asil_id": "image_name_1",
    "goruntu_id": "image_name_2"
})

kayitlar = veri.drop_duplicates(
    subset="goruntu_id"
).set_index("goruntu_id")

kopya_alanlari = [
    "lezyon_id",
    "hasta_id",
    "teshis_kod",
    "bolge_kod",
    "yas",
    "cinsiyet_kod",
    "kotu_huylu"
]

kopya_alan_sayilari = {
    alan: 0 for alan in kopya_alanlari
}

celiskili_ciftler = set()
eksik_kopya_cifti = 0

for sira, satir in kopyalar.iterrows():

    gid1 = str(satir["image_name_1"]).strip()
    gid2 = str(satir["image_name_2"]).strip()

    if gid1 not in kayitlar.index or gid2 not in kayitlar.index:
        eksik_kopya_cifti += 1

        rapor.append({
            "kayit_no": "",
            "veri_seti": "genel",
            "goruntu_id": f"{gid1} / {gid2}",
            "lezyon_id": "",
            "alan": "goruntu_id",
            "sorun": "Kopya listesindeki goruntu ortak veride bulunamadi",
            "tur": "HATA"
        })
        continue

    asil_kopya_mi = kayitlar.at[gid1, "kopya_mi"]
    kopya_mi = kayitlar.at[gid2, "kopya_mi"]
    kopya_asil_id = kayitlar.at[gid2, "kopya_asil_id"]

    if (
        pd.isna(asil_kopya_mi)
        or asil_kopya_mi != False
        or pd.isna(kopya_mi)
        or kopya_mi != True
        or pd.isna(kopya_asil_id)
        or str(kopya_asil_id).strip() != gid1
    ):
        rapor.append({
            "kayit_no": "",
            "veri_seti": "genel",
            "goruntu_id": gid2,
            "lezyon_id": kayitlar.at[gid2, "lezyon_id"],
            "alan": "kopya_mi / kopya_asil_id",
            "sorun": f"Kopya isaretlemesi veya asil goruntu eslesmesi hatali: {gid1} / {gid2}",
            "tur": "HATA"
        })

    for alan in kopya_alanlari:

        deger1 = kayitlar.at[gid1, alan]
        deger2 = kayitlar.at[gid2, alan]

        ayni = (
            (pd.isna(deger1) and pd.isna(deger2))
            or
            (
                pd.notna(deger1)
                and pd.notna(deger2)
                and deger1 == deger2
            )
        )

        if not ayni:

            celiskili_ciftler.add(sira)
            kopya_alan_sayilari[alan] += 1

            rapor.append({
                "kayit_no": "",
                "veri_seti": "genel",
                "goruntu_id": gid1,
                "lezyon_id": kayitlar.at[gid1, "lezyon_id"],
                "alan": alan,
                "sorun": (
                    f"Kopya cifti {gid1} / {gid2}: "
                    f"{alan} degerleri farkli "
                    f"({deger1} / {deger2})"
                ),
                "tur": "HATA"
            })

sutunlar = [
    "kayit_no",
    "veri_seti",
    "goruntu_id",
    "lezyon_id",
    "alan",
    "sorun",
    "tur"
]

rapor_df = pd.DataFrame(
    rapor,
    columns=sutunlar
)

ozet_satirlari = []

for alan, aciklama in [
    ("hasta_id", "Ayni lezyonda farkli hasta kimligi"),
    ("teshis_kod", "Ayni lezyonda farkli teshis"),
    ("bolge_kod", "Ayni lezyonda farkli anatomik bolge")
]:
    sayi = rapor_df.loc[
        rapor_df["sorun"] == aciklama, "lezyon_id"
    ].nunique()

    ozet_satirlari.append({
        "kayit_no": "",
        "veri_seti": "genel",
        "goruntu_id": "",
        "lezyon_id": "",
        "alan": alan,
        "sorun": f"DBR-45 kontrol sonucu: {aciklama} - {sayi} celiskili lezyon",
        "tur": "BILGI"
    })

sifir_yas = int(
    ((kaynak == "ham10000") & yas.eq(0)).sum()
)

ozet_satirlari.append({
    "kayit_no": "",
    "veri_seti": "ham10000",
    "goruntu_id": "",
    "lezyon_id": "",
    "alan": "yas",
    "sorun": f"Yasi 0 olan goruntu sayisi: {sifir_yas}",
    "tur": "BILGI"
})


for alan, aciklama, sayi in [
    (
        "goruntu_id",
        "Ortak listedeki toplam kopya cifti",
        len(kopyalar)
    ),
    (
        "lezyon_id",
        "Kopya ciftlerinde farkli lezyon kimligi",
        kopya_alan_sayilari["lezyon_id"]
    ),
    (
        "bolge_kod",
        "Kopya ciftlerinde farkli anatomik bolge",
        kopya_alan_sayilari["bolge_kod"]
    )
]:
    ozet_satirlari.append({
        "kayit_no": "",
        "veri_seti": "genel",
        "goruntu_id": "",
        "lezyon_id": "",
        "alan": alan,
        "sorun": f"{aciklama}: {sayi}",
        "tur": "BILGI"
    })

kaydedilecek_rapor = pd.concat(
    [
        rapor_df,
        pd.DataFrame(ozet_satirlari, columns=sutunlar)
    ],
    ignore_index=True
)


kaydedilecek_rapor["cozum"] = ""

kopya_sorunlari = kaydedilecek_rapor["sorun"].str.startswith(
    "Kopya cifti ", na=False
)

kaydedilecek_rapor.loc[kopya_sorunlari, "cozum"] = (
    "Kaynak metadata degistirilmedi. "
    "Kopya goruntu isaretlendi ve arama ile degerlendirme disinda tutulacak."
)

eksik_bilgi = (
    (kaydedilecek_rapor["tur"] == "UYARI")
    & kaydedilecek_rapor["sorun"].str.contains("eksik", case=False, na=False)
)

kaydedilecek_rapor.loc[eksik_bilgi, "cozum"] = (
    "Kaynakta eksik bilgi; veritabaninda NULL olarak korunacak."
)

kaydedilecek_rapor.loc[
    kaydedilecek_rapor["tur"] == "BILGI", "cozum"
] = "Kontrol sonucu bilgilendirme amaclidir."

diger_hatalar = (
    (kaydedilecek_rapor["tur"] == "HATA")
    & ~kopya_sorunlari
)

kaydedilecek_rapor.loc[diger_hatalar, "cozum"] = (
    "Veri sorumlusu tarafindan incelenmeli."
)


kaydedilecek_rapor.to_csv(
    rapor_yolu,
    index=False,
    encoding="utf-8-sig",
    sep=";"
)

print("\n--- ORTAK METADATA DOGRULAMA ---")

print("Toplam goruntu:", len(veri))

print("\n--- VERI SETI DAGILIMI ---")
print(kaynak.value_counts(dropna=False))

print("\n--- HATA VE UYARI SAYILARI ---")
print("HATA:", (rapor_df["tur"] == "HATA").sum())
print("UYARI:", (rapor_df["tur"] == "UYARI").sum())

print("\n--- ALAN BAZINDA SORUNLAR ---")
print(rapor_df["alan"].value_counts())

print("\n--- SORUN BULUNAN FARKLI GORUNTU ---")
print(rapor_df["goruntu_id"].nunique())

print("\n--- RAPOR KAYDEDILDI ---")
print(rapor_yolu.resolve())


print("\n--- ORTAK KOPYA LISTESI KONTROLU ---")

print("Toplam kopya cifti:", len(kopyalar))
print("Resmi ISIC:", int(kopyalar["kaynak"].eq("isic_listesi").sum()))
print("Ek kopyalar:", int(kopyalar["kaynak"].eq("vektor_taramasi").sum()))
print("Isaretli kopya:", int(veri["kopya_mi"].eq(True).sum()))
print("Aramada kullanilacak:", int(veri["kopya_mi"].eq(False).sum()))

print("Ortak veride bulunamayan cift:", eksik_kopya_cifti)

print(
    "Farkli lezyon kimligi:",
    kopya_alan_sayilari["lezyon_id"]
)

print(
    "Farkli anatomik bolge:",
    kopya_alan_sayilari["bolge_kod"]
)

print(
    "Celiskili kopya cifti:",
    len(celiskili_ciftler)
)




print("\n--- LEZYON CELISKI KONTROLU (DBR-45) ---")

for sorun in [
    "Ayni lezyonda farkli hasta kimligi",
    "Ayni lezyonda farkli teshis",
    "Ayni lezyonda farkli anatomik bolge"
]:
    sayi = rapor_df.loc[
        rapor_df["sorun"] == sorun, "lezyon_id"
    ].nunique()

    print(sorun, ":", sayi)

print("\nHAM10000 yas 0 kayit sayisi:",
      ((kaynak == "ham10000") & yas.eq(0)).sum())


print("\n--- KONTROL TAMAMLANDI ---")