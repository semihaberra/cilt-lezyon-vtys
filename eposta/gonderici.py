"""
E-posta göndericisi (FR-58, FR-62, FR-63, NFR-28, NFR-31).

Kuyruktaki "bekliyor" kayıtlarını 012 ve 018'deki fonksiyonlarla alır, SMTP
(Gmail) üzerinden gönderir ve sonucu kaydeder. Veritabanına
eposta_gonderici rolüyle bağlanır; bu rolün yapabildiği her şey dört
fonksiyondan ibarettir, tablolara doğrudan erişimi yoktur:
    eposta_bekleyenleri_al, eposta_gonderim_denetle,
    davet_anahtari_kaydet, eposta_sonucu_kaydet

Çalıştırma (proje kök klasöründen):
    python -m eposta.gonderici              # bir tur: bekleyenleri bir kez dener
    python -m eposta.gonderici --surekli    # her 60 saniyede bir tur
    python -m eposta.gonderici --kuru       # yalnızca listeler, hiçbir şey değiştirmez

Ortam değişkenleri (.env):
    POSTGRES_GONDERICI_DSN   eposta_gonderici rolüyle bağlantı
    SMTP_KULLANICI           gönderen Gmail adresi
    SMTP_SIFRE               Gmail uygulama şifresi
    UYGULAMA_ADRESI          ör. https://lezyon.ornek.edu.tr
                             (http:// yalnızca localhost için kabul edilir)
    SMTP_SUNUCU, SMTP_PORT   isteğe bağlı (varsayılan smtp.gmail.com, 587)
    SMTP_YEREL               isteğe bağlı; 1 ise TLS ve oturum açma kullanılmaz
                             (yerel Mailpit için, sunum ve test). YALNIZCA
                             SMTP_SUNUCU localhost ya da 127.0.0.1 ise geçerlidir;
                             başka bir sunucuyla birlikte verilirse çalışmayı
                             reddeder. Bu modda SMTP_SIFRE gerekmez. Ayarsa ya
                             da 0 ise Gmail yolu değişmez (STARTTLS + giriş).
    POSTGRES_HATA_DSN        isteğe bağlı; hata_yonetimi.hata_kaydet kullanır

Gönderim koşulu (018):
    Her kayıt, gönderilmeden hemen önce ve gönderimle AYNI işlemde yeniden
    denetlenir. Hasta hesabı pasifleştirildiyse ya da e-postanın bağlı
    olduğu paylaşım geri alındıysa e-posta gönderilmez, kayıt "iptal"
    olur (deneme sayılmaz, hata kaydı yazılmaz). Denetim ile SMTP gönderimi
    arasındaki birkaç saniyelik pencere bilerek bırakılmıştır; gerekçesi
    018_eposta_gonderim_kosullari.sql dosyasının başındadır.

Hata türleri:
    Kalıcı hata (SMTP 5xx: adres reddedildi vb.) ya da geçersiz ileti:
        deneme sayısı artar; üçüncüde kayıt "hata" olur ve hata kaydı yazılır.
    Geçici hata (SMTP 4xx: sunucu meşgul, posta kutusu geçici olarak dolu):
        deneme SAYILMAZ; kayıt beklemede kalır, sonraki turda yeniden denenir.
    Sistemsel hata (yanlış şifre, sunucuya ulaşılamaması, bağlantı kopması):
        deneme SAYILMAZ, tur durur. Ayar düzeltilince kayıtlar kendiliğinden gider.

Davet anahtarı:
    Yeni anahtarın özeti ile e-postanın gönderimi AYNI veritabanı işlemindedir;
    işlem yalnızca SMTP sunucusu e-postayı kabul ederse onaylanır. Gönderim
    başarısız olursa işlem geri alınır ve hastanın önceki geçerli bağlantısı
    (varsa) bozulmaz. Ham anahtar yalnızca bellekte ve e-postada bulunur;
    veritabanına SHA-256 özeti gider.

Güvenlik:
    Bağlantının eposta_gonderici rolüyle kurulduğu denetlenir; başka bir rolle
    (örneğin süper kullanıcıyla) çalışmayı reddeder.
    Günlüklere ve hata kayıtlarına e-posta adresi, anahtar ya da veritabanı
    hata metni yazılmaz; yalnızca eposta_id, hata türü ve SQLSTATE kodu.

Gönderim "en az bir kez"dir: SMTP kabul ettikten sonra veritabanı işlemi
onaylanamazsa kayıt beklemede kalır ve sonraki turda yeni bir anahtarla
yeniden gönderilir (yalnızca son e-postadaki bağlantı geçerli olur).
"""

