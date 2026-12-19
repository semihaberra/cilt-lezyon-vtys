"""
FR-64 içe aktarma: okuma ve kayıt denetimi birim testleri.
Veritabanı ve model gerekmez; veritabanındaki durum sahte bir nesneyle verilir.

Çalıştırma (proje kök klasöründen):
    python -m pytest testler/ice_aktar_test.py -v
"""
import json
from pathlib import Path

import numpy as np
import psycopg
import pytest

from veritabani import ice_aktar as ia


def durum(**degisen):
    temel = dict(
        teshisler={
            "melanoma": {"ad": "melanom", "kotu_huylu_mu": True},
            "nevus": {"ad": "nevüs", "kotu_huylu_mu": False},
        },
        bolgeler={"torso": "gövde"},
        modeller={},
        mevcut_goruntuler=set(),
        mevcut_yollar=set(),
        lezyonlar={},
        hastalar={},
    )
    temel.update(degisen)
    return ia.VeritabaniDurumu(**temel)


@pytest.fixture
def veri(tmp_path):
    (tmp_path / "yeni").mkdir()
    for ad in ("a.jpg", "b.jpg"):
        (tmp_path / "yeni" / ad).write_bytes(b"x")
    return tmp_path


def kayit(**degisen):
    k = {
        "goruntu_id": "ISIC_9000001", "veri_seti": "isic2020",
        "lezyon_id": "IL_9000001", "hasta_id": "IP_9000001",
        "teshis_kod": "melanoma", "dosya_yolu": "yeni/a.jpg",
        "yas": 45, "cinsiyet_kod": "female", "bolge_kod": "torso", "kotu_huylu": True,
    }
    k.update(degisen)
    return k


def denetle(kayitlar, veri, **d):
    return ia.kayitlari_denetle(kayitlar, durum(**d), veri)


# --- Kayıt denetimi -----------------------------------------------------------

def test_gecerli_kayit(veri):
    gecerli, hatalar = denetle([kayit()], veri)
    assert hatalar == []
    assert len(gecerli) == 1


def test_kotu_huylu_bos_ise_teshis_tablosundan_alinir(veri):
    gecerli, _ = denetle([kayit(kotu_huylu=None)], veri)
    assert gecerli[0][1]["kotu_huylu"] is True


@pytest.mark.parametrize("degisen, beklenen", [
    ({"yas": 130}, "0–120"),
    ({"yas": "kırk"}, "sayı"),
    ({"cinsiyet_kod": "erkek"}, "cinsiyet_kod"),
    ({"veri_seti": "isic2019"}, "veri_seti"),
    ({"hasta_id": None}, "hasta_id zorunlu"),
    ({"teshis_kod": "psoriasis"}, "teshis tablosunda yok"),
    ({"kotu_huylu": False}, "DBR-138"),
    ({"bolge_kod": "kuyruk"}, "anatomik_bolge"),
    ({"dosya_yolu": "../.env"}, "göreli"),
    ({"dosya_yolu": "C:/Windows/x.jpg"}, "göreli"),
    ({"dosya_yolu": "yeni/a.txt"}, "JPG"),
    ({"dosya_yolu": "yeni/yok.jpg"}, "bulunamadı"),
    ({"lezyon_id": None}, "lezyon_id zorunlu"),
    ({"goruntu_id": 123}, "metin olmalı"),
    ({"tani": "x"}, "tanımsız alan"),
])
def test_hatali_alan(veri, degisen, beklenen):
    gecerli, hatalar = denetle([kayit(**degisen)], veri)
    assert gecerli == []
    assert len(hatalar) == 1
    assert hatalar[0].kayit_no == 1
    assert beklenen in hatalar[0].neden


def test_veritabaninda_olan_goruntu_reddedilir(veri):
    _, hatalar = denetle([kayit()], veri, mevcut_goruntuler={"ISIC_9000001"})
    assert "zaten var" in hatalar[0].neden


def test_veritabaninda_olan_dosya_yolu_reddedilir(veri):
    _, hatalar = denetle([kayit()], veri, mevcut_yollar={"yeni/a.jpg"})
    assert "zaten kayıtlı" in hatalar[0].neden


def test_dosyada_tekrarlanan_kimlik_ikinci_kayitta_raporlanir(veri):
    gecerli, hatalar = denetle([kayit(), kayit(dosya_yolu="yeni/b.jpg")], veri)
    assert [no for no, _ in gecerli] == [1]
    assert hatalar[0].kayit_no == 2
    assert "1. kayıtta" in hatalar[0].neden


