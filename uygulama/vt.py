"""Arayuzun veritabani katmani: sahte_*.py dosyalarinin yerini alir.

Ekranlar eskiden sahte katmandaki fonksiyonlari cagiriyordu; burada ayni adlar ve ayni
parametrelerle Nehir'in SQL fonksiyonlari (007, 008, 012, 015, 016), sorgu kayit/gecmis
modulleri ve vaka depolari (pgvector / Qdrant) cagrilir.

Hata kurali (NFR / #17-6): kullaniciya ham SQL hatasi gosterilmez. Veritabani hatalari
VtHatasi'na cevrilir; mesaj ya asagidaki Turkce karsiliklardan ya da Nehir'in
hata_mesaji_al() fonksiyonundan gelir. Hata ayrica hata_kaydi tablosuna yazilir.
"""
import functools
import hashlib
import logging
import os
from contextlib import contextmanager
from pathlib import Path

import psycopg
import streamlit as st
from dotenv import load_dotenv
from psycopg.rows import dict_row

from veritabani import oturum as _oturum
from veritabani.depo import Filtre, Sonuc            # noqa: F401  (ekranlar buradan alir)
from veritabani.hata_yonetimi import VeritabaniHatasi, hata_kaydet, hata_mesaji_al
from veritabani import sorgu_gecmisi as _gecmis
from veritabani import sorgu_kayit as _kayit

load_dotenv(Path(__file__).resolve().parents[1] / ".env")

VERI = Path(__file__).resolve().parents[1] / "veri"
gunluk = logging.getLogger("dermasearch")


# ---------------------------------------------------------------- hatalar
class VtHatasi(Exception):
    """Kullaniciya gosterilebilir mesaj tasir (ham SQL ayrintisi icermez)."""


# Ekranlar eski sahte katmandaki adlarla yakaliyor; hepsi ayni sinif.
PaylasimHatasi = HesapHatasi = AyarHatasi = KullaniciHatasi = DavetHatasi = VtHatasi

YETKISIZ = "Bu işlem için yetkiniz yok. Lütfen yeniden giriş yapın."
ULASILAMIYOR = "Veritabanına şu an ulaşılamıyor. Birkaç saniye sonra tekrar deneyin."

# SQL fonksiyonlarinin RAISE mesajlari -> ekranda gosterilecek Turkce metin
_MESAJLAR = {
    "Yetkisiz hekim oturumu.": YETKISIZ,
    "Yetkisiz hasta oturumu.": YETKISIZ,
    "Yetkisiz yonetici oturumu.": YETKISIZ,
    "Gecersiz veya yetkisiz oturum.": YETKISIZ,
    "Hekim hesabi bulunamadi veya islem yetkisiz.": YETKISIZ,
    "Aktif hekim hesabi bulunamadi.": YETKISIZ,
    "Paylasim bulunamadi veya yetkisiz istek.": "Paylaşım bulunamadı ya da bu işlem için yetkiniz yok.",
    "Yetkisiz paylasim istegi.": "Paylaşım bulunamadı ya da bu işlem için yetkiniz yok.",
    "Sorgu bu hekime ait degil.": "Bu arama size ait değil.",
    "Gecersiz hasta e-posta adresi.": "Geçerli bir e-posta adresi girin.",
    "Gecersiz e-posta adresi.": "Geçerli bir e-posta adresi girin.",
    "Bu e-posta adresi paylasim icin uygun degil.":
        "Bu e-posta adresiyle paylaşım yapılamaz (hasta hesabı değil ya da pasif).",
    "Gecersiz hasta hesabi.": "Hasta hesabı geçersiz ya da pasif.",
    "Bu e-posta adresi zaten kayitli.": "Bu e-posta adresiyle kayıtlı bir hesap zaten var.",
    "Gecersiz ad soyad.": "Ad soyad boş ya da çok uzun.",
    "Gecersiz kullanici rolu.": "Geçersiz rol.",
    "Gecersiz kullanici veya hesap durumu.":
        "Bu hesabın durumu değiştirilemez (yalnızca hekim hesapları pasif yapılabilir).",
    "Gecersiz veritabani secimi.": "Geçersiz veritabanı seçimi.",
    "KVKK aydinlatma metni onaylanmadan hesap etkinlestirilemez.":
        "Devam etmek için aydınlatma metnini okuyup açık rıza kutusunu işaretlemelisiniz.",
    "Gecersiz bcrypt sifre ozeti.": "Şifre işlenemedi. Lütfen farklı bir şifre deneyin.",
    "Sifre degistirme dogrulamasi basarisiz.": "Mevcut şifre doğrulanamadı. Lütfen tekrar deneyin.",
    "Giris kaydi olusturulamadi.": "Giriş kaydedilemedi. Lütfen tekrar deneyin.",
}


