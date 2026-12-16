from pathlib import Path
import subprocess

from uuid import uuid4
from time import sleep


def calistir(*args, veri=None, kontrol=True):

    sonuc = subprocess.run(
        args,
        input=veri,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE
    )

    if kontrol and sonuc.returncode != 0:

        print(
            sonuc.stdout.decode("utf-8", errors="replace")
        )

        print(
            sonuc.stderr.decode("utf-8", errors="replace")
        )

        raise RuntimeError(
            "Komut basarisiz: " + " ".join(args)
        )

    return sonuc


def metin(*args):

    return calistir(*args).stdout.decode(
        "utf-8", errors="replace"
    ).strip()


kaynaklar = [
    ("origin/main", range(1, 10)),

    ("origin/pr-20", [12]),
    ("HEAD", [10, 11, 13, 14, 15, 16])
]

betikler = []

for dal, numaralar in kaynaklar:

    commit = metin("git", "rev-parse", dal)

    dosyalar = metin(
        "git",
        "ls-tree",
        "-r",
        "--name-only",
        commit,
        "--",
        "veritabani/pgvector"
    ).splitlines()

    for numara in numaralar:

        eslesen = [
            dosya
            for dosya in dosyalar
            if dosya.split("/")[-1].startswith(
                f"{numara:03d}_"
            )
            and dosya.endswith(".sql")
        ]

        assert len(eslesen) == 1, (
            dal,
            numara,
            eslesen
        )

        dosya = eslesen[0]

        if dal == "HEAD":
            icerik = Path(dosya).read_bytes()
        else:
            icerik = calistir(
                "git",
                "show",
                f"{commit}:{dosya}"
            ).stdout

        betikler.append(
            (numara, dal, "WORKTREE" if dal == "HEAD" else commit, dosya, icerik)
        )

betikler.sort(key=lambda x: x[0])

assert len(betikler) == 16

print("BASARILI: 001-016 SQL dosyalari bulundu")

for numara, dal, commit, dosya, icerik in betikler:

    print(
        f"{numara:03d}",
        commit[:7],
        dosya
    )

konteyner = "vtys_kurulum_test_" + uuid4().hex[:8]

imaj = metin(
    "docker",
    "inspect",
    "vtys_postgres",
    "--format",
    "{{.Image}}"
)

olusturuldu = False


def sorgu(sql):

    return metin(
        "docker",
        "exec",
        konteyner,
        "psql",
        "-U",
        "postgres",
        "-d",
        "vtys",
        "-v",
        "ON_ERROR_STOP=1",
        "-A",
        "-t",
        "-c",
        sql
    )


