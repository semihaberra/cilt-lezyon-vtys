"""Gecici kullanici yonetimi katmani: Nehir'in 007_davet_kullanici.sql dosyasindaki
fonksiyonlari taklit eder (ayni adlar, ayni parametreler, ayni donus degerleri,
ayni kontroller):

    kullanici_olustur(ad_soyad, eposta, sifre_ozeti, rol) -> yeni kullanici_id
    kullanici_durum_degistir(kullanici_id, aktif_mi)      -> True; durum zaten ayniysa False
    kullanicilari_listele()                               -> kullanicilar (sifre ozeti haric)

Uc fonksiyon da yalnizca aktif yonetici oturumuyla calisir; oturum bilgisi ilk
parametre olan baglantidan gelir (sahte_oturum.py). Durum degistirme simdilik
yalnizca hekim hesaplarinda calisir (FR-19).

Bu bir simulasyondur: degisiklikler sahte_veri.KULLANICILAR'a yazilir (yeni hesapla
giris yapilabilir, pasif hesap giris yapamaz) ve denetim kaydi yazilmaz.
Gercekte fonksiyonlar denetim kaydini da yazar (FR-67)."""
import re
from datetime import datetime

from sahte_veri import KULLANICILAR


class KullaniciHatasi(Exception):
    pass


YETKISIZ = "Bu işlem için yetkiniz yok. Lütfen yeniden giriş yapın."
_EPOSTA = re.compile(r"^[^@\s]+@[^@\s]+[.][^@\s]+$")
_BCRYPT = re.compile(r"^[$]2[aby][$](0[4-9]|[12][0-9]|3[01])[$][./A-Za-z0-9]{53}$")
_OLUSTURMA = {}      # kullanici_id -> olusturma zamani (sahte_veri'deki hesaplarda yok)


def _yonetici_oturum_id(baglanti):
    """007'deki yonetici_oturum_id() karsiligi."""
    for k in KULLANICILAR.values():
        if k["id"] == baglanti.kullanici_id:
            if baglanti.rol == "yonetici" and k["rol"] == "yonetici" and k["aktif"]:
                return k["id"]
            break
    raise KullaniciHatasi(YETKISIZ)


def kullanici_olustur(baglanti, ad_soyad, eposta, sifre_ozeti, rol):
    _yonetici_oturum_id(baglanti)
    ad = (ad_soyad or "").strip()
    eposta = (eposta or "").strip().lower()
    if not ad or len(ad) > 255:
        raise KullaniciHatasi("Ad soyad boş olamaz.")
    if len(eposta) > 255 or not _EPOSTA.match(eposta):
        raise KullaniciHatasi("Geçersiz e-posta adresi.")
    if rol not in ("hekim", "yonetici"):
        raise KullaniciHatasi("Rol hekim ya da yönetici olmalı.")
    if sifre_ozeti is None or not _BCRYPT.match(sifre_ozeti):
        raise KullaniciHatasi("Şifre özeti geçersiz.")
    if any(e.strip().lower() == eposta for e in KULLANICILAR):
        raise KullaniciHatasi("Bu e-posta adresi zaten kayıtlı.")

    yeni_id = max(k["id"] for k in KULLANICILAR.values()) + 1
    KULLANICILAR[eposta] = {"id": yeni_id, "ad": ad, "rol": rol, "aktif": True,
                            "sifre_ozeti": sifre_ozeti}
    _OLUSTURMA[yeni_id] = datetime.now()
    return yeni_id


def kullanici_durum_degistir(baglanti, kullanici_id, aktif_mi):
    _yonetici_oturum_id(baglanti)
    if kullanici_id is None or aktif_mi is None:
        raise KullaniciHatasi("Geçersiz kullanıcı veya hesap durumu.")
    for k in KULLANICILAR.values():
        if k["id"] == kullanici_id and k["rol"] == "hekim":
            if k["aktif"] == aktif_mi:
                return False
            k["aktif"] = aktif_mi
            return True
    raise KullaniciHatasi("Hekim hesabı bulunamadı. Şimdilik yalnızca hekim hesapları "
                          "pasif ya da aktif yapılabilir.")


def kullanicilari_listele(baglanti):
    _yonetici_oturum_id(baglanti)
    satirlar = [{"kullanici_id": k["id"], "ad_soyad": k["ad"], "eposta": eposta,
                 "rol": k["rol"], "aktif_mi": k["aktif"],
                 "olusturma_zamani": _OLUSTURMA.get(k["id"])}
                for eposta, k in KULLANICILAR.items()]
    return sorted(satirlar, key=lambda r: r["kullanici_id"])