import argparse
import hashlib
import logging
import os
import secrets
import smtplib
import ssl
import time
from dataclasses import dataclass
from email.message import EmailMessage
from email.utils import formataddr, formatdate, make_msgid
from urllib.parse import urlsplit

import psycopg
from psycopg import errors
from psycopg.rows import dict_row
from dotenv import load_dotenv

from eposta.sablonlar import bildirim_iletisi, davet_iletisi
from veritabani.hata_yonetimi import hata_kaydet, hata_kodu_al, hata_mesaji_al


load_dotenv()

logger = logging.getLogger("eposta.gonderici")

GONDEREN_ADI = "Cilt Lezyonu Karar Destek Sistemi"
ISLEM_ADI = "eposta_gonderimi"
BEKLENEN_ROL = "eposta_gonderici"
YEREL_ADRESLER = {"localhost", "127.0.0.1", "::1"}
# SMTP_YEREL=1 yalnızca bu sunucu adlarıyla kabul edilir (TLS'siz, girişsiz
# bağlantı bu makinenin dışına asla gitmemeli).
YEREL_SMTP_SUNUCULARI = {"localhost", "127.0.0.1"}

# Bir turda en fazla bu kadar kayıt denenir; her kayıt bir turda en fazla
# bir kez denenir (başarısız olan sonraki turda yeniden denenir).
TUR_SINIRI = 50

# Aynı anda yalnızca bir gönderici çalışsın (PostgreSQL danışma kilidi)
GONDERICI_KILIT_ANAHTARI = 58_000_012

# Kuyruktaki durumlar (eposta_sonucu_kaydet ve eposta_gonderim_denetle)
DURUM_GONDERILDI = "gönderildi"
DURUM_HATA = "hata"
DURUM_IPTAL = "iptal"

# Veritabanına sonuç yazılmayan durumlar
SONUC_ATLANDI = "atlandi"
SONUC_GECICI = "gecici"


# ---------------------------------------------------------------------------
# Hatalar
# ---------------------------------------------------------------------------

class GondericiHatasi(Exception):
    """Göndericinin çalışmasına engel olan, kullanıcıya gösterilecek hata."""


class BaskaGondericiCalisiyor(GondericiHatasi):
    pass


class YanlisVeritabaniRolu(GondericiHatasi):
    pass


class SistemselSmtpHatasi(Exception):
    """Tek bir alıcıya değil, gönderimin tamamına engel olan hata
    (yanlış şifre, sunucuya ulaşılamaması, bağlantı kopması).
    Deneme sayısını artırmaz."""


# ---------------------------------------------------------------------------
# Ayarlar
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Ayarlar:
    dsn: str
    smtp_kullanici: str
    smtp_sifre: str
    smtp_sunucu: str
    smtp_port: int
    uygulama_adresi: str
    smtp_yerel: bool = False

    def __post_init__(self):
        # Ayarlar doğrudan oluşturulsa da (testler, başka kod) TLS'siz yol
        # uzak sunucuya açılamasın.
        if self.smtp_yerel and (
            self.smtp_sunucu.strip().lower() not in YEREL_SMTP_SUNUCULARI
        ):
            raise ValueError(
                "SMTP_YEREL=1 yalnızca SMTP_SUNUCU localhost ya da 127.0.0.1 "
                "iken kullanılabilir (TLS ve giriş kapalı olduğu için uzak "
                "sunucuda kullanılamaz)."
            )


