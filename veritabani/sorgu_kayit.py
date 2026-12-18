
import math

import numpy as np

from dataclasses import asdict
from typing import Sequence

from psycopg.rows import tuple_row
from psycopg.types.json import Jsonb
from pgvector.psycopg import register_vector

from veritabani.depo import Filtre, Sonuc


def _oturum_kontrol(cursor, hekim_id):

    cursor.execute("""
        SELECT NULLIF(
            current_setting('app.kullanici_id', true),
            ''
        )::INTEGER
    """)

    oturum_id = cursor.fetchone()[0]

    if oturum_id != hekim_id:
        raise PermissionError(
            "Hekim oturumu uyumsuz."
        )


def _sorgu_kontrol(cursor, sorgu_id, hekim_id):

    cursor.execute("""
        SELECT sorgu_id
        FROM sorgu
        WHERE sorgu_id = %s
          AND hekim_id = %s
    """, (
        sorgu_id,
        hekim_id
    ))

    if cursor.fetchone() is None:
        raise PermissionError(
            "Sorgu bulunamadi veya erisim yetkisi yok."
        )


def sorgu_kaydet(
    baglanti,
    hekim_id: int,
    model: str,
    filtre: Filtre,
    sonuclar: Sequence[Sonuc],
    yanit_suresi_ms: float,
    k: int,
    sorgu_vektoru=None,
    kaynak_goruntu_id: str | None = None,
    surum: str = "pgvector",
    gruplu: bool = False,
    sorgu_turu: str = "goruntu"
) -> int:

    if surum not in ("pgvector", "qdrant"):
        raise ValueError("Gecersiz veritabani surumu.")

    if not model or not model.strip():
        raise ValueError("Model adi bos olamaz.")

    # FR-08, FR-29: Ham metin saklanmaz.
    if sorgu_turu not in ("goruntu", "metin"):
        raise ValueError("Gecersiz sorgu turu.")

    if sorgu_turu == "metin":

        if model != "clip":
            raise ValueError("Metin aramasi yalnizca CLIP ile yapilabilir.")

        if kaynak_goruntu_id is not None:
            raise ValueError("Metin sorgusunda kaynak goruntu bulunamaz.")

    if k <= 0:
        raise ValueError("Sonuc sayisi pozitif olmali.")

    if (
        not math.isfinite(yanit_suresi_ms)
        or yanit_suresi_ms < 0
    ):
        raise ValueError("Gecersiz yanit suresi.")

    sonuclar = list(sonuclar)

    if len(sonuclar) > k:
        raise ValueError("Sonuc sayisi siniri asildi.")

    goruntu_ids = [
        s.goruntu_id
        for s in sonuclar
    ]

    if len(goruntu_ids) != len(set(goruntu_ids)):
        raise ValueError("Tekrarlanan sonuc goruntusu.")

    if gruplu:

        lezyon_ids = [
            s.lezyon_id
            for s in sonuclar
        ]

        if len(lezyon_ids) != len(set(lezyon_ids)):
            raise ValueError("Tekrarlanan sonuc lezyonu.")

    for sonuc in sonuclar:

        skor = float(sonuc.benzerlik)

        if not math.isfinite(skor) or not 0 <= skor <= 1:
            raise ValueError("Gecersiz benzerlik skoru.")

    q = None

    if surum == "pgvector":

        if sorgu_vektoru is None:
            raise ValueError("Sorgu vektoru gerekli.")

        q = np.asarray(
            sorgu_vektoru,
            dtype=np.float32
        )

        if q.shape != (512,):
            raise ValueError(
                "Sorgu vektoru 512 boyutlu olmali."
            )

        if not np.isfinite(q).all():
            raise ValueError("Gecersiz sorgu vektoru.")

        norm = np.linalg.norm(q)

        if norm == 0 or not np.isfinite(norm):
            raise ValueError("Gecersiz vektor uzunlugu.")

        q = q / norm

    elif sorgu_vektoru is not None:

        raise ValueError(
            "Qdrant sorgu vektoru PostgreSQL'e yazilmaz."
        )

    sorgu_kaynagi = (
        "veri seti"
        if kaynak_goruntu_id is not None
        else "yüklenen"
    )

    filtreler = asdict(filtre)

    filtreler["model"] = model
    filtreler["k"] = k
    filtreler["surum"] = surum
    filtreler["gruplu"] = gruplu
    filtreler["sorgu_turu"] = sorgu_turu

    with baglanti.transaction():

        if q is not None:
            register_vector(baglanti)

        with baglanti.cursor(
            row_factory=tuple_row
        ) as cursor:

            _oturum_kontrol(
                cursor,
                hekim_id
            )

            cursor.execute("""
                INSERT INTO sorgu (
                    sorgu_kaynagi,
                    sorgu_vektoru,
                    filtreler,
                    sonuc_sayisi,
                    yanit_suresi_ms,
                    hekim_id,
                    kaynak_goruntu_id
                )
                VALUES (
                    %s, %s, %s, %s,
                    %s, %s, %s
                )
                RETURNING sorgu_id
            """, (
                sorgu_kaynagi,
                q,
                Jsonb(filtreler),
                len(sonuclar),
                yanit_suresi_ms,
                hekim_id,
                kaynak_goruntu_id
            ))

            sorgu_id = cursor.fetchone()[0]

            if sonuclar:

                cursor.executemany("""
                    INSERT INTO sorgu_sonucu (
                        sorgu_id,
                        goruntu_id,
                        sira,
                        benzerlik_skoru
                    )
                    VALUES (%s, %s, %s, %s)
                """, [
                    (
                        sorgu_id,
                        sonuc.goruntu_id,
                        sira,
                        float(sonuc.benzerlik)
                    )
                    for sira, sonuc in enumerate(
                        sonuclar,
                        start=1
                    )
                ])

    return sorgu_id


