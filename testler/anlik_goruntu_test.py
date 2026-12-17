# anlik_goruntu.yukle guvenligi: sahte Qdrant ile (Docker/anahtar gerekmez).
# Calistir:  $env:PYTHONPATH = "."; python testler\anlik_goruntu_test.py
import json
import tempfile
from pathlib import Path

from veritabani.qdrant import anlik_goruntu as ag


class Sahte:
    def __init__(self, koleksiyonlar, alias, sayi):
        self.k, self.alias, self.sayi, self.cagrilar = set(koleksiyonlar), dict(alias), sayi, []

    def __call__(self, yontem, yol, **kw):
        self.cagrilar.append((yontem, yol))
        class R:
            def __init__(s, v): s.v = v
            def json(s): return s.v
        if yol.endswith("/exists"):
            return R({"result": {"exists": yol.split("/")[2] in self.k}})
        if yol == "/aliases" and yontem == "GET":
            return R({"result": {"aliases": [{"alias_name": a, "collection_name": c} for a, c in self.alias.items()]}})
        if yol.endswith("/snapshots/upload"):
            self.k.add(yol.split("/")[2]); return R({})
        if yol == "/collections/aliases":
            for e in kw["json"]["actions"]:
                if "delete_alias" in e: self.alias.pop(e["delete_alias"]["alias_name"], None)
                if "create_alias" in e: self.alias[e["create_alias"]["alias_name"]] = e["create_alias"]["collection_name"]
            return R({})
        raise AssertionError((yontem, yol))


def dene(sahte, sayilar, **kw):
    ag._istek = sahte
    ag._sayilar = lambda ad: sayilar
    ag._surum = lambda: "1.19.2"
    ag._sha256 = lambda y: "x"
    with tempfile.TemporaryDirectory() as d:
        dosya = Path(d) / "vakalar_v4-1.snapshot"
        dosya.write_bytes(b"x")
        Path(str(dosya) + ".json").write_text(json.dumps(
            {"koleksiyon": "vakalar_v4", "sha256": "x", "qdrant_surumu": "1.19.2",
             "toplam": 10, "kopya": 1, "aranabilir": 9}), encoding="utf-8")
        try:
            ag.yukle(dosya, kw.get("koleksiyon"), "vakalar", kw.get("uzerine_yaz", False))
            return None
        except SystemExit as e:
            return str(e.code)


DOGRU = {"toplam": 10, "kopya": 1, "aranabilir": 9}
YANLIS = {"toplam": 7, "kopya": 1, "aranabilir": 6}

# 1) hedef zaten var -> reddedilir, yukleme ve takma ad dokunulmaz
s = Sahte({"vakalar_v4"}, {"vakalar": "vakalar_v4"}, DOGRU)
h = dene(s, DOGRU)
assert h and "zaten var" in h, h
assert not any("upload" in y for _, y in s.cagrilar) and s.alias == {"vakalar": "vakalar_v4"}
print("1 var olan koleksiyon korunuyor: tamam")

# 2) yeni koleksiyon, sayilar dogru -> takma ad dogrulamadan sonra baglanir
s = Sahte({"eski"}, {"vakalar": "eski"}, DOGRU)
assert dene(s, DOGRU) is None
assert s.alias == {"vakalar": "vakalar_v4"}
print("2 dogrulama sonrasi takma ad degisiyor: tamam")

# 3) sayilar tutmuyor -> takma ad ESKI yerinde kalir, koleksiyon silinmez
s = Sahte({"eski"}, {"vakalar": "eski"}, YANLIS)
h = dene(s, YANLIS)
assert h and "uyusmuyor" in h and "degistirilmedi" in h, h
assert s.alias == {"vakalar": "eski"} and "vakalar_v4" in s.k
assert not any(y == "/collections/aliases" for _, y in s.cagrilar)
print("3 sayilar tutmazsa takma ad ve koleksiyon korunuyor: tamam")

# 4) --uzerine-yaz bilerek kullanilirsa yine dogrulama sonrasi baglanir
s = Sahte({"vakalar_v4"}, {"vakalar": "vakalar_v4"}, YANLIS)
h = dene(s, YANLIS, uzerine_yaz=True)
assert h and "uyusmuyor" in h
print("4 --uzerine-yaz dogrulamayi atlamiyor: tamam")
print("TUM TESTLER GECTI")
