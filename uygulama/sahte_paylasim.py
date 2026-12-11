"""Gecici paylasim katmani: Nehir'in 008_paylasim_fonksiyonlari.sql dosyasindaki
paylasim_olustur fonksiyonunu taklit eder (ayni parametreler, ayni kontroller).
Veritabani baglaninca bu dosyadaki fonksiyonlar gercek sorgularla degistirilecek;
ekranlar ayni kalacak."""
import itertools
from dataclasses import dataclass
from datetime import datetime

import streamlit as st

from sahte_veri import KULLANICILAR


class PaylasimHatasi(Exception):
    pass


@dataclass
class Paylasim:
    paylasim_id: int
    sorgu_id: int
    hekim_id: int
    hasta_id: int
    hasta_eposta: str
    hekim_notu: str | None
    kontrol_onerisi: str | None
    paylasim_zamani: datetime
    aktif_mi: bool = True


@st.cache_resource
def _depo():
    # Sunucu acik kaldikca butun oturumlar ayni kayitlari gorur:
    # hekim paylasir, cikis yapar, hasta girip paylasimi gorur.
    return {
        "sorgular": {},                  # sorgu_id -> hekim_id
        "paylasimlar": [],
        "davetliler": {},                # eposta -> {"id", "ad"}  (sifresi olmayan hasta hesaplari)
        "sorgu_sayac": itertools.count(1),
        "paylasim_sayac": itertools.count(1),
        "kullanici_sayac": itertools.count(100),
    }


def sorgu_kaydet(hekim_id):
    """Arama yapilinca cagrilir. Gercekte Nehir'in sorgu kayit fonksiyonu sorgu_id dondurecek."""
    d = _depo()
    sorgu_id = next(d["sorgu_sayac"])
    d["sorgular"][sorgu_id] = hekim_id
    return sorgu_id


def _kullanici_bul(eposta):
    k = KULLANICILAR.get(eposta)
    if k is not None:
        return {"id": k["id"], "rol": k["rol"], "aktif": k["aktif"]}
    dv = _depo()["davetliler"].get(eposta)
    if dv is not None:
        return {"id": dv["id"], "rol": "hasta", "aktif": True}
    return None


def kullanici_adi(kullanici_id):
    for k in KULLANICILAR.values():
        if k["id"] == kullanici_id:
            return k["ad"]
    for dv in _depo()["davetliler"].values():
        if dv["id"] == kullanici_id:
            return dv["ad"]
    return "Bilinmeyen kullanıcı"


def paylasim_olustur(hekim_id, sorgu_id, hasta_eposta, hekim_notu=None,
                     kontrol_onerisi=None, hasta_ad_soyad=None):
    """008'deki paylasim_olustur ile ayni sira ve kontroller. paylasim_id dondurur."""
    d = _depo()
    if d["sorgular"].get(sorgu_id) != hekim_id:
        raise PaylasimHatasi("Bu sorgu size ait değil, paylaşılamaz.")

    eposta = (hasta_eposta or "").strip().lower()
    if not eposta or len(eposta) > 255 or "@" not in eposta or "." not in eposta.split("@")[-1]:
        raise PaylasimHatasi("Geçersiz e-posta adresi. Lütfen hastanın e-posta adresini kontrol edin.")

    hasta = _kullanici_bul(eposta)
    if hasta is not None:
        if hasta["rol"] != "hasta" or not hasta["aktif"]:
            raise PaylasimHatasi("Bu e-posta adresiyle paylaşım yapılamaz: adres bir hekim ya da "
                                 "yönetici hesabına ait veya hesap pasif. Sonuçlar yalnızca aktif "
                                 "hasta hesaplarıyla paylaşılabilir.")
        hasta_id = hasta["id"]
    else:
        # Kayitli hesap yok: sifresiz davetli hasta hesabi acilir (FR-58)
        hasta_id = next(d["kullanici_sayac"])
        d["davetliler"][eposta] = {"id": hasta_id, "ad": (hasta_ad_soyad or "").strip() or "Davetli Hasta"}

    # Veritabanindaki uq_aktif_paylasim kisitinin karsiligi
    if any(p.aktif_mi and p.sorgu_id == sorgu_id and p.hasta_id == hasta_id for p in d["paylasimlar"]):
        raise PaylasimHatasi("Bu sonuç bu hastayla zaten paylaşılmış.")

    p = Paylasim(next(d["paylasim_sayac"]), sorgu_id, hekim_id, hasta_id, eposta,
                 hekim_notu, kontrol_onerisi, datetime.now())
    d["paylasimlar"].append(p)
    return p.paylasim_id


def hekim_paylasimlari(hekim_id):
    """Hekimin yaptigi paylasimlar, en yenisi ustte (FR-62)."""
    return sorted((p for p in _depo()["paylasimlar"] if p.hekim_id == hekim_id),
                  key=lambda p: p.paylasim_zamani, reverse=True)


def paylasimi_geri_al(hekim_id, paylasim_id):
    """Gercekte: UPDATE paylasim SET aktif_mi = FALSE (yalnizca kendi paylasimi, RLS)."""
    for p in _depo()["paylasimlar"]:
        if p.paylasim_id == paylasim_id and p.hekim_id == hekim_id:
            p.aktif_mi = False
            return
    raise PaylasimHatasi("Paylaşım bulunamadı.")


def hasta_paylasimlari(hasta_id):
    """Hastanin gorebildigi aktif paylasimlar (FR-59). Gercekte v_hasta_paylasim_ozeti."""
    return sorted((p for p in _depo()["paylasimlar"] if p.hasta_id == hasta_id and p.aktif_mi),
                  key=lambda p: p.paylasim_zamani, reverse=True)