def uygulama_adresini_denetle(adres: str) -> str:
    """Davet bağlantısı anahtarı taşıdığı için gerçek kullanımda HTTPS zorunlu;
    http:// yalnızca yerel geliştirmede (localhost) kabul edilir."""
    adres = adres.strip().rstrip("/")
    parca = urlsplit(adres)

    if not parca.hostname:
        raise ValueError(
            "UYGULAMA_ADRESI geçerli bir adres olmalı (ör. https://lezyon.ornek.edu.tr)."
        )
    if parca.scheme == "https":
        return adres
    if parca.scheme == "http" and parca.hostname in YEREL_ADRESLER:
        return adres

    raise ValueError(
        "UYGULAMA_ADRESI gerçek kullanımda https:// ile başlamalı; http:// "
        "yalnızca localhost için kabul edilir (bağlantı davet anahtarını taşır)."
    )


def yerel_modu_oku() -> bool:
    """SMTP_YEREL: ayarsız ya da 0 -> False, 1 -> True, başka değer hata."""
    deger = os.getenv("SMTP_YEREL", "").strip()
    if deger in ("", "0"):
        return False
    if deger == "1":
        return True
    raise SystemExit("HATA: SMTP_YEREL yalnızca 0 ya da 1 olabilir.")


def ayarlari_oku(smtp_gerekli: bool = True) -> Ayarlar:
    eksikler = []
    yerel = yerel_modu_oku()

    def oku(ad, varsayilan=None, zorunlu=True):
        deger = os.getenv(ad, varsayilan)
        if zorunlu and not deger:
            eksikler.append(ad)
        return (deger or "").strip()

    dsn = oku("POSTGRES_GONDERICI_DSN")
    kullanici = oku("SMTP_KULLANICI", zorunlu=smtp_gerekli)
    # Gmail uygulama şifresi 4'erli gruplar hâlinde gösterilir; boşluklar atılır
    # Yerel modda (Mailpit) giriş yapılmadığı için şifre istenmez
    sifre = oku(
        "SMTP_SIFRE", zorunlu=smtp_gerekli and not yerel
    ).replace(" ", "")
    sunucu = oku("SMTP_SUNUCU", "smtp.gmail.com")
    port_metni = oku("SMTP_PORT", "587")
    adres = oku("UYGULAMA_ADRESI", zorunlu=smtp_gerekli)

    if eksikler:
        raise SystemExit(
            "HATA: .env içinde eksik değişken(ler): " + ", ".join(eksikler)
        )

    if adres:
        try:
            adres = uygulama_adresini_denetle(adres)
        except ValueError as hata:
            raise SystemExit(f"HATA: {hata}") from None

    try:
        port = int(port_metni)
    except ValueError:
        raise SystemExit("HATA: SMTP_PORT bir sayı olmalı.") from None

    try:
        return Ayarlar(dsn, kullanici, sifre, sunucu, port, adres, yerel)
    except ValueError as hata:
        raise SystemExit(f"HATA: {hata}") from None


# ---------------------------------------------------------------------------
# SMTP
# ---------------------------------------------------------------------------

def smtp_kodlari(hata: Exception) -> list[int]:
    """SMTP yanıt kodlarını çıkarır (alıcı başına ya da tek kod)."""
    if isinstance(hata, smtplib.SMTPRecipientsRefused):
        return [kod for kod, _ in hata.recipients.values()]
    kod = getattr(hata, "smtp_code", None)
    return [kod] if isinstance(kod, int) else []


def gecici_mi(hata: Exception) -> bool:
    """SMTP'de 4xx kodları geçici, 5xx kodları kalıcı hatadır.
    Bütün kodlar 4xx ise hata geçicidir; kod yoksa kalıcı sayılır."""
    kodlar = smtp_kodlari(hata)
    return bool(kodlar) and all(400 <= kod < 500 for kod in kodlar)


