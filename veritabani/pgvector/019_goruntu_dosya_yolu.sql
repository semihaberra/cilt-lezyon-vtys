BEGIN;

SET LOCAL lock_timeout = '5s';

ALTER TABLE public.goruntu
ADD CONSTRAINT uq_goruntu_dosya_yolu
UNIQUE (dosya_yolu);

COMMIT;
