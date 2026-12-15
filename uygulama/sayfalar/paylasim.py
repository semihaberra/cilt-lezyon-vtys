"""Paylasim ekrani (FR-57 - FR-59, FR-62): hekim arama sonucunu hastayla paylasir,
yaptigi paylasimlari gorur ve geri alabilir."""
import streamlit as st

from kimlik import rol_gerekli
from sahte_oturum import uygulama_baglantisi
from sahte_paylasim import (PaylasimHatasi, paylasim_olustur, hekim_paylasimlari,
                            paylasim_geri_al)

rol_gerekli("hekim")
hekim = st.session_state["kullanici"]

KONTROL_ONERILERI = [
    "Kontrol gerekmiyor",
    "1 ay sonra kontrol",
    "3 ay sonra kontrol",
    "6 ay sonra kontrol",
    "En kısa sürede dermatoloji muayenesi",
]

st.title("Paylaşımlar")
st.caption(":orange[E-posta gönderimi şu an simülasyondur: hastaya bildirim ve davet e-postası "
           "gerçekten gönderilmiyor. Gerçek e-posta entegrasyonu tamamlanınca gönderilecek.]")

# --- Yeni paylasim ---
st.subheader("Sonucu hastayla paylaş")
# Arama ya da gecmis ekranindaki "Hastayla paylas" dugmesi bu bilgiyi birakir
secim = st.session_state.get("paylasilacak")

if secim is None:
    st.info("Paylaşmak için **Benzer vaka ara** ya da **Geçmiş aramalar** ekranında bir aramanın "
            "altındaki **Hastayla paylaş** düğmesine basın.")
else:
    sorgu_id = secim["sorgu_id"]
    st.caption(f"Sorgu #{sorgu_id} · {secim['sonuc_sayisi']} benzer vaka")
    with st.form("paylasim_formu"):
        eposta = st.text_input("Hastanın e-posta adresi (FR-57)")
        ad = st.text_input("Hastanın adı soyadı (isteğe bağlı)",
                           help="Bu e-postayla kayıtlı hesap yoksa davetli hasta hesabı bu adla açılır (FR-58).")
        notu = st.text_area("Hekim notu", max_chars=1000)
        kontrol = st.selectbox("Kontrol önerisi", KONTROL_ONERILERI)
        st.caption("Hasta yalnızca hekim notunu ve kontrol önerisini görür; benzerlik skorları, "
                   "teşhis dağılımı ve risk bilgisi gösterilmez (FR-59, NFR-28).")
        gonder = st.form_submit_button("Paylaş", type="primary")

    if gonder:
        try:
            with uygulama_baglantisi(hekim["id"], "hekim") as baglanti:
                paylasim_olustur(baglanti, hekim["id"], sorgu_id, eposta,
                                 hekim_notu=notu.strip() or None,
                                 kontrol_onerisi=kontrol,
                                 hasta_ad_soyad=ad.strip() or None)
            st.success("Sonuç paylaşıldı. Hastaya bildirim e-postası gidecek; kayıtlı hesabı yoksa "
                       "şifre belirleme daveti gidecek. (Şu an simülasyon: e-posta gerçekten "
                       "gönderilmedi.)")
        except PaylasimHatasi as e:
            st.error(str(e))

# --- Yapilan paylasimlar (FR-62) ---
st.subheader("Yaptığım paylaşımlar")
try:
    with uygulama_baglantisi(hekim["id"], "hekim") as baglanti:
        liste = hekim_paylasimlari(baglanti)
except PaylasimHatasi as e:
    st.error(str(e))
    st.stop()

if not liste:
    st.info("Henüz paylaşım yapmadınız.")
for p in liste:
    with st.container(border=True):
        sol, sag = st.columns([5, 1])
        durum = "aktif" if p["aktif_mi"] else ":gray[geri alındı]"
        sol.markdown(f"**{p['hasta_eposta']}** · Sorgu #{p['sorgu_id']} · "
                     f"{p['paylasim_zamani']:%d.%m.%Y %H:%M} · {durum}")
        sol.caption(f"Kontrol önerisi: {p['kontrol_onerisi'] or '-'}")
        if p["hekim_notu"]:
            sol.write(p["hekim_notu"])
        if p["aktif_mi"] and sag.button("Geri al", key=f"geri_al_{p['paylasim_id']}"):
            try:
                with uygulama_baglantisi(hekim["id"], "hekim") as baglanti:
                    paylasim_geri_al(baglanti, p["paylasim_id"])
            except PaylasimHatasi as e:
                st.error(str(e))
            else:
                # False (zaten geri alinmis) da basari sayilir; liste yenilenince durum gorunur
                st.rerun()      # yalnizca basariliysa yenile; hata mesaji kaybolmasin