class SmtpOturumu:
    """Bir tur boyunca tek SMTP bağlantısı; ilk iletide açılır."""

    def __init__(self, ayarlar: Ayarlar):
        self.ayarlar = ayarlar
        self._smtp = None

    def _ac(self):
        try:
            smtp = smtplib.SMTP(
                self.ayarlar.smtp_sunucu,
                self.ayarlar.smtp_port,
                timeout=20
            )
            if not self.ayarlar.smtp_yerel:
                # Sertifika doğrulamalı TLS
                smtp.starttls(context=ssl.create_default_context())
                smtp.login(self.ayarlar.smtp_kullanici, self.ayarlar.smtp_sifre)
            # Yerel mod (yalnızca localhost/127.0.0.1, bkz. Ayarlar): Mailpit
            # TLS ve giriş istemez.
        except OSError as hata:
            # smtplib.SMTPException de OSError'dan türer
            raise SistemselSmtpHatasi(type(hata).__name__) from hata
        self._smtp = smtp

    def gonder(self, ileti: EmailMessage):
        if self._smtp is None:
            self._ac()

        try:
            reddedilenler = self._smtp.send_message(ileti)
        except (smtplib.SMTPRecipientsRefused, smtplib.SMTPDataError):
            # Alıcıya ya da iletiye özgü; geçici/kalıcı ayrımı koda göre yapılır
            raise
        except OSError as hata:
            # Bağlantı koptu, gönderen reddedildi vb.: sistemsel
            self._smtp = None
            raise SistemselSmtpHatasi(type(hata).__name__) from hata

        if reddedilenler:
            raise smtplib.SMTPRecipientsRefused(reddedilenler)

    def kapat(self):
        if self._smtp is not None:
            try:
                self._smtp.quit()
            except OSError:
                pass
            self._smtp = None

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.kapat()


def ileti_olustur(
    ayarlar: Ayarlar,
    alici_eposta: str,
    konu: str,
    govde: str
) -> EmailMessage:
    # Varsayılan politika başlıklarda satır sonuna izin vermez
    # (başlık enjeksiyonuna karşı); geçersiz adres ValueError verir.
    ileti = EmailMessage()
    ileti["From"] = formataddr((GONDEREN_ADI, ayarlar.smtp_kullanici))
    ileti["To"] = alici_eposta
    ileti["Subject"] = konu
    ileti["Date"] = formatdate(localtime=True)
    ileti["Message-ID"] = make_msgid(
        domain=ayarlar.smtp_kullanici.split("@")[-1]
    )
    ileti.set_content(govde)
    return ileti


# ---------------------------------------------------------------------------
# Davet anahtarı
# ---------------------------------------------------------------------------

def davet_anahtari_uret() -> tuple[str, str]:
    """(ham anahtar, SHA-256 özeti) döndürür.

    Özet, 012'deki davet_kabul'ün hesapladığıyla aynı olmalı:
    encode(sha256(convert_to(anahtar, 'UTF8')), 'hex')
    """
    anahtar = secrets.token_urlsafe(32)
    ozet = hashlib.sha256(anahtar.encode("utf-8")).hexdigest()
    return anahtar, ozet


def adresi_maskele(eposta: str) -> str:
    ad, _, alan = (eposta or "").partition("@")
    return f"{ad[:1]}***@{alan}" if alan else "***"


# ---------------------------------------------------------------------------
# Veritabanı
# ---------------------------------------------------------------------------

def rol_denetle(con: psycopg.Connection):
    """Bağlantının eposta_gonderici rolüyle kurulduğunu doğrular.
    .env'e yanlışlıkla yönetici DSN'i yazılırsa gönderici süper kullanıcı
    yetkisiyle çalışmasın."""
    satir = con.execute("""
        SELECT current_user::text AS rol, r.rolsuper AS super
        FROM pg_roles AS r
        WHERE r.rolname = current_user
    """).fetchone()

    if satir is None or satir["rol"] != BEKLENEN_ROL or satir["super"]:
        rol = satir["rol"] if satir else "?"
        raise YanlisVeritabaniRolu(
            f"Gönderici yalnızca '{BEKLENEN_ROL}' rolüyle çalışır; "
            f"POSTGRES_GONDERICI_DSN '{rol}' rolüyle bağlanıyor."
        )


def baglan(ayarlar: Ayarlar) -> psycopg.Connection:
    con = psycopg.connect(ayarlar.dsn, autocommit=True, row_factory=dict_row)
    try:
        rol_denetle(con)
    except BaseException:
        con.close()
        raise
    return con


def kilit_al(con: psycopg.Connection):
    alindi = con.execute(
        "SELECT pg_try_advisory_lock(%s::bigint) AS alindi",
        (GONDERICI_KILIT_ANAHTARI,)
    ).fetchone()["alindi"]

    if not alindi:
        raise BaskaGondericiCalisiyor(
            "Başka bir e-posta göndericisi zaten çalışıyor."
        )


