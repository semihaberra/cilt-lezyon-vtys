import bcrypt
import streamlit as st
from sahte_veri import KULLANICILAR

class GirisHatasi(Exception):
    pass

def giris_yap(eposta, sifre):
    k = KULLANICILAR.get(eposta.strip().lower())
    if k is None or not bcrypt.checkpw(sifre.encode(), k["sifre_ozeti"].encode()):
        raise GirisHatasi("E-posta veya şifre hatalı.")
    if not k["aktif"]:
        raise GirisHatasi("Hesabınız pasif durumda. Lütfen yöneticiyle iletişime geçin.")
    return {"id": k["id"], "ad": k["ad"], "rol": k["rol"], "eposta": eposta.strip().lower()}

def rol_gerekli(*roller):
    # Her sayfanin basinda cagrilir: yanlis roldeki kullaniciyi durdurur.
    k = st.session_state.get("kullanici")
    if k is None or k["rol"] not in roller:
        st.error("Bu sayfayı görüntüleme yetkiniz yok.")
        st.stop()
    return k