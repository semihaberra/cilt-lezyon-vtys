CREATE TABLE kaynak_hasta (
    hasta_id VARCHAR(255) PRIMARY KEY,
    cinsiyet VARCHAR(255),
    kaynak_veri_seti VARCHAR(255) NOT NULL
);

CREATE TABLE teshis (
    teshis_id VARCHAR(255) PRIMARY KEY,
    ad VARCHAR(255) NOT NULL,
    kotu_huylu_mu BOOLEAN NOT NULL
);

CREATE TABLE anatomik_bolge (
    bolge_id VARCHAR(255) PRIMARY KEY,
    ad VARCHAR(255) NOT NULL
);

CREATE TABLE model (
    model_id SERIAL PRIMARY KEY,
    ad VARCHAR(255) NOT NULL,
    surum VARCHAR(255) NOT NULL,
    vektor_boyutu INTEGER NOT NULL
);

CREATE TABLE kullanici (
    kullanici_id SERIAL PRIMARY KEY,
    ad_soyad VARCHAR(255) NOT NULL,
    eposta VARCHAR(255) NOT NULL,
    sifre_ozeti TEXT NOT NULL,
    rol VARCHAR(30) NOT NULL,
    aktif_mi BOOLEAN NOT NULL,
    kvkk_onay_zamani TIMESTAMPTZ,
    olusturma_zamani TIMESTAMPTZ NOT NULL
);

CREATE TABLE indeks_testi (
    test_id SERIAL PRIMARY KEY,
    surum VARCHAR(10) NOT NULL,
    indeks_turu VARCHAR(30) NOT NULL,
    parametreler JSONB NOT NULL,
    niceleme VARCHAR(40),
    satir_sayisi INTEGER NOT NULL,
    eszamanli_istemci INTEGER NOT NULL,
    filtre_seciciligi NUMERIC(5,4),
    ortalama_ms NUMERIC(12,3) NOT NULL,
    p95_ms NUMERIC(12,3) NOT NULL,
    p99_ms NUMERIC(12,3) NOT NULL,
    sorgu_sn NUMERIC(12,3) NOT NULL,
    recall_10 NUMERIC(5,4) NOT NULL,
    olusturma_suresi_s NUMERIC(12,3) NOT NULL,
    disk_boyutu_bayt BIGINT NOT NULL,
    bellek_kullanimi_bayt BIGINT NOT NULL
);

CREATE TABLE lezyon (
    lezyon_id VARCHAR(255) PRIMARY KEY,
    kotu_huylu BOOLEAN NOT NULL,
    hasta_id VARCHAR(255),
    teshis_id VARCHAR(255) NOT NULL,
    bolge_id VARCHAR(255),

    FOREIGN KEY (hasta_id)
        REFERENCES kaynak_hasta(hasta_id),

    FOREIGN KEY (teshis_id)
        REFERENCES teshis(teshis_id),

    FOREIGN KEY (bolge_id)
        REFERENCES anatomik_bolge(bolge_id)
);

CREATE TABLE goruntu (
    goruntu_id VARCHAR(255) PRIMARY KEY,
    yaklasik_yas NUMERIC(5,1),
    dosya_yolu TEXT NOT NULL,
    veri_seti VARCHAR(20) NOT NULL,
    cinsiyet_kod VARCHAR(20),
    genislik INTEGER,
    yukseklik INTEGER,
    lezyon_id VARCHAR(255) NOT NULL,

    kopya_mi BOOLEAN NOT NULL DEFAULT FALSE,
    kopya_asil_id VARCHAR(255),

    FOREIGN KEY (lezyon_id)
        REFERENCES lezyon(lezyon_id),

    FOREIGN KEY (kopya_asil_id)
        REFERENCES goruntu(goruntu_id)
        DEFERRABLE INITIALLY DEFERRED,

    CONSTRAINT chk_kopya_eslesmesi CHECK (
        (kopya_mi = TRUE AND kopya_asil_id IS NOT NULL)
        OR
        (kopya_mi = FALSE AND kopya_asil_id IS NULL)
    ),

    CONSTRAINT chk_kopya_kendisi_degil CHECK (
        kopya_asil_id IS NULL
        OR kopya_asil_id <> goruntu_id
    )
);

CREATE TABLE goruntu_vektoru (
    vektor_id BIGSERIAL PRIMARY KEY,
    vektor VECTOR(512) NOT NULL,
    olusturma TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    goruntu_id VARCHAR(255) NOT NULL,
    model_id INTEGER NOT NULL,

    FOREIGN KEY (goruntu_id)
        REFERENCES goruntu(goruntu_id)
        ON DELETE CASCADE,

    FOREIGN KEY (model_id)
        REFERENCES model(model_id)
);

