"""
E-posta göndericisi testleri (PR #21 incelemesi).

Gerçek veritabanıyla ve SAHTE SMTP ile çalışır: hiçbir e-posta gönderilmez.

Test verisinin güvenliği:
    Test kullanıcıları 9901–9999 aralığındaki kimliklerle ve YALNIZCA bu
    teste ait e-posta alanıyla (@eposta-gonderici-testi.invalid) açılır.
    ".invalid" alan adı standart olarak hiçbir zaman gerçek olamaz.
    Temizlik önce denetler, sonra siler: aralıkta bu alana ait olmayan tek
    bir kullanıcı bile varsa HİÇBİR ŞEY silinmez ve veritabanı testleri
    atlanır. Silme komutları yalnızca test alanındaki kullanıcıları ve
    onlara bağlı kayıtları kapsar. Bu korumanın kendisi de test edilir
    (test_temizlik_test_disi_kullaniciyi_silmez; 9998–9999 bu test için
    ayrılmıştır ve geri alınan bir işlemde çalışır).

Gerekenler (.env):
    POSTGRES_DSN            yönetici bağlantısı (hazırlık ve denetim)
    POSTGRES_GONDERICI_DSN  eposta_gonderici rolü
012 ve 018 kurulu olmalı. Kuyrukta test dışı bekleyen kayıt varsa
veritabanı testleri atlanır (o kayıtlara dokunulmasın diye).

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
TEST_ALANI = "@eposta-gonderici-testi.invalid"
GECERLI_BCRYPT = "$2b$12$" + "a" * 53

# Test kullanıcılarını seçen alt sorgu ve parametreleri: kimlik aralıkta
# VE e-posta test alanında olmalı.
TEST_KULLANICILARI = (
    "SELECT kullanici_id FROM kullanici "
    "WHERE kullanici_id BETWEEN %(ilk)s AND %(son)s "
    "AND eposta LIKE %(alan)s"
)
TEST_PARAMETRELERI = {"ilk": TEST_ILK, "son": TEST_SON, "alan": "%" + TEST_ALANI}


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


class YabanciKayitVar(Exception):
    """Test aralığında teste ait olmayan bir kullanıcı bulundu."""


def _yabanci_kullanici_sayisi(con):
    return con.execute(
        "SELECT count(*) AS n FROM kullanici "
        "WHERE kullanici_id BETWEEN %(ilk)s AND %(son)s "
        "AND eposta NOT LIKE %(alan)s",
        TEST_PARAMETRELERI
    ).fetchone()["n"]


def _temizle(con):
    """Önce denetler, sonra yalnızca test kayıtlarını siler."""
    yabanci = _yabanci_kullanici_sayisi(con)
    if yabanci:
        raise YabanciKayitVar(
            f"{TEST_ILK}–{TEST_SON} aralığında teste ait olmayan {yabanci} "
            f"kullanıcı var; hiçbir şey silinmedi. Testleri ayrı bir test "
            f"veritabanında çalıştırın."
        )

    t = TEST_KULLANICILARI
    con.execute(
        f"DELETE FROM eposta_kuyrugu WHERE alici_kullanici_id IN ({t}) "
        f"OR paylasim_id IN (SELECT paylasim_id FROM paylasim "
        f"WHERE hasta_id IN ({t}) OR hekim_id IN ({t}))",
        TEST_PARAMETRELERI
    )
    con.execute(
        f"DELETE FROM paylasim WHERE hasta_id IN ({t}) OR hekim_id IN ({t})",
        TEST_PARAMETRELERI
    )
    con.execute(f"DELETE FROM sorgu WHERE hekim_id IN ({t})", TEST_PARAMETRELERI)
    con.execute(f"DELETE FROM denetim_kaydi WHERE kullanici_id IN ({t})", TEST_PARAMETRELERI)
    con.execute(f"DELETE FROM kullanici WHERE kullanici_id IN ({t})", TEST_PARAMETRELERI)


@pytest.fixture(scope="module")
def yonetici():
    dsn = os.getenv("POSTGRES_DSN")
    if not dsn or not os.getenv("POSTGRES_GONDERICI_DSN"):
        pytest.skip("POSTGRES_DSN ve POSTGRES_GONDERICI_DSN tanımlı olmalı")

    with psycopg.connect(dsn, autocommit=True, row_factory=dict_row) as con:
        eksik = con.execute(
            "SELECT to_regprocedure('public.eposta_bekleyenleri_al(integer)') IS NULL AS yok012, "
            "to_regprocedure('public.eposta_gonderim_denetle(integer)') IS NULL AS yok018"
        ).fetchone()
        if eksik["yok012"]:
            pytest.skip("012 kurulu değil")
        if eksik["yok018"]:
            pytest.skip("018 kurulu değil")
        yield con


@pytest.fixture
def temiz(yonetici):
    try:
        _temizle(yonetici)
    except YabanciKayitVar as hata:
        pytest.skip(str(hata))

    baska = yonetici.execute(
        "SELECT count(*) AS n FROM eposta_kuyrugu "
        f"WHERE durum = 'bekliyor' AND alici_kullanici_id NOT IN ({TEST_KULLANICILARI})",
        TEST_PARAMETRELERI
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


def adres_uret(kid):
    return f"test.{kid}{TEST_ALANI}"


def hasta_ekle(con, kid, sifre_ozeti=None, aktif=True):
    con.execute(
        "INSERT INTO kullanici (kullanici_id, ad_soyad, eposta, sifre_ozeti, rol, aktif_mi, olusturma_zamani) "
        "VALUES (%s, %s, %s, %s, 'hasta', %s, CURRENT_TIMESTAMP)",
        (kid, f"Test Hasta {kid}", adres_uret(kid), sifre_ozeti, aktif)
    )


def hekim_ekle(con, kid):
    con.execute(
        "INSERT INTO kullanici (kullanici_id, ad_soyad, eposta, sifre_ozeti, rol, aktif_mi, olusturma_zamani) "
        "VALUES (%s, %s, %s, %s, 'hekim', TRUE, CURRENT_TIMESTAMP)",
        (kid, f"Test Hekim {kid}", adres_uret(kid), GECERLI_BCRYPT)
    )


def sorgu_ekle(con, hekim_id):
    return con.execute(
        "INSERT INTO sorgu (sorgu_kaynagi, sonuc_sayisi, hekim_id) "
        "VALUES ('yüklenen', 10, %s) RETURNING sorgu_id",
        (hekim_id,)
    ).fetchone()["sorgu_id"]


def paylasim_ekle(con, sorgu_id, hasta_id, hekim_id):
    """009'daki tetikleyici kuyruk kaydını kendiliğinden açar."""
    return con.execute(
        "INSERT INTO paylasim (hekim_notu, kontrol_onerisi, paylasim_zamani, aktif_mi, sorgu_id, hasta_id, hekim_id) "
        "VALUES ('not', 'kontrol', CURRENT_TIMESTAMP, TRUE, %s, %s, %s) RETURNING paylasim_id",
        (sorgu_id, hasta_id, hekim_id)
    ).fetchone()["paylasim_id"]


