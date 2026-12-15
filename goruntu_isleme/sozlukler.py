"""Veri setlerindeki İngilizce değerlerin Türkçe karşılıkları ve HAM10000 → ISIC eşleştirmeleri.

Orijinal değerler değiştirilmez; veritabanında 'kod' olarak saklanır.
Bu sözlükler yalnızca kullanıcıya gösterilecek Türkçe adları ve iki veri setinin ortak adlarını verir.
"""

# Teşhis kodu (ISIC tarzı tam ad) → Türkçe gösterim adı
teshis_tr = {
    # ISIC 2020
    "unknown": "bilinmiyor",
    "nevus": "nevüs",
    "melanoma": "melanom",
    "seborrheic keratosis": "seboreik keratoz",
    "lentigo NOS": "lentigo (tanımlanmamış)",
    "lichenoid keratosis": "likenoid keratoz",
    "solar lentigo": "solar lentigo",
    "atypical melanocytic proliferation": "atipik melanositik proliferasyon",
    "cafe-au-lait macule": "sütlü kahve lekesi",
    # Yalnızca HAM10000'de olanlar
    "benign keratosis-like lesion": "iyi huylu keratoz benzeri lezyon",
    "basal cell carcinoma": "bazal hücreli karsinom",
    "actinic keratosis / intraepithelial carcinoma": "aktinik keratoz / intraepitelyal karsinom",
    "vascular lesion": "vasküler lezyon",
    "dermatofibroma": "dermatofibrom",
}

# Bölge kodu (ISIC genel bölgeleri) → Türkçe gösterim adı
bolge_tr = {
    "torso": "gövde",
    "lower extremity": "alt ekstremite",
    "upper extremity": "üst ekstremite",
    "head/neck": "baş / boyun",
    "palms/soles": "avuç içi / ayak tabanı",
    "oral/genital": "ağız / genital",
}

cinsiyet_tr = {
    "male": "erkek",
    "female": "kadın",
}

# HAM10000'deki kısa teşhis kodları → ISIC tarzı tam adlar
ham_teshis_kod = {
    "nv": "nevus",
    "mel": "melanoma",
    "bkl": "benign keratosis-like lesion",
    "bcc": "basal cell carcinoma",
    "akiec": "actinic keratosis / intraepithelial carcinoma",
    "vasc": "vascular lesion",
    "df": "dermatofibroma",
}

# HAM10000'deki ayrıntılı bölgeler → ISIC genel bölgeleri
ham_bolge_kod = {
    "back": "torso", "trunk": "torso", "abdomen": "torso", "chest": "torso",
    "lower extremity": "lower extremity", "foot": "lower extremity",
    "upper extremity": "upper extremity", "hand": "upper extremity",
    "face": "head/neck", "scalp": "head/neck", "ear": "head/neck", "neck": "head/neck",
    "acral": "palms/soles",
    "genital": "oral/genital",
}

# HAM10000'de kötü huylu sayılan teşhisler (akiec, kansere dönüşebilen lezyonları kapsar)
KOTU_HUYLU_HAM = {"mel", "bcc", "akiec"}
