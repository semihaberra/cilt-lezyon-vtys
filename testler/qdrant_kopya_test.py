# DBR-45: kopya goruntuler aramada disarida kalir; dosya_yolu doner
from qdrant_client import models as m
from veritabani.depo import Filtre
from veritabani.qdrant.depo import QdrantDeposu

d = QdrantDeposu()
kopya = d.c.scroll(
    "vakalar",
    scroll_filter=m.Filter(must=[m.FieldCondition(
        key="kopya_mi", match=m.MatchValue(value=True))]),
    limit=1, with_vectors=True, with_payload=True)[0][0]
kimlik = kopya.payload["goruntu_id"]
v = kopya.vector["clip"]
print("Kopya kayit:", kimlik, "| asil:", kopya.payload["kopya_asil_id"])

varsayilan = d.ara(v, "clip", 5, Filtre())
print("Varsayilan aramada kopya var mi:", kimlik in [s.goruntu_id for s in varsayilan])

d.kopyalari_dahil = True
dahil = d.ara(v, "clip", 5, Filtre())
print("Kopyalar dahilken ilk sonuc kendisi mi:", dahil[0].goruntu_id == kimlik)

print("dosya_yolu:", varsayilan[0].dosya_yolu)