def kullanici_mesaji(hata):
    """Herhangi bir hatayi kullaniciya gosterilecek Turkce mesaja cevirir."""
    if isinstance(hata, VtHatasi):
        return str(hata)
    if isinstance(hata, VeritabaniHatasi):
        # Nehir'in guvenli deposu: hata zaten kaydedildi, mesaj ham ayrinti icermez
        return ULASILAMIYOR if "baglanti" in str(hata).lower() else str(hata)
    if isinstance(hata, psycopg.Error):
        ana = getattr(getattr(hata, "diag", None), "message_primary", None)
        if ana in _MESAJLAR:
            return _MESAJLAR[ana]
        if isinstance(hata, psycopg.OperationalError):
            return ULASILAMIYOR
        return hata_mesaji_al(hata)
    if isinstance(hata, PermissionError):
        return YETKISIZ
    return "İşlem tamamlanamadı. Lütfen tekrar deneyin."


def _kaydet(islem, hata, kullanici_id):
    """Hata kaydi (FR-66). Kayit yazilamazsa uygulama durmaz; gunluge yalnizca kod yazilir."""
    kod = getattr(hata, "sqlstate", None) or type(hata).__name__
    try:
        hata_kaydet(islem_adi=islem[:100], hata_kodu=str(kod)[:30], mesaj=kullanici_mesaji(hata),
                    kullanici_id=kullanici_id, kaynak_veritabani="postgresql")
    except Exception:
        gunluk.warning("hata kaydi yazilamadi (islem=%s, kod=%s)", islem, kod)


def _korumali(islev):
    """Ilk parametresi baglanti olan fonksiyonlar: psycopg hatasini VtHatasi'na cevirir."""
    @functools.wraps(islev)
    def sarici(baglanti, *args, **kwargs):
        try:
            return islev(baglanti, *args, **kwargs)
        except psycopg.Error as e:
            _kaydet(islev.__name__, e, getattr(baglanti, "_dermasearch_kullanici", None))
            raise VtHatasi(kullanici_mesaji(e)) from None
    return sarici


# ---------------------------------------------------------------- baglantilar
@contextmanager
def uygulama_baglantisi(kullanici_id, rol):
    """Nehir'in oturum.uygulama_baglantisi'ni acar (RLS: app.kullanici_id, app.rol).
    Blok hatasiz biterse commit, hata olursa rollback; baglanti her durumda kapanir."""
    try:
        baglanti = _oturum.uygulama_baglantisi(kullanici_id, rol, row_factory=dict_row)
    except (psycopg.Error, ValueError, PermissionError) as e:
        gunluk.error("uygulama baglantisi acilamadi (%s)", type(e).__name__)
        raise VtHatasi(ULASILAMIYOR) from None
    baglanti._dermasearch_kullanici = kullanici_id
    with baglanti:
        yield baglanti


def _dsn(ad):
    deger = os.getenv(ad)
    if not deger:
        gunluk.error("%s tanimli degil (.env)", ad)
        raise VtHatasi(ULASILAMIYOR)
    return deger


KIMLIK_ROLU = "uygulama_kimlik_giris"


