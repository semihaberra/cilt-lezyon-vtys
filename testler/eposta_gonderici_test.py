"""
E-posta göndericisi testleri (PR #21 incelemesi).

Gerçek veritabanıyla ve SAHTE SMTP ile çalışır: hiçbir e-posta gönderilmez.
Her test kendi test kullanıcılarını (kimlik 9901–9999, adresler
@ornek.invalid) ve kuyruk kayıtlarını oluşturur, sonunda siler.

Gerekenler (.env):
    POSTGRES_DSN            yönetici bağlantısı (hazırlık ve denetim)
    POSTGRES_GONDERICI_DSN  eposta_gonderici rolü
012 kurulu olmalı. Kuyrukta test dışı bekleyen kayıt varsa veritabanı
testleri atlanır (o kayıtlara dokunulmasın diye).

davet_kabul'ü çağıran rol kuruluma göre seçilir: 015 kuruluysa
uygulama_kimlik_giris (015 yetkiyi bu role taşır), değilse uygulama.

Çalıştırma (proje kök klasöründen):
    python -m pytest testler/eposta_gonderici_test.py -v
"""

import dataclasses
import hashlib
import os
import re
import smtplib

import psycopg
import pytest
from psycopg import sql
from psycopg.rows import dict_row
from dotenv import load_dotenv

from eposta import gonderici as g


load_dotenv()

TEST_ILK, TEST_SON = 9901, 9999
GECERLI_BCRYPT = "$2b$12$" + "a" * 53


# ---------------------------------------------------------------------------
# Hazırlık
# ---------------------------------------------------------------------------

class SahteSmtp:
    """SmtpOturumu yerine geçer. hata verilirse her gönderimde onu yükseltir,
    verilmezse iletiyi kaydeder."""

    def __init__(self, hata=None):
        self.hata = hata
        self.gonderilenler = []

    def __call__(self, _ayarlar):
        return self

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def gonder(self, ileti):
        if self.hata is not None:
            raise self.hata
        self.gonderilenler.append(ileti)


def _temizle(con):
    aralik = (TEST_ILK, TEST_SON)
    con.execute("DELETE FROM eposta_kuyrugu WHERE alici_kullanici_id BETWEEN %s AND %s", aralik)
    con.execute("DELETE FROM denetim_kaydi WHERE kullanici_id BETWEEN %s AND %s", aralik)
    con.execute("DELETE FROM kullanici WHERE kullanici_id BETWEEN %s AND %s", aralik)


@pytest.fixture(scope="module")
def yonetici():
    dsn = os.getenv("POSTGRES_DSN")
    if not dsn or not os.getenv("POSTGRES_GONDERICI_DSN"):
        pytest.skip("POSTGRES_DSN ve POSTGRES_GONDERICI_DSN tanımlı olmalı")

    with psycopg.connect(dsn, autocommit=True, row_factory=dict_row) as con:
        yok = con.execute(
            "SELECT to_regprocedure('public.eposta_bekleyenleri_al(integer)') IS NULL AS yok"
        ).fetchone()["yok"]
        if yok:
            pytest.skip("012 kurulu değil")
        yield con


@pytest.fixture
def temiz(yonetici):
    _temizle(yonetici)
    baska = yonetici.execute(
        "SELECT count(*) AS n FROM eposta_kuyrugu "
        "WHERE durum = 'bekliyor' AND alici_kullanici_id NOT BETWEEN %s AND %s",
        (TEST_ILK, TEST_SON)
    ).fetchone()["n"]
    if baska:
        pytest.skip(f"Kuyrukta test dışı {baska} bekleyen kayıt var")
    yield yonetici
    _temizle(yonetici)


@pytest.fixture
def ayarlar():
    return g.Ayarlar(
        dsn=os.environ["POSTGRES_GONDERICI_DSN"],
        smtp_kullanici="gonderen@ornek.invalid",
        smtp_sifre="kullanilmaz",
        smtp_sunucu="localhost",
        smtp_port=25,
        uygulama_adresi="http://localhost:8501",
    )


def hasta_ekle(con, kid, sifre_ozeti=None):
    con.execute(
        "INSERT INTO kullanici (kullanici_id, ad_soyad, eposta, sifre_ozeti, rol, aktif_mi, olusturma_zamani) "
        "VALUES (%s, %s, %s, %s, 'hasta', TRUE, CURRENT_TIMESTAMP)",
        (kid, f"Test Hasta {kid}", f"test.{kid}@ornek.invalid", sifre_ozeti)
    )


