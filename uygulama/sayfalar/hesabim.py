"""Hesabim: sifre degistirme (FR-17, butun roller); hastalar icin KVKK metni ve
hesap silme talebi (FR-68)."""
import bcrypt
import streamlit as st

from kvkk_metni import AYDINLATMA_METNI
from sahte_hesap import (HesapHatasi, hesap_silme_talebi_olustur, kendi_sifre_ozetini_oku,
                         sifre_degistir)
from sahte_oturum import uygulama_baglantisi

kullanici = st.session_state.get("kullanici")
if kullanici is None:
    st.error("Bu sayfayı görüntüleme yetkiniz yok.")
    st.stop()

EN_AZ_SIFRE = 8

st.title("Hesabım")
st.markdown(f"**{kullanici['ad']}** · {kullanici['eposta']}")

for anahtar in ("hesap_mesaji",):
    if anahtar in st.session_state:
        st.success(st.session_state.pop(anahtar))

# --- Sifre degistirme (FR-17) ---
st.subheader("Şifre değiştir")
with st.form("sifre_degistir", clear_on_submit=True):
    eski = st.text_input("Mevcut şifre", type="password")
    yeni = st.text_input("Yeni şifre", type="password", help=f"En az {EN_AZ_SIFRE} karakter.")
    yeni2 = st.text_input("Yeni şifre (tekrar)", type="password")
    degistir = st.form_submit_button("Şifreyi değiştir")

if degistir:
    if len(yeni) < EN_AZ_SIFRE:
        st.error(f"Yeni şifre en az {EN_AZ_SIFRE} karakter olmalı.")
    elif yeni != yeni2:
        st.error("Yeni şifreler aynı değil.")
    elif yeni == eski:
        st.error("Yeni şifre mevcut şifreyle aynı olamaz.")
    else:
        try:
            with uygulama_baglantisi(kullanici["id"], kullanici["rol"]) as baglanti:
                # 1) Kayitli ozet okunur, mevcut sifre uygulamada bcrypt ile dogrulanir
                eski_ozet = kendi_sifre_ozetini_oku(baglanti)
                if eski_ozet is None:
                    st.error("Hesabınızın şifresi yok (yalnızca Google ile giriş yapıyorsunuz).")
                    st.stop()
                if not bcrypt.checkpw(eski.encode(), eski_ozet.encode()):
                    st.error("Mevcut şifre hatalı.")
                    st.stop()
                # 2) Yeni ozet uretilir; fonksiyon arada sifrenin degismedigini de kontrol eder
                yeni_ozet = bcrypt.hashpw(yeni.encode(), bcrypt.gensalt()).decode()
                sifre_degistir(baglanti, eski_ozet, yeni_ozet)
        except HesapHatasi as e:
            st.error(str(e))
        else:
            st.session_state["hesap_mesaji"] = "Şifreniz değiştirildi."
            st.rerun()

# --- Hastaya ozel: KVKK ve hesap silme talebi ---
if kullanici["rol"] == "hasta":
    st.subheader("Kişisel verileriniz")
    st.caption("Aydınlatma metnini onayladınız.")
    with st.expander("KVKK aydınlatma metni"):
        st.markdown(AYDINLATMA_METNI)

    st.subheader("Hesabımın silinmesini istiyorum (FR-68)")
    st.markdown("Talebiniz yöneticiye iletilir; hesabınız ve sizinle yapılan paylaşımlar "
                "talebiniz işlendikten sonra silinir. O zamana kadar hesabınız açık kalır.")
    emin = st.checkbox("Hesabımın ve paylaşımlarımın silinmesini istediğimi onaylıyorum.")
    if st.button("Silme talebi oluştur", disabled=not emin):
        try:
            with uygulama_baglantisi(kullanici["id"], "hasta") as baglanti:
                yeni_talep = hesap_silme_talebi_olustur(baglanti)
        except HesapHatasi as e:
            st.error(str(e))
        else:
            st.session_state["hesap_mesaji"] = (
                "Silme talebiniz alındı; yönetici tarafından işleme alınacak." if yeni_talep
                else "Daha önce bir silme talebi oluşturdunuz; talebiniz işlem sırasında.")
            st.rerun()