try:

    calistir(
        "docker",
        "run",
        "-d",
        "--name",
        konteyner,
        "--network",
        "none",
        "--memory",
        "1g",
        "--cpus",
        "2",
        "-e",
        "POSTGRES_HOST_AUTH_METHOD=trust",
        "-e",
        "POSTGRES_DB=vtys",
        imaj
    )

    olusturuldu = True

    print("BASARILI: Izole test konteyneri olusturuldu")

    for _ in range(90):

        sonuc = calistir(
            "docker",
            "exec",
            konteyner,
            "pg_isready",
            "-h",
            "127.0.0.1",
            "-U",
            "postgres",
            "-d",
            "vtys",
            kontrol=False
        )

        if sonuc.returncode == 0:
            break

        sleep(1)

    else:

        raise RuntimeError(
            "Test PostgreSQL baslatilamadi"
        )

    print("BASARILI: Bos PostgreSQL hazir")

    for numara, dal, commit, dosya, icerik in betikler:

        calistir(
            "docker",
            "exec",
            "-i",
            konteyner,
            "psql",
            "-U",
            "postgres",
            "-d",
            "vtys",
            "-v",
            "ON_ERROR_STOP=1",
            "-f",
            "-",
            veri=icerik
        )

        print("BASARILI:", dosya)

    print("\n--- TABLOLAR ---")

    print(sorgu("""
        SELECT tablename
        FROM pg_tables
        WHERE schemaname = 'public'
        ORDER BY tablename
    """))

    tablo_sayisi = int(sorgu("""
        SELECT COUNT(*)
        FROM pg_tables
        WHERE schemaname = 'public'
    """))

    print("Tablo sayisi:", tablo_sayisi)

    assert tablo_sayisi == 17

    print("BASARILI: 17 tablo olusturuldu")

    print("\n--- KISITLAR ---")

    print(sorgu("""
        SELECT contype, COUNT(*)
        FROM pg_constraint
        WHERE connamespace = 'public'::regnamespace
        GROUP BY contype
        ORDER BY contype
    """))

    assert sorgu("""
        SELECT COUNT(*)
        FROM pg_constraint
        WHERE connamespace = 'public'::regnamespace
          AND contype = 'f'
          AND NOT convalidated
    """) == "0"

    print("BASARILI: Yabanci anahtarlar dogrulanmis")

    print("\n--- GORUNUMLER ---")

    print(sorgu("""
        SELECT viewname
        FROM pg_views
        WHERE schemaname = 'public'
        ORDER BY viewname
    """))

    print("\n--- SOMUTLASTIRILMIS GORUNUMLER ---")

    print(sorgu("""
        SELECT matviewname
        FROM pg_matviews
        WHERE schemaname = 'public'
        ORDER BY matviewname
    """))

    print("\n--- INDEKSLER ---")

    print(sorgu("""
        SELECT indexname
        FROM pg_indexes
        WHERE schemaname = 'public'
        ORDER BY indexname
    """))

    print("\n--- RLS ---")

    print(sorgu("""
        SELECT relname, relrowsecurity
        FROM pg_class
        WHERE relnamespace = 'public'::regnamespace
          AND relkind = 'r'
        ORDER BY relname
    """))

    print("\n--- POLITIKALAR ---")

    print(sorgu("""
        SELECT tablename, COUNT(*)
        FROM pg_policies
        WHERE schemaname = 'public'
        GROUP BY tablename
        ORDER BY tablename
    """))

    print("\n--- ROLLER ---")

    print(sorgu("""
        SELECT rolname, rolcanlogin, rolsuper, rolbypassrls
        FROM pg_roles
        WHERE rolname NOT LIKE 'pg_%'
        ORDER BY rolname
    """))

    print("\n--- TETIKLEYICILER ---")

    print(sorgu("""
        SELECT event_object_table, trigger_name
        FROM information_schema.triggers
        WHERE trigger_schema = 'public'
        ORDER BY event_object_table, trigger_name
    """))

    print("\n--- PGVECTOR SURUMU ---")

    print(sorgu("""
        SELECT extversion
        FROM pg_extension
        WHERE extname = 'vector'
    """))


    assert sorgu("""
        SELECT is_nullable
        FROM information_schema.columns
        WHERE table_schema = 'public'
          AND table_name = 'indeks_testi'
          AND column_name = 'bellek_kullanimi_bayt'
    """) == "YES"

    print("BASARILI: Eksik bellek olcumleri NULL kabul ediyor")


    assert sorgu("""
        SELECT COUNT(*)
        FROM information_schema.columns
        WHERE table_schema = 'public'
          AND (
              (
                  table_name = 'sorgu'
                  AND column_name = 'sorgu_vektoru_biomedclip'
              )
              OR (
                  table_name = 'sorgu_sonucu'
                  AND column_name IN (
                      'rrf_skoru',
                      'clip_sirasi',
                      'biomedclip_sirasi',
                      'clip_benzerlik',
                      'biomedclip_benzerlik'
                  )
              )
          )
    """) == "6"

    print("BASARILI: RRF icin alti yeni sutun mevcut")

    assert sorgu("""
        SELECT COUNT(*)
        FROM public.sistem_ayari
        WHERE ayar_id = 1
          AND vektor_veritabani = 'pgvector'
    """) == "1"

    assert sorgu("""
        SELECT COUNT(*)
        FROM public.sistem_ayari
    """) == "1"

    print("BASARILI: Sistem ayari varsayilan pgvector")

    assert sorgu("""
        SELECT COUNT(*)
        FROM pg_proc p
        JOIN pg_roles r ON r.oid = p.proowner
        WHERE r.rolname = 'hesap_fonksiyon_sahibi'
          AND p.pronamespace = 'public'::regnamespace
          AND p.prosecdef
    """) == "8"

    print("BASARILI: Sekiz guvenli hesap fonksiyonu")

    assert sorgu("""
        SELECT COUNT(*)
        FROM pg_proc p
        JOIN pg_roles r ON r.oid = p.proowner
        WHERE r.rolname = 'sistem_ayar_sahibi'
          AND p.pronamespace = 'public'::regnamespace
          AND p.prosecdef
    """) == "2"

    print("BASARILI: Iki guvenli sistem ayari fonksiyonu")

    assert sorgu("""
        SELECT has_function_privilege(
            'uygulama_kimlik_giris',
            'public.giris_bilgisi_oku(text)',
            'EXECUTE'
        )
    """) == "t"

    assert sorgu("""
        SELECT has_function_privilege(
            'uygulama',
            'public.giris_bilgisi_oku(text)',
            'EXECUTE'
        )
    """) == "f"

    print("BASARILI: Giris rolu ve uygulama rolu ayrimi")

    for rol in (
        "uygulama",
        "uygulama_giris",
        "uygulama_kimlik_giris"
    ):

        assert sorgu(f"""
            SELECT has_any_column_privilege(
                '{rol}',
                'public.kullanici',
                'SELECT'
            )
        """) == "f"

    print("BASARILI: Dogrudan kullanici okuma yetkisi yok")

    assert sorgu("""
        SELECT rolcanlogin
           AND NOT rolsuper
           AND NOT rolcreatedb
           AND NOT rolcreaterole
           AND NOT rolreplication
           AND NOT rolbypassrls
        FROM pg_roles
        WHERE rolname = 'vtys_hata_giris'
    """) == "t"

    assert sorgu("""
        SELECT pg_has_role(
            'vtys_hata_giris',
            'vtys_hata_yazici',
            'USAGE'
        )
    """) == "t"

    for sutun in (
        "zaman",
        "islem_adi",
        "kaynak_veritabani",
        "hata_kodu",
        "mesaj",
        "kullanici_id"
    ):
        assert sorgu(f"""
            SELECT has_column_privilege(
                'vtys_hata_giris',
                'public.hata_kaydi',
                '{sutun}',
                'INSERT'
            )
        """) == "t"

    for yetki in ("SELECT", "UPDATE", "DELETE"):
        assert sorgu(f"""
            SELECT has_table_privilege(
                'vtys_hata_giris',
                'public.hata_kaydi',
                '{yetki}'
            )
        """) == "f"

    for yetki in ("SELECT", "UPDATE"):
        assert sorgu(f"""
            SELECT has_any_column_privilege(
                'vtys_hata_giris',
                'public.hata_kaydi',
                '{yetki}'
            )
        """) == "f"

    assert sorgu("""
        SELECT has_sequence_privilege(
            'vtys_hata_giris',
            'public.hata_kaydi_hata_id_seq',
            'USAGE'
        )
    """) == "t"

    print("BASARILI: Hata giris rolu ve sinirli yetkileri")

    assert sorgu("""
        SELECT COUNT(*)
        FROM pg_policies
        WHERE schemaname = 'public'
          AND tablename = 'paylasim'
          AND policyname = 'paylasim_kvkk_kontrolu'
          AND permissive = 'RESTRICTIVE'
    """) == "1"

    print("BASARILI: KVKK kisitlayici RLS politikasi")

    for rol, beklenen in (
        ("uygulama_kimlik_giris", "t"),
        ("uygulama", "f"),
        ("uygulama_giris", "f"),
        ("eposta_gonderici", "f")
    ):
        assert sorgu(f"""
            SELECT has_function_privilege(
                '{rol}',
                'public.davet_kabul(text,text,boolean)',
                'EXECUTE'
            )
        """) == beklenen

    print("BASARILI: Davet kabul yetkileri")

    sonuc = calistir(
        "docker",
        "exec",
        "-i",
        konteyner,
        "psql",
        "-U",
        "postgres",
        "-d",
        "vtys",
        "-v",
        "ON_ERROR_STOP=1",
        "-f",
        "-",
        veri=Path(
            "testler/test_015_kvkk_erisim.sql"
        ).read_bytes()
    )

    print(sonuc.stdout.decode("utf-8", errors="replace"))
    print(sonuc.stderr.decode("utf-8", errors="replace"))

    assert sorgu("""
        SELECT COUNT(*)
        FROM public.kullanici
        WHERE kullanici_id IN (9501, 9502, 9503)
    """) == "0"

    print("BASARILI: Gecici KVKK test kayitlari temizlendi")

    for dal, ad in (
        ("origin/main", "test_007_kullanici_yonetimi.sql"),
        ("origin/main", "test_008_paylasim_denetim.sql"),
        ("origin/main", "test_008_paylasim_okuma.sql"),
        ("origin/main", "test_009_eposta.sql"),
        ("origin/pr-20", "test_012_davet_eposta.sql")
    ):
        sql = calistir(
            "git", "show",
            f"{dal}:veritabani/testler/{ad}"
        ).stdout.decode("utf-8-sig")

        if ad.startswith("test_008"):
            hedef = "SET LOCAL ROLE uygulama;"
            assert hedef in sql
            sql = sql.replace(
                hedef,
                "UPDATE public.kullanici "
                "SET kvkk_onay_zamani = NOW() "
                "WHERE rol = 'hasta' AND aktif_mi;\n\n"
                + hedef,
                1
            )

        if ad.startswith("test_012"):
            once, ayrac, sonra = sql.partition("-- TEST 6:")
            assert ayrac
            assert sonra.count("SET LOCAL ROLE uygulama;") == 7
            sql = once + ayrac + sonra.replace(
                "SET LOCAL ROLE uygulama;",
                "SET LOCAL ROLE uygulama_kimlik_giris;"
            )

        for tablo, sutun in (
            ("kullanici", "kullanici_id"),
            ("sorgu", "sorgu_id"),
            ("paylasim", "paylasim_id"),
            ("eposta_kuyrugu", "eposta_id"),
            ("denetim_kaydi", "kayit_id")
        ):
            assert sorgu(
                f"SELECT COUNT(*) FROM public.{tablo}"
            ) == "0"

            sorgu(f"""
                SELECT setval(
                    pg_get_serial_sequence(
                        'public.{tablo}', '{sutun}'
                    ),
                    1,
                    false
                )
            """)

        sonuc = calistir(
            "docker", "exec", "-i", konteyner,
            "psql", "-U", "postgres", "-d", "vtys",
            "-v", "ON_ERROR_STOP=1", "-f", "-",
            veri=sql.encode("utf-8")
        )

        print(sonuc.stdout.decode("utf-8", errors="replace"))
        print(sonuc.stderr.decode("utf-8", errors="replace"))
        print("REGRESYON BASARILI:", ad)

    print("\nTUM BIRLESIK SQL KURULUM TESTLERI BASARILI")

finally:

    if olusturuldu:

        calistir(
            "docker",
            "rm",
            "-f",
            "-v",
            konteyner
        )

        print("Gecici test konteyneri temizlendi.")
