import math

import numpy as np

from dataclasses import asdict
from typing import Sequence

from psycopg.rows import tuple_row
from psycopg.types.json import Jsonb
from pgvector.psycopg import register_vector

from veritabani.depo import Filtre
from veritabani.rrf_arama import RrfSonuc


def _vektor_dogrula(vektor):

    q = np.asarray(
        vektor,
        dtype=np.float32
    )

    if q.shape != (512,):
        raise ValueError(
            "Sorgu vektoru 512 boyutlu olmali."
        )

    if not np.isfinite(q).all():
        raise ValueError(
            "Gecersiz sorgu vektoru."
        )

    norm = np.linalg.norm(
        q.astype(np.float64)
    )

    if not math.isfinite(norm) or norm == 0:
        raise ValueError(
            "Gecersiz vektor uzunlugu."
        )

    return (q / norm).astype(np.float32)


def _sonuclari_dogrula(
    sonuclar,
    k,
    rrf_k,
    aday_sayisi,
    gruplu
):

    if len(sonuclar) > k:
        raise ValueError(
            "Sonuc sayisi siniri asildi."
        )

    goruntuler = set()
    lezyonlar = set()
    onceki_skor = math.inf

    for sonuc in sonuclar:

        if not isinstance(sonuc, RrfSonuc):
            raise ValueError(
                "Gecersiz RRF sonucu."
            )

        vaka = sonuc.sonuc

        if vaka.goruntu_id in goruntuler:
            raise ValueError(
                "Tekrarlanan sonuc goruntusu."
            )

        goruntuler.add(vaka.goruntu_id)

        if gruplu:

            if vaka.lezyon_id in lezyonlar:
                raise ValueError(
                    "Tekrarlanan sonuc lezyonu."
                )

            lezyonlar.add(vaka.lezyon_id)

        hesaplanan_skor = 0.0

        for sira, benzerlik in (
            (
                sonuc.clip_sirasi,
                sonuc.clip_benzerlik
            ),
            (
                sonuc.biomedclip_sirasi,
                sonuc.biomedclip_benzerlik
            )
        ):

            if sira is None:

                if benzerlik is not None:
                    raise ValueError(
                        "Model sirasi eksik."
                    )

                continue

            if (
                type(sira) is not int
                or not 1 <= sira <= aday_sayisi
            ):
                raise ValueError(
                    "Gecersiz model sirasi."
                )

            if (
                benzerlik is None
                or not math.isfinite(benzerlik)
                or not 0 <= benzerlik <= 1
            ):
                raise ValueError(
                    "Gecersiz model benzerligi."
                )

            hesaplanan_skor += (
                1.0 / (rrf_k + sira)
            )

        if (
            hesaplanan_skor <= 0
            or not math.isfinite(sonuc.rrf_skoru)
            or not math.isclose(
                sonuc.rrf_skoru,
                hesaplanan_skor,
                rel_tol=1e-9
            )
        ):
            raise ValueError(
                "Gecersiz RRF skoru."
            )

        if sonuc.rrf_skoru > onceki_skor:
            raise ValueError(
                "RRF sonuc siralamasi gecersiz."
            )

        onceki_skor = sonuc.rrf_skoru

        beklenen_benzerlik = (
            sonuc.clip_benzerlik
            if sonuc.clip_benzerlik is not None
            else sonuc.biomedclip_benzerlik
        )

        if not math.isclose(
            float(vaka.benzerlik),
            beklenen_benzerlik,
            rel_tol=1e-7,
            abs_tol=1e-7
        ):
            raise ValueError(
                "Temel benzerlik skoru uyumsuz."
            )


