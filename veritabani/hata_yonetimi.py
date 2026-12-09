
import os
import time
import logging

import psycopg

from psycopg import errors
from dotenv import load_dotenv


load_dotenv()

logger = logging.getLogger(__name__)


class VeritabaniHatasi(Exception):

    def __init__(
        self,
        mesaj,
        hata_kodu,
        deneme_sayisi,
        kaydedildi
    ):

        super().__init__(mesaj)

        self.hata_kodu = hata_kodu
        self.deneme_sayisi = deneme_sayisi
        self.kaydedildi = kaydedildi


def baglanti_hatasi_mi(hata):

    kod = getattr(
        hata,
        "sqlstate",
        None
    )

    if kod is not None:

        return kod in {
            "08000",
            "08001",
            "08003",
            "08006",
            "08007",
            "57P01",
            "57P02",
            "57P03"
        }

    return isinstance(
        hata,
        psycopg.OperationalError
    )


def hata_kodu_al(hata):

    kod = getattr(
        hata,
        "sqlstate",
        None
    )

    if kod:
        return kod

    if baglanti_hatasi_mi(hata):
        return "08000"

    return type(hata).__name__[:30]


def hata_mesaji_al(hata):

    if isinstance(
        hata,
        errors.UniqueViolation
    ):
        return (
            "Bu kayit zaten mevcut. "
            "Bilgileri kontrol edip tekrar deneyin."
        )

    if isinstance(
        hata,
        errors.ForeignKeyViolation
    ):
        return (
            "Iliskili kayit bulunamadi veya "
            "baska bir kayit tarafindan kullaniliyor."
        )

    if isinstance(
        hata,
        errors.CheckViolation
    ):
        return (
            "Girilen deger izin verilen "
            "kurallara uygun degil."
        )

    if isinstance(
        hata,
        errors.NotNullViolation
    ):
        return (
            "Zorunlu bilgilerden biri eksik."
        )

    if isinstance(
        hata,
        errors.InsufficientPrivilege
    ):
        return (
            "Bu islemi yapmak icin "
            "yetkiniz bulunmuyor."
        )

    if isinstance(
        hata,
        errors.InvalidTextRepresentation
    ):
        return (
            "Girilen bilgi uygun veri "
            "biciminde degil."
        )

    if isinstance(
        hata,
        errors.QueryCanceled
    ):
        return (
            "Islem tamamlanamadi veya "
            "zaman asimina ugradi."
        )

    if baglanti_hatasi_mi(hata):
        return (
            "Veritabani baglantisi kurulamadi "
            "veya kesildi. Baglantiyi kontrol edin."
        )

    if isinstance(
        hata,
        psycopg.DataError
    ):
        return (
            "Girilen veri gecersiz veya "
            "izin verilen sinirlari asiyor."
        )

    return (
        "Veritabani islemi tamamlanamadi. "
        "Lutfen sistem yoneticisine basvurun."
    )


def hata_kaydet(
    islem_adi: str,
    hata_kodu: str,
    mesaj: str,
    kullanici_id: int | None = None,
    kaynak_veritabani: str = "postgresql",
    dsn: str | None = None
) -> bool:

    if (
        not isinstance(islem_adi, str)
        or not 1 <= len(islem_adi) <= 100
    ):
        raise ValueError(
            "Gecersiz islem adi."
        )

    if kaynak_veritabani not in (
        "postgresql",
        "qdrant"
    ):
        raise ValueError(
            "Gecersiz veritabani kaynagi."
        )

    if (
        not isinstance(hata_kodu, str)
        or not 1 <= len(hata_kodu) <= 30
    ):
        raise ValueError(
            "Gecersiz hata kodu."
        )

    if (
        not isinstance(mesaj, str)
        or not mesaj.strip()
    ):
        raise ValueError(
            "Hata mesaji gerekli."
        )

    dsn = (
        dsn
        or os.getenv("POSTGRES_HATA_DSN")
    )

    if dsn:

        try:

            with psycopg.connect(
                dsn,
                connect_timeout=5
            ) as con:

                con.execute("""
                    INSERT INTO public.hata_kaydi (
                        zaman,
                        islem_adi,
                        kaynak_veritabani,
                        hata_kodu,
                        mesaj,
                        kullanici_id
                    )
                    VALUES (
                        CURRENT_TIMESTAMP,
                        %s,
                        %s,
                        %s,
                        %s,
                        %s
                    )
                """, (
                    islem_adi,
                    kaynak_veritabani,
                    hata_kodu,
                    mesaj,
                    kullanici_id
                ))

            return True

        except psycopg.Error:

            pass

    logger.error(
        "Hata kaydi veritabanina yazilamadi. "
        "Islem=%s Kaynak=%s Kod=%s",
        islem_adi,
        kaynak_veritabani,
        hata_kodu
    )

    return False


def guvenli_calistir(
    islem,
    islem_adi: str,
    *,
    kullanici_id: int | None = None,
    hata_dsn: str | None = None,
    tekrar_guvenli: bool = False,
    bekle=time.sleep
):

    if not callable(islem):
        raise ValueError(
            "Calistirilabilir islem gerekli."
        )

    if (
        not isinstance(islem_adi, str)
        or not 1 <= len(islem_adi) <= 100
    ):
        raise ValueError(
            "Gecersiz islem adi."
        )

    if type(tekrar_guvenli) is not bool:
        raise ValueError(
            "Tekrar tercihi boolean olmali."
        )

    for deneme in range(1, 4):

        try:

            return islem()

        except psycopg.Error as hata:

            kod = hata_kodu_al(
                hata
            )

            mesaj = hata_mesaji_al(
                hata
            )

            yeniden_dene = (
                baglanti_hatasi_mi(hata)
                and tekrar_guvenli
                and deneme < 3
            )

            if (
                baglanti_hatasi_mi(hata)
                and not tekrar_guvenli
            ):

                mesaj = (
                    "Baglanti kesildi. Islemin "
                    "tamamlanip tamamlanmadigini "
                    "kontrol etmeden tekrar etmeyin."
                )

            kaydedildi = hata_kaydet(
                islem_adi=islem_adi,
                hata_kodu=kod,
                mesaj=(
                    f"Deneme {deneme}: {mesaj}"
                ),
                kullanici_id=kullanici_id,
                kaynak_veritabani="postgresql",
                dsn=hata_dsn
            )

            if yeniden_dene:

                bekle(
                    2 ** (deneme - 1)
                )

                continue

            raise VeritabaniHatasi(
                mesaj=mesaj,
                hata_kodu=kod,
                deneme_sayisi=deneme,
                kaydedildi=kaydedildi
            ) from None
