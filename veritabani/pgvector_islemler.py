
import numpy as np


class PgvectorIslemleri:

    @staticmethod
    def _numpy_vektor(vektor):

        if hasattr(vektor, "to_numpy"):
            vektor = vektor.to_numpy()

        return np.asarray(
            vektor,
            dtype=np.float32
        )

    @staticmethod
    def _model_bilgisi(cursor, model):

        cursor.execute("""
            SELECT
                model_id,
                vektor_boyutu
            FROM model
            WHERE LOWER(ad) = LOWER(%s)
        """, (model,))

        satirlar = cursor.fetchall()

        if len(satirlar) != 1:
            raise ValueError(
                f"Model bulunamadi veya belirsiz: {model}"
            )

        return satirlar[0]

    @staticmethod
    def _vektor_dogrula(vektor, boyut):

        v = PgvectorIslemleri._numpy_vektor(
            vektor
        )

        if v.shape != (boyut,):
            raise ValueError(
                f"Vektor {boyut} boyutlu olmali."
            )

        if not np.isfinite(v).all():
            raise ValueError(
                "Vektor gecersiz sayilar iceriyor."
            )

        norm = np.linalg.norm(v)

        if not np.isfinite(norm) or norm == 0:
            raise ValueError(
                "Gecersiz vektor uzunlugu."
            )

        if not np.isclose(
            norm,
            1.0,
            atol=1e-3
        ):
            raise ValueError(
                "Vektor normalize olmalidir."
            )

        return v

    def vektor_oku(
        self,
        goruntu_id: str,
        model: str
    ) -> np.ndarray | None:

        with self._baglan() as con:

            with con.cursor() as cursor:

                bilgi = self._model_bilgisi(
                    cursor,
                    model
                )

                cursor.execute("""
                    SELECT vektor
                    FROM goruntu_vektoru
                    WHERE goruntu_id = %s
                      AND model_id = %s
                """, (
                    goruntu_id,
                    bilgi["model_id"]
                ))

                satir = cursor.fetchone()

                if satir is None:
                    return None

                return self._numpy_vektor(
                    satir["vektor"]
                )

    def kaynak_goruntu_oku(
        self,
        goruntu_id: str,
        model: str
    ) -> dict | None:

        with self._baglan() as con:

            with con.cursor() as cursor:

                bilgi = self._model_bilgisi(
                    cursor,
                    model
                )

                cursor.execute("""
                    SELECT
                        g.goruntu_id,
                        g.dosya_yolu,
                        g.kopya_mi,
                        l.lezyon_id,
                        l.hasta_id,
                        v.vektor

                    FROM goruntu_vektoru v

                    JOIN goruntu g
                        ON v.goruntu_id = g.goruntu_id

                    JOIN lezyon l
                        ON g.lezyon_id = l.lezyon_id

                    WHERE g.goruntu_id = %s
                      AND v.model_id = %s
                """, (
                    goruntu_id,
                    bilgi["model_id"]
                ))

                satir = cursor.fetchone()

                if satir is None:
                    return None

                satir["vektor"] = self._numpy_vektor(
                    satir["vektor"]
                )

                return satir

    def guncelle(
        self,
        goruntu_id: str,
        payload: dict | None = None,
        vektorler: dict | None = None
    ) -> bool:

        if payload:
            raise ValueError(
                "Iliskisel ust veri bu metotla degistirilemez."
            )

        if not isinstance(vektorler, dict) or not vektorler:
            raise ValueError(
                "Guncellenecek vektorler gerekli."
            )

        with self._baglan() as con:

            with con.cursor() as cursor:

                cursor.execute("""
                    SELECT goruntu_id
                    FROM goruntu
                    WHERE goruntu_id = %s
                    FOR KEY SHARE
                """, (goruntu_id,))

                if cursor.fetchone() is None:
                    return False

                kayitlar = {}

                for model, vektor in vektorler.items():

                    if not isinstance(model, str):
                        raise ValueError(
                            "Gecersiz model adi."
                        )

                    bilgi = self._model_bilgisi(
                        cursor,
                        model
                    )

                    model_id = bilgi["model_id"]

                    if model_id in kayitlar:
                        raise ValueError(
                            "Ayni model birden fazla kez verildi."
                        )

                    v = self._vektor_dogrula(
                        vektor,
                        bilgi["vektor_boyutu"]
                    )

                    kayitlar[model_id] = v

                for model_id, v in sorted(
                    kayitlar.items()
                ):

                    cursor.execute("""
                        INSERT INTO goruntu_vektoru (
                            goruntu_id,
                            model_id,
                            vektor
                        )
                        VALUES (%s, %s, %s)

                        ON CONFLICT (
                            goruntu_id,
                            model_id
                        )

                        DO UPDATE SET
                            vektor = EXCLUDED.vektor,
                            olusturma = CURRENT_TIMESTAMP
                    """, (
                        goruntu_id,
                        model_id,
                        v
                    ))

                return True

    def sil(
        self,
        goruntu_id: str,
        model: str | None = None
    ) -> bool:

        with self._baglan() as con:

            with con.cursor() as cursor:

                if model is None:

                    cursor.execute("""
                        DELETE FROM goruntu_vektoru
                        WHERE goruntu_id = %s
                    """, (goruntu_id,))

                else:

                    bilgi = self._model_bilgisi(
                        cursor,
                        model
                    )

                    cursor.execute("""
                        DELETE FROM goruntu_vektoru
                        WHERE goruntu_id = %s
                          AND model_id = %s
                    """, (
                        goruntu_id,
                        bilgi["model_id"]
                    ))

                return cursor.rowcount > 0

    def kimlikler(
        self,
        model: str | None = None
    ) -> set[str]:

        with self._baglan() as con:

            with con.cursor() as cursor:

                if model is None:

                    cursor.execute("""
                        SELECT DISTINCT goruntu_id
                        FROM goruntu_vektoru
                    """)

                else:

                    bilgi = self._model_bilgisi(
                        cursor,
                        model
                    )

                    cursor.execute("""
                        SELECT DISTINCT goruntu_id
                        FROM goruntu_vektoru
                        WHERE model_id = %s
                    """, (
                        bilgi["model_id"],
                    ))

                return {
                    satir["goruntu_id"]
                    for satir in cursor.fetchall()
                }

    def goruntu_kimlikleri(self) -> set[str]:

        with self._baglan() as con:

            with con.cursor() as cursor:

                cursor.execute("""
                    SELECT goruntu_id
                    FROM goruntu
                """)

                return {
                    satir["goruntu_id"]
                    for satir in cursor.fetchall()
                }