def paylasim_kuyrugu(con, paylasim_id):
    return con.execute(
        "SELECT eposta_id FROM eposta_kuyrugu WHERE paylasim_id = %s",
        (paylasim_id,)
    ).fetchone()["eposta_id"]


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
IPTAL_0 = {"durum": "iptal", "deneme_sayisi": 0}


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
# Yerel SMTP modu (Mailpit): SMTP_YEREL=1 yalnızca localhost / 127.0.0.1
# ---------------------------------------------------------------------------

SMTP_ORTAM_ADLARI = (
    "POSTGRES_GONDERICI_DSN", "SMTP_KULLANICI", "SMTP_SIFRE", "SMTP_SUNUCU",
    "SMTP_PORT", "SMTP_YEREL", "UYGULAMA_ADRESI",
)


def ortam_kur(monkeypatch, **degerler):
    """Gerçek .env'deki değerler testi etkilemesin: hepsi silinir, yalnızca
    verilenler ayarlanır."""
    for ad in SMTP_ORTAM_ADLARI:
        monkeypatch.delenv(ad, raising=False)
    taban = {
        "POSTGRES_GONDERICI_DSN": "postgresql://x@127.0.0.1:5433/vtys",
        "SMTP_KULLANICI": "gonderen@ornek.invalid",
        "UYGULAMA_ADRESI": "http://localhost:8501",
    }
    taban.update(degerler)
    for ad, deger in taban.items():
        if deger is not None:
            monkeypatch.setenv(ad, deger)


def yerel_ayar(**degisen):
    ayar = dict(
        dsn="postgresql://x@127.0.0.1:5433/vtys",
        smtp_kullanici="gonderen@ornek.invalid",
        smtp_sifre="",
        smtp_sunucu="127.0.0.1",
        smtp_port=1025,
        uygulama_adresi="http://localhost:8501",
        smtp_yerel=True,
    )
    ayar.update(degisen)
    return g.Ayarlar(**ayar)