def test_dosya_icinde_celiskili_lezyon(veri):
    ikinci = kayit(goruntu_id="ISIC_9000002", dosya_yolu="yeni/b.jpg",
                   teshis_kod="nevus", kotu_huylu=None)
    gecerli, hatalar = denetle([kayit(), ikinci], veri)
    assert [no for no, _ in gecerli] == [1]
    assert hatalar[0].kayit_no == 2
    assert "teshis_kod" in hatalar[0].neden


def test_lezyon_veritabaniyla_celisirse_reddedilir(veri):
    db = {"IL_9000001": (False, "IP_9000001", "nevus", "torso")}
    _, hatalar = denetle([kayit()], veri, lezyonlar=db)
    assert "veritabanındakiyle çelişiyor" in hatalar[0].neden


def test_bos_deger_veritabanindaki_dolu_degerle_cakisir(veri):
    # toplu_yukle'deki kural: dosyada boş, veritabanında dolu ise çelişki
    db = {"IL_9000001": (True, "IP_9000001", "melanoma", "torso")}
    _, hatalar = denetle([kayit(bolge_kod=None)], veri, lezyonlar=db)
    assert "bolge_kod" in hatalar[0].neden


def test_ayni_lezyonun_yeni_goruntusu_kabul_edilir(veri):
    db = {"IL_9000001": (True, "IP_9000001", "melanoma", "torso")}
    gecerli, hatalar = denetle([kayit()], veri, lezyonlar=db,
                               hastalar={"IP_9000001": ("female", "isic2020")})
    assert hatalar == [] and len(gecerli) == 1


def test_hasta_cinsiyeti_veritabaniyla_celisirse_reddedilir(veri):
    _, hatalar = denetle([kayit()], veri, hastalar={"IP_9000001": ("male", "isic2020")})
    assert "hasta IP_9000001" in hatalar[0].neden


# --- Aynı lezyon iki veri setinde olamaz (FR-49 ile aynı kural) ----------------

def test_ayni_lezyon_dosyada_iki_veri_setinde_olamaz(veri):
    ikinci = kayit(goruntu_id="ISIC_9000002", dosya_yolu="yeni/b.jpg",
                   veri_seti="ham10000", hasta_id=None)
    gecerli, hatalar = denetle([kayit(), ikinci], veri)
    assert [no for no, _ in gecerli] == [1]
    assert hatalar[0].kayit_no == 2
    assert "iki veri setinde" in hatalar[0].neden


def test_lezyon_veritabaninda_baska_veri_setindeyse_reddedilir(veri):
    _, hatalar = denetle([kayit()], veri,
                         lezyon_veri_setleri={"IL_9000001": {"ham10000"}})
    assert "iki veri setinde" in hatalar[0].neden


# --- Ayıklamadan sonra tutarlılık yeniden denetlenir (--gecerlileri-yukle) -----

def test_ayiklamadan_sonra_tutarlilik_yeniden_denetlenir(veri):
    # Veritabanında lezyonun bölgesi dolu. İki kayıt birlikte tutarlı: birinin
    # bölgesi dolu, ötekininki boş, birleşen değer veritabanıyla aynı.
    d = durum(lezyonlar={"IL_9000001": (True, "IP_9000001", "melanoma", "torso")},
              hastalar={"IP_9000001": ("female", "isic2020")})
    ikinci = kayit(goruntu_id="ISIC_9000002", dosya_yolu="yeni/b.jpg", bolge_kod=None)
    gecerli, hatalar = ia.kayitlari_denetle([kayit(), ikinci], d, veri)
    assert hatalar == [] and len(gecerli) == 2

    # Bölgesi dolu olan kaydın görüntüsü bozuk çıkıp ayıklandı: kalan kayıt
    # tek başına veritabanıyla çelişir (bölge boş) ve yazılmamalıdır.
    hatalar = []
    kalan = ia.tutarliligi_kararlilastir([gecerli[1]], d, hatalar)
    assert kalan == []
    assert hatalar[0].kayit_no == 2
    assert "bolge_kod" in hatalar[0].neden


# --- Yedek hedefi = yazılan veritabanı ------------------------------------------

def test_yedek_hedefi_farkli_veritabaniysa_durur(monkeypatch):
    monkeypatch.setattr(ia, "_dsn_kimligi", lambda dsn: ("7400000000000000001", "vtys"))
    monkeypatch.setattr(ia, "_konteyner_kimligi", lambda k, v: ("7400000000000000002", "vtys"))
    with pytest.raises(ia.IceAktarmaHatasi, match="aynı veritabanı değil"):
        ia.hedef_denetle("dsn", "vtys-test", "vtys")


