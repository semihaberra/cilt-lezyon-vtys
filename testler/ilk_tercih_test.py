# veritabani/ilk_tercih_uygula.py testleri: sahte psql, Docker gerekmez.
# Calistir:  $env:PYTHONPATH = "."; python testler\ilk_tercih_test.py
from veritabani import ilk_tercih_uygula as it


class Sahte:
    def __init__(self, mevcut="pgvector", secim_sayisi=0, satir_var=True):
        self.mevcut, self.secim, self.satir_var, self.yazilanlar = mevcut, secim_sayisi, satir_var, []

    def __call__(self, sql):
        if sql.startswith("SELECT"):
            return f"{self.mevcut}|{self.secim}\n" if self.satir_var else ""
        self.yazilanlar.append(sql)
        return "UPDATE 1\n"


def hata_bekle(fonk, tur, parca):
    try:
        fonk()
    except tur as e:
        assert parca in str(e), str(e)
        return
    raise AssertionError("hata bekleniyordu")


# 1) tercih okuma: bos/tanimsiz -> pgvector, buyuk harf/bosluk temizlenir, gecersiz -> hata
assert it.tercih_oku({}) == "pgvector"
assert it.tercih_oku({it.DEGISKEN: ""}) == "pgvector"
assert it.tercih_oku({it.DEGISKEN: "  Qdrant "}) == "qdrant"
hata_bekle(lambda: it.tercih_oku({it.DEGISKEN: "mysql"}), ValueError, "gecersiz")
hata_bekle(lambda: it.tercih_oku({it.DEGISKEN: "qdrant'; DROP TABLE x;--"}), ValueError, "gecersiz")
print("1 tercih okuma ve dogrulama: tamam")

# 2) ilk kurulum, yonetici secimi yok, deger farkli -> UPDATE yazilir
s = Sahte(mevcut="pgvector", secim_sayisi=0)
assert it.uygula("qdrant", s) == "yazildi"
assert s.yazilanlar == ["UPDATE sistem_ayari SET vektor_veritabani = 'qdrant' WHERE ayar_id = 1;"]
print("2 ilk kurulumda tercih yaziliyor: tamam")

# 3) zaten ayni deger -> UPDATE yok
s = Sahte(mevcut="pgvector", secim_sayisi=0)
assert it.uygula("pgvector", s) == "ayni" and not s.yazilanlar
print("3 ayni deger tekrar yazilmiyor: tamam")

# 4) yonetici secim yapmis (denetim kaydi var) -> HICBIR sey yazilmaz, .env degeri farkli olsa bile
s = Sahte(mevcut="qdrant", secim_sayisi=2)
assert it.uygula("pgvector", s) == "korundu" and not s.yazilanlar
print("4 yoneticinin secimi ezilmiyor: tamam")

# 5) 016 uygulanmamis (satir yok) -> anlasilir hata, yazma yok
s = Sahte(satir_var=False)
hata_bekle(lambda: it.uygula("qdrant", s), RuntimeError, "016")
assert not s.yazilanlar
print("5 satir yoksa yazilmiyor: tamam")

# 6) gecersiz tercih SQL'e hic ulasmaz
s = Sahte()
hata_bekle(lambda: it.uygula("x'; --", s), ValueError, "gecersiz")
assert not s.yazilanlar
print("6 gecersiz deger SQL'e girmiyor: tamam")
print("TUM TESTLER GECTI")
