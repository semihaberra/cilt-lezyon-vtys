# FR-66, DBR-105, DBR-106: Qdrant hata yakalama ve baglanti hatasinda yeniden deneme
import datetime
import functools
import logging

from qdrant_client.http.exceptions import ResponseHandlingException, UnexpectedResponse
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

log = logging.getLogger("qdrant_depo")

KAYNAK = "qdrant"          # HataKaydi.kaynak veritabani (DBR-15)

# Uygulama hata kodlari (DBR-105: Qdrant hatalari uygulama hata koduna cevrilir)
BAGLANTI = "QDRANT_BAGLANTI"
YETKI = "QDRANT_YETKI"
KOLEKSIYON_YOK = "QDRANT_KOLEKSIYON_YOK"
GECERSIZ_ISTEK = "QDRANT_GECERSIZ_ISTEK"
BEKLENMEYEN = "QDRANT_BEKLENMEYEN"


class DepoHatasi(Exception):
    """Uygulamaya gosterilecek anlasilir hata mesaji tasir; kod HataKaydi'na yazilir."""

    def __init__(self, mesaj, kod=BEKLENMEYEN, islem=None):
        super().__init__(mesaj)
        self.mesaj = mesaj
        self.kod = kod
        self.islem = islem


BAGLANTI_HATALARI = (ResponseHandlingException, ConnectionError, TimeoutError)

# HataKaydi'na yazma (Nehir'in PostgreSQL deposu hazir olunca baglanir).
#   kayit_yazicisini_ayarla(f): f(kayit) -> None cagrilir; kayit sozlugu:
#   zaman, kullanici_id, islem_adi, kaynak_veritabani, hata_kodu, mesaj
# Yazma basarisiz olsa da asil hata kullaniciya aynen iletilir.
_kayit_yazici = None
_kullanici_bul = lambda: None          # oturumdaki kullanici kimligi (yoksa None)


def kayit_yazicisini_ayarla(yazici, kullanici_bul=None):
    global _kayit_yazici, _kullanici_bul
    _kayit_yazici = yazici
    if kullanici_bul is not None:
        _kullanici_bul = kullanici_bul


def _kaydet(islem, kod, ayrinti):
    if _kayit_yazici is None:
        return
    try:
        _kayit_yazici({
            "zaman": datetime.datetime.now(datetime.timezone.utc),
            "kullanici_id": _kullanici_bul(),
            "islem_adi": islem,
            "kaynak_veritabani": KAYNAK,
            "hata_kodu": kod,
            "mesaj": str(ayrinti)[:500],   # guvenli aciklama; ham hata ayrintisi gelmez
        })
    except Exception as e:                      # kayit hatasi asil hatayi gizlemesin
        log.error("FR-66: HataKaydi'na yazilamadi (%s)", type(e).__name__)


def korumali(islev):
    yeniden = retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=1, max=8),
        retry=retry_if_exception_type(BAGLANTI_HATALARI),
        reraise=True,
    )(islev)
    islem = islev.__name__

    @functools.wraps(islev)
    def sarici(*args, **kwargs):
        try:
            return yeniden(*args, **kwargs)
        except BAGLANTI_HATALARI as e:
            log.error("FR-66: baglanti hatasi (3 deneme sonrasi), islem=%s, tur=%s",
                      islem, type(e).__name__)
            _kaydet(islem, BAGLANTI, "Qdrant baglantisi kurulamadi (3 deneme sonrasi)")
            raise DepoHatasi("Vektor veritabanina (Qdrant) baglanilamadi. "
                             "Birkac saniye sonra tekrar deneyin.",
                             BAGLANTI, islem) from None   # ham ayrinti izde de gorunmesin
        except UnexpectedResponse as e:
            if e.status_code in (401, 403):
                kod, mesaj = YETKI, "Qdrant erisim anahtari gecersiz."
            elif e.status_code == 404:
                kod, mesaj = KOLEKSIYON_YOK, "Koleksiyon bulunamadi."
            elif e.status_code in (400, 422):
                kod, mesaj = GECERSIZ_ISTEK, "Qdrant istegi gecersiz bulundu."
            else:
                kod = BEKLENMEYEN
                mesaj = f"Qdrant beklenmeyen yanit verdi (kod {e.status_code})."
            # Ham yanit govdesi ve ayrinti (anahtar, istek icerigi icerebilir) yazilmaz
            log.error("FR-66: Qdrant HTTP %s, kod=%s, islem=%s", e.status_code, kod, islem)
            _kaydet(islem, kod, f"{mesaj} (HTTP {e.status_code})")
            raise DepoHatasi(mesaj, kod, islem) from None

    return sarici