def geri_bildirim_kaydet(
    baglanti,
    sorgu_id: int,
    hekim_id: int,
    faydali_mi: bool,
    yorum: str | None = None
) -> int:

    if not isinstance(faydali_mi, bool):
        raise ValueError(
            "Faydali bilgisi boolean olmali."
        )

    with baglanti.transaction():

        with baglanti.cursor(
            row_factory=tuple_row
        ) as cursor:

            _oturum_kontrol(
                cursor,
                hekim_id
            )

            _sorgu_kontrol(
                cursor,
                sorgu_id,
                hekim_id
            )

            cursor.execute("""
                INSERT INTO geri_bildirim (
                    sorgu_id,
                    hekim_id,
                    faydali_mi,
                    yorum
                )
                VALUES (%s, %s, %s, %s)

                ON CONFLICT (sorgu_id)
                DO UPDATE SET
                    faydali_mi = EXCLUDED.faydali_mi,
                    yorum = EXCLUDED.yorum

                RETURNING geribildirim_id
            """, (
                sorgu_id,
                hekim_id,
                faydali_mi,
                yorum
            ))

            geribildirim_id = cursor.fetchone()[0]

    return geribildirim_id


def sonuc_ilgisi_guncelle(
    baglanti,
    sorgu_id: int,
    hekim_id: int,
    goruntu_id: str,
    ilgili_mi: bool
) -> None:

    if not isinstance(ilgili_mi, bool):
        raise ValueError(
            "Ilgili bilgisi boolean olmali."
        )

    with baglanti.transaction():

        with baglanti.cursor(
            row_factory=tuple_row
        ) as cursor:

            _oturum_kontrol(
                cursor,
                hekim_id
            )

            _sorgu_kontrol(
                cursor,
                sorgu_id,
                hekim_id
            )

            cursor.execute("""
                UPDATE sorgu_sonucu
                SET ilgili_mi = %s
                WHERE sorgu_id = %s
                  AND goruntu_id = %s
            """, (
                ilgili_mi,
                sorgu_id,
                goruntu_id
            ))

            if cursor.rowcount != 1:
                raise ValueError(
                    "Sorgu sonucu bulunamadi."
                )