def kuyruga_ekle(con, kid, tur="davet"):
    return con.execute(
        "INSERT INTO eposta_kuyrugu (tur, durum, deneme_sayisi, zaman, alici_kullanici_id) "
        "VALUES (%s, 'bekliyor', 0, CURRENT_TIMESTAMP, %s) RETURNING eposta_id",
        (tur, kid)
    ).fetchone()["eposta_id"]


def kuyruk(con, eid):
    return con.execute(
        "SELECT durum, deneme_sayisi FROM eposta_kuyrugu WHERE eposta_id = %s",
        (eid,)
    ).fetchone()


def ozet_oku(con, kid):
    return con.execute(
        "SELECT davet_token_ozeti FROM kullanici WHERE kullanici_id = %s",
        (kid,)
    ).fetchone()["davet_token_ozeti"]


def davet_rolu(con):
    """davet_kabul'ü çağırabilen rol: 015 kuruluysa uygulama_kimlik_giris, değilse uygulama."""
    var = con.execute(
        "SELECT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'uygulama_kimlik_giris') AS var"
    ).fetchone()["var"]
    return "uygulama_kimlik_giris" if var else "uygulama"


BEKLIYOR_0 = {"durum": "bekliyor", "deneme_sayisi": 0}


# ---------------------------------------------------------------------------
# Veritabanı gerektirmeyen birim testleri
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("adres", [
    "http://localhost:8501",
    "http://127.0.0.1:8501/",
    "https://lezyon.ornek.edu.tr",
])
def test_gecerli_uygulama_adresleri(adres):
    g.uygulama_adresini_denetle(adres)


@pytest.mark.parametrize("adres", [
    "http://lezyon.ornek.edu.tr",
    "ftp://localhost",
    "localhost:8501",
    "https://",
])
def test_gecersiz_uygulama_adresleri(adres):
    with pytest.raises(ValueError):
        g.uygulama_adresini_denetle(adres)


def test_gecici_ve_kalici_smtp_kodlari():
    assert g.gecici_mi(smtplib.SMTPDataError(451, b"gecici"))
    assert not g.gecici_mi(smtplib.SMTPDataError(554, b"red"))
    assert g.gecici_mi(smtplib.SMTPRecipientsRefused({"a": (452, b"dolu")}))
    # Bir alıcı kalıcı reddedildiyse hata kalıcıdır
    assert not g.gecici_mi(smtplib.SMTPRecipientsRefused({"a": (452, b""), "b": (550, b"")}))
    assert not g.gecici_mi(ValueError("gecersiz adres"))


# ---------------------------------------------------------------------------
# Veritabanıyla testler
# ---------------------------------------------------------------------------

def test_basarili_davet_ve_anahtarin_davet_kabulde_gecerli_olmasi(temiz, ayarlar):
    hasta_ekle(temiz, 9901)
    eid = kuyruga_ekle(temiz, 9901)
    smtp = SahteSmtp()

    sonuc = g.bir_tur(ayarlar, smtp_fabrikasi=smtp)

    assert sonuc.gonderilen == 1
    assert kuyruk(temiz, eid)["durum"] == g.DURUM_GONDERILDI
    assert smtp.gonderilenler[0]["To"] == "test.9901@ornek.invalid"

    govde = smtp.gonderilenler[0].get_content()
    anahtar = re.search(r"\?davet=([A-Za-z0-9_-]+)", govde).group(1)
    assert hashlib.sha256(anahtar.encode()).hexdigest() == ozet_oku(temiz, 9901)

    # Python'da üretilen anahtar, SQL'deki davet_kabul ile kabul edilmeli
    # (şifre belirleme sayfasının kullanacağı rolle)
    temiz.execute(sql.SQL("SET ROLE {}").format(sql.Identifier(davet_rolu(temiz))))
    try:
        kid = temiz.execute(
            "SELECT public.davet_kabul(%s, %s, TRUE) AS kid",
            (anahtar, GECERLI_BCRYPT)
        ).fetchone()["kid"]
    finally:
        temiz.execute("RESET ROLE")
    assert kid == 9901


