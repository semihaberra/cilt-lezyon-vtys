# FR-69: ilk kurulumda vektor veritabani tercihini sistem_ayari tablosuna yazar.
#
# Kullanim (semayi kurduktan sonra, YALNIZCA ILK KURULUMDA bir kez):
#     python -m veritabani.ilk_tercih_uygula
#
# Tercih .env'deki VEKTOR_VERITABANI_ILK_TERCIH degiskeninden okunur (pgvector | qdrant).
# Bos ya da tanimsizsa pgvector kullanilir; gecersiz bir deger hata verir, hicbir sey yazilmaz.
# Yazma, konteynerde postgres hesabiyla yapilir: uygulama rollerine ek yetki ya da yeni
# SECURITY DEFINER fonksiyonu gerekmez (016'daki yetki yapisi aynen kalir). Uygulama bu degiskeni
# calisirken OKUMAZ, bu yuzden yeniden baslatma yoneticinin secimini ezemez.
#
# Ek guvenlik: yonetici ekranindan en az bir kez secim yapilmissa (denetim_kaydi'nda
# 'vektor_veritabani_degistirme' kaydi varsa) bu arac hicbir sey degistirmez.
import os
import subprocess
import sys

from dotenv import load_dotenv

GECERLI = ("pgvector", "qdrant")
VARSAYILAN = "pgvector"
OLAY = "vektor_veritabani_degistirme"          # 016: vektor_veritabani_degistir() bu islem turunu yazar
DEGISKEN = "VEKTOR_VERITABANI_ILK_TERCIH"


def tercih_oku(ortam) -> str:
    deger = (ortam.get(DEGISKEN) or "").strip().lower()
    if not deger:
        return VARSAYILAN
    if deger not in GECERLI:
        raise ValueError(f"{DEGISKEN}='{deger}' gecersiz; {' veya '.join(GECERLI)} olmali "
                         f"(bos birakirsan {VARSAYILAN} kullanilir).")
    return deger


def psql_ile(konteyner: str):
    def calistir(sql: str) -> str:
        r = subprocess.run(
            ["docker", "exec", "-i", konteyner, "psql", "-U", "postgres", "-d", "vtys",
             "-v", "ON_ERROR_STOP=1", "-At", "-F", "|", "-c", sql],
            capture_output=True, text=True)
        if r.returncode != 0:
            raise RuntimeError(f"psql hatasi: {r.stderr.strip()[:300]}")
        return r.stdout
    return calistir


def uygula(tercih: str, calistir) -> str:
    """Sonuc: 'yazildi', 'ayni' (zaten bu deger) ya da 'korundu' (yonetici secim yapmis)."""
    if tercih not in GECERLI:                  # SQL'e girmeden once ikinci kez dogrula
        raise ValueError(f"gecersiz tercih: {tercih}")
    durum = calistir(
        "SELECT a.vektor_veritabani, "
        f"(SELECT count(*) FROM denetim_kaydi WHERE islem_turu = '{OLAY}') "
        "FROM sistem_ayari a WHERE a.ayar_id = 1;").strip()
    if not durum:
        raise RuntimeError("sistem_ayari satiri bulunamadi; 016 numarali betik uygulanmis mi?")
    mevcut, secim_sayisi = durum.split("|")
    if int(secim_sayisi) > 0:
        return "korundu"
    if mevcut == tercih:
        return "ayni"
    calistir(f"UPDATE sistem_ayari SET vektor_veritabani = '{tercih}' WHERE ayar_id = 1;")
    return "yazildi"


def main():
    load_dotenv()
    try:
        tercih = tercih_oku(os.environ)
        sonuc = uygula(tercih, psql_ile(os.getenv("PG_KONTEYNER", "vtys_postgres")))
    except (ValueError, RuntimeError) as e:
        sys.exit(f"HATA: {e}")
    print({"yazildi": f"Ilk tercih yazildi: {tercih}",
           "ayni": f"Degisiklik yok: sistem_ayari zaten '{tercih}'.",
           "korundu": "Degistirilmedi: yonetici daha once secim yapmis, ilk kurulum tercihi uygulanmaz."}[sonuc])


if __name__ == "__main__":
    main()
