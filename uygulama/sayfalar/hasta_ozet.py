"""Hasta ozet ekrani (FR-59, NFR-28): hasta yalnizca hekim notunu ve kontrol onerisini gorur.
Her paylasimin goruntulendigi oturum basina bir kez kaydedilir (FR-67)."""
import logging

import streamlit as st

from kimlik import rol_gerekli
from bilesenler import yerel
from vt import PaylasimHatasi, hasta_paylasimlari, paylasim_goruntulendi, uygulama_baglantisi

rol_gerekli("hasta")
# Menu zaten yalnizca onay sayfasini gosteriyor; bu ikinci kontrol sayfa baska yoldan acilirsa diye
if st.session_state.get("kvkk_onayli") is not True:
    st.error("Paylaşılan sonuçları görmek için önce KVKK aydınlatma metnini onaylamalısınız.")
    st.stop()
gunluk = logging.getLogger("dermasearch")
hasta = st.session_state["kullanici"]

st.title("Paylaşılan sonuçlar")
st.warning("Bu sistem teşhis koymaz, karar destek amaçlıdır. Kesin değerlendirme için hekiminize danışınız.")   # FR-59, NFR-28

try:
    with uygulama_baglantisi(hasta["id"], "hasta") as baglanti:
        liste = hasta_paylasimlari(baglanti)
except PaylasimHatasi as e:
    st.error(str(e))
    st.stop()

if not liste:
    st.info("Hekiminizin sizinle paylaştığı bir sonuç henüz yok.")

# Streamlit sayfayi her tiklamada yeniden calistirir; goruntuleme kaydi
# her paylasim icin oturum basina yalnizca bir kez yazilsin.
kaydedilenler = st.session_state.setdefault("goruntulenen_paylasimlar", set())

for p in liste:
    # FR-67: icerik ancak goruntuleme denetim kaydi yazildiktan sonra gosterilir; kayit
    # yazilamazsa icerik gosterilmez (her goruntuleme kayit altinda olmali, Nehir #34-4)
    if p["paylasim_id"] not in kaydedilenler:
        try:
            with uygulama_baglantisi(hasta["id"], "hasta") as baglanti:
                paylasim_goruntulendi(baglanti, p["paylasim_id"])
            kaydedilenler.add(p["paylasim_id"])
        except PaylasimHatasi:
            # Gunluge yalnizca islem adi ve kimlik yazilir, ham hata ayrintisi ya da kisisel veri yazilmaz
            gunluk.warning("paylasim_goruntuleme kaydi yazilamadi (paylasim_id=%s)", p["paylasim_id"])
    with st.container(border=True):
        st.markdown(f"**{p['hekim_adi']}** · {yerel(p['paylasim_zamani']):%d.%m.%Y}")
        if p["paylasim_id"] not in kaydedilenler:
            st.warning("Bu paylaşım şu an görüntülenemiyor. Lütfen biraz sonra sayfayı yenileyin.")
            continue
        st.write(p["hekim_notu"] or "Hekiminiz not eklemedi.")
        if p["kontrol_onerisi"]:
            st.markdown(f"**Kontrol önerisi:** {p['kontrol_onerisi']}")
