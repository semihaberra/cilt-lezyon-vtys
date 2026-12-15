"""Gecici davet katmani: Berra'nin e-posta gondericisini ve 012'deki davet_kabul fonksiyonunu
taklit eder (FR-58).

Gercekte:
  * Gonderici davet e-postasini atarken anahtari secrets.token_urlsafe(32) ile uretir;
    veritabanina yalnizca SHA-256 ozeti (davet_token_ozeti) ve son tarih yazilir.
  * Baglanti bicimi: <uygulama adresi>/?davet=<anahtar>. 72 saat gecerli, tek kullanimlik.
  * davet_kabul(p_token, p_sifre_ozeti): basariliysa kullanici_id, gecersiz ya da suresi
    dolmussa NULL dondurur. KVKK onayi ayni islemde kaydedilir.

Bu simulasyonda e-posta gonderilmez: davet baglantisi Streamlit'in calistigi cmd penceresine
"[SAHTE E-POSTA]" diye yazilir. Veritabani baglaninca bu dosyanin yerini gercek
davet_kabul cagrisi alacak; sifre belirleme sayfasi ayni kalacak."""
import hashlib
import re
import secrets
from datetime import datetime, timedelta

import streamlit as st

from sahte_veri import KULLANICILAR

GECERLILIK = timedelta(hours=72)
UYGULAMA_ADRESI = "http://localhost:8501"
_BCRYPT = re.compile(r"^[$]2[aby][$](0[4-9]|[12][0-9]|3[01])[$][./A-Za-z0-9]{53}$")


@st.cache_resource
def _depo():
    return {"davetler": {}}     # anahtar ozeti -> {kullanici_id, eposta, ad, son_tarih, kullanildi}


def _ozet(anahtar):
    return hashlib.sha256(anahtar.encode()).hexdigest()


def davet_gonder(kullanici_id, eposta, ad):
    """E-posta gondericisinin karsiligi: anahtar uretir, ozetini saklar, baglantiyi 'gonderir'."""
    anahtar = secrets.token_urlsafe(32)
    _depo()["davetler"][_ozet(anahtar)] = {
        "kullanici_id": kullanici_id, "eposta": eposta, "ad": ad,
        "son_tarih": datetime.now() + GECERLILIK, "kullanildi": False,
    }
    print(f"[SAHTE E-POSTA] {eposta} adresine davet: {UYGULAMA_ADRESI}/?davet={anahtar}", flush=True)
    return anahtar


def davet_kabul(token, sifre_ozeti):
    """Basariliysa kullanici_id, anahtar gecersiz / kullanilmis / suresi dolmussa None."""
    if not token or sifre_ozeti is None or not _BCRYPT.match(sifre_ozeti):
        return None
    davetler = _depo()["davetler"]
    kayit = davetler.get(_ozet(token))
    if kayit is None or kayit["kullanildi"] or kayit["son_tarih"] < datetime.now():
        return None

    # Davetli hasta artik sifresiyle giris yapabilir; KVKK onayi ayni islemde yazilir
    KULLANICILAR[kayit["eposta"]] = {
        "id": kayit["kullanici_id"], "ad": kayit["ad"], "rol": "hasta", "aktif": True,
        "sifre_ozeti": sifre_ozeti, "kvkk_onay_zamani": datetime.now(),
    }
    # Ayni kullaniciya gitmis butun davetler artik kullanilamaz (tek kullanimlik)
    for d in davetler.values():
        if d["kullanici_id"] == kayit["kullanici_id"]:
            d["kullanildi"] = True
    import sahte_paylasim       # dongusel import olmasin diye burada
    sahte_paylasim.davetli_kaydini_kaldir(kayit["eposta"])
    return kayit["kullanici_id"]
