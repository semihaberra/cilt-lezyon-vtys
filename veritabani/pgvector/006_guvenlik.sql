DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1
        FROM pg_roles
        WHERE rolname = 'uygulama'
    ) THEN
        CREATE ROLE uygulama NOLOGIN;
    END IF;
END
$$;


REVOKE ALL ON ALL TABLES IN SCHEMA public
FROM uygulama;

REVOKE ALL ON ALL SEQUENCES IN SCHEMA public
FROM uygulama;

GRANT USAGE ON SCHEMA public
TO uygulama;


GRANT SELECT ON
    kaynak_hasta,
    lezyon,
    goruntu,
    teshis,
    anatomik_bolge,
    model,
    goruntu_vektoru
TO uygulama;


GRANT SELECT, INSERT ON sorgu
TO uygulama;


GRANT SELECT, INSERT ON paylasim
TO uygulama;

GRANT UPDATE (aktif_mi) ON paylasim
TO uygulama;


GRANT SELECT ON v_hasta_paylasim_ozeti
TO uygulama;


GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public
TO uygulama;


ALTER TABLE paylasim
ENABLE ROW LEVEL SECURITY;


CREATE POLICY paylasim_okuma
ON paylasim
FOR SELECT
TO uygulama
USING (
    hasta_id =
        NULLIF(
            current_setting('app.kullanici_id', true),
            ''
        )::INTEGER

    OR

    hekim_id =
        NULLIF(
            current_setting('app.kullanici_id', true),
            ''
        )::INTEGER
);


CREATE POLICY paylasim_ekleme
ON paylasim
FOR INSERT
TO uygulama
WITH CHECK (
    hekim_id = 
        NULLIF(
            current_setting('app.kullanici_id', true),
            ''
        )::INTEGER
);


CREATE POLICY paylasim_guncelleme
ON paylasim
FOR UPDATE
TO uygulama
USING (
    hekim_id =
        NULLIF(
            current_setting('app.kullanici_id', true),
            ''
        )::INTEGER
)
WITH CHECK (
    hekim_id =
        NULLIF(
            current_setting('app.kullanici_id', true),
            ''
        )::INTEGER
);


ALTER TABLE sorgu
ENABLE ROW LEVEL SECURITY;


CREATE POLICY sorgu_okuma
ON sorgu
FOR SELECT
TO uygulama
USING (
    hekim_id =
        NULLIF(
            current_setting('app.kullanici_id', true),
            ''
        )::INTEGER
);


CREATE POLICY sorgu_ekleme
ON sorgu
FOR INSERT
TO uygulama
WITH CHECK (
    hekim_id =
        NULLIF(
            current_setting('app.kullanici_id', true),
            ''
        )::INTEGER
);