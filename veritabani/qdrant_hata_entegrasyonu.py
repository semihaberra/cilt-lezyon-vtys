from veritabani.hata_yonetimi import hata_kaydet


HATA_MESAJLARI = {
    "QDRANT_BAGLANTI": (
        "Qdrant baglantisi kurulamadi veya kesildi."
    ),
    "QDRANT_YETKI": (
        "Qdrant erisim yetkisi bulunmuyor."
    ),
    "QDRANT_KOLEKSIYON_YOK": (
        "Qdrant koleksiyonu bulunamadi."
    ),
    "QDRANT_GECERSIZ_ISTEK": (
        "Qdrant istegi gecersiz bulundu."
    ),
    "QDRANT_BEKLENMEYEN": (
        "Beklenmeyen Qdrant hatasi olustu."
    )
}


def qdrant_hata_kaydet(
    kayit: dict,
    *,
    dsn: str | None = None
) -> bool:

    if kayit.get("kaynak_veritabani") != "qdrant":
        raise ValueError(
            "Gecersiz hata kaynagi."
        )

    kod = kayit.get("hata_kodu")

    if kod not in HATA_MESAJLARI:
        kod = "QDRANT_BEKLENMEYEN"

    return hata_kaydet(
        islem_adi=kayit["islem_adi"],
        hata_kodu=kod,
        mesaj=HATA_MESAJLARI[kod],
        kullanici_id=kayit.get("kullanici_id"),
        kaynak_veritabani="qdrant",
        dsn=dsn
    )


def qdrant_hata_yazicisini_ayarla(
    kullanici_bul=None,
    *,
    dsn: str | None = None
):

    from veritabani.qdrant.hata import (
        kayit_yazicisini_ayarla
    )

    if kullanici_bul is None:
        kullanici_bul = lambda: None

    if not callable(kullanici_bul):
        raise ValueError(
            "Kullanici bulma fonksiyonu gerekli."
        )

    def yazici(kayit):

        return qdrant_hata_kaydet(
            kayit,
            dsn=dsn
        )

    kayit_yazicisini_ayarla(
        yazici,
        kullanici_bul
    )
