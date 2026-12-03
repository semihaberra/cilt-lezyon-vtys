from dotenv import load_dotenv
from qdrant_client import models as m
from veritabani.depo import Filtre
from veritabani.qdrant.depo import QdrantDeposu

load_dotenv()
d = QdrantDeposu()
ALANLAR = {"cinsiyet_kod": "cinsiyet", "bolge_kod": "bolge"}

for kod, ad in ALANLAR.items():
    nokta = d.c.scroll(
        "vakalar", limit=1, with_vectors=["clip"], with_payload=True,
        scroll_filter=m.Filter(
            must=[m.IsEmptyCondition(is_empty=m.PayloadField(key=kod))],
            must_not=[m.FieldCondition(key="kopya_mi",
                                       match=m.MatchValue(value=True))]))[0][0]
    sonuclar = d.ara(nokta.vector["clip"], "clip", 5, Filtre())
    kendi = [s for s in sonuclar if s.goruntu_id == nokta.payload["goruntu_id"]]
    assert kendi, f"{kod}: bos kayit kendi vektoruyle bulunamadi"
    assert getattr(kendi[0], ad) == "bilinmiyor", f"{ad} 'bilinmiyor' donmedi"
    print(f"{kod}: {kendi[0].goruntu_id} -> {ad}={getattr(kendi[0], ad)!r}")

print("TAMAM")