def _kimlik_baglantisi():
    """Giris oncesi islemler icin dar yetkili baglanti (POSTGRES_KIMLIK_DSN).
    .env'ye yanlislikla genis yetkili bir DSN yazilirsa baglanti kullanilmaz (Nehir #22)."""
    try:
        con = psycopg.connect(_dsn("POSTGRES_KIMLIK_DSN"), row_factory=dict_row, connect_timeout=5)
    except psycopg.Error as e:
        gunluk.error("kimlik baglantisi acilamadi (%s)", type(e).__name__)
        raise VtHatasi(ULASILAMIYOR) from None
    rol = con.execute("SELECT current_user AS r").fetchone()["r"]
    if rol != KIMLIK_ROLU:
        con.close()
        gunluk.error("POSTGRES_KIMLIK_DSN beklenmeyen rolle baglaniyor: %s", rol)
        raise VtHatasi(ULASILAMIYOR)
    return con


# ---------------------------------------------------------------- giris (015, kimlik rolu)
def giris_bilgisi_oku(eposta):
    """Giris oncesi: e-postanin hesabi (kullanici_id, ad_soyad, rol, aktif_mi, sifre_ozeti) ya da None."""
    try:
        with _kimlik_baglantisi() as con:
            return con.execute("SELECT * FROM giris_bilgisi_oku(%s)", (eposta,)).fetchone()
    except psycopg.Error as e:
        _kaydet("giris_bilgisi_oku", e, None)
        raise VtHatasi(kullanici_mesaji(e)) from None


def giris_kaydi_olustur(kullanici_id, yontem):
    try:
        with _kimlik_baglantisi() as con:
            con.execute("SELECT giris_kaydi_olustur(%s, %s)", (kullanici_id, yontem))
    except psycopg.Error as e:
        _kaydet("giris_kaydi_olustur", e, kullanici_id)
        raise VtHatasi(kullanici_mesaji(e)) from None


# ---------------------------------------------------------------- davet (012)
def davet_kabul(token, sifre_ozeti, kvkk_onay):
    """Giris yapilmadan cagrilir. Basariliysa kullanici_id, gecersiz/kullanilmis/suresi
    dolmus anahtarda None. 015'te yetki yalnizca kimlik rolunde (uygulama rolunden kaldirildi)."""
    try:
        with _kimlik_baglantisi() as con:
            return con.execute("SELECT davet_kabul(%s, %s, %s) AS id",
                               (token, sifre_ozeti, kvkk_onay)).fetchone()["id"]
    except psycopg.Error as e:
        _kaydet("davet_kabul", e, None)
        raise VtHatasi(kullanici_mesaji(e)) from None


# ---------------------------------------------------------------- paylasim (008)
@_korumali
def paylasim_olustur(baglanti, hekim_id, sorgu_id, hasta_eposta, hekim_notu=None,
                     kontrol_onerisi=None, hasta_ad_soyad=None):
    return baglanti.execute("SELECT paylasim_olustur(%s, %s, %s, %s, %s, %s) AS id",
                            (hekim_id, sorgu_id, hasta_eposta, hekim_notu, kontrol_onerisi,
                             hasta_ad_soyad)).fetchone()["id"]


@_korumali
def hekim_paylasimlari(baglanti):
    return baglanti.execute("SELECT * FROM hekim_paylasimlari()").fetchall()


@_korumali
def hasta_paylasimlari(baglanti):
    return baglanti.execute("SELECT * FROM hasta_paylasimlari()").fetchall()


@_korumali
def paylasim_geri_al(baglanti, paylasim_id):
    return baglanti.execute("SELECT paylasim_geri_al(%s) AS s", (paylasim_id,)).fetchone()["s"]


@_korumali
def paylasim_goruntulendi(baglanti, paylasim_id):
    return baglanti.execute("SELECT paylasim_goruntulendi(%s) AS s", (paylasim_id,)).fetchone()["s"]


# ---------------------------------------------------------------- hesap (015)
@_korumali
def kendi_sifre_ozetini_oku(baglanti):
    return baglanti.execute("SELECT kendi_sifre_ozetini_oku() AS s").fetchone()["s"]