def bekleyenleri_al(con: psycopg.Connection, sinir: int) -> list[dict]:
    # Ayrı işlem: tür düzeltmesi kalıcı olur, satır kilitleri hemen bırakılır.
    # Aynı anda tek gönderici olduğunu danışma kilidi güvence altına alır.
    with con.transaction():
        return con.execute(
            "SELECT * FROM public.eposta_bekleyenleri_al(%s)",
            (sinir,)
        ).fetchall()


def gonderime_uygun_mu(con: psycopg.Connection, eposta_id: int) -> bool:
    """018: hasta etkin ve paylaşım geri alınmamışsa TRUE. Değilse kayıt
    veritabanında "iptal" yapılır ve FALSE döner. Açık bir işlem içinde
    çağrılmalıdır (kuyruk satırı kilitlenir)."""
    return con.execute(
        "SELECT public.eposta_gonderim_denetle(%s) AS uygun",
        (eposta_id,)
    ).fetchone()["uygun"]


# ---------------------------------------------------------------------------
# Kuyruk işleme
# ---------------------------------------------------------------------------

@dataclass
class TurSonucu:
    gonderilen: int = 0
    yeniden_denenecek: int = 0
    hataya_dusen: int = 0
    gecici: int = 0
    atlanan: int = 0
    iptal: int = 0
    sistemsel_hata: str | None = None

    def ozet(self) -> str:
        metin = (
            f"gönderilen={self.gonderilen}, "
            f"yeniden denenecek={self.yeniden_denenecek}, "
            f"hataya düşen={self.hataya_dusen}, "
            f"geçici hata={self.gecici}, "
            f"atlanan={self.atlanan}, "
            f"iptal={self.iptal}"
        )
        if self.sistemsel_hata:
            metin += f", SİSTEMSEL HATA={self.sistemsel_hata}"
        return metin


def tek_kaydi_isle(
    con: psycopg.Connection,
    ayarlar: Ayarlar,
    smtp,
    kayit: dict
) -> str:
    """Kaydın yeni durumunu (gönderildi / bekliyor / hata / iptal) ya da
    SONUC_GECICI, SONUC_ATLANDI döndürür. Sistemsel SMTP hatasında
    SistemselSmtpHatasi yükseltir."""

    eposta_id = kayit["eposta_id"]
    hata = None

    try:
        # Denetim, (davette) anahtarın yazılması ve gönderim tek işlemde:
        #  - denetim uygun değilse iptal bu işlemle kalıcı olur, e-posta gitmez;
        #  - SMTP hata verirse işlem geri alınır, hastanın önceki bağlantısı
        #    bozulmaz.
        with con.transaction():
            if not gonderime_uygun_mu(con, eposta_id):
                logger.info(
                    "eposta_id=%s iptal edildi: hasta hesabı pasif ya da "
                    "paylaşım geri alınmış",
                    eposta_id
                )
                return DURUM_IPTAL

            if kayit["tur"] == "davet":
                anahtar, ozet = davet_anahtari_uret()
                son_tarih = con.execute(
                    "SELECT public.davet_anahtari_kaydet(%s, %s) AS son_tarih",
                    (eposta_id, ozet)
                ).fetchone()["son_tarih"]

                konu, govde = davet_iletisi(
                    kayit["alici_ad_soyad"],
                    f"{ayarlar.uygulama_adresi}/?davet={anahtar}",
                    son_tarih
                )
            else:
                konu, govde = bildirim_iletisi(
                    kayit["alici_ad_soyad"],
                    ayarlar.uygulama_adresi
                )

            smtp.gonder(
                ileti_olustur(ayarlar, kayit["alici_eposta"], konu, govde)
            )

    except errors.InvalidParameterValue:
        # Hasta bu arada şifresini belirledi; kayıt beklemede kalır ve
        # sonraki turda bildirim olarak gönderilir.
        logger.info("eposta_id=%s atlandı: artık davet değil", eposta_id)
        return SONUC_ATLANDI
    except SistemselSmtpHatasi:
        raise
    except (smtplib.SMTPException, ValueError) as yakalanan:
        hata = yakalanan

    if hata is not None and gecici_mi(hata):
        logger.warning(
            "eposta_id=%s geçici SMTP hatası (%s, kod %s); deneme sayılmadı",
            eposta_id, type(hata).__name__, smtp_kodlari(hata)
        )
        return SONUC_GECICI

    hata_turu = type(hata).__name__ if hata is not None else None

    with con.transaction():
        durum = con.execute(
            "SELECT public.eposta_sonucu_kaydet(%s, %s) AS durum",
            (eposta_id, hata is None)
        ).fetchone()["durum"]

    if hata is None:
        logger.info("eposta_id=%s gönderildi (%s)", eposta_id, kayit["tur"])
    else:
        logger.warning(
            "eposta_id=%s gönderilemedi (%s, kod %s), yeni durum: %s",
            eposta_id, hata_turu, smtp_kodlari(hata), durum
        )

    if durum == DURUM_HATA:
        # Ayrı bağlantıyla yazılır (hata_yonetimi); e-posta adresi yazılmaz.
        hata_kaydet(
            islem_adi=ISLEM_ADI,
            hata_kodu=hata_turu[:30],
            mesaj=(
                f"eposta_id={eposta_id}: e-posta 3 denemede "
                f"gonderilemedi ({hata_turu})."
            ),
            kullanici_id=None,
            kaynak_veritabani="postgresql"
        )

    return durum


