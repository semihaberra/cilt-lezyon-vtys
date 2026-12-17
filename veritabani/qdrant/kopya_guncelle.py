# DBR-45: Qdrant'taki kopya_mi / kopya_asil_id alanlarini goruntu_isleme/kopyalar.csv'ye gore gunceller.
# Tek kaynak: kopyalar.csv (goruntu_id, asil_id, kaynak). Idempotent: ikinci calistirma degisiklik yapmaz.
# Kullanim (once kuru calistirma, hicbir sey degismez):
#     python -m veritabani.qdrant.kopya_guncelle goruntu_isleme/kopyalar.csv
# Uygulamak icin sonuna --uygula ekle. Ucuncu parametre: koleksiyon veya takma ad (varsayilan vakalar).
import sys
import pandas as pd
from qdrant_client import models as m
from veritabani.qdrant.depo import QdrantDeposu, nokta_id
from veritabani.qdrant.hata import korumali


def kopyalari_oku(yol: str) -> dict:
    df = pd.read_csv(yol)
    eksik = {"goruntu_id", "asil_id"} - set(df.columns)
    if eksik:
        sys.exit(f"HATA: {yol} dosyasinda sutun yok: {sorted(eksik)}")
    if df["goruntu_id"].duplicated().any():
        sys.exit("HATA: kopyalar.csv'de ayni goruntu_id birden fazla kez geciyor")
    if (df["goruntu_id"] == df["asil_id"]).any():
        sys.exit("HATA: bir goruntu kendi kopyasi olarak isaretlenmis")
    return dict(zip(df["goruntu_id"], df["asil_id"]))


@korumali
def _isaretliler(d: QdrantDeposu) -> dict:
    # Qdrant'ta su an kopya_mi=True olanlar: goruntu_id -> kopya_asil_id
    sonuc, sonraki = {}, None
    filtre = m.Filter(must=[m.FieldCondition(key="kopya_mi", match=m.MatchValue(value=True))])
    while True:
        noktalar, sonraki = d.c.scroll(d.koleksiyon, limit=1000, offset=sonraki, scroll_filter=filtre,
                                       with_payload=["goruntu_id", "kopya_asil_id"], with_vectors=False)
        for p in noktalar:
            sonuc[p.payload["goruntu_id"]] = p.payload.get("kopya_asil_id")
        if sonraki is None:
            return sonuc


@korumali
def _yaz(d: QdrantDeposu, islemler):
    for i in range(0, len(islemler), 200):
        d.c.batch_update_points(d.koleksiyon, update_operations=islemler[i:i + 200], wait=True)


def guncelle(yol: str, koleksiyon: str = "vakalar", uygula: bool = False) -> dict:
    istenen = kopyalari_oku(yol)
    d = QdrantDeposu(koleksiyon)
    var = d.kimlikler()
    yok = sorted((set(istenen) | set(istenen.values())) - var)
    if yok:
        sys.exit(f"HATA: Qdrant'ta olmayan goruntu_id'ler var ({len(yok)}), ornek: {yok[:3]}")
    simdi = _isaretliler(d)
    kapat = sorted(set(simdi) - set(istenen))                                   # artik kopya degil
    ac = sorted(g for g, a in istenen.items() if simdi.get(g, "__yok__") != a)  # yeni ya da asili degisen
    ozet = {"toplam": len(var), "istenen_kopya": len(istenen), "simdi_kopya": len(simdi),
            "kopya_olmaktan_cikacak": len(kapat), "kopya_olacak_veya_degisecek": len(ac)}
    print(ozet)
    if not uygula:
        print("Kuru calistirma: hicbir sey degismedi. Uygulamak icin --uygula ekle.")
        return ozet
    islemler = [m.SetPayloadOperation(set_payload=m.SetPayload(
        payload={"kopya_mi": False, "kopya_asil_id": None}, points=[nokta_id(g)])) for g in kapat]
    islemler += [m.SetPayloadOperation(set_payload=m.SetPayload(
        payload={"kopya_mi": True, "kopya_asil_id": istenen[g]}, points=[nokta_id(g)])) for g in ac]
    _yaz(d, islemler)
    toplam, aranabilir = d.say(kopyalar_dahil=True), d.say()
    print(f"Sonuc: toplam {toplam}, kopya {toplam - aranabilir}, aranabilir {aranabilir}")
    if toplam - aranabilir != len(istenen) or set(_isaretliler(d)) != set(istenen):
        raise RuntimeError("Dogrulama basarisiz: Qdrant kopya sayisi kopyalar.csv ile uyusmuyor")
    print("Dogrulama tamam: Qdrant ve kopyalar.csv ayni.")
    return ozet


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if not args:
        sys.exit("Kullanim: python -m veritabani.qdrant.kopya_guncelle goruntu_isleme/kopyalar.csv [koleksiyon] [--uygula]")
    guncelle(args[0], args[1] if len(args) > 1 else "vakalar", "--uygula" in sys.argv)
