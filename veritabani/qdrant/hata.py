# FR-66, DBR-105, DBR-106: Qdrant hata yakalama ve baglanti hatasinda yeniden deneme
import functools
import logging

from qdrant_client.http.exceptions import ResponseHandlingException, UnexpectedResponse
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

log = logging.getLogger("qdrant_depo")


class DepoHatasi(Exception):
    """Uygulamaya gosterilecek anlasilir hata mesaji tasir."""


BAGLANTI_HATALARI = (ResponseHandlingException, ConnectionError, TimeoutError)


def korumali(islev):
    yeniden = retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=1, max=8),
        retry=retry_if_exception_type(BAGLANTI_HATALARI),
        reraise=True,
    )(islev)

    @functools.wraps(islev)
    def sarici(*args, **kwargs):
        try:
            return yeniden(*args, **kwargs)
        except BAGLANTI_HATALARI as e:
            log.error("FR-66: baglanti hatasi (3 deneme sonrasi): %s", e)
            raise DepoHatasi("Vektor veritabanina (Qdrant) baglanilamadi. "
                             "Birkac saniye sonra tekrar deneyin.") from e
        except UnexpectedResponse as e:
            log.error("FR-66: Qdrant HTTP %s: %s", e.status_code, e)
            if e.status_code in (401, 403):
                raise DepoHatasi("Qdrant erisim anahtari gecersiz.") from e
            if e.status_code == 404:
                raise DepoHatasi("Koleksiyon bulunamadi.") from e
            raise DepoHatasi(
                f"Qdrant beklenmeyen yanit verdi (kod {e.status_code}).") from e

    return sarici