def test_yedek_hedefi_ayni_veritabaniysa_devam_eder(monkeypatch):
    monkeypatch.setattr(ia, "_dsn_kimligi", lambda dsn: ("7400000000000000001", "vtys"))
    monkeypatch.setattr(ia, "_konteyner_kimligi", lambda k, v: ("7400000000000000001", "vtys"))
    ia.hedef_denetle("dsn", "vtys-test", "vtys")


# --- Dosya okuma ----------------------------------------------------------------

def test_json_liste_olmali(tmp_path):
    yol = tmp_path / "v.json"
    yol.write_text('{"goruntu_id": "x"}', encoding="utf-8")
    with pytest.raises(ia.IceAktarmaHatasi, match="listesi"):
        ia.dosya_oku(yol)


def test_bozuk_json_satir_numarasiyla_raporlanir(tmp_path):
    yol = tmp_path / "v.json"
    yol.write_text('[\n {"goruntu_id": "x",}\n]', encoding="utf-8")
    with pytest.raises(ia.IceAktarmaHatasi, match="satır 2"):
        ia.dosya_oku(yol)


def test_desteklenmeyen_uzanti(tmp_path):
    yol = tmp_path / "v.csv"
    yol.write_text("a,b", encoding="utf-8")
    with pytest.raises(ia.IceAktarmaHatasi, match="json veya .xml"):
        ia.dosya_oku(yol)


XML_GECERLI = """<?xml version="1.0" encoding="UTF-8"?>
<vakalar>
  <vaka>
    <goruntu_id>ISIC_9000001</goruntu_id>
    <veri_seti>isic2020</veri_seti>
    <lezyon_id>IL_9000001</lezyon_id>
    <hasta_id>IP_9000001</hasta_id>
    <teshis_kod>melanoma</teshis_kod>
    <dosya_yolu>yeni/a.jpg</dosya_yolu>
    <yas>45</yas>
    <cinsiyet_kod>female</cinsiyet_kod>
    <bolge_kod>torso</bolge_kod>
    <kotu_huylu>true</kotu_huylu>
  </vaka>
</vakalar>
"""


def test_xml_okunur_ve_denetlenir(veri):
    yol = veri / "v.xml"
    yol.write_text(XML_GECERLI, encoding="utf-8")
    ham = ia.dosya_oku(yol)
    gecerli, hatalar = ia.kayitlari_denetle(ham, durum(), veri)
    assert hatalar == []
    assert gecerli[0][1]["yas"] == 45.0
    assert gecerli[0][1]["kotu_huylu"] is True


def test_xml_dis_varlik_saldirisi_reddedilir(tmp_path):
    yol = tmp_path / "v.xml"
    yol.write_text(
        '<?xml version="1.0"?>\n'
        '<!DOCTYPE vakalar [<!ENTITY gizli SYSTEM "file:///etc/passwd">]>\n'
        '<vakalar><vaka><goruntu_id>&gizli;</goruntu_id></vaka></vakalar>',
        encoding="utf-8")
    with pytest.raises(ia.IceAktarmaHatasi, match="DTD"):
        ia.dosya_oku(yol)


def test_xml_kok_vakalar_olmali(tmp_path):
    yol = tmp_path / "v.xml"
    yol.write_text("<kayitlar><vaka/></kayitlar>", encoding="utf-8")
    with pytest.raises(ia.IceAktarmaHatasi, match="<vakalar>"):
        ia.dosya_oku(yol)


def test_xml_tekrarlanan_alan_kayit_hatasi_olur(veri):
    yol = veri / "v.xml"
    yol.write_text(
        "<vakalar><vaka><goruntu_id>A</goruntu_id><goruntu_id>B</goruntu_id></vaka></vakalar>",
        encoding="utf-8")
    _, hatalar = ia.kayitlari_denetle(ia.dosya_oku(yol), durum(), veri)
    assert hatalar[0].kayit_no == 1
    assert "birden çok kez" in hatalar[0].neden


def test_wsl_baslaticisi_bash_olarak_kullanilmaz(monkeypatch):
    # Windows'ta "bash" adı System32'deki WSL başlatıcısına gidebilir; yedek alınamaz
    monkeypatch.setenv("YEDEK_BASH", r"C:\Windows\System32\bash.exe")
    with pytest.raises(ia.IceAktarmaHatasi, match="WSL"):
        ia._bash_bul()


# --- Yazma sonucu ve vektör klasörü (DBR-115) ---------------------------------

def _klasor(tmp_path):
    k = tmp_path / "ice_aktarma" / "deneme"
    k.mkdir(parents=True)
    (k / "kimlikler.csv").write_text("sira,goruntu_id\n", encoding="utf-8")
    return k


