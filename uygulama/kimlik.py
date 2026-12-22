"""Giris (FR-15, FR-65) ve sayfa yetki kontrolu.
Hesap bilgisi giris oncesi kimlik rolu (POSTGRES_KIMLIK_DSN) ile 015'teki giris_bilgisi_oku()
fonksiyonundan okunur; sifre uygulamada bcrypt ile dogrulanir. Basarili giris
giris_kaydi_olustur() ile denetim kaydina yazilir."""
import streamlit as st

from sifre_kontrol import sifre_dogru_mu
from vt import VtHatasi, giris_bilgisi_oku, giris_kaydi_olustur


class GirisHatasi(Exception):
    pass


HATALI = "E-posta veya şifre hatalı."
PASIF = "Hesabınız pasif durumda. Lütfen yöneticiyle iletişime geçin."


def _oturum(k, eposta):
    return {"id": k["kullanici_id"], "ad": k["ad_soyad"], "rol": k["rol"], "eposta": eposta}


def giris_yap(eposta, sifre):
    eposta = (eposta or "").strip().lower()
    try:
        k = giris_bilgisi_oku(eposta)
    except VtHatasi as e:
        raise GirisHatasi(str(e)) from None
    # Hesap yoksa, sifresi yoksa (davetli ya da yalnizca Google) ya da sifre yanlissa ayni mesaj
    if k is None or not k["sifre_ozeti"] or not sifre_dogru_mu(sifre or "", k["sifre_ozeti"]):
        raise GirisHatasi(HATALI)
    if not k["aktif_mi"]:
        raise GirisHatasi(PASIF)
    try:
        giris_kaydi_olustur(k["kullanici_id"], "sifre")
    except VtHatasi as e:
        raise GirisHatasi(str(e)) from None
    return _oturum(k, eposta)


def google_ile_giris(google_kullanici):
    """FR-65: Google'ın doğruladığı e-postayı kendi kullanıcı listemizde arar.
    Hesap yoksa otomatik hesap AÇILMAZ: hekim hesaplarını yönetici açar (FR-14)."""
    if not google_kullanici.get("email_verified", False):
        raise GirisHatasi("Google hesabınızın e-posta adresi doğrulanmamış.")
    eposta = (google_kullanici.get("email") or "").strip().lower()
    try:
        k = giris_bilgisi_oku(eposta)
    except VtHatasi as e:
        raise GirisHatasi(str(e)) from None
    if k is None:
        raise GirisHatasi(
            "Bu Google hesabıyla kayıtlı bir kullanıcı yok. "
            "Hesap açılması için yöneticinize başvurun."
        )
    if not k["aktif_mi"]:
        raise GirisHatasi(PASIF)
    if k["rol"] == "hasta" and not k["sifre_ozeti"]:
        # Davetli hasta once e-postadaki baglantiyla sifresini belirleyip KVKK metnini onaylamali
        raise GirisHatasi("Hesabınız henüz etkinleştirilmemiş. Lütfen önce e-postanıza gelen davet "
                          "bağlantısıyla şifrenizi belirleyin.")
    try:
        giris_kaydi_olustur(k["kullanici_id"], "google")
    except VtHatasi as e:
        raise GirisHatasi(str(e)) from None
    return _oturum(k, eposta)


def rol_gerekli(*roller):
    # Her sayfanin basinda cagrilir: yanlis roldeki kullaniciyi durdurur.
    k = st.session_state.get("kullanici")
    if k is None or k["rol"] not in roller:
        st.error("Bu sayfayı görüntüleme yetkiniz yok.")
        st.stop()
    return k