@_korumali
def sifre_degistir(baglanti, eski_ozet, yeni_ozet):
    return baglanti.execute("SELECT sifre_degistir(%s, %s) AS s", (eski_ozet, yeni_ozet)).fetchone()["s"]


@_korumali
def kvkk_onay_durumu(baglanti):
    return bool(baglanti.execute("SELECT kvkk_onay_durumu() AS s").fetchone()["s"])


@_korumali
def kvkk_onayla(baglanti):
    return baglanti.execute("SELECT kvkk_onayla() AS s").fetchone()["s"]


@_korumali
def hesap_silme_talebi_olustur(baglanti):
    return baglanti.execute("SELECT hesap_silme_talebi_olustur() AS s").fetchone()["s"]


# ---------------------------------------------------------------- sistem ayari (016)
@_korumali
def vektor_veritabani_oku(baglanti):
    return baglanti.execute("SELECT vektor_veritabani_oku() AS s").fetchone()["s"]


@_korumali
def vektor_veritabani_degistir(baglanti, surum):
    return baglanti.execute("SELECT vektor_veritabani_degistir(%s) AS s", (surum,)).fetchone()["s"]


# ---------------------------------------------------------------- kullanici yonetimi (007)
@_korumali
def kullanici_olustur(baglanti, ad_soyad, eposta, sifre_ozeti, rol):
    return baglanti.execute("SELECT kullanici_olustur(%s, %s, %s, %s) AS id",
                            (ad_soyad, eposta, sifre_ozeti, rol)).fetchone()["id"]


@_korumali
def kullanici_durum_degistir(baglanti, kullanici_id, aktif_mi):
    return baglanti.execute("SELECT kullanici_durum_degistir(%s, %s) AS s",
                            (kullanici_id, aktif_mi)).fetchone()["s"]


@_korumali
def kullanicilari_listele(baglanti):
    return baglanti.execute("SELECT * FROM kullanicilari_listele()").fetchall()


# ---------------------------------------------------------------- sorgu kaydi ve gecmisi
# Ekranlar ilk parametre olarak None gonderiyordu (sahte katman); burada hekimin oturumu
# acilir ve Nehir'in fonksiyonlari gercek baglantiyla cagrilir.
def _hekim_ile(islev, hekim_id, *args, **kwargs):
    try:
        with uygulama_baglantisi(hekim_id, "hekim") as baglanti:
            return islev(baglanti, *args, **kwargs)
    except psycopg.Error as e:
        _kaydet(islev.__name__, e, hekim_id)
        raise VtHatasi(kullanici_mesaji(e)) from None
    except VeritabaniHatasi as e:
        raise VtHatasi(kullanici_mesaji(e)) from None
    except PermissionError:
        raise VtHatasi(YETKISIZ) from None