def rrf_sorgu_kaydet(
    baglanti,
    hekim_id: int,
    filtre: Filtre,
    sonuclar: Sequence[RrfSonuc],
    yanit_suresi_ms: float,
    k: int,
    clip_vektoru,
    biomedclip_vektoru,
    kaynak_goruntu_id: str | None = None,
    rrf_k: int = 60,
    aday_sayisi: int | None = None,
    gruplu: bool = False,
    *,
    surum: str = "pgvector",
    qdrant_sorgu_deposu=None
) -> int:

    if surum not in ("pgvector", "qdrant"):
        raise ValueError(
            "Gecersiz veritabani surumu."
        )

    if surum == "qdrant":

        if not all(
            callable(getattr(qdrant_sorgu_deposu, ad, None))
            for ad in ("kaydet", "sil")
        ):
            raise ValueError(
                "Qdrant sorgu deposu gerekli."
            )

    elif qdrant_sorgu_deposu is not None:

        raise ValueError(
            "Pgvector icin Qdrant sorgu deposu verilmemeli."
        )

    if type(hekim_id) is not int or hekim_id <= 0:
        raise ValueError(
            "Gecersiz hekim kimligi."
        )

    if not isinstance(filtre, Filtre):
        raise ValueError(
            "Gecersiz filtre."
        )

    if type(k) is not int or k <= 0:
        raise ValueError(
            "Sonuc sayisi pozitif olmali."
        )

    if type(rrf_k) is not int or rrf_k <= 0:
        raise ValueError(
            "RRF sabiti pozitif olmali."
        )

    if type(gruplu) is not bool:
        raise ValueError(
            "Gruplu arama ayari gecersiz."
        )

    if aday_sayisi is None:
        aday_sayisi = max(50, k * 5)

    if (
        type(aday_sayisi) is not int
        or aday_sayisi < k
    ):
        raise ValueError(
            "Gecersiz aday sayisi."
        )

    if (
        not math.isfinite(yanit_suresi_ms)
        or yanit_suresi_ms < 0
    ):
        raise ValueError(
            "Gecersiz yanit suresi."
        )

    clip = _vektor_dogrula(
        clip_vektoru
    )

    biomedclip = _vektor_dogrula(
        biomedclip_vektoru
    )

    sonuclar = list(sonuclar)

    _sonuclari_dogrula(
        sonuclar,
        k,
        rrf_k,
        aday_sayisi,
        gruplu
    )

    filtreler = asdict(filtre)

    filtreler.update({
        "model": "rrf",
        "surum": surum,
        "k": k,
        "rrf_k": rrf_k,
        "aday_sayisi": aday_sayisi,
        "gruplu": gruplu
    })

    sorgu_kaynagi = (
        "veri seti"
        if kaynak_goruntu_id is not None
        else "y\u00fcklenen"
    )

    with baglanti.transaction():

        if surum == "pgvector":
            register_vector(baglanti)

        with baglanti.cursor(
            row_factory=tuple_row
        ) as cursor:

            cursor.execute("""
                SELECT
                    current_setting(
                        'app.rol', true
                    ),
                    NULLIF(
                        current_setting(
                            'app.kullanici_id', true
                        ),
                        ''
                    )::INTEGER
            """)

            rol, oturum_id = cursor.fetchone()

            if rol != "hekim" or oturum_id != hekim_id:
                raise PermissionError(
                    "Gecersiz hekim oturumu."
                )

            cursor.execute("""
                INSERT INTO public.sorgu (
                    sorgu_kaynagi,
                    sorgu_vektoru,
                    sorgu_vektoru_biomedclip,
                    filtreler,
                    sonuc_sayisi,
                    yanit_suresi_ms,
                    hekim_id,
                    kaynak_goruntu_id
                )
                VALUES (
                    %s, %s, %s, %s,
                    %s, %s, %s, %s
                )
                RETURNING sorgu_id
            """, (
                sorgu_kaynagi,
                clip if surum == "pgvector" else None,
                biomedclip if surum == "pgvector" else None,
                Jsonb(filtreler),
                len(sonuclar),
                yanit_suresi_ms,
                hekim_id,
                kaynak_goruntu_id
            ))

            sorgu_id = cursor.fetchone()[0]

            if sonuclar:

                cursor.executemany("""
                    INSERT INTO public.sorgu_sonucu (
                        sorgu_id,
                        goruntu_id,
                        sira,
                        benzerlik_skoru,
                        rrf_skoru,
                        clip_sirasi,
                        biomedclip_sirasi,
                        clip_benzerlik,
                        biomedclip_benzerlik
                    )
                    VALUES (
                        %s, %s, %s, %s, %s,
                        %s, %s, %s, %s
                    )
                """, [
                    (
                        sorgu_id,
                        sonuc.sonuc.goruntu_id,
                        sira,
                        float(
                            sonuc.sonuc.benzerlik
                        ),
                        sonuc.rrf_skoru,
                        sonuc.clip_sirasi,
                        sonuc.biomedclip_sirasi,
                        sonuc.clip_benzerlik,
                        sonuc.biomedclip_benzerlik
                    )
                    for sira, sonuc in enumerate(
                        sonuclar,
                        start=1
                    )
                ])

            if surum == "qdrant":

                try:

                    qdrant_sorgu_deposu.kaydet(
                        sorgu_id,
                        {
                            "clip": clip.tolist(),
                            "biomedclip": biomedclip.tolist()
                        },
                        kullanici_id=hekim_id,
                        k=k,
                        model="rrf",
                        rrf_k=rrf_k,
                        aday_sayisi=aday_sayisi,
                        gruplu=gruplu
                    )

                except Exception:

                    try:

                        qdrant_sorgu_deposu.sil(
                            sorgu_id
                        )

                    except Exception:

                        import logging

                        logging.getLogger(__name__).error(
                            "Qdrant sorgu temizlenemedi. Sorgu ID=%s",
                            sorgu_id
                        )

                    raise

    return sorgu_id
