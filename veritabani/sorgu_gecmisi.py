import json
import time

import numpy as np

from dataclasses import fields
from psycopg.rows import dict_row

from veritabani.depo import Filtre
from veritabani.rrf_arama import rrf_ara


def _hekim_kontrol(cursor, hekim_id):

    cursor.execute("""
        SELECT
            current_setting(
                'app.rol', true
            ) AS rol,
            NULLIF(
                current_setting(
                    'app.kullanici_id', true
                ),
                ''
            )::INTEGER AS kullanici_id
    """)

    oturum = cursor.fetchone()

    if (
        oturum["rol"] != "hekim"
        or oturum["kullanici_id"] != hekim_id
    ):
        raise PermissionError(
            "Gecersiz hekim oturumu."
        )


def _sorguyu_oku(cursor, sorgu_id, hekim_id):

    cursor.execute("""
        SELECT
            sorgu_id,
            hekim_id,
            zaman,
            sorgu_kaynagi,
            kaynak_goruntu_id,
            filtreler,
            sonuc_sayisi,
            yanit_suresi_ms
        FROM sorgu
        WHERE sorgu_id = %s
          AND hekim_id = %s
    """, (
        sorgu_id,
        hekim_id
    ))

    sorgu = cursor.fetchone()

    if sorgu is None:
        raise PermissionError(
            "Sorgu bulunamadi veya erisim yetkisi yok."
        )

    return sorgu


def _vektoru_dogrula(vektor):

    if vektor is None:
        raise ValueError(
            "Sorgu vektoru bulunamadi."
        )

    vektor = np.asarray(
        vektor,
        dtype=np.float32
    )

    if (
        vektor.shape != (512,)
        or not np.isfinite(vektor).all()
    ):
        raise ValueError(
            "Gecersiz sorgu vektoru."
        )

    norm = np.linalg.norm(
        vektor.astype(np.float64)
    )

    if norm == 0 or not np.isfinite(norm):
        raise ValueError(
            "Gecersiz vektor uzunlugu."
        )

    return vektor


def gecmis_sorgular(
    baglanti,
    hekim_id: int,
    limit: int = 100,
    offset: int = 0
) -> list[dict]:

    if not 1 <= limit <= 1000:
        raise ValueError(
            "Gecersiz sorgu limiti."
        )

    if offset < 0:
        raise ValueError(
            "Gecersiz offset."
        )

    with baglanti.transaction():

        with baglanti.cursor(
            row_factory=dict_row
        ) as cursor:

            _hekim_kontrol(
                cursor,
                hekim_id
            )

            cursor.execute("""
                SELECT
                    sorgu_id,
                    zaman,
                    sorgu_kaynagi,
                    kaynak_goruntu_id,
                    filtreler,
                    sonuc_sayisi,
                    yanit_suresi_ms
                FROM sorgu
                WHERE hekim_id = %s
                ORDER BY zaman DESC, sorgu_id DESC
                LIMIT %s OFFSET %s
            """, (
                hekim_id,
                limit,
                offset
            ))

            return cursor.fetchall()