def sorgu_kaydet(_baglanti, hekim_id, model, filtre, sonuclar, yanit_suresi_ms, k,
                 sorgu_vektoru=None, kaynak_goruntu_id=None, surum="pgvector", gruplu=False,
                 sorgu_turu="goruntu"):
    """pgvector: sorgu vektoru PostgreSQL'e yazilir. Qdrant: PostgreSQL'e NULL yazilir, vektor
    Qdrant'taki sorgu_vektorleri koleksiyonuna ayni sorgu_id ile yazilir (rehber 15).
    Tutarlilik (rrf_kayit ile ayni yontem): Qdrant yazimi PostgreSQL islemi commit edilmeden
    yapilir; basarisiz olursa Qdrant'taki kayit silinmeye calisilir ve PostgreSQL kaydi geri
    alinir. Boylece vektoru olmayan bir Qdrant sorgusu gecmise dusmez.
    Qdrant yazimi basarili olup PostgreSQL commit'i basarisiz olursa Qdrant'taki kayit da silinir
    (Sevval #34), boylece Qdrant'ta sahipsiz sorgu vektoru kalmaz."""
    qdrant_yazilan = None           # Qdrant'a yazilan sorgu_id (commit basarisiz olursa silinir)
    try:
        with uygulama_baglantisi(hekim_id, "hekim") as baglanti:
            sorgu_id = _kayit.sorgu_kaydet(
                baglanti, hekim_id, model, filtre, sonuclar, yanit_suresi_ms, k,
                sorgu_vektoru=sorgu_vektoru if surum == "pgvector" else None,
                kaynak_goruntu_id=kaynak_goruntu_id, surum=surum, gruplu=gruplu,
                sorgu_turu=sorgu_turu)       # FR-08/FR-29: metin sorgusu da kaydedilir (metnin kendisi degil)
            if surum == "qdrant":
                if sorgu_vektoru is None:
                    raise ValueError("Qdrant sorgusu icin sorgu vektoru gerekli.")
                depo = _qdrant_sorgu_deposu()
                try:
                    depo.kaydet(sorgu_id, {model: [float(x) for x in sorgu_vektoru]},
                                kullanici_id=hekim_id, k=k)
                    qdrant_yazilan = sorgu_id
                except Exception:
                    try:
                        depo.sil(sorgu_id)
                    except Exception:
                        gunluk.error("qdrant sorgu kaydi temizlenemedi (sorgu_id=%s)", sorgu_id)
                    raise           # PostgreSQL islemi geri alinir
            # with blogu biterken PostgreSQL commit edilir
        return sorgu_id
    except psycopg.Error as e:
        if qdrant_yazilan is not None:     # commit basarisiz: Qdrant'taki kayit da kaldirilir
            try:
                _qdrant_sorgu_deposu().sil(qdrant_yazilan)
            except Exception:
                gunluk.error("qdrant sorgu kaydi temizlenemedi (sorgu_id=%s)", qdrant_yazilan)
        _kaydet("sorgu_kaydet", e, hekim_id)
        raise VtHatasi(kullanici_mesaji(e)) from None
    except PermissionError:
        raise VtHatasi(YETKISIZ) from None
    except VtHatasi:
        raise
    except Exception as e:          # Qdrant yazimi ya da dogrulama hatasi
        gunluk.warning("sorgu kaydedilemedi (%s)", type(e).__name__)
        raise VtHatasi("Arama kaydedilemedi.") from None


def rrf_sorgu_kaydet(_baglanti, hekim_id, filtre, sonuclar, yanit_suresi_ms, k, clip_vektoru,
                     biomedclip_vektoru, kaynak_goruntu_id=None, rrf_k=60, aday_sayisi=None,
                     gruplu=False, surum="pgvector"):
    """RRF aramasini kaydeder (Nehir'in rrf_kayit.py'si). Qdrant'ta iki vektor sorgu_vektorleri
    koleksiyonuna yazilir; yazim basarisiz olursa PostgreSQL islemi geri alinir (rrf_kayit icinde)."""
    from veritabani.rrf_kayit import rrf_sorgu_kaydet as _rrf_kaydet
    try:
        with uygulama_baglantisi(hekim_id, "hekim") as baglanti:
            return _rrf_kaydet(
                baglanti, hekim_id, filtre, sonuclar, yanit_suresi_ms, k, clip_vektoru,
                biomedclip_vektoru, kaynak_goruntu_id=kaynak_goruntu_id, rrf_k=rrf_k,
                aday_sayisi=aday_sayisi, gruplu=gruplu, surum=surum,
                qdrant_sorgu_deposu=_qdrant_sorgu_deposu() if surum == "qdrant" else None)
    except psycopg.Error as e:
        _kaydet("rrf_sorgu_kaydet", e, hekim_id)
        raise VtHatasi(kullanici_mesaji(e)) from None
    except PermissionError:
        raise VtHatasi(YETKISIZ) from None
    except VtHatasi:
        raise
    except Exception as e:
        gunluk.warning("rrf sorgusu kaydedilemedi (%s)", type(e).__name__)
        raise VtHatasi("Arama kaydedilemedi.") from None


