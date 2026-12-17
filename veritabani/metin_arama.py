import numpy as np

from veritabani.depo import Filtre


def metin_sorgu_vektoru(metin, *, kodlayici=None):

    if not isinstance(metin, str):
        raise ValueError("Sorgu metin olmalidir.")

    metin = metin.strip()

    if not metin:
        raise ValueError("Sorgu metni bos olamaz.")

    if kodlayici is None:

        from goruntu_isleme.modeller import metin_vektoru

        kodlayici = metin_vektoru

    vektor = np.asarray(
        kodlayici("clip", metin),
        dtype=np.float32
    )

    if vektor.shape != (512,):
        raise ValueError("Metin vektoru 512 boyutlu olmali.")

    if not np.all(np.isfinite(vektor)):
        raise ValueError("Gecersiz metin vektoru.")

    norm = np.linalg.norm(vektor.astype(np.float64))

    if norm == 0 or not np.isfinite(norm):
        raise ValueError("Gecersiz vektor uzunlugu.")

    return (vektor / norm).astype(np.float32)


def metinle_ara(
    depo,
    metin,
    k,
    filtre=None,
    *,
    gruplu=False,
    kodlayici=None
):

    if type(k) is not int or k <= 0:
        raise ValueError("Sonuc sayisi pozitif olmali.")

    if type(gruplu) is not bool:
        raise ValueError("Gecersiz gruplama secenegi.")

    if filtre is None:
        filtre = Filtre()

    vektor = metin_sorgu_vektoru(
        metin,
        kodlayici=kodlayici
    )

    if gruplu:

        return depo.gruplu_ara(
            vektor,
            "clip",
            k,
            filtre
        )

    return depo.ara(
        vektor,
        "clip",
        k,
        filtre
    )