class SahteSmtpLib:
    """smtplib.SMTP yerine geçer; hangi çağrıların yapıldığını kaydeder."""

    cagrilar = []

    def __init__(self, sunucu, port, timeout=None):
        type(self).cagrilar.append(("baglan", sunucu, port))

    def starttls(self, context=None):
        type(self).cagrilar.append(("starttls",))

    def login(self, kullanici, sifre):
        type(self).cagrilar.append(("login", kullanici, sifre))

    def send_message(self, ileti):
        type(self).cagrilar.append(("gonder", ileti["To"]))
        return {}

    def quit(self):
        type(self).cagrilar.append(("quit",))


@pytest.fixture
def sahte_smtplib(monkeypatch):
    SahteSmtpLib.cagrilar = []
    monkeypatch.setattr(g.smtplib, "SMTP", SahteSmtpLib)
    return SahteSmtpLib.cagrilar


@pytest.mark.parametrize("sunucu", ["127.0.0.1", "localhost", "LOCALHOST"])
def test_yerel_mod_localhost_ile_kabul_edilir_ve_sifre_istenmez(monkeypatch, sunucu):
    ortam_kur(monkeypatch, SMTP_YEREL="1", SMTP_SUNUCU=sunucu, SMTP_PORT="1025")

    ayar = g.ayarlari_oku()

    assert ayar.smtp_yerel is True
    assert ayar.smtp_port == 1025
    assert ayar.smtp_sifre == ""


@pytest.mark.parametrize("sunucu", [
    None,                      # SMTP_SUNUCU yok: varsayılan smtp.gmail.com
    "smtp.gmail.com",
    "mail.ornek.edu.tr",
    "127.0.0.1.ornek.com",     # öneki yerel gibi görünen uzak ad
    "localhost.ornek.com",
    "0.0.0.0",
    "::1",
    "192.168.1.20",
])
def test_yerel_mod_uzak_sunucuda_hata_verir(monkeypatch, sunucu):
    ortam_kur(monkeypatch, SMTP_YEREL="1", SMTP_SUNUCU=sunucu, SMTP_SIFRE="x")

    with pytest.raises(SystemExit) as hata:
        g.ayarlari_oku()

    assert "SMTP_YEREL" in str(hata.value)


def test_yerel_mod_uzak_sunucuda_kuru_modda_da_hata_verir(monkeypatch):
    ortam_kur(monkeypatch, SMTP_YEREL="1", SMTP_SUNUCU="smtp.gmail.com")

    with pytest.raises(SystemExit):
        g.ayarlari_oku(smtp_gerekli=False)


@pytest.mark.parametrize("deger", ["evet", "2", "true", "-1", "1 0"])
def test_yerel_mod_gecersiz_deger_hata_verir(monkeypatch, deger):
    ortam_kur(monkeypatch, SMTP_YEREL=deger, SMTP_SUNUCU="127.0.0.1")

    with pytest.raises(SystemExit):
        g.ayarlari_oku()


@pytest.mark.parametrize("deger", [None, "", "0"])
def test_yerel_mod_kapaliyken_gmail_ayarlari_degismez(monkeypatch, deger):
    ortam_kur(monkeypatch, SMTP_YEREL=deger, SMTP_SIFRE="abcd efgh ijkl mnop")

    ayar = g.ayarlari_oku()

    assert ayar.smtp_yerel is False
    assert ayar.smtp_sunucu == "smtp.gmail.com"
    assert ayar.smtp_port == 587
    assert ayar.smtp_sifre == "abcdefghijklmnop"


def test_yerel_mod_kapaliyken_sifre_hala_zorunlu(monkeypatch):
    ortam_kur(monkeypatch)  # SMTP_SIFRE yok, SMTP_YEREL yok

    with pytest.raises(SystemExit) as hata:
        g.ayarlari_oku()

    assert "SMTP_SIFRE" in str(hata.value)


def test_yerel_mod_ayarlar_dogrudan_olusturulsa_da_uzak_sunucuyu_reddeder():
    with pytest.raises(ValueError):
        yerel_ayar(smtp_sunucu="smtp.gmail.com", smtp_port=587)


def test_yerel_modda_starttls_ve_giris_yapilmaz(sahte_smtplib):
    ayar = yerel_ayar()
    ileti = g.ileti_olustur(ayar, "hasta@ornek.invalid", "konu", "govde")

    with g.SmtpOturumu(ayar) as oturum:
        oturum.gonder(ileti)

    assert sahte_smtplib == [
        ("baglan", "127.0.0.1", 1025),
        ("gonder", "hasta@ornek.invalid"),
        ("quit",),
    ]


