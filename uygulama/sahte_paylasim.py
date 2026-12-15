"""Gecici paylasim katmani: Nehir'in 008_paylasim_fonksiyonlari.sql dosyasindaki
fonksiyonlari taklit eder (ayni adlar, ayni parametreler, ayni donus sutunlari,
ayni oturum kontrolleri):

    paylasim_olustur(hekim_id, sorgu_id, hasta_eposta, hekim_notu, kontrol_onerisi, hasta_ad_soyad)
    hekim_paylasimlari()          -> hekimin paylasimlari (hasta_eposta ile)
    hasta_paylasimlari()          -> hastanin aktif paylasimlari (hekim_adi ile)
    paylasim_geri_al(paylasim_id) -> True; zaten geri alinmissa False
    paylasim_goruntulendi(paylasim_id) -> True

Veritabanindaki fonksiyonlar kimin cagirdigini oturumdan (app.kullanici_id, app.rol)
okur; burada bu bilgi ilk parametre olan baglantidan gelir (sahte_oturum.py).
Veritabani baglaninca bu dosya, ayni fonksiyonlari SQL ile cagiran bir dosyayla
degistirilecek; ekranlar ayni kalacak.

Bu bir simulasyondur: e-posta gonderilmez ve denetim kaydi yazilmaz. Gercekte
fonksiyonlar denetim kaydini yazar, 009'daki tetikleyici e-postayi kuyruga
ekler, e-posta gonderici de kuyruktan gonderir."""
import itertools
from datetime import datetime

import streamlit as st

from sahte_davet import davet_gonder
from sahte_sorgu import sorgu_sahibi
from sahte_veri import KULLANICILAR


class PaylasimHatasi(Exception):
    pass


YETKISIZ = "Bu işlem için yetkiniz yok. Lütfen yeniden giriş yapın."


@st.cache_resource
def _depo():
    # Sunucu acik kaldikca butun oturumlar ayni kayitlari gorur:
    # hekim paylasir, cikis yapar, hasta girip paylasimi gorur.
    return {
        "paylasimlar": [],               # paylasim tablosunun satirlari (sozluk)
        "davetliler": {},                # eposta -> {"id", "ad"}  (sifresi olmayan hasta hesaplari)
        "paylasim_sayac": itertools.count(1),
        "kullanici_sayac": itertools.count(100),
    }


def _kullanici_bul(eposta):
    k = KULLANICILAR.get(eposta)
    if k is not None:
        return {"id": k["id"], "ad": k["ad"], "rol": k["rol"], "aktif": k["aktif"], "eposta": eposta}
    dv = _depo()["davetliler"].get(eposta)
    if dv is not None:
        return {"id": dv["id"], "ad": dv["ad"], "rol": "hasta", "aktif": True, "eposta": eposta}
    return None


def _kullanici_id_ile(kullanici_id):
    for eposta, k in KULLANICILAR.items():
        if k["id"] == kullanici_id:
            return _kullanici_bul(eposta)
    for eposta, dv in _depo()["davetliler"].items():
        if dv["id"] == kullanici_id:
            return _kullanici_bul(eposta)
    return None


def _oturum_kontrol(baglanti, rol):
    """Veritabanindaki kontrolun karsiligi: oturumdaki kullanici bu rolde ve aktif olmali."""
    k = _kullanici_id_ile(baglanti.kullanici_id)
    if baglanti.rol != rol or k is None or k["rol"] != rol or not k["aktif"]:
        raise PaylasimHatasi(YETKISIZ)
    return baglanti.kullanici_id