def sorgu_detayi(
    baglanti,
    sorgu_id: int,
    hekim_id: int
) -> dict:

    with baglanti.transaction():

        with baglanti.cursor(
            row_factory=dict_row
        ) as cursor:

            _hekim_kontrol(
                cursor,
                hekim_id
            )

            sorgu = _sorguyu_oku(
                cursor,
                sorgu_id,
                hekim_id
            )

            cursor.execute("""
                SELECT
                    ss.goruntu_id,
                    ss.sira,
                    ss.benzerlik_skoru
                        ::DOUBLE PRECISION AS benzerlik,
                    ss.ilgili_mi,
                    l.lezyon_id,
                    t.ad AS teshis,
                    l.kotu_huylu,
                    g.yaklasik_yas
                        ::DOUBLE PRECISION AS yas,
                    CASE g.cinsiyet_kod
                        WHEN 'male' THEN 'erkek'
                        WHEN 'female' THEN 'kad\u0131n'
                        ELSE 'bilinmiyor'
                    END AS cinsiyet,
                    COALESCE(
                        b.ad,
                        'bilinmiyor'
                    ) AS bolge,
                    g.dosya_yolu

                FROM sorgu_sonucu ss

                JOIN goruntu g
                    ON ss.goruntu_id = g.goruntu_id

                JOIN lezyon l
                    ON g.lezyon_id = l.lezyon_id

                JOIN teshis t
                    ON l.teshis_id = t.teshis_id

                LEFT JOIN anatomik_bolge b
                    ON l.bolge_id = b.bolge_id

                WHERE ss.sorgu_id = %s

                ORDER BY ss.sira
            """, (sorgu_id,))

            sonuclar = cursor.fetchall()

            filtreler = sorgu["filtreler"]

            if (
                isinstance(filtreler, dict)
                and filtreler.get("model") == "rrf"
            ):

                cursor.execute("""
                    SELECT
                        goruntu_id,
                        rrf_skoru,
                        clip_sirasi,
                        biomedclip_sirasi,
                        clip_benzerlik,
                        biomedclip_benzerlik
                    FROM sorgu_sonucu
                    WHERE sorgu_id = %s
                """, (sorgu_id,))

                rrf_kayitlari = {
                    satir["goruntu_id"]: satir
                    for satir in cursor.fetchall()
                }

                for sonuc in sonuclar:

                    ek = rrf_kayitlari.get(
                        sonuc["goruntu_id"]
                    )

                    if (
                        ek is None
                        or ek["rrf_skoru"] is None
                    ):
                        raise ValueError(
                            "RRF sonuc bilgisi eksik."
                        )

                    sonuc.update(ek)

            cursor.execute("""
                SELECT
                    geribildirim_id,
                    faydali_mi,
                    yorum,
                    zaman
                FROM geri_bildirim
                WHERE sorgu_id = %s
                  AND hekim_id = %s
            """, (
                sorgu_id,
                hekim_id
            ))

            geri_bildirim = cursor.fetchone()

            return {
                "sorgu": sorgu,
                "sonuclar": sonuclar,
                "geri_bildirim": geri_bildirim
            }