def geri_bildirim_kaydet(_baglanti, sorgu_id, hekim_id, faydali_mi, yorum=None):
    return _hekim_ile(_kayit.geri_bildirim_kaydet, hekim_id, sorgu_id, hekim_id, faydali_mi, yorum)


def sonuc_ilgisi_guncelle(_baglanti, sorgu_id, hekim_id, goruntu_id, ilgili_mi):
    return _hekim_ile(_kayit.sonuc_ilgisi_guncelle, hekim_id, sorgu_id, hekim_id, goruntu_id,
                      ilgili_mi)


def gecmis_sorgular(_baglanti, hekim_id, limit=100, offset=0):
    return _hekim_ile(_gecmis.gecmis_sorgular, hekim_id, hekim_id, limit, offset)


def sorgu_detayi(_baglanti, sorgu_id, hekim_id):
    return _hekim_ile(_gecmis.sorgu_detayi, hekim_id, sorgu_id, hekim_id)


class _Depolar:
    """yeniden_ara icin: yalnizca sorgunun kayitli surumundeki depo olusturulur
    (Qdrant ayarli degilse pgvector sorgulari yine calisir)."""
    def __init__(self, hekim_id):
        self.hekim_id = hekim_id

    def get(self, surum):
        return vaka_deposu(self.hekim_id, surum)


def yeniden_ara(_baglanti, sorgu_id, hekim_id, depolar=None, qdrant_vektor_oku=None):
    depolar = depolar or _Depolar(hekim_id)
    try:
        with _arama_hatalari():         # Qdrant / guvenli depo hatalari
            return _hekim_ile(_gecmis.yeniden_ara, hekim_id, sorgu_id, hekim_id, depolar,
                              qdrant_vektor_oku or _qdrant_sorgu_vektoru)
    except ValueError as e:
        gunluk.warning("yeniden arama yapilamadi (sorgu_id=%s): %s", sorgu_id, e)
        raise VtHatasi("Bu arama yeniden çalıştırılamadı (sorgu vektörü bulunamadı).") from None


# ---------------------------------------------------------------- vaka depolari
def vaka_deposu(hekim_id, surum):
    """FR-69: yoneticinin sectigi veritabani. Qdrant salt okuma anahtariyla baglanir."""
    if surum == "qdrant":
        try:
            return _qdrant_deposu()
        except ValueError:          # .env'de QDRANT_OKUMA_ANAHTARI yok
            gunluk.error("Qdrant salt okuma anahtari tanimli degil (.env)")
            raise VtHatasi("Qdrant bağlantısı ayarlanmamış. Yöneticiye başvurun.") from None
    from veritabani.oturumlu_pgvector_depo import OturumluPgvectorDeposu
    return OturumluPgvectorDeposu(hekim_id, "hekim", hata_dsn=os.getenv("POSTGRES_HATA_DSN"))


@st.cache_resource
def _qdrant_deposu():
    from veritabani.qdrant.depo import QdrantDeposu
    return QdrantDeposu(salt_okuma=True)


@st.cache_resource
def _qdrant_sorgu_deposu():
    from veritabani.qdrant.sorgu_deposu import SorguDeposu
    depo = SorguDeposu()
    depo.hazirla()
    return depo


def qdrant_hazir_mi():
    """FR-69: Qdrant secilmeden once baglanti ve koleksiyon kontrolu (Nehir #17).
    Donus: (hazir mi, aranabilir vaka sayisi ya da kullaniciya gosterilecek mesaj)."""
    from veritabani.qdrant.hata import DepoHatasi
    try:
        sayi = vaka_deposu(None, "qdrant").say()
    except VtHatasi as e:
        return False, str(e)
    except DepoHatasi as e:         # yetki / baglanti / koleksiyon ayrimi Sevval'in mesajinda (Sevval #34)
        return False, e.mesaj
    except Exception as e:
        gunluk.warning("qdrant kontrolu basarisiz (%s)", type(e).__name__)
        return False, "Qdrant'a bağlanılamadı ya da 'vakalar' koleksiyonu yok."
    if not sayi:
        return False, "Qdrant'taki 'vakalar' koleksiyonu boş."
    # Aramalarin kaydi sorgu_vektorleri koleksiyonuna yazma anahtariyla yapilir (Sevval #34):
    # anahtar eksik/yanlissa gecis yapilmaz, yoksa her aramada "Arama kaydedilemedi" cikar.
    try:
        _qdrant_sorgu_deposu.clear()        # onbellekte eski (hatali) baglanti kalmasin
        _qdrant_sorgu_deposu()
    except DepoHatasi as e:
        return False, e.mesaj
    except Exception as e:
        gunluk.warning("qdrant sorgu deposu acilamadi (%s)", type(e).__name__)
        return False, ("Qdrant'a sorgu kaydı yazılamıyor (yazma anahtarı eksik ya da yanlış "
                       "olabilir). Aramalar kaydedilemeyeceği için Qdrant seçilemez.")
    return True, sayi


