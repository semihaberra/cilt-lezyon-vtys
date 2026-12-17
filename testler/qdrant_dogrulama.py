from dotenv import load_dotenv
from qdrant_client import models as m
from veritabani.depo import Filtre
from veritabani.qdrant.depo import QdrantDeposu

load_dotenv()
d = QdrantDeposu()

# 1) say() kopyasiz sayar
assert d.say() == 42716, d.say()
assert d.say(kopyalar_dahil=True) == 43141

# 2) Kopya kayit varsayilan aramada cikmaz, kopyalar dahilken cikar
kopya = d.c.scroll(
    "vakalar", limit=1, with_vectors=["clip"], with_payload=True,
    scroll_filter=m.Filter(must=[m.FieldCondition(
        key="kopya_mi", match=m.MatchValue(value=True))]))[0][0]
kid, v = kopya.payload["goruntu_id"], kopya.vector["clip"]
assert kid not in {s.goruntu_id for s in d.ara(v, "clip", 10, Filtre())}
d.kopyalari_dahil = True
assert kid in {s.goruntu_id for s in d.ara(v, "clip", 10, Filtre())}
d.kopyalari_dahil = False

# 3) Gruplu arama: lezyon basina tek sonuc, dosya yolu dolu
g = d.gruplu_ara(v, "clip", 10, Filtre())
assert len({s.lezyon_id for s in g}) == len(g)
assert all(s.dosya_yolu for s in g)

# 4) Cinsiyet filtresi cinsiyeti bilinmeyen kaydi getirmez
dolu = d.c.scroll(
    "vakalar", limit=1, with_payload=True,
    scroll_filter=m.Filter(must_not=[m.IsEmptyCondition(
        is_empty=m.PayloadField(key="cinsiyet_kod"))]))[0][0]
r = d.ara(v, "clip", 50, Filtre(cinsiyet=dolu.payload["cinsiyet_kod"]))
assert r and all(s.cinsiyet != "bilinmiyor" for s in r)

print("TAMAM")