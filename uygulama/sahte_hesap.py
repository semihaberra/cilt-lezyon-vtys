"""Gecici hesap katmani: Nehir'in 015_kullanici_hesap_fonksiyonlari.sql dosyasindaki oturumlu
fonksiyonlari taklit eder (ayni adlar, ayni donus degerleri, ayni oturum kontrolleri):

    kendi_sifre_ozetini_oku()             -> oturumdaki kullanicinin sifre ozeti (yoksa None)
    sifre_degistir(eski_ozet, yeni_ozet)  -> True; yeni ozet eskisiyle ayniysa False
    kvkk_onay_durumu()                    -> True / False (yalnizca hasta)
    kvkk_onayla()                         -> True; zaten onaylanmissa False (yalnizca hasta)
    hesap_silme_talebi_olustur()          -> True; zaten talep varsa False (yalnizca hasta)

Oturum bilgisi ilk parametre olan baglantidan gelir (sahte_oturum.py). Bu bir simulasyondur:
degisiklikler sahte_veri.KULLANICILAR'a yazilir, denetim kaydi yazilmaz (gercekte fonksiyonlar
yazar). Giris fonksiyonlari (giris_bilgisi_oku, giris_kaydi_olustur) entegrasyonda kimlik.py'ye
baglanacak."""
import re

import streamlit as st

from sahte_veri import KULLANICILAR


class HesapHatasi(Exception):
    pass


YETKISIZ = "Bu işlem için yetkiniz yok. Lütfen yeniden giriş yapın."
_BCRYPT = re.compile(r"^[$]2[aby][$](0[4-9]|[12][0-9]|3[01])[$][./A-Za-z0-9]{53}$")


@st.cache_resource
def _silme_talepleri():
    return set()        # gercekte denetim kaydinda 'hesap_silme_talebi' satirlari


def _hesap(baglanti, rol=None):
    """015'teki hesap_oturum_id() karsiligi: oturumdaki kullanici aktif ve rolu dogru olmali."""
    for k in KULLANICILAR.values():
        if k["id"] == baglanti.kullanici_id:
            if k["aktif"] and k["rol"] == baglanti.rol and (rol is None or k["rol"] == rol):
                return k
            break
    raise HesapHatasi(YETKISIZ)


def kendi_sifre_ozetini_oku(baglanti):
    return _hesap(baglanti).get("sifre_ozeti")


def sifre_degistir(baglanti, eski_ozet, yeni_ozet):
    k = _hesap(baglanti)
    if yeni_ozet is None or not _BCRYPT.match(yeni_ozet):
        raise HesapHatasi("Yeni şifre özeti geçersiz.")
    if k.get("sifre_ozeti") is None or eski_ozet != k["sifre_ozeti"]:
        # Arada sifre baska bir oturumda degistiyse de buraya dusulur
        raise HesapHatasi("Şifre değiştirilemedi. Sayfayı yenileyip yeniden deneyin.")
    if yeni_ozet == k["sifre_ozeti"]:
        return False
    k["sifre_ozeti"] = yeni_ozet
    return True


def kvkk_onay_durumu(baglanti):
    return _hesap(baglanti, "hasta").get("kvkk_onay_zamani") is not None


def kvkk_onayla(baglanti):
    from datetime import datetime
    k = _hesap(baglanti, "hasta")
    if k.get("kvkk_onay_zamani") is not None:
        return False
    k["kvkk_onay_zamani"] = datetime.now()
    return True


def hesap_silme_talebi_olustur(baglanti):
    k = _hesap(baglanti, "hasta")
    talepler = _silme_talepleri()
    if k["id"] in talepler:
        return False
    talepler.add(k["id"])
    return True