def _qdrant_sorgu_vektoru(sorgu_id, model):
    kayit = _qdrant_sorgu_deposu().oku(sorgu_id)
    return None if kayit is None else kayit["vektorler"].get(model)


@contextmanager
def _arama_hatalari():
    """Depo hatalarini (PostgreSQL ya da Qdrant) VtHatasi'na cevirir."""
    from veritabani.qdrant.hata import DepoHatasi
    try:
        yield
    except DepoHatasi as e:            # Qdrant: mesaj zaten kullaniciya uygun
        raise VtHatasi(e.mesaj) from None
    except (psycopg.Error, VeritabaniHatasi) as e:      # PostgreSQL / Nehir'in guvenli deposu
        raise VtHatasi(kullanici_mesaji(e)) from None
    except PermissionError:
        raise VtHatasi(YETKISIZ) from None


def ara(hekim_id, surum, vektor, model, k, filtre):
    """Tek modelle arama (FR-03), secili veritabaninda (FR-69)."""
    with _arama_hatalari():
        return vaka_deposu(hekim_id, surum).ara(vektor, model, k, filtre)


def rrf_ara(hekim_id, surum, clip_vektoru, biomedclip_vektoru, k, filtre):
    """Iki modelin siralamalarini RRF ile birlestirir (Nehir'in rrf_arama.py'si).
    Donus: RrfSonuc listesi (sonuc, rrf_skoru, model siralari ve benzerlikleri)."""
    from veritabani.rrf_arama import rrf_ara as _rrf_ara
    with _arama_hatalari():
        return _rrf_ara(vaka_deposu(hekim_id, surum), clip_vektoru, biomedclip_vektoru, k, filtre)


def metin_vektoru(metin):
    """FR-29: metnin CLIP vektoru (Nehir'in metin_arama.metin_sorgu_vektoru'su). Arama ve
    kayit ayni vektoru kullanir; metnin kendisi hicbir yere yazilmaz."""
    from veritabani.metin_arama import metin_sorgu_vektoru
    try:
        return metin_sorgu_vektoru(metin)
    except ValueError:
        raise VtHatasi("Aranacak görüntüyü tarif eden bir metin yazın.") from None


@st.cache_data(ttl=600, show_spinner=False)
def secenekler(hekim_id, kod_sutunu, ad_sutunu):
    """Filtre menuleri ({kod: Turkce ad}); 10 dakika onbellekte tutulur."""
    try:
        return vaka_deposu(hekim_id, "pgvector").secenekler(kod_sutunu, ad_sutunu)
    except (psycopg.Error, VeritabaniHatasi) as e:
        raise VtHatasi(kullanici_mesaji(e)) from None


def kayitli_vektor(hekim_id, goruntu_id, model):
    """FR-28: veri setinden secilen goruntunun kayitli model vektoru (iki veritabaninda ayni)."""
    try:
        return vaka_deposu(hekim_id, "pgvector").vektor_oku(goruntu_id, model)
    except (psycopg.Error, VeritabaniHatasi) as e:
        raise VtHatasi(kullanici_mesaji(e)) from None