def _hata_veren(tur):
    def yaz():
        raise tur("deneme")
    return yaz


def test_geri_alinan_yazmada_klasor_silinir(tmp_path, capsys):
    k = _klasor(tmp_path)
    with pytest.raises(ia.YazmaGeriAlindi):
        ia.yaz_ve_isaretle(k, _hata_veren(ia.YazmaGeriAlindi))
    assert not k.exists()
    assert "silindi:" in capsys.readouterr().out


def test_silinemeyen_klasor_icin_silindi_denmez(tmp_path, capsys, monkeypatch):
    k = _klasor(tmp_path)

    def silinemez(_yol):
        raise PermissionError("kilitli")

    monkeypatch.setattr(ia.shutil, "rmtree", silinemez)
    with pytest.raises(ia.YazmaGeriAlindi):
        ia.yaz_ve_isaretle(k, _hata_veren(ia.YazmaGeriAlindi))
    cikti = capsys.readouterr().out
    assert k.exists()
    assert "silinemedi" in cikti
    assert "silindi:" not in cikti


def test_dogrulanamayan_yazmada_klasor_korunur_ama_hazir_degil(tmp_path):
    k = _klasor(tmp_path)
    with pytest.raises(ia.YazmaSonrasiDogrulamaHatasi):
        ia.yaz_ve_isaretle(k, _hata_veren(ia.YazmaSonrasiDogrulamaHatasi))
    assert (k / "kimlikler.csv").exists()
    assert (k / ia.DOGRULANMADI_DOSYASI).exists()
    assert not (k / ia.HAZIR_DOSYASI).exists()


def test_dogrulanan_yazmada_klasor_hazir_isaretlenir(tmp_path):
    k = _klasor(tmp_path)
    assert ia.yaz_ve_isaretle(k, lambda: 3) == 3
    assert (k / ia.HAZIR_DOSYASI).exists()
    assert not (k / ia.DOGRULANMADI_DOSYASI).exists()


# --- Commit sonucu belirsizse klasör korunur (Nehir #27) ------------------------

@pytest.mark.parametrize("sqlstate, belirsiz", [
    (None, True),        # sunucudan cevap gelmedi
    ("08006", True),     # bağlantı koptu
    ("57P01", True),     # sunucu kapatılıyor
    ("40003", True),     # işlemin sonucu bilinmiyor
    ("23505", False),    # sunucu hata bildirdi: işlem geri alındı
    ("22P02", False),    # geçersiz değer: işlem geri alındı
    ("40001", False),    # serileştirme hatası: sunucu geri aldı
])
def test_sonuc_belirsiz_mi(sqlstate, belirsiz):
    assert ia.sonuc_belirsiz_mi(sqlstate) is belirsiz


@pytest.mark.parametrize("kisit, beklenen", [
    ("goruntu_pkey", "görüntü kimliği"),
    ("uq_goruntu_dosya_yolu", "dosya yolu"),
    ("baska_kisit", "kısıt: baska_kisit"),
    (None, "kısıt: bilinmiyor"),
])
def test_benzersizlik_mesaji_kisita_gore(kisit, beklenen):
    mesaj = ia.benzersizlik_mesaji(kisit)
    assert beklenen in mesaj
    assert "23505" in mesaj and "geri alındı" in mesaj


class _SahteDepo:
    def __init__(self, hata):
        self.hata = hata

    def toplu_yukle(self, kayitlar, yalnizca_yeni=False):
        raise self.hata


def _yazmayi_dene(monkeypatch, hata):
    monkeypatch.setattr(ia, "PgvectorDeposu", lambda dsn: _SahteDepo(hata))
    ia.postgresqle_yaz([], {}, durum(), "dsn")


def test_baglanti_koparsa_sonuc_belirsiz_sayilir(monkeypatch):
    with pytest.raises(ia.YazmaSonucuBelirsiz, match="onaylanmış da olabilir"):
        _yazmayi_dene(monkeypatch, psycopg.OperationalError("baglanti koptu"))


def test_sunucu_kapanirken_sonuc_belirsiz_sayilir(monkeypatch):
    with pytest.raises(ia.YazmaSonucuBelirsiz, match="57P01"):
        _yazmayi_dene(monkeypatch, psycopg.errors.AdminShutdown("kapaniyor"))


def test_benzersizlik_hatasi_kesin_geri_alma_sayilir(monkeypatch):
    with pytest.raises(ia.YazmaGeriAlindi, match="23505"):
        _yazmayi_dene(monkeypatch, psycopg.errors.UniqueViolation("zaten var"))