def paylasim_olustur(baglanti, hekim_id, sorgu_id, hasta_eposta, hekim_notu=None,
                     kontrol_onerisi=None, hasta_ad_soyad=None):
    """008'deki paylasim_olustur ile ayni sira ve kontroller. paylasim_id dondurur."""
    if baglanti.kullanici_id != hekim_id:
        raise PaylasimHatasi(YETKISIZ)
    _oturum_kontrol(baglanti, "hekim")
    if sorgu_sahibi(sorgu_id) != hekim_id:
        raise PaylasimHatasi("Bu sorgu size ait değil, paylaşılamaz.")

    eposta = (hasta_eposta or "").strip().lower()
    if not eposta or len(eposta) > 255 or "@" not in eposta or "." not in eposta.split("@")[-1]:
        raise PaylasimHatasi("Geçersiz e-posta adresi. Lütfen hastanın e-posta adresini kontrol edin.")

    d = _depo()
    hasta = _kullanici_bul(eposta)
    if hasta is not None:
        if hasta["rol"] != "hasta" or not hasta["aktif"]:
            raise PaylasimHatasi("Bu e-posta adresiyle paylaşım yapılamaz: adres bir hekim ya da "
                                 "yönetici hesabına ait veya hesap pasif. Sonuçlar yalnızca aktif "
                                 "hasta hesaplarıyla paylaşılabilir.")
        hasta_id = hasta["id"]
        davet_gerekli = eposta in d["davetliler"]      # davetli, henuz sifre belirlememis
    else:
        # Kayitli hesap yok: sifresiz davetli hasta hesabi acilir (FR-58)
        hasta_id = next(d["kullanici_sayac"])
        d["davetliler"][eposta] = {"id": hasta_id, "ad": (hasta_ad_soyad or "").strip() or "Davetli Hasta"}
        davet_gerekli = True

    # Veritabanindaki uq_aktif_paylasim kisitinin karsiligi
    if any(p["aktif_mi"] and p["sorgu_id"] == sorgu_id and p["hasta_id"] == hasta_id
           for p in d["paylasimlar"]):
        raise PaylasimHatasi("Bu sonuç bu hastayla zaten paylaşılmış.")

    # Gercekte tetikleyici kuyruga ekler, gonderici e-postayi atar (FR-58, FR-63)
    if davet_gerekli:
        davet_gonder(hasta_id, eposta, d["davetliler"][eposta]["ad"])
    else:
        print(f"[SAHTE E-POSTA] {eposta} adresine bildirim: hekiminiz bir sonucu sizinle paylaştı.",
              flush=True)

    paylasim_id = next(d["paylasim_sayac"])
    d["paylasimlar"].append({
        "paylasim_id": paylasim_id, "sorgu_id": sorgu_id, "hekim_id": hekim_id,
        "hasta_id": hasta_id, "hekim_notu": hekim_notu, "kontrol_onerisi": kontrol_onerisi,
        "paylasim_zamani": datetime.now(), "aktif_mi": True,
    })
    return paylasim_id


def hekim_paylasimlari(baglanti):
    """Oturumdaki hekimin butun paylasimlari, en yenisi ustte (FR-62)."""
    hekim_id = _oturum_kontrol(baglanti, "hekim")
    satirlar = []
    for p in _depo()["paylasimlar"]:
        if p["hekim_id"] == hekim_id:
            satirlar.append({
                "paylasim_id": p["paylasim_id"], "sorgu_id": p["sorgu_id"],
                "hekim_id": p["hekim_id"], "hasta_id": p["hasta_id"],
                "hasta_eposta": _kullanici_id_ile(p["hasta_id"])["eposta"],
                "hekim_notu": p["hekim_notu"], "kontrol_onerisi": p["kontrol_onerisi"],
                "paylasim_zamani": p["paylasim_zamani"], "aktif_mi": p["aktif_mi"],
            })
    return sorted(satirlar, key=lambda r: (r["paylasim_zamani"], r["paylasim_id"]), reverse=True)


def hasta_paylasimlari(baglanti):
    """Oturumdaki hastanin aktif paylasimlari (FR-59): yalnizca not ve kontrol onerisi."""
    hasta_id = _oturum_kontrol(baglanti, "hasta")
    satirlar = []
    for p in _depo()["paylasimlar"]:
        if p["hasta_id"] == hasta_id and p["aktif_mi"]:
            satirlar.append({
                "paylasim_id": p["paylasim_id"], "hasta_id": p["hasta_id"],
                "hekim_id": p["hekim_id"], "hekim_adi": _kullanici_id_ile(p["hekim_id"])["ad"],
                "hekim_notu": p["hekim_notu"], "kontrol_onerisi": p["kontrol_onerisi"],
                "paylasim_zamani": p["paylasim_zamani"],
            })
    return sorted(satirlar, key=lambda r: (r["paylasim_zamani"], r["paylasim_id"]), reverse=True)


def paylasim_geri_al(baglanti, paylasim_id):
    """True: geri alindi. False: zaten geri alinmisti. Baskasinin paylasimi: hata."""
    hekim_id = _oturum_kontrol(baglanti, "hekim")
    for p in _depo()["paylasimlar"]:
        if p["paylasim_id"] == paylasim_id and p["hekim_id"] == hekim_id:
            if not p["aktif_mi"]:
                return False
            p["aktif_mi"] = False
            return True
    raise PaylasimHatasi("Paylaşım bulunamadı.")


def paylasim_goruntulendi(baglanti, paylasim_id):
    """Hasta paylasimi gordugunde cagrilir (gercekte denetim kaydi yazar, FR-67)."""
    hasta_id = _oturum_kontrol(baglanti, "hasta")
    for p in _depo()["paylasimlar"]:
        if p["paylasim_id"] == paylasim_id and p["hasta_id"] == hasta_id and p["aktif_mi"]:
            return True
    raise PaylasimHatasi("Paylaşım bulunamadı.")


def davetli_kaydini_kaldir(eposta):
    """Davetli hasta sifresini belirleyince (sahte_davet.davet_kabul) hesabi artik
    sahte_veri.KULLANICILAR'dadir; davetli listesinden cikarilir."""
    _depo()["davetliler"].pop(eposta, None)
