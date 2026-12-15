"""Gecici sistem ayari: Nehir'in 016_sistem_ayarlari.sql dosyasindaki fonksiyonlari taklit eder
(FR-69):

    vektor_veritabani_oku()               -> 'pgvector' ya da 'qdrant' (aktif herhangi bir oturum)
    vektor_veritabani_degistir(surum)     -> True; secim zaten ayniysa False (yalnizca yonetici)

Ayar butun kullanicilar icin gecerlidir; ilk deger pgvector. Her yeni aramada yeniden okunur.
Bu bir simulasyondur: denetim kaydi yazilmaz, ayar Streamlit kapaninca sifirlanir."""
import streamlit as st

from sahte_veri import KULLANICILAR


class AyarHatasi(Exception):
    pass


YETKISIZ = "Bu işlem için yetkiniz yok. Lütfen yeniden giriş yapın."
SURUMLER = ("pgvector", "qdrant")


@st.cache_resource
def _ayar():
    return {"vektor_veritabani": "pgvector"}


def _oturum(baglanti, rol=None):
    for k in KULLANICILAR.values():
        if k["id"] == baglanti.kullanici_id:
            if k["aktif"] and k["rol"] == baglanti.rol and (rol is None or k["rol"] == rol):
                return k
            break
    raise AyarHatasi(YETKISIZ)


def vektor_veritabani_oku(baglanti):
    _oturum(baglanti)
    return _ayar()["vektor_veritabani"]


def vektor_veritabani_degistir(baglanti, surum):
    _oturum(baglanti, "yonetici")
    if surum not in SURUMLER:
        raise AyarHatasi("Geçersiz veritabanı seçimi.")
    ayar = _ayar()
    if ayar["vektor_veritabani"] == surum:
        return False
    ayar["vektor_veritabani"] = surum
    return True
