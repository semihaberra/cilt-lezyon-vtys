BEGIN;

ALTER TABLE public.sorgu
ADD COLUMN sorgu_vektoru_biomedclip vector(512);

ALTER TABLE public.sorgu_sonucu
ADD COLUMN rrf_skoru DOUBLE PRECISION,
ADD COLUMN clip_sirasi INTEGER,
ADD COLUMN biomedclip_sirasi INTEGER,
ADD COLUMN clip_benzerlik DOUBLE PRECISION,
ADD COLUMN biomedclip_benzerlik DOUBLE PRECISION;

ALTER TABLE public.sorgu
ADD CONSTRAINT ck_sorgu_rrf_vektorleri
CHECK (
    CASE
        WHEN filtreler->>'model' = 'rrf' THEN
            CASE filtreler->>'surum'
                WHEN 'pgvector' THEN
                    sorgu_vektoru IS NOT NULL
                    AND sorgu_vektoru_biomedclip IS NOT NULL
                WHEN 'qdrant' THEN
                    sorgu_vektoru IS NULL
                    AND sorgu_vektoru_biomedclip IS NULL
                ELSE FALSE
            END
        ELSE sorgu_vektoru_biomedclip IS NULL
    END
);

ALTER TABLE public.sorgu_sonucu
ADD CONSTRAINT ck_sorgu_sonucu_rrf
CHECK (
    (
        rrf_skoru IS NULL
        AND clip_sirasi IS NULL
        AND biomedclip_sirasi IS NULL
        AND clip_benzerlik IS NULL
        AND biomedclip_benzerlik IS NULL
    )
    OR
    (
        rrf_skoru IS NOT NULL
        AND rrf_skoru > 0
        AND rrf_skoru <= 1
        AND (
            clip_sirasi IS NOT NULL
            OR biomedclip_sirasi IS NOT NULL
        )
        AND (
            (
                clip_sirasi IS NULL
                AND clip_benzerlik IS NULL
            )
            OR
            (
                clip_sirasi IS NOT NULL
                AND clip_sirasi >= 1
                AND clip_benzerlik IS NOT NULL
                AND clip_benzerlik BETWEEN 0 AND 1
            )
        )
        AND (
            (
                biomedclip_sirasi IS NULL
                AND biomedclip_benzerlik IS NULL
            )
            OR
            (
                biomedclip_sirasi IS NOT NULL
                AND biomedclip_sirasi >= 1
                AND biomedclip_benzerlik IS NOT NULL
                AND biomedclip_benzerlik BETWEEN 0 AND 1
            )
        )
    )
);

COMMIT;