def yuklenen_vektor(model, goruntu):
    """FR-02: yuklenen goruntunun vektoru, veri setiyle ayni modelle (Semiha'nin modeller.py)."""
    from goruntu_isleme.modeller import goruntu_vektoru
    return goruntu_vektoru(model, goruntu)


# ---------------------------------------------------------------- veri setindeki goruntuler (FR-28)
def veri_seti_kaydi(hekim_id, goruntu_id):
    """Goruntu kimligiyle veritabanindaki kayit (buyuk/kucuk harf duyarsiz): (kimlik, kayit) ya da (None, None).
    kayit: lezyon_id, hasta_id, dosya_yolu, kopya_mi, kopya_asil_id, dosya_var."""
    try:
        with uygulama_baglantisi(hekim_id, "hekim") as b:
            kayit = b.execute("""
                SELECT g.goruntu_id, g.dosya_yolu, g.kopya_mi, g.kopya_asil_id,
                       l.lezyon_id, l.hasta_id
                FROM goruntu g JOIN lezyon l ON l.lezyon_id = g.lezyon_id
                WHERE upper(g.goruntu_id) = upper(%s)""", (goruntu_id,)).fetchone()
    except psycopg.Error as e:
        raise VtHatasi(kullanici_mesaji(e)) from None
    if kayit is None:
        return None, None
    kayit["dosya_var"] = (VERI / kayit["dosya_yolu"]).is_file()
    return kayit["goruntu_id"], kayit


def asil_goruntu(hekim_id, kimlik, kayit):
    """Kopya isaretli goruntuyu asil goruntusune cevirir (zincir varsa sonuna kadar).
    Donus: (asil kimlik, asil kayit, gecilen kopya kimlikleri)."""
    gecilen = []
    while kayit["kopya_mi"] and kayit["kopya_asil_id"] and len(gecilen) < 10:
        asil_kimlik, asil = veri_seti_kaydi(hekim_id, kayit["kopya_asil_id"])
        if asil is None or asil_kimlik in gecilen or asil_kimlik == kimlik:
            break
        gecilen.append(kimlik)
        kimlik, kayit = asil_kimlik, asil
    return kimlik, kayit, gecilen


def resim_yolu(hekim_id, goruntu_id):
    """Veri setindeki goruntunun dosya yolu; bulunamazsa None."""
    try:
        _, kayit = veri_seti_kaydi(hekim_id, goruntu_id)
    except VtHatasi:
        return None
    if kayit is None or not kayit["dosya_var"]:
        return None
    return str(VERI / kayit["dosya_yolu"])


# ---------------------------------------------------------------- yardimci
def davet_anahtari_ozeti(token):
    """012 ile ayni ozet (SHA-256, hex); testlerde kullanilir."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


# ---------------------------------------------------------------- yonetici: veri seti ozeti (FR-56)
@st.cache_data(ttl=600, show_spinner=False)
def veri_seti_ozeti(yonetici_id):
    """Ozet ekrani icin goruntu basina satir (parquet'teki sutun adlariyla): goruntu_id,
    lezyon_id, hasta_id, veri_seti, teshis, teshis_kod, kopya_mi. 10 dakika onbellekte."""
    import pandas as pd
    try:
        with uygulama_baglantisi(yonetici_id, "yonetici") as b:
            satirlar = b.execute("""
                SELECT g.goruntu_id, g.lezyon_id, l.hasta_id, g.veri_seti,
                       t.ad AS teshis, t.teshis_id AS teshis_kod, g.kopya_mi
                FROM goruntu g
                JOIN lezyon l ON l.lezyon_id = g.lezyon_id
                LEFT JOIN teshis t ON t.teshis_id = l.teshis_id""").fetchall()   # tanisiz lezyon dusmesin
    except psycopg.Error as e:
        _kaydet("veri_seti_ozeti", e, yonetici_id)
        raise VtHatasi(kullanici_mesaji(e)) from None
    return pd.DataFrame(satirlar, columns=["goruntu_id", "lezyon_id", "hasta_id", "veri_seti",
                                           "teshis", "teshis_kod", "kopya_mi"])
