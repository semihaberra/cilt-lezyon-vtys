#!/usr/bin/env bash
# =====================================================================
# PostgreSQL geri yükleme ve doğrulama (FR-55)
#
# Ne yapar:
#   1. Yedek dosyalarının SHA-256 özetlerini denetler (bozulma/değişiklik).
#   2. Hedef sunucunun hazır olmasını bekler; sürümü ve pgvector'ü denetler.
#      Hedef sunucu TEMİZ olmalıdır: postgres dışında rol, sistem veritabanları
#      dışında veritabanı bulunmamalıdır. Rol dosyası sunucunun tamamına
#      uygulandığı için, başka işlerin kullandığı aynı adlı rollerin ayarları
#      ve şifreleri değişebilir. Bu yüzden geri yükleme, yalnızca bu iş için
#      ayrılmış bir sunucuya yapılır.
#   3. Rolleri yükler: eksik olanları oluşturur, ayarlarını ve üyeliklerini
#      kurar. Tablo ve fonksiyon sahipleri bu rollere bağlı olduğu için
#      roller veritabanından ÖNCE gelmelidir.
#   4. Veritabanını yedekteki adıyla yeniden oluşturur (pg_restore --create).
#      Böylece veritabanı düzeyindeki yetkiler (GRANT CONNECT gibi) de gelir.
#      Sahiplikler korunur: SECURITY DEFINER fonksiyonların sahibi
#      süper kullanıcıya geçmez.
#   5. Geri yüklenen veritabanının parmak izini yedek anındakiyle
#      karşılaştırır; tek satır fark bile varsa başarısız sayar.
#      Ardından sorgu planlayıcı için istatistikleri toplar (ANALYZE).
#
# Kullanım (proje kök klasöründen):
#   bash veritabani/yedekleme/geri_yukle.sh <yedek_klasoru> [konteyner]
#   Varsayılan konteyner: vtys-test
#
# Temiz sunucu denetimini bilinçli olarak kapatmak için (önerilmez):
#   TEMIZ_SUNUCU_DENETIMI=kapali bash veritabani/yedekleme/geri_yukle.sh ...
# =====================================================================
set -euo pipefail

# Git Bash'in yol çevirisini kapat (bkz. yedekle.sh).
export MSYS_NO_PATHCONV=1

hata() {
    echo "HATA: $*" >&2
    exit 1
}

