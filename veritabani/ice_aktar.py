"""
FR-64: Yeni vaka kayıtlarının JSON veya XML dosyasından içe aktarılması.

Kullanım (proje kök klasöründen):
    python -m veritabani.ice_aktar vakalar.json                    # yalnızca denetim, yazmaz
    python -m veritabani.ice_aktar vakalar.xml --uygula --yedek-konteyner vtys-test
    python -m veritabani.ice_aktar vakalar.json --uygula --yedeksiz  # yalnızca deneme ortamı

Dosya biçimi (alanlar üst veri dosyasıyla aynı):
    Zorunlu      : goruntu_id, veri_seti, lezyon_id, teshis_kod, dosya_yolu
    İsteğe bağlı : hasta_id (isic2020'de zorunlu), yas, cinsiyet_kod, bolge_kod, kotu_huylu
    JSON : kayıtların listesi        [ {"goruntu_id": "...", ...}, ... ]
    XML  : <vakalar><vaka><goruntu_id>...</goruntu_id>...</vaka></vakalar>
    dosya_yolu veri/ klasörüne göre yazılır (ör. isic512/train/ISIC_0000000.jpg).

Akış:
    0. --uygula ile yedek alınacaksa önce POSTGRES_DSN'in ve yedek konteynerinin
       AYNI veritabanını gösterdiği denetlenir (kurulum kimliği + veritabanı adı).
    1. Dosya okunur; XML dış varlık saldırılarına karşı defusedxml ile, DTD yasak.
    2. Her kayıt denetlenir; hatalar kayıt numarası ve nedeniyle raporlanır.
       Kurallar şema kısıtlarıyla ve veritabanındaki mevcut kayıtlarla aynıdır.
       Aynı lezyon kimliği iki veri setinde olamaz (dosyada ya da veritabanında).
    3. Görüntüler açılır. Ayıklanan kayıt olursa lezyon/hasta tutarlılığı kalan
       kayıtlarla yeniden denetlenir; yeni kayıt ayıklanmayana kadar tekrarlanır.
    4. İki modelle vektörler üretilir (FR-02).
    5. Tek hatalı kayıt bile varsa hiçbir şey yazılmaz (--gecerlileri-yukle ile
       yalnızca geçerliler yüklenir).
    6. --uygula: önce yedek alınır (NFR-15), vektörler veri/ice_aktarma/ altına
       kaydedilir, kayıtlar tek işlemle PostgreSQL'e yazılır (NFR-14). Görüntü ve
       vektör satırları ON CONFLICT olmadan eklenir: denetimden sonra aynı kimlik
       ya da aynı dosya yolu (019) eklenmişse işlem geri alınır, var olan
       vektörlerin üzerine yazılmaz.
       Vektör klasörü (DBR-115): yazma kesin olarak geri alınırsa silinir.
       Sonuç belirsizse (commit sırasında bağlantı koptu, sunucu kapandı, Ctrl+C)
       ya da yazma onaylanıp sonraki sayı denetimi tutmazsa klasör korunur ve
       DOGRULANMADI.txt ile işaretlenir. Yalnızca doğrulanmış yazmada klasöre hazir.txt yazılır;
       Qdrant yükleyicisi yalnızca hazir.txt olan klasörleri yüklemelidir.
Qdrant'a ekleme, kaydedilen vektör dosyasından Sürüm B yükleyicisiyle yapılır.
kayitlar.json, ust_veri.parquet ile aynı sütun adlarını ve sırasını taşır
(+ genislik, yukseklik); PostgreSQL'e yazılan değerler de aynı fonksiyondan gelir.

Gerekenler (.env): POSTGRES_DSN (denetim modunda da okuma için gerekir).
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import os
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path, PurePosixPath

import numpy as np
import psycopg
from defusedxml import DefusedXmlException
from defusedxml.ElementTree import ParseError
from defusedxml.ElementTree import parse as guvenli_xml_oku
from dotenv import load_dotenv
from PIL import Image
from psycopg import errors
from psycopg.rows import dict_row

from veritabani.depo import Filtre
from veritabani.pgvector_depo import PgvectorDeposu

load_dotenv()

ZORUNLU = ("goruntu_id", "veri_seti", "lezyon_id", "teshis_kod", "dosya_yolu")
ISTEGE_BAGLI = ("hasta_id", "yas", "cinsiyet_kod", "bolge_kod", "kotu_huylu")
ALANLAR = ZORUNLU + ISTEGE_BAGLI
METIN_ALANLARI = ("goruntu_id", "veri_seti", "lezyon_id", "hasta_id",
                  "teshis_kod", "dosya_yolu", "cinsiyet_kod", "bolge_kod")

VERI_SETLERI = ("isic2020", "ham10000")          # ck_goruntu_veri_seti
CINSIYETLER = ("male", "female")                 # ck_goruntu_cinsiyet_kod
UZANTILAR = (".jpg", ".jpeg", ".png")            # FR-20
EN_KISA_KENAR = 224                              # FR-23
KIMLIK_UZUNLUGU = 255                            # VARCHAR(255)
MODEL_ADLARI = ("clip", "biomedclip")
TOPLU_BOYU = 32
KOPYA_UYARI_ESIGI = 0.99
YEDEK_BETIGI = Path("veritabani") / "yedekleme" / "yedekle.sh"
HAZIR_DOSYASI = "hazir.txt"                 # yalnızca doğrulanmış yazmada
DOGRULANMADI_DOSYASI = "DOGRULANMADI.txt"   # sonucu belirsiz ya da doğrulanamadı

# 23505'te hangi kısıtın tetiklendiği. PostgreSQL'in hata metni sunucunun dil
# ayarına göre değişir ("Key" / "Anahtar"); kısıt adı değişmez.
GORUNTU_KIMLIK_KISITI = "goruntu_pkey"        # 002: goruntu_id PRIMARY KEY (varsayılan ad)
DOSYA_YOLU_KISITI = "uq_goruntu_dosya_yolu"   # 019: UNIQUE (dosya_yolu)

# Bu SQLSTATE'lerde işlemin akıbeti bilinemez: 08 bağlantı hataları,
# 57 sunucu kapanması / işlem iptali, 40003 "işlemin sonucu bilinmiyor".
# sqlstate'in hiç olmaması da (sunucudan cevap gelmedi) belirsizdir.
BELIRSIZ_SQLSTATE_SINIFLARI = ("08", "57")
BELIRSIZ_SQLSTATELER = ("40003",)

# lezyon tablosundaki sırayla (toplu_yukle ile aynı)
LEZYON_ALANLARI = ("kotu_huylu", "hasta_id", "teshis_kod", "bolge_kod")
# kaynak_hasta tablosundaki sırayla (cinsiyet, kaynak_veri_seti)
HASTA_ALANLARI = ("cinsiyet_kod", "veri_seti")

# ust_veri.parquet'in sütunları, aynı sırayla (17 Aralık'ta parquet'ten okundu).
# kayitlar.json bu adlarla yazılır; Qdrant yükleyicisi ana veriyle aynı kodu kullanabilir.
UST_VERI_SUTUNLARI = (
    "goruntu_id", "veri_seti", "dosya_yolu", "hasta_id", "lezyon_id", "yas",
    "cinsiyet_kod", "bolge_kod", "bolge_orijinal", "teshis_kod", "teshis_orijinal",
    "kotu_huylu", "teshis", "bolge", "cinsiyet", "dosya_var", "kopya_asil_id", "kopya_mi",
)
CINSIYET_ADLARI = {"male": "erkek", "female": "kadın"}

# Kurulum kimliği her initdb'de benzersizdir: iki konteyner aynı adı
# taşıyabilir, aynı kimliği taşıyamaz.
KIMLIK_SORGUSU = (
    "SELECT system_identifier::text AS kume, current_database() AS vt "
    "FROM pg_control_system()"
)


class IceAktarmaHatasi(Exception):
    """Dosya veya ortam düzeyinde, işlemi tümüyle durduran hata."""


class YazmaGeriAlindi(IceAktarmaHatasi):
    """PostgreSQL işlemi kesin olarak geri alındı (sunucu hata bildirdi ya da hata
    commit'ten önce çıktı); veritabanına hiçbir kayıt yazılmadı."""


class YazmaSonucuBelirsiz(IceAktarmaHatasi):
    """PostgreSQL'den işlemin sonucu alınamadı (ör. commit sırasında bağlantı koptu);
    kayıtlar veritabanında olabilir de olmayabilir de."""


class YazmaSonrasiDogrulamaHatasi(IceAktarmaHatasi):
    """İşlem onaylandı ama sonraki sayı denetimi tutmadı ya da yapılamadı;
    kayıtlar veritabanında olabilir."""


@dataclass
class Hata:
    kayit_no: int
    goruntu_id: str | None
    neden: str


@dataclass
class VeritabaniDurumu:
    teshisler: dict          # teshis_id -> {"ad": ..., "kotu_huylu_mu": ...}
    bolgeler: dict           # bolge_id -> ad
    modeller: dict           # model adı (küçük harf) -> {"surum": ..., "vektor_boyutu": ...}
    mevcut_goruntuler: set   # dosyadaki kimliklerden veritabanında olanlar
    mevcut_yollar: set       # dosyadaki yollardan veritabanında olanlar
    lezyonlar: dict          # lezyon_id -> (kotu_huylu, hasta_id, teshis_id, bolge_id)
    hastalar: dict           # hasta_id -> (cinsiyet, kaynak_veri_seti)
    # lezyon_id -> {veri_seti, ...}: lezyonun veritabanındaki görüntülerinin veri setleri
    lezyon_veri_setleri: dict = field(default_factory=dict)


# ---------------------------------------------------------------------------
# 1. Dosya okuma
# ---------------------------------------------------------------------------

def dosya_oku(yol: Path) -> list:
    if not yol.is_file():
        raise IceAktarmaHatasi(f"Dosya bulunamadı: {yol}")
    uzanti = yol.suffix.lower()
    if uzanti == ".json":
        return json_oku(yol)
    if uzanti == ".xml":
        return xml_oku(yol)
    raise IceAktarmaHatasi("Yalnızca .json veya .xml uzantılı dosya içe aktarılabilir.")


def json_oku(yol: Path) -> list:
    try:
        with yol.open(encoding="utf-8-sig") as f:
            veri = json.load(f)
    except UnicodeDecodeError:
        raise IceAktarmaHatasi("JSON dosyası UTF-8 kodlamalı olmalı.") from None
    except json.JSONDecodeError as h:
        raise IceAktarmaHatasi(
            f"JSON okunamadı (satır {h.lineno}, sütun {h.colno}): {h.msg}") from None
    if not isinstance(veri, list):
        raise IceAktarmaHatasi('JSON dosyası kayıtların listesi olmalı: [ {...}, {...} ]')
    return veri


def xml_oku(yol: Path) -> list:
    """<vaka> öğelerini sözlüğe çevirir. Bir <vaka> okunamıyorsa listede onun yerine
    hata metni durur; böylece hata o kaydın numarasıyla raporlanır."""
    try:
        kok = guvenli_xml_oku(str(yol), forbid_dtd=True).getroot()
    except DefusedXmlException:
        raise IceAktarmaHatasi(
            "XML dosyasında DTD veya varlık (entity) tanımı var; "
            "güvenlik nedeniyle okunmadı.") from None
    except ParseError as h:
        raise IceAktarmaHatasi(f"XML okunamadı: {h}") from None

    if kok.tag != "vakalar":
        raise IceAktarmaHatasi(f"XML kök öğesi <vakalar> olmalı, <{kok.tag}> bulundu.")

    kayitlar = []
    for vaka in kok:
        if vaka.tag != "vaka":
            kayitlar.append(f"<vakalar> altında yalnızca <vaka> olabilir, <{vaka.tag}> bulundu")
            continue
        kayit, sorun = {}, None
        for alan in vaka:
            if len(alan):
                sorun = f"<{alan.tag}> öğesinin içinde başka öğe olmamalı"
            elif alan.tag in kayit:
                sorun = f"<{alan.tag}> alanı birden çok kez yazılmış"
            kayit[alan.tag] = alan.text
        kayitlar.append(sorun if sorun else kayit)
    return kayitlar


# ---------------------------------------------------------------------------
# 2. Değer dönüştürme
# ---------------------------------------------------------------------------

def _bos(deger) -> bool:
    return deger is None or (isinstance(deger, str) and not deger.strip())


def _metin(deger, alan: str, sorun: list) -> str | None:
    if deger is None:
        return None
    if not isinstance(deger, str):
        sorun.append(f"{alan} metin olmalı")
        return None
    deger = deger.strip()
    if len(deger) > KIMLIK_UZUNLUGU:
        sorun.append(f"{alan} en fazla {KIMLIK_UZUNLUGU} karakter olabilir")
    return deger or None


def _yas(deger, sorun: list) -> float | None:
    if _bos(deger):
        return None
    if isinstance(deger, bool):
        sorun.append("yaş sayı olmalı")
        return None
    try:
        yas = float(deger)
    except (TypeError, ValueError):
        sorun.append(f"yaş sayı olmalı ({deger!r})")
        return None
    if not math.isfinite(yas) or not 0 <= yas <= 120:
        sorun.append(f"yaş {deger}; 0–120 arasında olmalı")
        return None
    return yas


def _mantiksal(deger, sorun: list) -> bool | None:
    if _bos(deger):
        return None
    if isinstance(deger, bool):
        return deger
    if isinstance(deger, str):
        k = deger.strip().lower()
        if k in ("true", "1", "evet"):
            return True
        if k in ("false", "0", "hayir", "hayır"):
            return False
    sorun.append(f"kotu_huylu true veya false olmalı ({deger!r})")
    return None


def _yol_normalle(yol: str) -> str:
    return PurePosixPath(yol.strip().replace("\\", "/")).as_posix()


def _yol_sorunu(yol: str) -> str | None:
    p = PurePosixPath(yol.replace("\\", "/"))
    if p.is_absolute() or ".." in p.parts or ":" in yol:
        return "dosya_yolu veri/ klasörüne göre göreli olmalı (.. ve mutlak yol kullanılamaz)"
    if p.suffix.lower() not in UZANTILAR:
        return "dosya_yolu yalnızca JPG veya PNG dosyası olabilir"
    return None


def _tam_yol(veri_klasoru: Path, yol: str) -> Path:
    return veri_klasoru.joinpath(*PurePosixPath(yol).parts)


# ---------------------------------------------------------------------------
# 3. Veritabanındaki durum (yalnızca okuma)
# ---------------------------------------------------------------------------

def durum_oku(dsn: str, ham_kayitlar: list) -> VeritabaniDurumu:
    def topla(alan, donustur=lambda s: s):
        return sorted({
            donustur(k[alan].strip())
            for k in ham_kayitlar
            if isinstance(k, dict) and isinstance(k.get(alan), str) and k[alan].strip()
        })

    with psycopg.connect(dsn, row_factory=dict_row) as con:
        con.read_only = True

        teshisler = {
            r["teshis_id"]: {"ad": r["ad"], "kotu_huylu_mu": r["kotu_huylu_mu"]}
            for r in con.execute("SELECT teshis_id, ad, kotu_huylu_mu FROM teshis")
        }
        bolgeler = {
            r["bolge_id"]: r["ad"]
            for r in con.execute("SELECT bolge_id, ad FROM anatomik_bolge")
        }

        modeller = {}
        for r in con.execute(
            "SELECT LOWER(ad) AS ad, surum, vektor_boyutu FROM model WHERE LOWER(ad) = ANY(%s)",
            (list(MODEL_ADLARI),)
        ):
            if r["ad"] in modeller:
                raise IceAktarmaHatasi(f"model tablosunda '{r['ad']}' birden çok kez var.")
            modeller[r["ad"]] = r

        mevcut_goruntuler = {
            r["goruntu_id"] for r in con.execute(
                "SELECT goruntu_id FROM goruntu WHERE goruntu_id = ANY(%s)",
                (topla("goruntu_id"),))
        }
        mevcut_yollar = {
            r["dosya_yolu"] for r in con.execute(
                "SELECT dosya_yolu FROM goruntu WHERE dosya_yolu = ANY(%s)",
                (topla("dosya_yolu", _yol_normalle),))
        }
        lezyonlar = {
            r["lezyon_id"]: (r["kotu_huylu"], r["hasta_id"], r["teshis_id"], r["bolge_id"])
            for r in con.execute(
                "SELECT lezyon_id, kotu_huylu, hasta_id, teshis_id, bolge_id "
                "FROM lezyon WHERE lezyon_id = ANY(%s)",
                (topla("lezyon_id"),))
        }
        hastalar = {
            r["hasta_id"]: (r["cinsiyet"], r["kaynak_veri_seti"])
            for r in con.execute(
                "SELECT hasta_id, cinsiyet, kaynak_veri_seti "
                "FROM kaynak_hasta WHERE hasta_id = ANY(%s)",
                (topla("hasta_id"),))
        }
        # lezyon tablosunda veri seti yok; lezyonun mevcut görüntülerine bakılır
        lezyon_veri_setleri: dict = {}
        for r in con.execute(
            "SELECT lezyon_id, veri_seti FROM goruntu "
            "WHERE lezyon_id = ANY(%s) GROUP BY lezyon_id, veri_seti",
            (topla("lezyon_id"),)
        ):
            lezyon_veri_setleri.setdefault(r["lezyon_id"], set()).add(r["veri_seti"])

    return VeritabaniDurumu(teshisler, bolgeler, modeller, mevcut_goruntuler,
                            mevcut_yollar, lezyonlar, hastalar, lezyon_veri_setleri)


# ---------------------------------------------------------------------------
# 4. Kayıt denetimi
# ---------------------------------------------------------------------------

def kayitlari_denetle(ham_kayitlar: list, durum: VeritabaniDurumu,
                      veri_klasoru: Path) -> tuple[list, list]:
    """Geçerli kayıtları [(kayıt no, kayıt)] ve hataları [Hata] olarak döndürür."""
    hatalar: list[Hata] = []
    adaylar = []
    ilk_kimlik: dict[str, int] = {}
    ilk_yol: dict[str, int] = {}

    for no, ham in enumerate(ham_kayitlar, start=1):
        if isinstance(ham, str):              # XML okuma sırasında bulunan sorun
            hatalar.append(Hata(no, None, ham))
            continue
        if not isinstance(ham, dict):
            hatalar.append(Hata(no, None, 'kayıt {"alan": değer} biçiminde bir nesne olmalı'))
            continue

        sorun: list[str] = []
        tanimsiz = sorted(str(a) for a in set(ham) - set(ALANLAR))
        if tanimsiz:
            sorun.append("tanımsız alan: " + ", ".join(tanimsiz))
        for alan in ZORUNLU:
            if _bos(ham.get(alan)):
                sorun.append(f"{alan} zorunlu")

        k = {alan: _metin(ham.get(alan), alan, sorun) for alan in METIN_ALANLARI}
        k["yas"] = _yas(ham.get("yas"), sorun)
        k["kotu_huylu"] = _mantiksal(ham.get("kotu_huylu"), sorun)
        gid = k["goruntu_id"]

        if k["veri_seti"] and k["veri_seti"] not in VERI_SETLERI:
            sorun.append(f"veri_seti '{k['veri_seti']}'; isic2020 veya ham10000 olmalı")
        if k["veri_seti"] == "isic2020" and not k["hasta_id"]:
            sorun.append("isic2020 kayıtlarında hasta_id zorunlu")
        if k["cinsiyet_kod"] and k["cinsiyet_kod"] not in CINSIYETLER:
            sorun.append(f"cinsiyet_kod '{k['cinsiyet_kod']}'; male, female ya da boş olmalı")

        if k["teshis_kod"]:
            teshis = durum.teshisler.get(k["teshis_kod"])
            if teshis is None:
                sorun.append(f"teshis_kod '{k['teshis_kod']}' teshis tablosunda yok")
            elif k["kotu_huylu"] is None:
                k["kotu_huylu"] = teshis["kotu_huylu_mu"]
            elif k["kotu_huylu"] != teshis["kotu_huylu_mu"]:
                tur = "kötü" if teshis["kotu_huylu_mu"] else "iyi"
                sorun.append(f"kotu_huylu {str(k['kotu_huylu']).lower()}, ama "
                             f"'{k['teshis_kod']}' teşhisi {tur} huylu kayıtlı (DBR-138)")

        if k["bolge_kod"] and k["bolge_kod"] not in durum.bolgeler:
            sorun.append(f"bolge_kod '{k['bolge_kod']}' anatomik_bolge tablosunda yok")

        if gid:
            if gid in durum.mevcut_goruntuler:
                sorun.append("bu görüntü veritabanında zaten var; içe aktarma yalnızca yeni vaka ekler")
            if gid in ilk_kimlik:
                sorun.append(f"aynı goruntu_id {ilk_kimlik[gid]}. kayıtta da var")
            else:
                ilk_kimlik[gid] = no

        if k["dosya_yolu"]:
            yol_sorunu = _yol_sorunu(k["dosya_yolu"])
            if yol_sorunu:
                sorun.append(yol_sorunu)
            else:
                yol = _yol_normalle(k["dosya_yolu"])
                k["dosya_yolu"] = yol
                if not _tam_yol(veri_klasoru, yol).is_file():
                    sorun.append(f"görüntü dosyası bulunamadı: veri/{yol}")
                if yol in durum.mevcut_yollar:
                    sorun.append("bu dosya yolu veritabanında zaten kayıtlı")
                if yol in ilk_yol:
                    sorun.append(f"aynı dosya_yolu {ilk_yol[yol]}. kayıtta da var")
                else:
                    ilk_yol[yol] = no

        if sorun:
            hatalar.append(Hata(no, gid, "; ".join(sorun)))
        else:
            adaylar.append((no, k))

    return tutarliligi_kararlilastir(adaylar, durum, hatalar), hatalar


def _birlestir(eski: tuple | None, yeni: tuple) -> tuple[bool, tuple]:
    """PgvectorDeposu._biriktir ile aynı kural: boş değer doluyla tamamlanır,
    iki dolu değer farklıysa çelişkidir."""
    if eski is None:
        return True, yeni
    if any(a is not None and b is not None and a != b for a, b in zip(eski, yeni)):
        return False, eski
    return True, tuple(a if a is not None else b for a, b in zip(eski, yeni))


def _farklar(alanlar, eski, yeni, bos_dahil=False) -> str:
    def goster(d):
        return "boş" if d is None else repr(d)
    return ", ".join(
        f"{alan}: {goster(a)} / {goster(b)}"
        for alan, a, b in zip(alanlar, eski, yeni)
        if a != b and (bos_dahil or (a is not None and b is not None))
    )


def tutarliligi_kararlilastir(adaylar: list, durum: VeritabaniDurumu, hatalar: list) -> list:
    """Tutarlılık denetimini, artık kayıt ayıklanmayana kadar tekrarlar.

    Ayıklanan bir kayıt, aynı lezyonun ya da hastanın birleşen değerine katkı
    vermiş olabilir (ör. hasta_id'si dolu kayıt ayıklandı, kalanınki boş).
    Kalan kayıtlar o değer olmadan yeniden denetlenmelidir; böylece yazılan
    küme, tek başına doğrulamadan temiz geçen küme olur (--gecerlileri-yukle).
    Her turda en az bir kayıt ayıklandığı için döngü sonludur."""
    while True:
        kalan = _tutarlilik_denetle(adaylar, durum, hatalar)
        if len(kalan) == len(adaylar):
            return kalan
        adaylar = kalan


def _tutarlilik_denetle(adaylar: list, durum: VeritabaniDurumu, hatalar: list) -> list:
    """Aynı lezyon/hastaya ait kayıtlar birbiriyle ve veritabanıyla çelişmemeli (DBR-45).
    toplu_yukle'deki kuralla aynı: dosyadaki kayıtlar birleşirken boş değer doldurulur;
    birleşen değer, veritabanında o kayıt varsa onunla birebir aynı olmalıdır.
    Aynı lezyon kimliği iki veri setinde olamaz (FR-49 doğrulamasıyla aynı kural)."""
    lezyon_d, hasta_d, lezyon_seti = {}, {}, {}
    lezyon_kayitlari, hasta_kayitlari = {}, {}
    sorunlu: dict[int, list[str]] = {}

    for no, k in adaylar:
        lid, hid, vs = k["lezyon_id"], k["hasta_id"], k["veri_seti"]

        if lid in lezyon_seti and lezyon_seti[lid] != vs:
            sorunlu.setdefault(no, []).append(
                f"lezyon {lid} dosyada iki veri setinde var ({lezyon_seti[lid]} / {vs}); "
                f"aynı lezyon kimliği iki veri setinde olamaz")
            continue

        lezyon = tuple(k[a] for a in LEZYON_ALANLARI)
        tamam, yeni_l = _birlestir(lezyon_d.get(lid), lezyon)
        if not tamam:
            sorunlu.setdefault(no, []).append(
                f"lezyon {lid} dosyadaki önceki kayıtlarla çelişiyor "
                f"({_farklar(LEZYON_ALANLARI, lezyon_d[lid], lezyon)})")
            continue
        if hid:
            hasta = tuple(k[a] for a in HASTA_ALANLARI)
            tamam, yeni_h = _birlestir(hasta_d.get(hid), hasta)
            if not tamam:
                sorunlu.setdefault(no, []).append(
                    f"hasta {hid} dosyadaki önceki kayıtlarla çelişiyor "
                    f"({_farklar(HASTA_ALANLARI, hasta_d[hid], hasta)})")
                continue
            hasta_d[hid] = yeni_h
            hasta_kayitlari.setdefault(hid, []).append(no)
        lezyon_d[lid] = yeni_l
        lezyon_seti[lid] = vs
        lezyon_kayitlari.setdefault(lid, []).append(no)

    for lid, deger in lezyon_d.items():
        db = durum.lezyonlar.get(lid)
        if db is not None and db != deger:
            mesaj = (f"lezyon {lid} veritabanındakiyle çelişiyor "
                     f"({_farklar(LEZYON_ALANLARI, db, deger, bos_dahil=True)}; veritabanı / dosya)")
            for no in lezyon_kayitlari[lid]:
                sorunlu.setdefault(no, []).append(mesaj)

        db_setleri = durum.lezyon_veri_setleri.get(lid)
        if db_setleri and db_setleri != {lezyon_seti[lid]}:
            mesaj = (f"lezyon {lid} veritabanında {', '.join(sorted(db_setleri))} veri setinde "
                     f"kayıtlı, dosyada {lezyon_seti[lid]}; aynı lezyon kimliği iki veri "
                     f"setinde olamaz")
            for no in lezyon_kayitlari[lid]:
                sorunlu.setdefault(no, []).append(mesaj)

    for hid, deger in hasta_d.items():
        db = durum.hastalar.get(hid)
        if db is not None and db != deger:
            mesaj = (f"hasta {hid} veritabanındakiyle çelişiyor "
                     f"({_farklar(HASTA_ALANLARI, db, deger, bos_dahil=True)}; veritabanı / dosya)")
            for no in hasta_kayitlari[hid]:
                sorunlu.setdefault(no, []).append(mesaj)

    gecerliler = []
    for no, k in adaylar:
        if no in sorunlu:
            hatalar.append(Hata(no, k["goruntu_id"], "; ".join(sorunlu[no])))
        else:
            gecerliler.append((no, k))
    return gecerliler


# ---------------------------------------------------------------------------
# 5. Görüntüler ve vektörler
# ---------------------------------------------------------------------------

def goruntuleri_isle(kayitlar: list, veri_klasoru: Path, hatalar: list) -> list:
    """Görüntüleri açar, boyutlarını kayda yazar; açılamayanları ve küçükleri ayıklar."""
    kalan = []
    for no, k in kayitlar:
        try:
            with Image.open(_tam_yol(veri_klasoru, k["dosya_yolu"])) as img:
                img.load()
                genislik, yukseklik = img.size
        except Exception:  # bozuk, kesik ya da desteklenmeyen dosya
            hatalar.append(Hata(no, k["goruntu_id"],
                                f"görüntü açılamadı (bozuk olabilir): veri/{k['dosya_yolu']}"))
            continue
        if min(genislik, yukseklik) < EN_KISA_KENAR:
            hatalar.append(Hata(no, k["goruntu_id"],
                                f"görüntü çok küçük ({genislik}×{yukseklik}); "
                                f"kısa kenar en az {EN_KISA_KENAR} piksel olmalı"))
            continue
        k["genislik"], k["yukseklik"] = genislik, yukseklik
        kalan.append((no, k))
    return kalan


def vektorleri_uret(kayitlar: list, veri_klasoru: Path, modeller_db: dict) -> dict:
    """Toplu üretimle aynı fonksiyonla (FR-02) iki modelin vektörlerini üretir."""
    from goruntu_isleme.modeller import MODELLER, goruntu_vektorleri  # torch'u yalnızca burada yükle

    for ad in MODEL_ADLARI:
        db = modeller_db.get(ad)
        if db is None:
            raise IceAktarmaHatasi(
                f"model tablosunda '{ad}' yok; önce ana veri veri_yukle ile yüklenmeli.")
        if db["surum"] != MODELLER[ad].surum or db["vektor_boyutu"] != MODELLER[ad].boyut:
            raise IceAktarmaHatasi(
                f"'{ad}' modelinin sürümü veritabanındakiyle aynı değil "
                f"({db['surum']} / {MODELLER[ad].surum}); vektörler karşılaştırılamaz (FR-02).")

    yollar = [_tam_yol(veri_klasoru, k["dosya_yolu"]) for _, k in kayitlar]
    vektorler = {}
    for ad in MODEL_ADLARI:
        parcalar = [goruntu_vektorleri(ad, yollar[i:i + TOPLU_BOYU])
                    for i in range(0, len(yollar), TOPLU_BOYU)]
        vektorler[ad] = np.concatenate(parcalar)
        print(f"Vektör üretildi: {ad} {vektorler[ad].shape}")
    return vektorler


def olasi_kopya_uyarilari(kayitlar: list, clip: np.ndarray, dsn: str) -> list[str]:
    """Benzerliği eşiğin üstündeki çiftler için uyarı. Engellemez: yüksek vektör
    benzerliği aynı görüntü olduğunu kanıtlamaz, karar yöneticinindir."""
    uyarilar = []
    for bas in range(0, len(clip), 1000):
        benzerlik = clip[bas:bas + 1000] @ clip.T
        for i, satir in enumerate(benzerlik):
            a = bas + i
            for b in np.nonzero(satir >= KOPYA_UYARI_ESIGI)[0]:
                if b > a:
                    uyarilar.append(
                        f"Kayıt {kayitlar[a][0]} ({kayitlar[a][1]['goruntu_id']}) ile kayıt "
                        f"{kayitlar[b][0]} ({kayitlar[b][1]['goruntu_id']}) çok benzer "
                        f"({satir[b]:.4f}); aynı görüntü olup olmadığını kontrol edin")

    depo = PgvectorDeposu(dsn)
    depo.kopyalari_dahil = True
    for (no, k), v in zip(kayitlar, clip):
        sonuc = depo.ara(v, "clip", 1, Filtre())
        if sonuc and sonuc[0].benzerlik >= KOPYA_UYARI_ESIGI:
            uyarilar.append(
                f"Kayıt {no} ({k['goruntu_id']}) veritabanındaki {sonuc[0].goruntu_id} ile "
                f"çok benzer ({sonuc[0].benzerlik:.4f}); aynı görüntü olup olmadığını kontrol edin")
    return uyarilar


# ---------------------------------------------------------------------------
# 6. Hedef denetimi, yedek ve yazma
# ---------------------------------------------------------------------------

def _dsn_kimligi(dsn: str) -> tuple[str, str]:
    """POSTGRES_DSN'in gösterdiği (kurulum kimliği, veritabanı adı)."""
    try:
        with psycopg.connect(dsn, row_factory=dict_row) as con:
            r = con.execute(KIMLIK_SORGUSU).fetchone()
    except psycopg.Error as h:
        raise IceAktarmaHatasi(
            f"POSTGRES_DSN ile veritabanı kimliği okunamadı (SQLSTATE {h.sqlstate}); "
            "yazılmadı.") from None
    return r["kume"], r["vt"]


def _konteyner_kimligi(konteyner: str, veritabani: str) -> tuple[str, str]:
    """Yedeği alınacak konteynerdeki (kurulum kimliği, veritabanı adı)."""
    docker = shutil.which("docker")
    if not docker:
        raise IceAktarmaHatasi("docker bulunamadı; yedek hedefi denetlenemedi, yazılmadı.")
    sonuc = subprocess.run(
        [docker, "exec", konteyner, "psql", "-U", "postgres", "-d", veritabani,
         "-v", "ON_ERROR_STOP=1", "-At", "-F", "|", "-c",
         "SELECT system_identifier::text, current_database() FROM pg_control_system()"],
        capture_output=True, text=True,
    )
    if sonuc.returncode != 0:
        raise IceAktarmaHatasi(
            f"Yedek konteynerindeki veritabanına ulaşılamadı ({konteyner} / {veritabani}); "
            "yazılmadı.")
    parcalar = sonuc.stdout.strip().split("|")
    if len(parcalar) != 2:
        raise IceAktarmaHatasi("Yedek konteynerinden beklenmeyen yanıt geldi; yazılmadı.")
    return parcalar[0], parcalar[1]


def hedef_denetle(dsn: str, konteyner: str, veritabani: str) -> None:
    """Yedeği alınacak veritabanı ile yazılacak veritabanı aynı olmalı (NFR-15).
    Kurulum kimliği her PostgreSQL kurulumunda benzersizdir; port ya da
    konteyner adına güvenilmez."""
    dsn_k = _dsn_kimligi(dsn)
    kon_k = _konteyner_kimligi(konteyner, veritabani)
    if dsn_k != kon_k:
        raise IceAktarmaHatasi(
            "POSTGRES_DSN ile yedek hedefi aynı veritabanı değil "
            f"(POSTGRES_DSN: kurulum {dsn_k[0]}, veritabanı {dsn_k[1]} / "
            f"{konteyner}: kurulum {kon_k[0]}, veritabanı {kon_k[1]}). "
            "Ne yedek alındı ne yazıldı (NFR-15).")
    print(f"Hedef doğrulandı: POSTGRES_DSN ile {konteyner}/{veritabani} aynı veritabanı.")


def _bash_bul() -> str:
    """yedekle.sh'yi çalıştıracak bash'in tam yolu. Windows'ta yalnızca "bash" adı
    verilirse işletim sistemi PATH'ten önce System32'deki WSL başlatıcısını bulur;
    betik WSL içinde çalışır ve docker'a ulaşamaz. Bu yüzden PATH'teki bash
    (Git Bash) tam yoluyla çağrılır; YEDEK_BASH ile elle de verilebilir."""
    yol = os.getenv("YEDEK_BASH") or shutil.which("bash")
    if not yol:
        raise IceAktarmaHatasi(
            "bash bulunamadı; komutu Git Bash içinden çalıştırın ya da YEDEK_BASH ile yolunu verin.")
    if "system32" in yol.lower():
        raise IceAktarmaHatasi(
            f"bash olarak WSL başlatıcısı bulundu ({yol}); yedekle.sh Git Bash ile çalışmalı. "
            "Git Bash'in bash.exe yolunu YEDEK_BASH ile verin.")
    return yol


def yedek_al(konteyner: str, veritabani: str) -> None:
    if not YEDEK_BETIGI.is_file():
        raise IceAktarmaHatasi(
            f"{YEDEK_BETIGI.as_posix()} bulunamadı (FR-55). "
            "Yedek alınmadan veritabanına yazılmaz (NFR-15).")
    print(f"Yedek alınıyor: {konteyner} / {veritabani}")
    if subprocess.run([_bash_bul(), YEDEK_BETIGI.as_posix(), konteyner, veritabani]).returncode != 0:
        raise IceAktarmaHatasi("Yedek alınamadı; veritabanına yazılmadı (NFR-15).")


def ust_veri_kaydi(k: dict, durum: VeritabaniDurumu) -> dict:
    """Kaydı ust_veri.parquet'in sütun adları ve sırasıyla verir (+ genislik, yukseklik).
    Hem PostgreSQL'e yazılan hem kayitlar.json'a giden değerler buradan gelir (DBR-115).
    İçe aktarılan kayıtta kaynak değer dosyadaki koddur: *_orijinal = *_kod (ISIC ile aynı).
    Boş cinsiyetin ve bölgenin adı da boştur ("bilinmiyor" yalnızca ekranda gösterilir)."""
    satir = {
        "goruntu_id": k["goruntu_id"],
        "veri_seti": k["veri_seti"],
        "dosya_yolu": k["dosya_yolu"],
        "hasta_id": k["hasta_id"],
        "lezyon_id": k["lezyon_id"],
        "yas": k["yas"],
        "cinsiyet_kod": k["cinsiyet_kod"],
        "bolge_kod": k["bolge_kod"],
        "bolge_orijinal": k["bolge_kod"],
        "teshis_kod": k["teshis_kod"],
        "teshis_orijinal": k["teshis_kod"],
        "kotu_huylu": k["kotu_huylu"],
        "teshis": durum.teshisler[k["teshis_kod"]]["ad"],
        "bolge": durum.bolgeler[k["bolge_kod"]] if k["bolge_kod"] else None,
        "cinsiyet": CINSIYET_ADLARI.get(k["cinsiyet_kod"]),
        "dosya_var": True,
        "kopya_asil_id": None,
        "kopya_mi": False,
    }
    satir["genislik"] = k.get("genislik")
    satir["yukseklik"] = k.get("yukseklik")
    return satir


def vektorleri_kaydet(kayitlar: list, vektorler: dict, durum: VeritabaniDurumu,
                      veri_klasoru: Path, kaynak: Path) -> Path:
    """vektor_uret ile aynı biçim: kimlikler.csv + vektorler_<model>.npy (+ kayitlar.json).
    Üç dosyada da i. satır aynı görüntüdür."""
    taban = veri_klasoru / "ice_aktarma" / f"{datetime.now():%Y%m%d_%H%M%S}_{kaynak.stem}"
    taban.parent.mkdir(parents=True, exist_ok=True)
    klasor, ek = taban, 1
    while True:
        try:
            klasor.mkdir()
            break
        except FileExistsError:
            ek += 1
            klasor = taban.with_name(f"{taban.name}_{ek}")

    with open(klasor / "kimlikler.csv", "w", encoding="utf-8", newline="") as f:
        yazici = csv.writer(f)
        yazici.writerow(["sira", "goruntu_id"])
        for sira, (_, k) in enumerate(kayitlar):
            yazici.writerow([sira, k["goruntu_id"]])
    for ad, dizi in vektorler.items():
        np.save(klasor / f"vektorler_{ad}.npy", dizi)
    (klasor / "kayitlar.json").write_text(
        json.dumps([ust_veri_kaydi(k, durum) for _, k in kayitlar],
                   ensure_ascii=False, indent=1), encoding="utf-8")
    return klasor


def sonuc_belirsiz_mi(sqlstate: str | None) -> bool:
    """Sunucu bir hata cevabı verdiyse işlem geri alınmıştır: sonuç kesindir.
    Cevap gelmediyse (sqlstate yok) ya da hata bağlantı / sunucu kapanması
    sınıfındaysa commit'in sonucu bilinemez."""
    return (sqlstate is None
            or sqlstate[:2] in BELIRSIZ_SQLSTATE_SINIFLARI
            or sqlstate in BELIRSIZ_SQLSTATELER)


def benzersizlik_mesaji(kisit: str | None) -> str:
    """23505 için kullanıcı mesajı; hangi değerin çakıştığı kısıt adından anlaşılır."""
    if kisit == GORUNTU_KIMLIK_KISITI:
        neden = "aynı görüntü kimliğiyle başka bir kayıt eklenmiş"
    elif kisit == DOSYA_YOLU_KISITI:
        neden = ("aynı dosya yoluyla başka bir görüntü eklenmiş "
                 "(bir dosya yolu yalnızca bir görüntüye ait olabilir)")
    else:
        neden = ("benzersiz olması gereken bir değer başka bir kayıtta kullanılmış "
                 f"(kısıt: {kisit or 'bilinmiyor'})")
    return (f"Denetimden sonra {neden} (SQLSTATE 23505); var olan kayıtların ve "
            "vektörlerin üzerine yazılmadı, işlem geri alındı, hiçbir kayıt yazılmadı.")


def postgresqle_yaz(kayitlar: list, vektorler: dict, durum: VeritabaniDurumu, dsn: str) -> int:
    def kayit_uret():
        # kayitlar.json ile aynı değerler: iki veritabanına giden bilgi ayrışmasın
        for i, (_, k) in enumerate(kayitlar):
            yield {
                **ust_veri_kaydi(k, durum),
                "vektorler": {ad: vektorler[ad][i] for ad in MODEL_ADLARI},
            }

    try:
        # yalnizca_yeni: görüntü ve vektör satırları ON CONFLICT olmadan eklenir;
        # denetimden sonra aynı kimlik ya da dosya yolu (019) eklenmişse 23505 ile
        # tümü geri alınır. Commit, toplu_yukle'deki bağlantı bloğundan çıkılırken
        # yapılır; ondan sonra çalışan sorgu yoktur.
        yuklenen = PgvectorDeposu(dsn).toplu_yukle(kayit_uret(), yalnizca_yeni=True)
    except errors.UniqueViolation as h:
        raise YazmaGeriAlindi(benzersizlik_mesaji(h.diag.constraint_name)) from None
    except psycopg.Error as h:
        if sonuc_belirsiz_mi(h.sqlstate):
            raise YazmaSonucuBelirsiz(
                f"PostgreSQL'den işlemin sonucu alınamadı (SQLSTATE {h.sqlstate or 'yok'}); "
                "işlem onaylanmış da olabilir, geri alınmış da.") from None
        raise YazmaGeriAlindi(
            f"PostgreSQL hatası (SQLSTATE {h.sqlstate}); işlem geri alındı, hiçbir kayıt yazılmadı.") from None
    except ValueError as h:
        raise YazmaGeriAlindi(f"{h}; işlem geri alındı, hiçbir kayıt yazılmadı.") from None

    # Buradan sonrası işlem ONAYLANDIKTAN sonra: kayıtlar veritabanında olabilir
    kimlikler = [k["goruntu_id"] for _, k in kayitlar]
    try:
        with psycopg.connect(dsn) as con:
            vektor_sayisi = con.execute(
                "SELECT count(*) FROM goruntu_vektoru WHERE goruntu_id = ANY(%s)", (kimlikler,)
            ).fetchone()[0]
    except psycopg.Error as h:
        raise YazmaSonrasiDogrulamaHatasi(
            f"Yazma onaylandı ama sonraki sayı denetimi yapılamadı (SQLSTATE {h.sqlstate}).") from None
    beklenen = len(kimlikler) * len(MODEL_ADLARI)
    if yuklenen != len(kimlikler) or vektor_sayisi != beklenen:
        raise YazmaSonrasiDogrulamaHatasi(
            f"Yazma onaylandı ama sayılar tutmuyor: {yuklenen}/{len(kimlikler)} görüntü, "
            f"{vektor_sayisi}/{beklenen} vektör.")
    return yuklenen


def _klasoru_sil(klasor: Path) -> bool:
    """Klasörü siler; gerçekten silindiyse True döner."""
    try:
        shutil.rmtree(klasor)
    except FileNotFoundError:
        pass
    except OSError:
        return False
    return not klasor.exists()


def _dogrulanmadi_isaretle(klasor: Path, neden: str) -> None:
    """Klasörü korur ve Qdrant aktarımına hazır olmadığını işaretler."""
    try:
        (klasor / DOGRULANMADI_DOSYASI).write_text(
            f"{datetime.now():%Y-%m-%d %H:%M:%S}\n{neden}\n"
            "Kayıtlar PostgreSQL'de olabilir. Bu klasör Qdrant'a aktarılmadan önce "
            "veritabanıyla karşılaştırılmalıdır.\n", encoding="utf-8")
    except OSError:
        pass
    print(f"UYARI: Vektör klasörü korundu ama Qdrant aktarımına hazır değil "
          f"({HAZIR_DOSYASI} yazılmadı): {klasor}\n"
          f"  Neden: {neden}\n"
          f"  Denetim: {klasor / 'kimlikler.csv'} içindeki görüntülerin goruntu ve "
          "goruntu_vektoru tablolarında olup olmadığına bakın; hiçbiri yoksa klasör "
          "silinebilir.")


def yaz_ve_isaretle(klasor: Path, yaz) -> int:
    """yaz() PostgreSQL'e yazar; sonuca göre vektör klasörü (DBR-115):
      - yazma kesin geri alındı -> silinir (silinemezse açıkça uyarılır)
      - sonucu belirsiz         -> korunur, DOGRULANMADI.txt yazılır, hazir.txt yazılmaz
                                   (commit sırasında bağlantı koptu, sunucu kapandı, Ctrl+C)
      - onaylandı, doğrulanmadı -> korunur, DOGRULANMADI.txt yazılır, hazir.txt yazılmaz
      - onaylandı ve doğrulandı -> hazir.txt yazılır
    İşaret olumludur: hazir.txt yoksa klasör Qdrant aktarımına hazır sayılmaz;
    böylece süreç yarıda kesilse bile klasör yanlışlıkla aktarılmaz."""
    try:
        yuklenen = yaz()
    except YazmaGeriAlindi:
        if _klasoru_sil(klasor):
            print(f"Yazma geri alındığı için vektör klasörü silindi: {klasor}")
        else:
            print(f"UYARI: Yazma geri alındı ama vektör klasörü silinemedi: {klasor}. "
                  "Elle silin; içindeki vektörler Qdrant'a yüklenmemeli.")
        raise
    except (YazmaSonucuBelirsiz, YazmaSonrasiDogrulamaHatasi) as h:
        _dogrulanmadi_isaretle(klasor, str(h))
        raise
    except KeyboardInterrupt:
        _dogrulanmadi_isaretle(
            klasor, "Yazma sırasında kesildi (Ctrl+C); işlem onaylanmış da olabilir, "
                    "geri alınmış da.")
        raise
    (klasor / HAZIR_DOSYASI).write_text(
        f"{datetime.now():%Y-%m-%d %H:%M:%S}\n"
        f"{yuklenen} görüntü PostgreSQL'e yazıldı ve sayılar doğrulandı.\n",
        encoding="utf-8")
    return yuklenen


# ---------------------------------------------------------------------------
# 7. Komut satırı
# ---------------------------------------------------------------------------

def hatalari_yazdir(hatalar: list, rapor_yolu: Path | None, en_fazla: int = 50) -> None:
    for h in hatalar[:en_fazla]:
        kimlik = f" ({h.goruntu_id})" if h.goruntu_id else ""
        print(f"  Kayıt {h.kayit_no}{kimlik}: {h.neden}")
    if len(hatalar) > en_fazla:
        ek = f"tamamı {rapor_yolu}" if rapor_yolu else "tamamı için --hata-raporu dosya.csv"
        print(f"  ... ve {len(hatalar) - en_fazla} hata daha ({ek})")
    if rapor_yolu and hatalar:
        with open(rapor_yolu, "w", encoding="utf-8-sig", newline="") as f:
            yazici = csv.writer(f)
            yazici.writerow(["kayit_no", "goruntu_id", "neden"])
            for h in hatalar:
                yazici.writerow([h.kayit_no, h.goruntu_id or "", h.neden])


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="FR-64: JSON/XML dosyasından vaka içe aktarma")
    ap.add_argument("dosya", type=Path, help=".json veya .xml dosyası")
    ap.add_argument("--uygula", action="store_true", help="veritabanına yaz (yoksa yalnızca denetler)")
    ap.add_argument("--gecerlileri-yukle", action="store_true",
                    help="hatalı kayıt olsa da geçerli kayıtları yükle")
    ap.add_argument("--yedek-konteyner", help="yedeklenecek PostgreSQL konteyneri (NFR-15)")
    ap.add_argument("--yedek-veritabani", default="vtys")
    ap.add_argument("--yedeksiz", action="store_true",
                    help="yedek almadan yaz; YALNIZCA atılabilir deneme ortamında")
    ap.add_argument("--veri", type=Path, default=Path("veri"), help="görüntülerin bulunduğu klasör")
    ap.add_argument("--hata-raporu", type=Path, help="bütün hataların yazılacağı CSV dosyası")
    args = ap.parse_args(argv)

    if args.yedeksiz and not args.uygula:
        ap.error("--yedeksiz yalnızca --uygula ile kullanılabilir")
    if args.uygula and not args.yedeksiz and not args.yedek_konteyner:
        ap.error("--uygula için --yedek-konteyner gerekli (NFR-15: yazmadan önce yedek alınır)")

    dsn = os.getenv("POSTGRES_DSN")
    if not dsn:
        raise IceAktarmaHatasi("POSTGRES_DSN tanımlı değil (.env).")

    # Yanlış hedefle dakikalarca vektör üretilmesin: denetim en başta
    if args.uygula and not args.yedeksiz:
        hedef_denetle(dsn, args.yedek_konteyner, args.yedek_veritabani)

    ham = dosya_oku(args.dosya)
    if not ham:
        raise IceAktarmaHatasi("Dosyada kayıt yok.")
    print(f"Okunan kayıt: {len(ham)}")

    durum = durum_oku(dsn, ham)
    gecerliler, hatalar = kayitlari_denetle(ham, durum, args.veri)
    gecerliler = goruntuleri_isle(gecerliler, args.veri, hatalar)
    # Görüntüsü ayıklanan kayıt olduysa kalanların tutarlılığı yeniden denetlenir
    gecerliler = tutarliligi_kararlilastir(gecerliler, durum, hatalar)
    hatalar.sort(key=lambda h: h.kayit_no)

    print(f"Geçerli: {len(gecerliler)}, hatalı: {len(hatalar)}")
    hatalari_yazdir(hatalar, args.hata_raporu)

    if hatalar and not args.gecerlileri_yukle:
        print("Hatalı kayıt olduğu için hiçbir kayıt yazılmadı. Dosyayı düzeltip yeniden "
              "çalıştırın (yalnızca geçerlileri yüklemek için --gecerlileri-yukle).")
        return 1
    if not gecerliler:
        print("Yüklenecek geçerli kayıt yok.")
        return 1

    vektorler = vektorleri_uret(gecerliler, args.veri, durum.modeller)
    for uyari in olasi_kopya_uyarilari(gecerliler, vektorler["clip"], dsn):
        print("UYARI:", uyari)

    if not args.uygula:
        print("Denetim tamam; veritabanına yazılmadı (yazmak için --uygula).")
        return 0

    if args.yedeksiz:
        print("UYARI: --yedeksiz; yedek alınmadan yazılıyor (yalnızca deneme ortamı için).")
    else:
        yedek_al(args.yedek_konteyner, args.yedek_veritabani)

    klasor = vektorleri_kaydet(gecerliler, vektorler, durum, args.veri, args.dosya)
    print(f"Vektörler kaydedildi: {klasor}")

    yuklenen = yaz_ve_isaretle(
        klasor, lambda: postgresqle_yaz(gecerliler, vektorler, durum, dsn))
    print(f"PostgreSQL'e yazıldı: {yuklenen} görüntü, {yuklenen * len(MODEL_ADLARI)} vektör.")
    print(f"Klasör Qdrant aktarımına hazır ({HAZIR_DOSYASI}); ekleme Sürüm B yükleyicisiyle yapılmalı.")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except IceAktarmaHatasi as hata:
        print(f"HATA: {hata}", file=sys.stderr)
        sys.exit(2)