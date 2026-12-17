"""Gecici oturum: Nehir'in veritabani/oturum.py dosyasindaki
uygulama_baglantisi(kullanici_id, rol) fonksiyonunun karsiligi.

Gercek fonksiyon veritabani baglantisi acar ve app.kullanici_id / app.rol
ayarlarini yapar; veritabani fonksiyonlari kimin cagirdigini buradan okur.
Bu sahte surum yalnizca kimligi ve rolu tasir. Ekranlar ikisini de ayni
sekilde kullanir:

    with uygulama_baglantisi(kullanici["id"], kullanici["rol"]) as baglanti:
        ...
"""
from dataclasses import dataclass


@dataclass(frozen=True)
class SahteBaglanti:
    kullanici_id: int
    rol: str

    def __enter__(self):
        return self

    def __exit__(self, *hata):
        return False


def uygulama_baglantisi(kullanici_id, rol):
    # oturum.py'deki oturum_dogrula ile ayni kontroller
    if type(kullanici_id) is not int or not 1 <= kullanici_id <= 2147483647:
        raise ValueError("Gecersiz kullanici kimligi.")
    if rol not in ("hekim", "hasta", "yonetici"):
        raise ValueError("Gecersiz kullanici rolu.")
    return SahteBaglanti(kullanici_id, rol)