[ $# -ge 1 ] || { echo "Kullanım: bash $0 <yedek_klasoru> [konteyner]" >&2; exit 2; }
[ -d "$1" ] || hata "Yedek klasörü bulunamadı: $1"

YEDEK="$(cd "$1" && pwd)"
KONTEYNER="${2:-vtys-test}"
BETIK_KLASORU="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

psql_calistir() {
    docker exec -i "$KONTEYNER" psql -U postgres -X -q -At -F '|' -v ON_ERROR_STOP=1 "$@"
}

bolum() {
    sed -n "/^## $1/,/^## /{/^## /!p}" "$2"
}

SECONDS=0

# --- 1. Bütünlük -----------------------------------------------------
echo "[1/5] Yedek dosyalarının bütünlüğü denetleniyor..."
for dosya in bilgi.txt roller.sql veritabani.dump parmak_izi.txt SHA256SUMS; do
    [ -f "$YEDEK/$dosya" ] || hata "Yedek klasöründe '$dosya' yok: $YEDEK"
done
(cd "$YEDEK" && sha256sum --quiet -c SHA256SUMS) \
    || hata "SHA-256 denetimi başarısız: yedek dosyaları bozulmuş ya da değiştirilmiş."

VERITABANI="$(sed -n 's/^veritabani=//p' "$YEDEK/bilgi.txt")"
[[ "$VERITABANI" =~ ^[a-z_][a-z0-9_]*$ ]] || hata "bilgi.txt içinde geçerli bir veritabanı adı yok."

# --- 2. Hedef sunucu -------------------------------------------------
echo "[2/5] Hedef sunucu denetleniyor ($KONTEYNER)..."
# -h 127.0.0.1: Docker imajı ilk kurulumda geçici bir sunucu açar ve bu
# sunucu yalnızca yerel soket üzerinden dinler. TCP üzerinden yanıt
# geldiğinde asıl sunucu ayaktadır.
for _ in $(seq 1 60); do
    if docker exec "$KONTEYNER" pg_isready -h 127.0.0.1 -U postgres -q 2>/dev/null; then
        break
    fi
    sleep 1
done
docker exec "$KONTEYNER" pg_isready -h 127.0.0.1 -U postgres -q \
    || hata "'$KONTEYNER' konteynerindeki PostgreSQL 60 saniyede hazır olmadı."

KAYNAK_ANA_SURUM="$(sed -n 's/^sunucu_surumu=\([0-9]*\).*/\1/p' "$YEDEK/bilgi.txt")"
HEDEF_ANA_SURUM="$(psql_calistir -d postgres -c "SHOW server_version" | sed 's/^\([0-9]*\).*/\1/')"
[ "$HEDEF_ANA_SURUM" -ge "$KAYNAK_ANA_SURUM" ] \
    || hata "Hedef sunucu ($HEDEF_ANA_SURUM) yedeğin alındığı sunucudan ($KAYNAK_ANA_SURUM) eski."

[ "$(psql_calistir -d postgres -c "SELECT count(*) FROM pg_available_extensions WHERE name = 'vector'")" = "1" ] \
    || hata "Hedef sunucuda pgvector yok. pgvector/pgvector:pg17 imajını kullanın."

if [ "$(psql_calistir -d postgres -c "SELECT count(*) FROM pg_database WHERE datname = '$VERITABANI'")" != "0" ]; then
    hata "'$KONTEYNER' içinde '$VERITABANI' veritabanı zaten var; üzerine yazılmaz. Gerçekten silmek istiyorsanız önce: docker exec $KONTEYNER psql -U postgres -c \"DROP DATABASE $VERITABANI;\""
fi

# Temiz sunucu denetimi: başka veritabanı ya da başka rol olmamalı
DIGER_VERITABANLARI="$(psql_calistir -d postgres -c "SELECT coalesce(string_agg(datname, ', ' ORDER BY datname), '') FROM pg_database WHERE datname NOT IN ('postgres', 'template0', 'template1')")"
DIGER_ROLLER="$(psql_calistir -d postgres -c "SELECT coalesce(string_agg(rolname, ', ' ORDER BY rolname), '') FROM pg_roles WHERE rolname !~ '^pg_' AND rolname <> current_user")"

if [ -n "$DIGER_VERITABANLARI" ] || [ -n "$DIGER_ROLLER" ]; then
    if [ "${TEMIZ_SUNUCU_DENETIMI:-acik}" = "kapali" ]; then
        echo "UYARI: Hedef sunucu temiz değil, denetim bilinçli olarak kapatıldı." >&2
        [ -n "$DIGER_VERITABANLARI" ] && echo "       Diğer veritabanları: $DIGER_VERITABANLARI" >&2
        [ -n "$DIGER_ROLLER" ] && echo "       Mevcut roller (ayarları değişebilir): $DIGER_ROLLER" >&2
    else
        echo "Hedef sunucu temiz değil:" >&2
        [ -n "$DIGER_VERITABANLARI" ] && echo "  Diğer veritabanları: $DIGER_VERITABANLARI" >&2
        [ -n "$DIGER_ROLLER" ] && echo "  Mevcut roller: $DIGER_ROLLER" >&2
        hata "Rol dosyası sunucunun tamamına uygulanır; mevcut rollerin ayarları ve şifreleri değişebilir. Geri yüklemeyi yalnızca bu iş için açılmış yeni bir konteynere yapın (BENIOKU.md)."
    fi
fi

# --- 3. Roller -------------------------------------------------------
echo "[3/5] Roller yükleniyor..."
MEVCUT_ROLLER="$(psql_calistir -d postgres -c "SELECT string_agg(rolname, ',') FROM pg_roles")"
awk -v mevcut="$MEVCUT_ROLLER" '
    BEGIN {
        n = split(mevcut, liste, ",")
        for (i = 1; i <= n; i++) vardi[liste[i]] = 1
    }
    # Hedefte zaten olan rolü yeniden oluşturma (CREATE ROLE hata verir);
    # ayarları ve üyelikleri aşağıdaki ALTER/GRANT satırlarıyla yine kurulur.
    /^CREATE ROLE [^ ]+;$/ {
        ad = $3
        sub(/;$/, "", ad)
        gsub(/"/, "", ad)
        if (ad in vardi) next
    }
    # Kurulumu yapan süper kullanıcıya dokunma: hedefteki şifresi ve
    # ayarları kalsın.
    /^ALTER ROLE postgres / { next }
    { print }
' "$YEDEK/roller.sql" | psql_calistir -d postgres > /dev/null

# --- 4. Veritabanı ---------------------------------------------------
echo "[4/5] Veritabanı geri yükleniyor (birkaç dakika sürebilir)..."
if ! docker exec -i "$KONTEYNER" pg_restore -U postgres -d postgres --create --exit-on-error < "$YEDEK/veritabani.dump"; then
    hata "pg_restore başarısız. '$VERITABANI' yarım kalmış olabilir; inceledikten sonra silip tekrar deneyin."
fi

# --- 5. Doğrulama ----------------------------------------------------
echo "[5/5] Doğrulama: parmak izi yedek anındakiyle karşılaştırılıyor..."
DOGRULAMA="$YEDEK/dogrulama_${KONTEYNER}_$(date +%Y%m%d_%H%M%S).txt"
psql_calistir -d "$VERITABANI" < "$BETIK_KLASORU/parmak_izi.sql" > "$DOGRULAMA"
if ! diff -u "$YEDEK/parmak_izi.txt" "$DOGRULAMA"; then
    hata "Doğrulama BAŞARISIZ: geri yüklenen veritabanı yedekle aynı değil (farklar yukarıda)."
fi

# Geri yüklenen veritabanında istatistik yoktur; olmazsa sorgu planlayıcı
# indeksleri kullanmayan kötü planlar seçebilir.
docker exec "$KONTEYNER" vacuumdb -U postgres -d "$VERITABANI" --analyze-only -q

echo
echo "Geri yükleme ve doğrulama BAŞARILI ($SECONDS sn)."
echo "Geri yüklenen veritabanı ($KONTEYNER / $VERITABANI):"
bolum ozet "$DOGRULAMA" | sed 's/^/  /'
echo "Satır sayısı ve içerik özeti birebir aynı tablo sayısı: $(bolum tablolar "$DOGRULAMA" | wc -l)"
echo "Doğrulama çıktısı: $DOGRULAMA"