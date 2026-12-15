"""Davetli hastanin sifre belirleme sayfasi (FR-58) ve KVKK acik rizasi (NFR-30).
E-postadaki baglanti (<uygulama adresi>/?davet=<anahtar>) ile acilir; giris gerektirmez."""
import bcrypt
import streamlit as st

from kvkk_metni import ACIK_RIZA, AYDINLATMA_METNI
from sahte_davet import DavetHatasi, davet_kabul

EN_AZ_SIFRE = 8

st.title("DermaSearch · Şifrenizi belirleyin")

anahtar = st.query_params.get("davet")

if st.session_state.pop("davet_tamam", False):
    st.success("Hesabınız oluşturuldu. E-posta adresiniz ve yeni şifrenizle giriş yapabilirsiniz.")
    if st.button("Giriş sayfasına git", type="primary"):
        st.query_params.clear()
        st.rerun()
    st.stop()

if not anahtar:
    st.error("Davet bağlantısı eksik. E-postanızdaki bağlantıyı yeniden açın.")
    st.stop()

st.markdown("Hekiminiz bir sonucu sizinle paylaştı. Sonucu görebilmek için hesabınızın şifresini "
            "belirleyin. Bu bağlantı 72 saat geçerlidir ve yalnızca bir kez kullanılabilir.")

with st.form("sifre_belirle"):
    sifre = st.text_input("Şifre", type="password", help=f"En az {EN_AZ_SIFRE} karakter.")
    sifre2 = st.text_input("Şifre (tekrar)", type="password")
    with st.expander("KVKK aydınlatma metni", expanded=True):
        st.markdown(AYDINLATMA_METNI)
    riza = st.checkbox(ACIK_RIZA)
    gonder = st.form_submit_button("Hesabımı oluştur", type="primary")

if gonder:
    if len(sifre) < EN_AZ_SIFRE:
        st.error(f"Şifre en az {EN_AZ_SIFRE} karakter olmalı.")
    elif sifre != sifre2:
        st.error("Şifreler aynı değil.")
    elif not riza:
        st.error("Devam etmek için aydınlatma metnini okuyup açık rıza kutusunu işaretlemelisiniz.")
    else:
        ozet = bcrypt.hashpw(sifre.encode(), bcrypt.gensalt()).decode()
        # davet_kabul yalnizca form gonderilince cagrilir; sayfa acilinca degil
        try:
            kullanici_id = davet_kabul(anahtar, ozet, riza)
        except DavetHatasi as e:
            st.error(str(e))
        else:
            if kullanici_id is None:
                st.error("Bu bağlantı geçersiz, daha önce kullanılmış ya da süresi dolmuş. "
                         "Hekiminizden sonucu sizinle yeniden paylaşmasını isteyin.")
            else:
                st.session_state["davet_tamam"] = True
                st.rerun()
