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

def google_ile_giris(google_kullanici):
    """FR-65: Google'ın doğruladığı e-postayı kendi kullanıcı listemizde arar.
    Hesap yoksa otomatik hesap AÇILMAZ: hekim hesaplarını yönetici açar (FR-14)."""
    if not google_kullanici.get("email_verified", False):
        raise GirisHatasi("Google hesabınızın e-posta adresi doğrulanmamış.")
    eposta = (google_kullanici.get("email") or "").strip().lower()
    k = KULLANICILAR.get(eposta)
    if k is None:
        raise GirisHatasi(
            "Bu Google hesabıyla kayıtlı bir kullanıcı yok. "
            "Hesap açılması için yöneticinize başvurun."
        )
    if not k["aktif"]:
        raise GirisHatasi("Hesabınız pasif durumda. Lütfen yöneticiyle iletişime geçin.")
    return {"id": k["id"], "ad": k["ad"], "rol": k["rol"], "eposta": eposta}

def rol_gerekli(*roller):
    # Her sayfanin basinda cagrilir: yanlis roldeki kullaniciyi durdurur.
    k = st.session_state.get("kullanici")
    if k is None or k["rol"] not in roller:
        st.error("Bu sayfayı görüntüleme yetkiniz yok.")
        st.stop()
    return k