CREATE TABLE sorgu (
    sorgu_id BIGSERIAL PRIMARY KEY,
    zaman TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    sorgu_kaynagi VARCHAR(30) NOT NULL,
    sorgu_vektoru VECTOR(512),
    filtreler JSONB,
    sonuc_sayisi INTEGER NOT NULL,
    yanit_suresi_ms NUMERIC(12,3),
    hekim_id INTEGER NOT NULL,
    kaynak_goruntu_id VARCHAR(255),

    FOREIGN KEY (hekim_id)
        REFERENCES kullanici(kullanici_id),

    FOREIGN KEY (kaynak_goruntu_id)
        REFERENCES goruntu(goruntu_id)
);

CREATE TABLE sorgu_sonucu (
    sorgu_id BIGINT NOT NULL,
    goruntu_id VARCHAR(255) NOT NULL,
    sira INTEGER NOT NULL,
    benzerlik_skoru NUMERIC(7,6) NOT NULL, 
    ilgili_mi BOOLEAN,

    PRIMARY KEY (sorgu_id, goruntu_id),

    FOREIGN KEY (sorgu_id)
        REFERENCES sorgu(sorgu_id),

    FOREIGN KEY (goruntu_id)
        REFERENCES goruntu(goruntu_id)
        ON DELETE RESTRICT
);

CREATE TABLE geri_bildirim (
    geribildirim_id BIGSERIAL PRIMARY KEY,
    faydali_mi BOOLEAN NOT NULL,
    yorum TEXT, 
    zaman TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    sorgu_id BIGINT NOT NULL,
    hekim_id INTEGER NOT NULL,

    FOREIGN KEY (sorgu_id)
        REFERENCES sorgu(sorgu_id),

    FOREIGN KEY (hekim_id)
        REFERENCES kullanici(kullanici_id)
);

CREATE TABLE paylasim (
    paylasim_id BIGSERIAL PRIMARY KEY,
    hekim_notu TEXT,
    kontrol_onerisi TEXT,
    paylasim_zamani TIMESTAMPTZ NOT NULL,
    aktif_mi BOOLEAN NOT NULL,
    sorgu_id BIGINT NOT NULL,
    hasta_id INTEGER NOT NULL,
    hekim_id INTEGER NOT NULL,

    FOREIGN KEY (sorgu_id)
        REFERENCES sorgu(sorgu_id),

    FOREIGN KEY (hasta_id)
        REFERENCES kullanici(kullanici_id),

    FOREIGN KEY (hekim_id)
        REFERENCES kullanici(kullanici_id)
);

CREATE TABLE denetim_kaydi (
    kayit_id BIGSERIAL PRIMARY KEY,
    islem_turu VARCHAR(30) NOT NULL,
    tablo_adi VARCHAR(100) NOT NULL,
    ilgili_kayit_id VARCHAR(255) NOT NULL,
    eski_deger JSONB,
    yeni_deger JSONB,
    zaman TIMESTAMPTZ NOT NULL,
    kullanici_id INTEGER NOT NULL,

    FOREIGN KEY (kullanici_id)
        REFERENCES kullanici(kullanici_id)
);

CREATE TABLE hata_kaydi (
    hata_id BIGSERIAL PRIMARY KEY,
    zaman TIMESTAMPTZ NOT NULL,
    islem_adi VARCHAR(100) NOT NULL,
    kaynak_veritabani VARCHAR(30) NOT NULL,
    hata_kodu VARCHAR(30),
    mesaj TEXT NOT NULL,
    kullanici_id INTEGER,

    FOREIGN KEY (kullanici_id)
        REFERENCES kullanici(kullanici_id)
);

CREATE TABLE eposta_kuyrugu (
    eposta_id SERIAL PRIMARY KEY,
    tur VARCHAR(30) NOT NULL,
    durum VARCHAR(30) NOT NULL,
    deneme_sayisi INTEGER NOT NULL,
    zaman TIMESTAMPTZ NOT NULL,
    alici_kullanici_id INTEGER NOT NULL,
    paylasim_id BIGINT,

    FOREIGN KEY (alici_kullanici_id)
        REFERENCES kullanici(kullanici_id),

    FOREIGN KEY (paylasim_id)
        REFERENCES paylasim(paylasim_id)
);