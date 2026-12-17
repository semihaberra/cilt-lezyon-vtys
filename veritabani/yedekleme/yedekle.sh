#!/usr/bin/env bash
# =====================================================================
# PostgreSQL yedekleme (FR-55)
#
# Ne yapar:
#   1. Veritabanının parmak izini alır (satır sayıları, içerik özetleri,
#      yapı, sahipler, yetkiler).
#   2. Rolleri yedekler (pg_dumpall --roles-only). Roller veritabanına
#      değil sunucuya aittir; pg_dump onları almaz.
#   3. Veritabanını yedekler (pg_dump, özel biçim, sıkıştırılmış).
#   4. Yedeğin okunabildiğini denetler (pg_restore --list).
#   5. Parmak izini yeniden alır; iki parmak izi farklıysa yedek sırasında
#      veritabanına yazılmış demektir ve yedek geçersiz sayılır. Eşleşmeleri
#      ise yazma olmadığını KANITLAMAZ (arada yazılıp geri alınan bir değişiklik
#      görünmez; roller ve veritabanı ayrı anlarda alınır). Bu yüzden yedek,
#      uygulama veritabanına yazmıyorken alınmalıdır.
#   6. Dosyaların SHA-256 özetlerini yazar (geri yüklemede bütünlük denetimi).
#
# Kullanım (proje kök klasöründen):
#   bash veritabani/yedekleme/yedekle.sh [konteyner] [veritabani]
#   Varsayılan: konteyner = vtys-test, veritabani = vtys
#
# Yedeklerin yazılacağı klasör:
#   YEDEK_KLASORU ortam değişkeniyle seçilir; verilmezse <proje>/veri/yedekler.
#   Yedekler kişisel sağlık verisi içerir. .gitignore yedeklerin depoya
#   girmesini engeller, ama buluta yüklenmelerini engellemez. Klasör yolu
#   OneDrive, Dropbox, Google Drive ya da iCloud içinde görünüyorsa betik
#   hiçbir şey yazmadan durur; eşitlenmeyen bir klasör verin, örneğin:
#     YEDEK_KLASORU="$HOME/vtys_yedekler" bash veritabani/yedekleme/yedekle.sh
#
# Her yedek <YEDEK_KLASORU>/<veritabani>_<YYYYMMDD_HHMMSS>[_N]/ altına yazılır.
# Klasör tek adımda (mkdir) oluşturulur; aynı saniyede başlayan iki yedek
# aynı klasörü alamaz, ikincisi _2 ekiyle ayrı bir klasöre yazılır.
# =====================================================================
set -euo pipefail

# Git Bash, yola benzeyen argümanları Windows yoluna çevirmeye çalışır;
# docker'a giden argümanlar bozulmasın diye bu çeviriyi kapatıyoruz.
export MSYS_NO_PATHCONV=1

KONTEYNER="${1:-vtys-test}"
VERITABANI="${2:-vtys}"

BETIK_KLASORU="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJE_KLASORU="$(cd "$BETIK_KLASORU/../.." && pwd)"
ZAMAN="$(date +%Y%m%d_%H%M%S)"

hata() {
    echo "HATA: $*" >&2
    exit 1
}

psql_calistir() {
    docker exec -i "$KONTEYNER" psql -U postgres -X -q -At -F '|' -v ON_ERROR_STOP=1 "$@"
}

# Parmak izi dosyasından bir bölümü (başlığı hariç) yazdırır.
bolum() {
    sed -n "/^## $1/,/^## /{/^## /!p}" "$2"
}

# Yedekler kişisel sağlık verisi içerir; bulut eşitleme klasörüne yazılmaz.
# Karar klasör adına göre verilir: adı bilinen eşitleme klasörlerini yakalar,
# her eşitleme aracını değil.
bulut_klasoru_denetle() {
    case "${1,,}" in
        *onedrive*|*dropbox*|*"google drive"*|*googledrive*|*icloud*)
            echo "HATA: Yedek klasörü bir bulut eşitleme klasöründe görünüyor:" >&2
            echo "      $1" >&2
            echo "      Yedekler kişisel sağlık verisi içerir; buluta yüklenmemeleri için yedek alınmadı." >&2
            echo "      Eşitlenmeyen bir klasör verin, örneğin:" >&2
            echo "        YEDEK_KLASORU=\"\$HOME/vtys_yedekler\" bash veritabani/yedekleme/yedekle.sh" >&2
            exit 1
            ;;
    esac
}

# --- Ön denetimler ---------------------------------------------------
[[ "$VERITABANI" =~ ^[a-z_][a-z0-9_]*$ ]] || hata "Geçersiz veritabanı adı: $VERITABANI"

docker exec "$KONTEYNER" pg_isready -U postgres -q \
    || hata "'$KONTEYNER' konteynerine ulaşılamıyor. Docker Desktop açık mı, konteyner çalışıyor mu? (docker start $KONTEYNER)"