def test_gmail_yolunda_starttls_ve_giris_sirayla_yapilir(sahte_smtplib):
    ayar = yerel_ayar(
        smtp_sunucu="smtp.gmail.com", smtp_port=587,
        smtp_sifre="uygulama-sifresi", smtp_yerel=False,
    )
    ileti = g.ileti_olustur(ayar, "hasta@ornek.invalid", "konu", "govde")

    with g.SmtpOturumu(ayar) as oturum:
        oturum.gonder(ileti)

    assert sahte_smtplib == [
        ("baglan", "smtp.gmail.com", 587),
        ("starttls",),
        ("login", "gonderen@ornek.invalid", "uygulama-sifresi"),
        ("gonder", "hasta@ornek.invalid"),
        ("quit",),
    ]


# ---------------------------------------------------------------------------
# Test verisi korumasının testi
# ---------------------------------------------------------------------------

def test_temizlik_test_disi_kullaniciyi_silmez(yonetici):
    # Geri alınan işlem: ne olursa olsun veritabanında iz kalmaz
    with yonetici.transaction(force_rollback=True):
        yonetici.execute(
            "INSERT INTO kullanici (kullanici_id, ad_soyad, eposta, sifre_ozeti, rol, aktif_mi, olusturma_zamani) "
            "VALUES (9999, 'Gercek Kisi', 'gercek.kisi@ornek.com.tr', %s, 'hasta', TRUE, CURRENT_TIMESTAMP)",
            (GECERLI_BCRYPT,)
        )
        hasta_ekle(yonetici, 9998)

        with pytest.raises(YabanciKayitVar):
            _temizle(yonetici)

        # Ne yabancı kullanıcı ne de test kullanıcısı silinmiş olmalı
        kalan = yonetici.execute(
            "SELECT count(*) AS n FROM kullanici WHERE kullanici_id IN (9998, 9999)"
        ).fetchone()["n"]
        assert kalan == 2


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
    assert smtp.gonderilenler[0]["To"] == adres_uret(9901)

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
        {adres_uret(9902): (550, b"no such user")}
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


# ---------------------------------------------------------------------------
# Gönderim koşulu (018): pasif hasta, geri alınmış paylaşım
# ---------------------------------------------------------------------------

def test_pasif_hastaya_eposta_gonderilmez(temiz, ayarlar):
    hasta_ekle(temiz, 9908, GECERLI_BCRYPT, aktif=False)
    eid = kuyruga_ekle(temiz, 9908, "bildirim")
    smtp = SahteSmtp()

    sonuc = g.bir_tur(ayarlar, smtp_fabrikasi=smtp)

    assert sonuc.iptal == 1
    assert sonuc.gonderilen == 0
    assert smtp.gonderilenler == []
    assert kuyruk(temiz, eid) == IPTAL_0


@pytest.mark.parametrize("paylasim_etkin", [True, False])
def test_davet_yalnizca_paylasim_etkinse_gider(temiz, ayarlar, paylasim_etkin):
    # Gerçek akış: paylaşım eklenir, 009'daki tetikleyici kuyruğa davet ekler.
    # Davetli hastanın şifresi ve KVKK onayı yok; etkin paylaşımda davet
    # gitmeli (018'deki RLS politikası ve KVKK politikasının gönderici
    # rolüne uygulanmadığı burada sınanır).
    hekim_ekle(temiz, 9920)
    hasta_ekle(temiz, 9909)
    pid = paylasim_ekle(temiz, sorgu_ekle(temiz, 9920), 9909, 9920)
    eid = paylasim_kuyrugu(temiz, pid)

    if not paylasim_etkin:
        temiz.execute("UPDATE paylasim SET aktif_mi = FALSE WHERE paylasim_id = %s", (pid,))

    smtp = SahteSmtp()
    sonuc = g.bir_tur(ayarlar, smtp_fabrikasi=smtp)

    if paylasim_etkin:
        assert sonuc.gonderilen == 1
        assert kuyruk(temiz, eid)["durum"] == g.DURUM_GONDERILDI
        assert len(smtp.gonderilenler) == 1
        assert ozet_oku(temiz, 9909) is not None
    else:
        assert sonuc.iptal == 1
        assert kuyruk(temiz, eid) == IPTAL_0
        assert smtp.gonderilenler == []
        assert ozet_oku(temiz, 9909) is None  # anahtar hiç yazılmadı


# ---------------------------------------------------------------------------
# Güvenlik
# ---------------------------------------------------------------------------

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