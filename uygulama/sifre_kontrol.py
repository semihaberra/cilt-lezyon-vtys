"""Sifre kurallari ve bcrypt islemleri (FR-14, FR-17, FR-58).
bcrypt en fazla 72 bayt isler; daha uzun sifre (bcrypt 5) hata verir ya da (eski surumler) sessizce kesilir."""
import logging

import bcrypt

EN_AZ_SIFRE = 8
EN_FAZLA_BAYT = 72
gunluk = logging.getLogger("dermasearch")


class SifreHatasi(Exception):
    pass


def sifre_kural_hatasi(sifre):
    """Kurala uymayan sifre icin kullaniciya gosterilecek mesaj; uygunsa None."""
    if len(sifre) < EN_AZ_SIFRE:
        return f"Şifre en az {EN_AZ_SIFRE} karakter olmalı."
    if len(sifre.encode("utf-8")) > EN_FAZLA_BAYT:
        return (f"Şifre çok uzun: en fazla {EN_FAZLA_BAYT} bayt olabilir "
                "(Türkçe harfler ve semboller 2 bayt sayılır).")
    return None


def sifre_ozetle(sifre):
    try:
        return bcrypt.hashpw(sifre.encode("utf-8"), bcrypt.gensalt()).decode()
    except (ValueError, TypeError):
        gunluk.warning("sifre ozeti uretilemedi")
        raise SifreHatasi("Şifre işlenemedi. Lütfen farklı bir şifre deneyin.") from None


def sifre_dogru_mu(sifre, ozet):
    if len(sifre.encode("utf-8")) > EN_FAZLA_BAYT:     # bcrypt'e hic gonderilmez (Nehir #34)
        return False
    try:
        return bcrypt.checkpw(sifre.encode("utf-8"), ozet.encode())
    except (ValueError, TypeError):
        return False