def yeniden_arama_bilgisi(
    baglanti,
    sorgu_id: int,
    hekim_id: int,
    qdrant_vektor_oku=None
) -> dict:

    with baglanti.transaction():

        with baglanti.cursor(
            row_factory=dict_row
        ) as cursor:

            _hekim_kontrol(
                cursor,
                hekim_id
            )

            sorgu = _sorguyu_oku(
                cursor,
                sorgu_id,
                hekim_id
            )

            filtreler = sorgu["filtreler"]

            if not isinstance(filtreler, dict):
                raise ValueError(
                    "Gecersiz filtre kaydi."
                )

            model = filtreler.get("model")
            k = filtreler.get("k")
            surum = filtreler.get("surum")
            gruplu = filtreler.get("gruplu")
            sorgu_turu = filtreler.get("sorgu_turu", "goruntu")

            if sorgu_turu not in ("goruntu", "metin"):
                raise ValueError("Gecersiz sorgu turu.")

            if sorgu_turu == "metin":

                if model != "clip":
                    raise ValueError("Gecersiz metin sorgusu modeli.")

                if sorgu["kaynak_goruntu_id"] is not None:
                    raise ValueError("Metin sorgusunda kaynak goruntu bulunamaz.")

            if not isinstance(model, str) or not model.strip():
                raise ValueError(
                    "Sorgunun model bilgisi eksik."
                )

            if type(k) is not int or k <= 0:
                raise ValueError(
                    "Gecersiz sonuc sayisi."
                )

            if surum not in (
                "pgvector",
                "qdrant"
            ):
                raise ValueError(
                    "Gecersiz veritabani surumu."
                )

            if not isinstance(gruplu, bool):
                raise ValueError(
                    "Gruplu arama bilgisi eksik."
                )

            alanlar = {
                alan.name
                for alan in fields(Filtre)
            }

            filtre = Filtre(**{
                ad: deger
                for ad, deger in filtreler.items()
                if ad in alanlar
            })

            bilgi = {
                "eski_sorgu_id": sorgu_id,
                "hekim_id": hekim_id,
                "model": model,
                "sorgu_turu": sorgu_turu,
                "k": k,
                "surum": surum,
                "gruplu": gruplu,
                "filtre": filtre,
                "kaynak_goruntu_id":
                    sorgu["kaynak_goruntu_id"]
            }

            if model == "rrf":

                rrf_k = filtreler.get("rrf_k")

                aday_sayisi = filtreler.get(
                    "aday_sayisi"
                )

                if type(rrf_k) is not int or rrf_k <= 0:
                    raise ValueError(
                        "Gecersiz RRF sabiti."
                    )

                if (
                    type(aday_sayisi) is not int
                    or aday_sayisi < k
                ):
                    raise ValueError(
                        "Gecersiz RRF aday sayisi."
                    )

                if surum == "pgvector":

                    cursor.execute("""
                        SELECT
                            sorgu_vektoru::TEXT
                                AS clip_vektoru,
                            sorgu_vektoru_biomedclip::TEXT
                                AS biomedclip_vektoru
                        FROM sorgu
                        WHERE sorgu_id = %s
                          AND hekim_id = %s
                    """, (
                        sorgu_id,
                        hekim_id
                    ))

                    satir = cursor.fetchone()

                    if (
                        satir is None
                        or satir["clip_vektoru"] is None
                        or satir["biomedclip_vektoru"] is None
                    ):
                        raise ValueError(
                            "RRF sorgu vektorleri eksik."
                        )

                    clip = json.loads(
                        satir["clip_vektoru"]
                    )

                    biomedclip = json.loads(
                        satir["biomedclip_vektoru"]
                    )

                else:

                    if not callable(qdrant_vektor_oku):
                        raise ValueError(
                            "Qdrant vektor okuma fonksiyonu gerekli."
                        )

                    clip = qdrant_vektor_oku(
                        sorgu_id,
                        "clip"
                    )

                    biomedclip = qdrant_vektor_oku(
                        sorgu_id,
                        "biomedclip"
                    )

                bilgi.update({
                    "rrf_k": rrf_k,
                    "aday_sayisi": aday_sayisi,
                    "clip_vektoru": _vektoru_dogrula(clip),
                    "biomedclip_vektoru": _vektoru_dogrula(biomedclip)
                })

                return bilgi

            if surum == "pgvector":

                cursor.execute("""
                    SELECT
                        sorgu_vektoru::TEXT AS vektor
                    FROM sorgu
                    WHERE sorgu_id = %s
                      AND hekim_id = %s
                """, (
                    sorgu_id,
                    hekim_id
                ))

                satir = cursor.fetchone()

                if satir is None or satir["vektor"] is None:
                    raise ValueError(
                        "Sorgu vektoru bulunamadi."
                    )

                vektor = json.loads(
                    satir["vektor"]
                )

            else:

                if not callable(qdrant_vektor_oku):
                    raise ValueError(
                        "Qdrant vektor okuma fonksiyonu gerekli."
                    )

                vektor = qdrant_vektor_oku(
                    sorgu_id,
                    model
                )

            bilgi["vektor"] = _vektoru_dogrula(
                vektor
            )

            return bilgi


def yeniden_ara(
    baglanti,
    sorgu_id: int,
    hekim_id: int,
    depolar: dict,
    qdrant_vektor_oku=None
) -> dict:

    bilgi = yeniden_arama_bilgisi(
        baglanti,
        sorgu_id,
        hekim_id,
        qdrant_vektor_oku
    )

    depo = depolar.get(
        bilgi["surum"]
    )

    if depo is None:
        raise ValueError(
            "Gerekli vaka deposu bulunamadi."
        )

    baslangic = time.perf_counter()

    if bilgi["model"] == "rrf":

        sonuclar = rrf_ara(
            depo=depo,
            clip_vektoru=bilgi["clip_vektoru"],
            biomedclip_vektoru=bilgi["biomedclip_vektoru"],
            k=bilgi["k"],
            filtre=bilgi["filtre"],
            rrf_k=bilgi["rrf_k"],
            aday_sayisi=bilgi["aday_sayisi"],
            gruplu=bilgi["gruplu"]
        )

    elif bilgi["gruplu"]:

        sonuclar = depo.gruplu_ara(
            bilgi["vektor"],
            bilgi["model"],
            bilgi["k"],
            bilgi["filtre"]
        )

    else:

        sonuclar = depo.ara(
            bilgi["vektor"],
            bilgi["model"],
            bilgi["k"],
            bilgi["filtre"]
        )

    sure_ms = (
        time.perf_counter() - baslangic
    ) * 1000

    return {
        **bilgi,
        "sonuclar": sonuclar,
        "yanit_suresi_ms": sure_ms
    }