def bir_tur(ayarlar: Ayarlar, smtp_fabrikasi=SmtpOturumu) -> TurSonucu:
    """Bekleyen kayıtları bir kez dener. smtp_fabrikasi testlerde sahte
    SMTP vermek için değiştirilebilir."""
    sonuc = TurSonucu()

    with baglan(ayarlar) as con:
        kilit_al(con)

        kayitlar = bekleyenleri_al(con, TUR_SINIRI)
        if not kayitlar:
            return sonuc

        with smtp_fabrikasi(ayarlar) as smtp:
            for kayit in kayitlar:
                try:
                    durum = tek_kaydi_isle(con, ayarlar, smtp, kayit)
                except SistemselSmtpHatasi as hata:
                    sonuc.sistemsel_hata = str(hata)
                    break

                if durum == SONUC_ATLANDI:
                    sonuc.atlanan += 1
                elif durum == SONUC_GECICI:
                    sonuc.gecici += 1
                elif durum == DURUM_IPTAL:
                    sonuc.iptal += 1
                elif durum == DURUM_GONDERILDI:
                    sonuc.gonderilen += 1
                elif durum == DURUM_HATA:
                    sonuc.hataya_dusen += 1
                else:
                    sonuc.yeniden_denenecek += 1

    return sonuc


# ---------------------------------------------------------------------------
# Hata bildirimi
# ---------------------------------------------------------------------------

def sistemsel_hatayi_kaydet(hata_adi: str):
    logger.error(
        "Sistemsel SMTP hatası (%s): tur durduruldu, deneme sayıları "
        "artırılmadı. SMTP_KULLANICI / SMTP_SIFRE ve ağ bağlantısını "
        "kontrol edin.",
        hata_adi
    )
    hata_kaydet(
        islem_adi=ISLEM_ADI,
        hata_kodu=hata_adi[:30],
        mesaj=(
            "SMTP baglantisi veya kimlik dogrulamasi basarisiz; "
            "tur durduruldu, deneme sayilari artirilmadi."
        ),
        kullanici_id=None,
        kaynak_veritabani="postgresql"
    )


def veritabani_hatasini_kaydet(hata: psycopg.Error) -> str:
    """Hata metni veri içerebileceği için yazılmaz; yalnızca SQLSTATE ve
    hata_yonetimi'nin genel Türkçe mesajı."""
    kod = hata_kodu_al(hata)
    mesaj = hata_mesaji_al(hata)
    logger.error("Veritabanı hatası (kod %s): %s", kod, mesaj)
    hata_kaydet(
        islem_adi=ISLEM_ADI,
        hata_kodu=kod[:30],
        mesaj=mesaj,
        kullanici_id=None,
        kaynak_veritabani="postgresql"
    )
    return kod


# ---------------------------------------------------------------------------
# Kuru çalıştırma
# ---------------------------------------------------------------------------

