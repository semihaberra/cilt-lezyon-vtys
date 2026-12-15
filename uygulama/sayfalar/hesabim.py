"""Hesabim: sifre degistirme (FR-17, butun roller); hastalar icin KVKK metni ve
hesap silme talebi (FR-68)."""
import streamlit as st

from kvkk_metni import AYDINLATMA_METNI
from vt import (HesapHatasi, hesap_silme_talebi_olustur, kendi_sifre_ozetini_oku, sifre_degistir,
                uygulama_baglantisi)
from sifre_kontrol import (EN_AZ_SIFRE, SifreHatasi, sifre_dogru_mu, sifre_kural_hatasi,
                           sifre_ozetle)

kullanici = st.session_state.get("kullanici")
if kullanici is None:
    st.error("Bu sayfayı görüntüleme yetkiniz yok.")
    st.stop()

st.title("Hesabım")
st.markdown(f"**{kullanici['ad']}** · {kullanici['eposta']}")

for anahtar in ("hesap_mesaji",):
    if anahtar in st.session_state:
        st.success(st.session_state.pop(anahtar))

# --- Sifre degistirme (FR-17) ---
st.subheader("Şifre değiştir")
with st.form("sifre_degistir", clear_on_submit=True):
    eski = st.text_input("Mevcut şifre", type="password")
    yeni = st.text_input("Yeni şifre", type="password", help=f"En az {EN_AZ_SIFRE} karakter, en fazla 72 bayt.")
    yeni2 = st.text_input("Yeni şifre (tekrar)", type="password")
    degistir = st.form_submit_button("Şifreyi değiştir")

if degistir:
    if hata := sifre_kural_hatasi(yeni):
        st.error("Yeni " + hata[0].lower() + hata[1:])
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
                if not sifre_dogru_mu(eski, eski_ozet):
                    st.error("Mevcut şifre hatalı.")
                    st.stop()
                # 2) Yeni ozet uretilir; fonksiyon arada sifrenin degismedigini de kontrol eder
                yeni_ozet = sifre_ozetle(yeni)
                if not sifre_degistir(baglanti, eski_ozet, yeni_ozet):
                    # 015: kayitli ozet bu arada degistiyse FALSE doner
                    raise HesapHatasi("Şifreniz bu sırada değişmiş görünüyor. Lütfen tekrar deneyin.")
        except (SifreHatasi, HesapHatasi) as e:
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
