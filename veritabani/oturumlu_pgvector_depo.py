from psycopg.rows import dict_row

from veritabani.oturum import (
    uygulama_dsn,
    oturum_dogrula,
    uygulama_baglantisi
)

from veritabani.pgvector_guvenli_depo import (
    GuvenliPgvectorDeposu
)


class OturumluPgvectorDeposu(GuvenliPgvectorDeposu):

    def __init__(
        self,
        kullanici_id,
        rol,
        *,
        dsn=None,
        **kwargs
    ):

        oturum_dogrula(kullanici_id, rol)

        super().__init__(
            dsn=uygulama_dsn(dsn),
            kullanici_id=kullanici_id,
            **kwargs
        )

        self.rol = rol

    def _baglan(self):

        return uygulama_baglantisi(
            self.kullanici_id,
            self.rol,
            dsn=self.dsn,
            row_factory=dict_row,
            vektor=True
        )

    def _arama_yetkisi(self):

        if self.rol not in ("hekim", "yonetici"):
            raise PermissionError(
                "Bu kullanicinin vaka arama yetkisi yok."
            )

    def ara(self, vektor, model, k, filtre):

        self._arama_yetkisi()

        return super().ara(
            vektor,
            model,
            k,
            filtre
        )

    def gruplu_ara(self, vektor, model, k, filtre):

        self._arama_yetkisi()

        return super().gruplu_ara(
            vektor,
            model,
            k,
            filtre
        )
