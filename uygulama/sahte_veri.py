"""Gecici test verileri. Nehir'in Kullanici tablosu hazir olunca silinecek."""
import bcrypt

def _ozet(sifre):
    # Sifreyi geri cevrilemeyen bir ozete donusturur (NFR-06).
    return bcrypt.hashpw(sifre.encode(), bcrypt.gensalt()).decode()

KULLANICILAR = {
    "hekim@test.com":    {"id": 1, "ad": "Dr. Ayşe Yılmaz",  "rol": "hekim",    "aktif": True,  "sifre_ozeti": _ozet("hekim123")},
    "hasta@test.com":    {"id": 2, "ad": "Mehmet Demir",     "rol": "hasta",    "aktif": True,  "sifre_ozeti": _ozet("hasta123")},
    "yonetici@test.com": {"id": 3, "ad": "Sistem Yöneticisi", "rol": "yonetici", "aktif": True,  "sifre_ozeti": _ozet("yonetici123")},
    "pasif@test.com":    {"id": 4, "ad": "Pasif Hekim",      "rol": "hekim",    "aktif": False, "sifre_ozeti": _ozet("pasif123")},
}