def test_uc_kalici_hatadan_sonra_durum_hata(temiz, ayarlar, monkeypatch):
    kayitlar = []
    monkeypatch.setattr(g, "hata_kaydet", lambda **k: kayitlar.append(k) or True)

    hasta_ekle(temiz, 9902, GECERLI_BCRYPT)
    eid = kuyruga_ekle(temiz, 9902, "bildirim")
    smtp = SahteSmtp(smtplib.SMTPRecipientsRefused(
        {"test.9902@ornek.invalid": (550, b"no such user")}
    ))

    for beklenen in (1, 2):
        g.bir_tur(ayarlar, smtp_fabrikasi=smtp)
        assert kuyruk(temiz, eid) == {"durum": "bekliyor", "deneme_sayisi": beklenen}

    sonuc = g.bir_tur(ayarlar, smtp_fabrikasi=smtp)

    assert sonuc.hataya_dusen == 1
    assert kuyruk(temiz, eid) == {"durum": "hata", "deneme_sayisi": 3}
    assert len(kayitlar) == 1
    assert f"eposta_id={eid}" in kayitlar[0]["mesaj"]
    assert "@" not in kayitlar[0]["mesaj"]  # hata kaydında e-posta adresi yok


def test_sistemsel_hata_deneme_saymaz_ve_turu_durdurur(temiz, ayarlar):
    hasta_ekle(temiz, 9903, GECERLI_BCRYPT)
    hasta_ekle(temiz, 9904, GECERLI_BCRYPT)
    e1 = kuyruga_ekle(temiz, 9903, "bildirim")
    e2 = kuyruga_ekle(temiz, 9904, "bildirim")

    sonuc = g.bir_tur(
        ayarlar,
        smtp_fabrikasi=SahteSmtp(g.SistemselSmtpHatasi("SMTPAuthenticationError"))
    )

    assert sonuc.sistemsel_hata == "SMTPAuthenticationError"
    assert kuyruk(temiz, e1) == BEKLIYOR_0
    assert kuyruk(temiz, e2) == BEKLIYOR_0


@pytest.mark.parametrize("hata", [
    smtplib.SMTPDataError(451, b"gecici"),
    smtplib.SMTPRecipientsRefused({"x": (452, b"kutu dolu")}),
])
def test_gecici_smtp_hatasi_deneme_saymaz(temiz, ayarlar, hata):
    hasta_ekle(temiz, 9905, GECERLI_BCRYPT)
    eid = kuyruga_ekle(temiz, 9905, "bildirim")

    sonuc = g.bir_tur(ayarlar, smtp_fabrikasi=SahteSmtp(hata))

    assert sonuc.gecici == 1
    assert kuyruk(temiz, eid) == BEKLIYOR_0


def test_kalici_veri_hatasi_deneme_sayar(temiz, ayarlar):
    hasta_ekle(temiz, 9906, GECERLI_BCRYPT)
    eid = kuyruga_ekle(temiz, 9906, "bildirim")

    g.bir_tur(ayarlar, smtp_fabrikasi=SahteSmtp(smtplib.SMTPDataError(554, b"red")))

    assert kuyruk(temiz, eid) == {"durum": "bekliyor", "deneme_sayisi": 1}


@pytest.mark.parametrize("hata", [
    smtplib.SMTPDataError(554, b"kalici"),
    smtplib.SMTPDataError(451, b"gecici"),
    g.SistemselSmtpHatasi("SMTPServerDisconnected"),
])
def test_basarisiz_gonderim_onceki_anahtari_korur(temiz, ayarlar, hata):
    hasta_ekle(temiz, 9907)
    eski = hashlib.sha256(b"EskiAnahtar_0123456789abcdefXYZ").hexdigest()
    temiz.execute(
        "UPDATE kullanici SET davet_token_ozeti = %s, "
        "davet_son_tarih = CURRENT_TIMESTAMP + INTERVAL '1 day' "
        "WHERE kullanici_id = 9907",
        (eski,)
    )
    kuyruga_ekle(temiz, 9907)

    g.bir_tur(ayarlar, smtp_fabrikasi=SahteSmtp(hata))

    assert ozet_oku(temiz, 9907) == eski


def test_eszamanli_ikinci_gonderici_calismaz(temiz, ayarlar):
    with psycopg.connect(ayarlar.dsn, autocommit=True) as ilk:
        alindi = ilk.execute(
            "SELECT pg_try_advisory_lock(%s::bigint)",
            (g.GONDERICI_KILIT_ANAHTARI,)
        ).fetchone()[0]
        assert alindi

        with pytest.raises(g.BaskaGondericiCalisiyor):
            g.bir_tur(ayarlar, smtp_fabrikasi=SahteSmtp())


def test_yonetici_roluyle_calismayi_reddeder(temiz, ayarlar):
    yanlis = dataclasses.replace(ayarlar, dsn=os.environ["POSTGRES_DSN"])

    with pytest.raises(g.YanlisVeritabaniRolu):
        g.bir_tur(yanlis, smtp_fabrikasi=SahteSmtp())