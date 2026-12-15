BEGIN;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1
        FROM pg_roles
        WHERE rolname = 'vtys_hata_yazici'
    ) THEN

        CREATE ROLE vtys_hata_yazici
            NOLOGIN
            NOSUPERUSER
            NOCREATEDB
            NOCREATEROLE
            NOREPLICATION
            NOBYPASSRLS;

    END IF;

    IF NOT EXISTS (
        SELECT 1
        FROM pg_roles
        WHERE rolname = 'vtys_hata_giris'
    ) THEN

        CREATE ROLE vtys_hata_giris
            LOGIN
            INHERIT
            NOSUPERUSER
            NOCREATEDB
            NOCREATEROLE
            NOREPLICATION
            NOBYPASSRLS;

    END IF;
END
$$;

GRANT vtys_hata_yazici
TO vtys_hata_giris
WITH INHERIT TRUE;

GRANT USAGE
ON SCHEMA public
TO vtys_hata_yazici;

REVOKE ALL PRIVILEGES
ON public.hata_kaydi
FROM vtys_hata_yazici;

GRANT INSERT (
    zaman,
    islem_adi,
    kaynak_veritabani,
    hata_kodu,
    mesaj,
    kullanici_id
)
ON public.hata_kaydi
TO vtys_hata_yazici;

GRANT USAGE
ON SEQUENCE public.hata_kaydi_hata_id_seq
TO vtys_hata_yazici;

DO $$
BEGIN
    EXECUTE format(
        'GRANT CONNECT ON DATABASE %I TO vtys_hata_yazici, vtys_hata_giris',
        current_database()
    );
END
$$;

COMMIT;