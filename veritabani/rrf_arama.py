
from dataclasses import dataclass
from typing import Sequence

from veritabani.depo import VakaDeposu, Filtre, Sonuc


@dataclass(frozen=True)
class RrfSonuc:

    sonuc: Sonuc
    rrf_skoru: float
    clip_sirasi: int | None
    biomedclip_sirasi: int | None
    clip_benzerlik: float | None
    biomedclip_benzerlik: float | None


def _parametre_kontrol(k, rrf_k, gruplu):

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
            "Gruplu arama ayari boolean olmali."
        )


def rrf_birlestir(
    clip_sonuclari: Sequence[Sonuc],
    biomedclip_sonuclari: Sequence[Sonuc],
    k: int = 10,
    rrf_k: int = 60,
    gruplu: bool = False
) -> list[RrfSonuc]:

    _parametre_kontrol(
        k,
        rrf_k,
        gruplu
    )

    kayitlar = {}

    for model, sonuclar in (
        ("clip", clip_sonuclari),
        ("biomedclip", biomedclip_sonuclari)
    ):

        gorulenler = set()

        for sira, sonuc in enumerate(
            sonuclar,
            start=1
        ):

            gid = sonuc.goruntu_id

            if gid in gorulenler:

                raise ValueError(
                    f"Tekrarlanan goruntu: {model}/{gid}"
                )

            gorulenler.add(gid)

            if gid not in kayitlar:

                kayitlar[gid] = {
                    "sonuc": sonuc,
                    "rrf_skoru": 0.0,
                    "clip_sirasi": None,
                    "biomedclip_sirasi": None,
                    "clip_benzerlik": None,
                    "biomedclip_benzerlik": None
                }

            kayit = kayitlar[gid]

            if (
                kayit["sonuc"].lezyon_id
                != sonuc.lezyon_id
            ):

                raise ValueError(
                    f"Celiskili lezyon bilgisi: {gid}"
                )

            kayit["rrf_skoru"] += (
                1.0 / (rrf_k + sira)
            )

            kayit[f"{model}_sirasi"] = sira

            kayit[f"{model}_benzerlik"] = float(
                sonuc.benzerlik
            )

    birlesik = [
        RrfSonuc(**kayit)
        for kayit in kayitlar.values()
    ]

    birlesik.sort(
        key=lambda sonuc: (
            -sonuc.rrf_skoru,
            min(
                sira
                for sira in (
                    sonuc.clip_sirasi,
                    sonuc.biomedclip_sirasi
                )
                if sira is not None
            ),
            sonuc.sonuc.goruntu_id
        )
    )

    if not gruplu:
        return birlesik[:k]

    secilenler = []
    gorulen_lezyonlar = set()

    for sonuc in birlesik:

        lezyon_id = sonuc.sonuc.lezyon_id

        if lezyon_id in gorulen_lezyonlar:
            continue

        gorulen_lezyonlar.add(lezyon_id)
        secilenler.append(sonuc)

        if len(secilenler) == k:
            break

    return secilenler


def rrf_ara(
    depo: VakaDeposu,
    clip_vektoru: Sequence[float],
    biomedclip_vektoru: Sequence[float],
    k: int,
    filtre: Filtre,
    rrf_k: int = 60,
    aday_sayisi: int | None = None,
    gruplu: bool = False
) -> list[RrfSonuc]:

    _parametre_kontrol(
        k,
        rrf_k,
        gruplu
    )

    if aday_sayisi is None:

        aday_sayisi = max(
            50,
            k * 5
        )

    if (
        type(aday_sayisi) is not int
        or aday_sayisi < k
    ):

        raise ValueError(
            "Aday sayisi sonuc sayisindan az olamaz."
        )

    clip_sonuclari = depo.ara(
        clip_vektoru,
        "clip",
        aday_sayisi,
        filtre
    )

    biomedclip_sonuclari = depo.ara(
        biomedclip_vektoru,
        "biomedclip",
        aday_sayisi,
        filtre
    )

    return rrf_birlestir(
        clip_sonuclari,
        biomedclip_sonuclari,
        k=k,
        rrf_k=rrf_k,
        gruplu=gruplu
    )
