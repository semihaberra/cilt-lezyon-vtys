"""Arayuzun sorgu kaydinda PostgreSQL commit'i ile Qdrant sorgu vektoru arasindaki tutarlilik
(uygulama/vt.py: sorgu_kaydet, rrf_sorgu_kaydet, _commit_et, _belirsiz_mi).

Veritabani ya da Qdrant gerekmez: sahte baglanti ve sahte Qdrant deposuyla calisir.
Calistirma (proje kokunden): python -m testler.uygulama_qdrant_commit_test

Beklenen davranis (#34):
- Qdrant yazimi zaman asimina duserse (yazim gerceklesmis olabilir) kayit silinir.
- Commit kesin reddedilirse (ornegin kisit ihlali) kayit silinir.
- Commit sirasinda baglanti koparsa sonuc belirsizdir: kayit SILINMEZ.
- Commit basarili olduktan sonra baglanti kapanirken hata olursa kayit SILINMEZ.
"""
import os
import sys

import psycopg

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "uygulama"))

import vt  # noqa: E402
import veritabani.rrf_kayit as rrf_kayit  # noqa: E402

SORGU_ID = 42


class SahteBaglanti:
    def __init__(self, commit_hatasi=None, kapanis_hatasi=None):
        self.commit_hatasi = commit_hatasi
        self.kapanis_hatasi = kapanis_hatasi

    def __enter__(self):
        return self

    def __exit__(self, tur, deger, iz):
        if tur is None and self.kapanis_hatasi is not None:
            raise self.kapanis_hatasi
        return False

    def commit(self):
        if self.commit_hatasi is not None:
            raise self.commit_hatasi


class SahteQdrant:
    def __init__(self, yazim_hatasi=None):
        self.yazim_hatasi = yazim_hatasi
        self.yazilan = []
        self.silinen = []

    def kaydet(self, sorgu_id, vektorler, **_):
        self.yazilan.append(sorgu_id)          # yazim gerceklesti ...
        if self.yazim_hatasi is not None:
            raise self.yazim_hatasi            # ... ama yanit alinamadi

    def sil(self, sorgu_id):
        self.silinen.append(sorgu_id)


def hazirla(baglanti, qdrant):
    vt._oturum.uygulama_baglantisi = lambda *a, **k: baglanti
    vt._kayit.sorgu_kaydet = lambda *a, **k: SORGU_ID
    vt._qdrant_sorgu_deposu = lambda: qdrant
    vt._kaydet = lambda *a, **k: None          # hata kaydi veritabanina yazilmasin


def normal_kaydet():
    return vt.sorgu_kaydet(None, 1, "clip", None, [], 10.0, 5,
                           sorgu_vektoru=[0.1, 0.2], surum="qdrant")


def rrf_kaydet(qdrant):
    def sahte_rrf(*a, qdrant_sorgu_deposu=None, **k):
        qdrant_sorgu_deposu.kaydet(SORGU_ID, {})
        return SORGU_ID
    rrf_kayit.rrf_sorgu_kaydet = sahte_rrf
    return vt.rrf_sorgu_kaydet(None, 1, None, [], 10.0, 5, [0.1], [0.2], surum="qdrant")


def sonuc(kaydet, baglanti, qdrant):
    hazirla(baglanti, qdrant)
    try:
        return kaydet(), qdrant.silinen
    except vt.VtHatasi:
        return None, qdrant.silinen


def main():
    # normal sorgu
    q = SahteQdrant()
    assert sonuc(normal_kaydet, SahteBaglanti(), q) == (SORGU_ID, [])
    print("BASARILI: normal kayit, silme yok")

    q = SahteQdrant(yazim_hatasi=TimeoutError("yanit yok"))
    assert sonuc(normal_kaydet, SahteBaglanti(), q) == (None, [SORGU_ID])
    print("BASARILI: Qdrant zaman asimi -> kayit silindi")

    q = SahteQdrant()
    assert sonuc(normal_kaydet, SahteBaglanti(psycopg.errors.CheckViolation("kisit")), q) == (None, [SORGU_ID])
    print("BASARILI: commit kesin red -> kayit silindi")

    q = SahteQdrant()
    assert sonuc(normal_kaydet, SahteBaglanti(psycopg.OperationalError("koptu")), q) == (None, [])
    print("BASARILI: commit belirsiz (baglanti koptu) -> kayit korundu")

    q = SahteQdrant()
    assert sonuc(normal_kaydet, SahteBaglanti(psycopg.InterfaceError("kapali")), q) == (None, [])
    print("BASARILI: commit belirsiz (InterfaceError) -> kayit korundu")

    q = SahteQdrant()
    assert sonuc(normal_kaydet, SahteBaglanti(kapanis_hatasi=psycopg.OperationalError("kapanis")), q) == (None, [])
    print("BASARILI: commit sonrasi kapanis hatasi -> kayit korundu")

    # RRF ayni kurallar
    q = SahteQdrant()
    assert sonuc(lambda: rrf_kaydet(q), SahteBaglanti(), q) == (SORGU_ID, [])
    q = SahteQdrant()
    assert sonuc(lambda: rrf_kaydet(q), SahteBaglanti(psycopg.errors.CheckViolation("kisit")), q) == (None, [SORGU_ID])
    q = SahteQdrant()
    assert sonuc(lambda: rrf_kaydet(q), SahteBaglanti(psycopg.OperationalError("koptu")), q) == (None, [])
    q = SahteQdrant()
    assert sonuc(lambda: rrf_kaydet(q), SahteBaglanti(kapanis_hatasi=psycopg.OperationalError("kapanis")), q) == (None, [])
    print("BASARILI: RRF ayni kurallar (kesin red siler; belirsiz ve kapanis hatasi korur)")

    # _belirsiz_mi
    assert vt._belirsiz_mi(vt._BelirsizCommit())
    assert not vt._belirsiz_mi(psycopg.errors.CheckViolation("kisit"))
    print("BASARILI: _belirsiz_mi")


if __name__ == "__main__":
    main()
