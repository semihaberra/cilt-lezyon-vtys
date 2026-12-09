
import time

from functools import wraps

from veritabani.pgvector_depo import PgvectorDeposu
from veritabani.hata_yonetimi import guvenli_calistir


def hata_korumasi(tekrar_guvenli=False):

    def dekorator(fonksiyon):

        @wraps(fonksiyon)
        def sarmalayici(self, *args, **kwargs):

            return guvenli_calistir(
                lambda: fonksiyon(
                    self,
                    *args,
                    **kwargs
                ),
                islem_adi=fonksiyon.__name__,
                kullanici_id=self.kullanici_id,
                hata_dsn=self.hata_dsn,
                tekrar_guvenli=tekrar_guvenli,
                bekle=self.bekle
            )

        return sarmalayici

    return dekorator


class GuvenliPgvectorDeposu(PgvectorDeposu):

    def __init__(
        self,
        *args,
        kullanici_id=None,
        hata_dsn=None,
        bekle=time.sleep,
        **kwargs
    ):

        super().__init__(
            *args,
            **kwargs
        )

        self.kullanici_id = kullanici_id
        self.hata_dsn = hata_dsn
        self.bekle = bekle

    @hata_korumasi(tekrar_guvenli=True)
    def ara(self, vektor, model, k, filtre):

        return super().ara(
            vektor,
            model,
            k,
            filtre
        )

    @hata_korumasi(tekrar_guvenli=True)
    def gruplu_ara(self, vektor, model, k, filtre):

        return super().gruplu_ara(
            vektor,
            model,
            k,
            filtre
        )

    @hata_korumasi(tekrar_guvenli=True)
    def say(self, kopyalar_dahil=False):

        return super().say(
            kopyalar_dahil
        )

    @hata_korumasi(tekrar_guvenli=True)
    def secenekler(self, kod_sutunu, ad_sutunu):

        return super().secenekler(
            kod_sutunu,
            ad_sutunu
        )

    @hata_korumasi(tekrar_guvenli=True)
    def vektor_oku(self, goruntu_id, model):

        return super().vektor_oku(
            goruntu_id,
            model
        )

    @hata_korumasi(tekrar_guvenli=True)
    def kaynak_goruntu_oku(self, goruntu_id, model):

        return super().kaynak_goruntu_oku(
            goruntu_id,
            model
        )

    @hata_korumasi(tekrar_guvenli=True)
    def kimlikler(self, model=None):

        return super().kimlikler(model)

    @hata_korumasi(tekrar_guvenli=True)
    def goruntu_kimlikleri(self):

        return super().goruntu_kimlikleri()

    @hata_korumasi(tekrar_guvenli=False)
    def toplu_yukle(self, kayitlar):

        return super().toplu_yukle(
            kayitlar
        )

    @hata_korumasi(tekrar_guvenli=False)
    def guncelle(
        self,
        goruntu_id,
        payload=None,
        vektorler=None
    ):

        return super().guncelle(
            goruntu_id,
            payload=payload,
            vektorler=vektorler
        )

    @hata_korumasi(tekrar_guvenli=False)
    def sil(self, goruntu_id, model=None):

        return super().sil(
            goruntu_id,
            model
        )

    def guvenli_islem(
        self,
        islem,
        islem_adi,
        tekrar_guvenli=False
    ):

        return guvenli_calistir(
            islem=islem,
            islem_adi=islem_adi,
            kullanici_id=self.kullanici_id,
            hata_dsn=self.hata_dsn,
            tekrar_guvenli=tekrar_guvenli,
            bekle=self.bekle
        )
