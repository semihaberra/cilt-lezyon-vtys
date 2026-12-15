"""
E-posta göndericisi (FR-58, FR-63, NFR-28, NFR-31).

Kuyruktaki "bekliyor" kayıtlarını 012'deki fonksiyonlarla alır, SMTP
(Gmail) üzerinden gönderir ve sonucu kaydeder. Veritabanına
eposta_gonderici rolüyle bağlanır; bu rolün yapabildiği her şey üç
fonksiyondan ibarettir, tablolara doğrudan erişimi yoktur:
    eposta_bekleyenleri_al, davet_anahtari_kaydet, eposta_sonucu_kaydet

Çalıştırma (proje kök klasöründen):
    python -m eposta.gonderici              # bir tur: bekleyenleri bir kez dener
    python -m eposta.gonderici --surekli    # her 60 saniyede bir tur
    python -m eposta.gonderici --kuru       # yalnızca listeler, hiçbir şey değiştirmez

Ortam değişkenleri (.env):
    POSTGRES_GONDERICI_DSN   eposta_gonderici rolüyle bağlantı
    SMTP_KULLANICI           gönderen Gmail adresi
    SMTP_SIFRE               Gmail uygulama şifresi
    UYGULAMA_ADRESI          ör. http://localhost:8501
    SMTP_SUNUCU, SMTP_PORT   isteğe bağlı (varsayılan smtp.gmail.com, 587)
    POSTGRES_HATA_DSN        isteğe bağlı; hata_yonetimi.hata_kaydet kullanır

Hata türleri:
    Alıcıya özgü hata (adres reddedildi vb.): deneme sayısı artar; üçüncüde
        kayıt "hata" olur ve hata kaydı yazılır.
    Sistemsel hata (yanlış şifre, sunucuya ulaşılamaması): deneme sayısı
        ARTMAZ, tur durur. Ayar düzeltilince kayıtlar kendiliğinden gider.

Gizlilik:
    Ham davet anahtarı yalnızca bellekte ve e-postada bulunur; veritabanına
    SHA-256 özeti gider. Günlüklere ve hata kayıtlarına e-posta adresi ya da
    anahtar yazılmaz, yalnızca eposta_id yazılır.

Gönderim "en az bir kez"dir: SMTP kabul ettikten sonra sonuç yazılamazsa
kayıt beklemede kalır ve sonraki turda yeniden gönderilir.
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

import psycopg
from psycopg import errors
from psycopg.rows import dict_row
from dotenv import load_dotenv

from eposta.sablonlar import bildirim_iletisi, davet_iletisi
from veritabani.hata_yonetimi import hata_kaydet


load_dotenv()

logger = logging.getLogger("eposta.gonderici")

GONDEREN_ADI = "Cilt Lezyonu Karar Destek Sistemi"
ISLEM_ADI = "eposta_gonderimi"

# Bir turda en fazla bu kadar kayıt denenir; her kayıt bir turda en fazla
# bir kez denenir (başarısız olan sonraki turda yeniden denenir).
TUR_SINIRI = 50

# Aynı anda yalnızca bir gönderici çalışsın (PostgreSQL danışma kilidi)
GONDERICI_KILIT_ANAHTARI = 58_000_012

DURUM_GONDERILDI = "gönderildi"
DURUM_HATA = "hata"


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


def ayarlari_oku(smtp_gerekli: bool = True) -> Ayarlar:
    eksikler = []

    def oku(ad, varsayilan=None, zorunlu=True):
        deger = os.getenv(ad, varsayilan)
        if zorunlu and not deger:
            eksikler.append(ad)
        return (deger or "").strip()

    dsn = oku("POSTGRES_GONDERICI_DSN")
    kullanici = oku("SMTP_KULLANICI", zorunlu=smtp_gerekli)
    # Gmail uygulama şifresi 4'erli gruplar hâlinde gösterilir; boşluklar atılır
    sifre = oku("SMTP_SIFRE", zorunlu=smtp_gerekli).replace(" ", "")
    sunucu = oku("SMTP_SUNUCU", "smtp.gmail.com")
    port_metni = oku("SMTP_PORT", "587")
    adres = oku("UYGULAMA_ADRESI", zorunlu=smtp_gerekli).rstrip("/")

    if eksikler:
        raise SystemExit(
            "HATA: .env içinde eksik değişken(ler): " + ", ".join(eksikler)
        )

    if adres and not adres.startswith(("http://", "https://")):
        raise SystemExit(
            "HATA: UYGULAMA_ADRESI http:// veya https:// ile başlamalı."
        )

    try:
        port = int(port_metni)
    except ValueError:
        raise SystemExit("HATA: SMTP_PORT bir sayı olmalı.") from None

    return Ayarlar(dsn, kullanici, sifre, sunucu, port, adres)


# ---------------------------------------------------------------------------
# SMTP
# ---------------------------------------------------------------------------

class SistemselSmtpHatasi(Exception):
    """Tek bir alıcıya değil, gönderimin tamamına engel olan hata
    (yanlış şifre, sunucuya ulaşılamaması, bağlantı kopması).
    Deneme sayısını artırmaz."""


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
            smtp.starttls(context=ssl.create_default_context())
            smtp.login(self.ayarlar.smtp_kullanici, self.ayarlar.smtp_sifre)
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
            # Alıcıya özgü: deneme olarak sayılır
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
# Kuyruk işleme
# ---------------------------------------------------------------------------

@dataclass
class TurSonucu:
    gonderilen: int = 0
    yeniden_denenecek: int = 0
    hataya_dusen: int = 0
    atlanan: int = 0
    sistemsel_hata: str | None = None

    def ozet(self) -> str:
        metin = (
            f"gönderilen={self.gonderilen}, "
            f"yeniden denenecek={self.yeniden_denenecek}, "
            f"hataya düşen={self.hataya_dusen}, "
            f"atlanan={self.atlanan}"
        )
        if self.sistemsel_hata:
            metin += f", SİSTEMSEL HATA={self.sistemsel_hata}"
        return metin


def kilit_al(con: psycopg.Connection):
    alindi = con.execute(
        "SELECT pg_try_advisory_lock(%s::bigint) AS alindi",
        (GONDERICI_KILIT_ANAHTARI,)
    ).fetchone()["alindi"]

    if not alindi:
        raise SystemExit(
            "HATA: Başka bir e-posta göndericisi zaten çalışıyor."
        )


def bekleyenleri_al(con: psycopg.Connection, sinir: int) -> list[dict]:
    # Ayrı işlem: tür düzeltmesi kalıcı olur, satır kilitleri hemen bırakılır.
    # Aynı anda tek gönderici olduğunu danışma kilidi güvence altına alır.
    with con.transaction():
        return con.execute(
            "SELECT * FROM public.eposta_bekleyenleri_al(%s)",
            (sinir,)
        ).fetchall()


def tek_kaydi_isle(
    con: psycopg.Connection,
    ayarlar: Ayarlar,
    smtp: SmtpOturumu,
    kayit: dict
) -> str | None:
    """Kaydın yeni durumunu döndürür; kayıt atlandıysa None.
    Sistemsel SMTP hatasında SistemselSmtpHatasi yükseltir."""

    eposta_id = kayit["eposta_id"]

    if kayit["tur"] == "davet":
        anahtar, ozet = davet_anahtari_uret()
        try:
            # Önce özet kaydedilir, sonra e-posta gider: tersi olsaydı
            # özet yazılamadığında hastanın elinde çalışmayan bir bağlantı kalırdı.
            with con.transaction():
                son_tarih = con.execute(
                    "SELECT public.davet_anahtari_kaydet(%s, %s) AS son_tarih",
                    (eposta_id, ozet)
                ).fetchone()["son_tarih"]
        except errors.InvalidParameterValue:
            # Hasta bu arada şifresini belirledi; kayıt beklemede kalır ve
            # sonraki turda bildirim olarak gönderilir.
            logger.info("eposta_id=%s atlandı: artık davet değil", eposta_id)
            return None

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

    hata_turu = None
    try:
        ileti = ileti_olustur(ayarlar, kayit["alici_eposta"], konu, govde)
        smtp.gonder(ileti)
    except SistemselSmtpHatasi:
        raise
    except (smtplib.SMTPException, ValueError) as hata:
        hata_turu = type(hata).__name__

    with con.transaction():
        durum = con.execute(
            "SELECT public.eposta_sonucu_kaydet(%s, %s) AS durum",
            (eposta_id, hata_turu is None)
        ).fetchone()["durum"]

    if hata_turu is None:
        logger.info("eposta_id=%s gönderildi (%s)", eposta_id, kayit["tur"])
    else:
        logger.warning(
            "eposta_id=%s gönderilemedi (%s), yeni durum: %s",
            eposta_id, hata_turu, durum
        )

    if durum == DURUM_HATA:
        # Ayrı bağlantıyla yazılır (Nehir'in hata_yonetimi modülü);
        # e-posta adresi yazılmaz.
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


def bir_tur(ayarlar: Ayarlar) -> TurSonucu:
    sonuc = TurSonucu()

    with psycopg.connect(
        ayarlar.dsn,
        autocommit=True,
        row_factory=dict_row
    ) as con:
        kilit_al(con)

        kayitlar = bekleyenleri_al(con, TUR_SINIRI)
        if not kayitlar:
            return sonuc

        with SmtpOturumu(ayarlar) as smtp:
            for kayit in kayitlar:
                try:
                    durum = tek_kaydi_isle(con, ayarlar, smtp, kayit)
                except SistemselSmtpHatasi as hata:
                    sonuc.sistemsel_hata = str(hata)
                    break

                if durum is None:
                    sonuc.atlanan += 1
                elif durum == DURUM_GONDERILDI:
                    sonuc.gonderilen += 1
                elif durum == DURUM_HATA:
                    sonuc.hataya_dusen += 1
                else:
                    sonuc.yeniden_denenecek += 1

    return sonuc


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


# ---------------------------------------------------------------------------
# Kuru çalıştırma
# ---------------------------------------------------------------------------

def kuru_calistir(ayarlar: Ayarlar):
    with psycopg.connect(
        ayarlar.dsn,
        autocommit=True,
        row_factory=dict_row
    ) as con:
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

    if args.kuru:
        kuru_calistir(ayarlar)
        return 0

    if not args.surekli:
        sonuc = bir_tur(ayarlar)
        if sonuc.sistemsel_hata:
            sistemsel_hatayi_kaydet(sonuc.sistemsel_hata)
        print("Tur tamamlandı:", sonuc.ozet())
        return 1 if sonuc.sistemsel_hata else 0

    aralik = max(10, args.aralik)
    son_sistemsel_hata = None
    logger.info("Sürekli mod: her %s saniyede bir tur (Ctrl+C ile durdurun)", aralik)

    try:
        while True:
            try:
                sonuc = bir_tur(ayarlar)
            except psycopg.OperationalError as hata:
                logger.error(
                    "Veritabanına bağlanılamadı (%s); sonraki turda yeniden denenecek.",
                    type(hata).__name__
                )
            else:
                # Aynı sistemsel hata her turda hata kaydını doldurmasın:
                # yalnızca ilk ortaya çıktığında ya da değiştiğinde yazılır.
                if sonuc.sistemsel_hata and sonuc.sistemsel_hata != son_sistemsel_hata:
                    sistemsel_hatayi_kaydet(sonuc.sistemsel_hata)
                son_sistemsel_hata = sonuc.sistemsel_hata

                if sonuc.gonderilen or sonuc.yeniden_denenecek or sonuc.hataya_dusen:
                    logger.info("Tur: %s", sonuc.ozet())

            time.sleep(aralik)
    except KeyboardInterrupt:
        logger.info("Gönderici durduruldu.")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())