def test_sunucu_hatasi_kesin_geri_alma_sayilir(monkeypatch):
    with pytest.raises(ia.YazmaGeriAlindi, match="22P02"):
        _yazmayi_dene(monkeypatch, psycopg.errors.InvalidTextRepresentation("gecersiz"))


def test_sonucu_belirsiz_yazmada_klasor_korunur_ama_hazir_degil(tmp_path, capsys):
    k = _klasor(tmp_path)
    with pytest.raises(ia.YazmaSonucuBelirsiz):
        ia.yaz_ve_isaretle(k, _hata_veren(ia.YazmaSonucuBelirsiz))
    assert (k / "kimlikler.csv").exists()
    assert (k / ia.DOGRULANMADI_DOSYASI).exists()
    assert not (k / ia.HAZIR_DOSYASI).exists()
    assert "silindi" not in capsys.readouterr().out


def test_yazma_ctrl_c_ile_kesilirse_klasor_korunur(tmp_path):
    k = _klasor(tmp_path)
    with pytest.raises(KeyboardInterrupt):
        ia.yaz_ve_isaretle(k, _hata_veren(KeyboardInterrupt))
    assert (k / "kimlikler.csv").exists()
    assert "Ctrl+C" in (k / ia.DOGRULANMADI_DOSYASI).read_text(encoding="utf-8")
    assert not (k / ia.HAZIR_DOSYASI).exists()


# --- Qdrant dosyası: ust_veri.parquet ile aynı sütunlar ---------------------------

# 17 Aralık'ta veri/ust_veri.parquet'ten okunan sütunlar, aynı sırayla
PARQUET_SUTUNLARI = [
    "goruntu_id", "veri_seti", "dosya_yolu", "hasta_id", "lezyon_id", "yas",
    "cinsiyet_kod", "bolge_kod", "bolge_orijinal", "teshis_kod", "teshis_orijinal",
    "kotu_huylu", "teshis", "bolge", "cinsiyet", "dosya_var", "kopya_asil_id", "kopya_mi",
]


def test_ust_veri_kaydi_parquet_sutunlariyla_ayni(veri):
    gecerli, _ = denetle([kayit()], veri)
    k = gecerli[0][1]
    k["genislik"], k["yukseklik"] = 512, 384
    satir = ia.ust_veri_kaydi(k, durum())
    assert list(satir) == PARQUET_SUTUNLARI + ["genislik", "yukseklik"]
    assert satir["teshis"] == "melanom"
    assert satir["bolge"] == "gövde"
    assert satir["cinsiyet"] == "kadın"
    assert satir["teshis_orijinal"] == "melanoma"
    assert satir["bolge_orijinal"] == "torso"
    assert satir["kopya_mi"] is False and satir["kopya_asil_id"] is None
    assert satir["dosya_var"] is True


def test_bos_cinsiyet_ve_bolgenin_adi_da_bos(veri):
    gecerli, _ = denetle([kayit(cinsiyet_kod=None, bolge_kod=None)], veri)
    k = gecerli[0][1]
    k["genislik"] = k["yukseklik"] = 300
    satir = ia.ust_veri_kaydi(k, durum())
    assert satir["cinsiyet"] is None
    assert satir["bolge"] is None and satir["bolge_orijinal"] is None


def test_kayitlar_json_kimlikler_ve_vektorlerle_ayni_sirada(tmp_path, veri):
    ikinci = kayit(goruntu_id="ISIC_9000002", dosya_yolu="yeni/b.jpg")
    gecerli, hatalar = denetle([kayit(), ikinci], veri)
    assert hatalar == []
    for _, k in gecerli:
        k["genislik"] = k["yukseklik"] = 300
    vektorler = {ad: np.zeros((2, 512), dtype=np.float32) for ad in ia.MODEL_ADLARI}

    klasor = ia.vektorleri_kaydet(gecerli, vektorler, durum(), tmp_path, Path("deneme.json"))

    csv_kimlikleri = [
        satir.split(",")[1]
        for satir in (klasor / "kimlikler.csv").read_text(encoding="utf-8").splitlines()[1:]
    ]
    kayitlar = json.loads((klasor / "kayitlar.json").read_text(encoding="utf-8"))
    assert csv_kimlikleri == [r["goruntu_id"] for r in kayitlar] == ["ISIC_9000001", "ISIC_9000002"]
    assert list(kayitlar[0]) == PARQUET_SUTUNLARI + ["genislik", "yukseklik"]
    for ad in ia.MODEL_ADLARI:
        assert np.load(klasor / f"vektorler_{ad}.npy").shape == (2, 512)