[ "$(psql_calistir -d postgres -c "SELECT count(*) FROM pg_database WHERE datname = '$VERITABANI'")" = "1" ] \
    || hata "'$KONTEYNER' içinde '$VERITABANI' veritabanı yok."

# --- Yedek klasörü ---------------------------------------------------
# Oluşturulan klasör ve dosyalar yalnızca sahibine açık olsun (kişisel veri).
umask 077

YEDEK_KOKU="${YEDEK_KLASORU:-$PROJE_KLASORU/veri/yedekler}"

# Klasör oluşturulmadan önce: bulut klasöründe boş bir klasör bile açılmasın.
bulut_klasoru_denetle "$YEDEK_KOKU"

mkdir -p "$YEDEK_KOKU" || hata "Yedek klasörü oluşturulamadı: $YEDEK_KOKU"
YEDEK_KOKU="$(cd "$YEDEK_KOKU" && pwd -P)"

# Bağlantılar çözüldükten sonra yeniden: adında "onedrive" geçmeyen ama
# eşitleme klasörüne giden bir bağlantı da yakalansın.
bulut_klasoru_denetle "$YEDEK_KOKU"

# Benzersiz klasör: mkdir tek adımda ya oluşturur ya da "zaten var" der.
# İki yedek aynı saniyede başlasa bile biri klasörü alır, diğeri _2'yi dener.
HEDEF="$YEDEK_KOKU/${VERITABANI}_${ZAMAN}"
ek=1
until mkdir "$HEDEF" 2>/dev/null; do
    ek=$((ek + 1))
    [ "$ek" -le 100 ] || hata "Benzersiz yedek klasörü oluşturulamadı: $YEDEK_KOKU"
    HEDEF="$YEDEK_KOKU/${VERITABANI}_${ZAMAN}_${ek}"
done

# Herhangi bir adım başarısız olursa yarım kalan yedek bırakılmaz:
# yarım bir yedek, sonradan sağlam sanılabilir.
TAMAM=0
temizle() {
    if [ "$TAMAM" != "1" ]; then
        echo "Yedekleme tamamlanamadı; yarım kalan klasör siliniyor: $HEDEF" >&2
        rm -rf "$HEDEF"
    fi
}
trap temizle EXIT

SECONDS=0

echo "[1/6] Parmak izi alınıyor (yedek öncesi)..."
psql_calistir -d "$VERITABANI" < "$BETIK_KLASORU/parmak_izi.sql" > "$HEDEF/parmak_izi.txt"

echo "[2/6] Roller yedekleniyor..."
docker exec "$KONTEYNER" pg_dumpall -U postgres --roles-only > "$HEDEF/roller.sql"

echo "[3/6] Veritabanı yedekleniyor (birkaç dakika sürebilir)..."
docker exec "$KONTEYNER" pg_dump -U postgres -d "$VERITABANI" -Fc > "$HEDEF/veritabani.dump"

echo "[4/6] Yedeğin okunabildiği denetleniyor..."
docker exec -i "$KONTEYNER" pg_restore --list < "$HEDEF/veritabani.dump" > "$HEDEF/icerik_listesi.txt" \
    || hata "Yedek dosyası okunamıyor (pg_restore --list başarısız)."

echo "[5/6] Parmak izi yeniden alınıyor (yedek sonrası)..."
psql_calistir -d "$VERITABANI" < "$BETIK_KLASORU/parmak_izi.sql" > "$HEDEF/parmak_izi_sonra.txt"
if ! diff -q "$HEDEF/parmak_izi.txt" "$HEDEF/parmak_izi_sonra.txt" > /dev/null; then
    hata "Yedek sırasında veritabanına yazıldı; parmak izi yedekle eşleşmeyebilir. Uygulama yazmıyorken tekrar deneyin."
fi
rm "$HEDEF/parmak_izi_sonra.txt"

echo "[6/6] Bilgi ve bütünlük dosyaları yazılıyor..."
SUNUCU_SURUMU="$(psql_calistir -d postgres -c "SHOW server_version")"
PG_DUMP_SURUMU="$(docker exec "$KONTEYNER" pg_dump --version)"
cat > "$HEDEF/bilgi.txt" <<EOF
zaman=$ZAMAN
konteyner=$KONTEYNER
veritabani=$VERITABANI
sunucu_surumu=$SUNUCU_SURUMU
pg_dump_surumu=$PG_DUMP_SURUMU
EOF
(cd "$HEDEF" && sha256sum bilgi.txt roller.sql veritabani.dump parmak_izi.txt > SHA256SUMS)

TAMAM=1

echo
echo "Yedekleme tamamlandı ($SECONDS sn): $HEDEF"
echo "Yedeklenen veritabanı:"
bolum ozet "$HEDEF/parmak_izi.txt" | sed 's/^/  /'
echo "Denetlenen tablo sayısı: $(bolum tablolar "$HEDEF/parmak_izi.txt" | wc -l)"
echo "Dosyalar:"
du -h "$HEDEF"/* | sed 's/^/  /'