def kuru_calistir(ayarlar: Ayarlar):
    """Bekleyenleri listeler. Gönderim koşulu (018) burada denetlenmez;
    listede, gönderim sırasında iptal edilecek kayıtlar da görünebilir."""
    with baglan(ayarlar) as con:
        # force_rollback: tür düzeltmesi ve kilitler geri alınır,
        # veritabanında hiçbir şey değişmez.
        with con.transaction(force_rollback=True):
            kayitlar = con.execute(
                "SELECT * FROM public.eposta_bekleyenleri_al(%s)",
                (100,)
            ).fetchall()

    if not kayitlar:
        print("Bekleyen e-posta yok.")
        return

    print(f"Bekleyen e-posta: {len(kayitlar)} (en fazla 100 gösterilir)")
    for k in kayitlar:
        print(
            f"  eposta_id={k['eposta_id']}  tur={k['tur']}  "
            f"deneme={k['deneme_sayisi']}  alici={adresi_maskele(k['alici_eposta'])}"
        )


# ---------------------------------------------------------------------------
# Giriş noktası
# ---------------------------------------------------------------------------

def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="E-posta kuyruğu göndericisi")
    parser.add_argument(
        "--surekli", action="store_true",
        help="Durdurulana kadar belirli aralıklarla çalış"
    )
    parser.add_argument(
        "--aralik", type=int, default=60,
        help="Sürekli modda turlar arası saniye (en az 10)"
    )
    parser.add_argument(
        "--kuru", action="store_true",
        help="Yalnızca bekleyenleri listele; hiçbir şey gönderme ya da değiştirme"
    )
    args = parser.parse_args(argv)

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s"
    )

    ayarlar = ayarlari_oku(smtp_gerekli=not args.kuru)
    if ayarlar.smtp_yerel:
        logger.info(
            "Yerel SMTP modu (SMTP_YEREL=1): %s:%s, TLS ve giriş kullanılmıyor",
            ayarlar.smtp_sunucu, ayarlar.smtp_port
        )

    if not args.surekli:
        try:
            if args.kuru:
                kuru_calistir(ayarlar)
                return 0
            sonuc = bir_tur(ayarlar)
        except GondericiHatasi as hata:
            print(f"HATA: {hata}")
            return 1
        except psycopg.Error as hata:
            kod = veritabani_hatasini_kaydet(hata)
            print(f"HATA: Veritabanı işlemi tamamlanamadı (kod {kod}). Ayrıntı için günlüğe bakın.")
            return 1

        if sonuc.sistemsel_hata:
            sistemsel_hatayi_kaydet(sonuc.sistemsel_hata)
        print("Tur tamamlandı:", sonuc.ozet())
        return 1 if sonuc.sistemsel_hata else 0

    aralik = max(10, args.aralik)
    son_hata = None
    logger.info("Sürekli mod: her %s saniyede bir tur (Ctrl+C ile durdurun)", aralik)

    try:
        while True:
            yeni_hata = None
            try:
                sonuc = bir_tur(ayarlar)
            except YanlisVeritabaniRolu as hata:
                # Ayar hatası; düzeltilmeden çalışmaya devam etmenin anlamı yok
                print(f"HATA: {hata}")
                return 1
            except BaskaGondericiCalisiyor:
                logger.info("Başka bir gönderici çalışıyor; bu tur atlandı.")
            except psycopg.Error as hata:
                yeni_hata = f"vt:{hata_kodu_al(hata)}"
                # Aynı hata her turda hata kaydını doldurmasın
                if yeni_hata != son_hata:
                    veritabani_hatasini_kaydet(hata)
            else:
                if sonuc.sistemsel_hata:
                    yeni_hata = f"smtp:{sonuc.sistemsel_hata}"
                    if yeni_hata != son_hata:
                        sistemsel_hatayi_kaydet(sonuc.sistemsel_hata)

                if (sonuc.gonderilen or sonuc.yeniden_denenecek
                        or sonuc.hataya_dusen or sonuc.gecici or sonuc.iptal):
                    logger.info("Tur: %s", sonuc.ozet())

            son_hata = yeni_hata
            time.sleep(aralik)
    except KeyboardInterrupt:
        logger.info("Gönderici durduruldu.")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())