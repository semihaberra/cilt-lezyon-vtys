"""
E-posta metinleri (FR-58, FR-63, NFR-28).

NFR-28: E-postalar teşhis, benzerlik skoru, risk bilgisi ya da hekim adı
İÇERMEZ. Yalnızca "sizinle bir değerlendirme paylaşıldı" bilgisini ve
sisteme giriş / hesap etkinleştirme bağlantısını taşır. Ayrıntılar yalnızca
kimliği doğrulanmış hasta oturumunda görülebilir.
"""

from datetime import datetime


TANI_UYARISI = (
    "Bu sistem tanı koymaz; paylaşılan bilgiler hekiminizin "
    "değerlendirmesine yardımcı olmak içindir. Sorularınız için "
    "lütfen hekiminizle görüşün."
)


def _selam(ad_soyad: str | None) -> str:
    ad = (ad_soyad or "").strip()
    return f"Merhaba {ad}," if ad else "Merhaba,"


def _tarih_metni(zaman: datetime) -> str:
    # Sunucunun yerel saatine çevrilir (Türkiye'de çalıştığı varsayılır)
    return zaman.astimezone().strftime("%d.%m.%Y %H:%M")


def davet_iletisi(
    ad_soyad: str | None,
    baglanti: str,
    son_tarih: datetime
) -> tuple[str, str]:
    """Şifresi olmayan (davetle açılmış) hasta için: konu ve gövde."""

    konu = "Hekiminiz sizinle bir değerlendirme paylaştı – hesabınızı etkinleştirin"

    govde = f"""{_selam(ad_soyad)}

Hekiminiz, cilt lezyonu karar destek sistemi üzerinden sizinle bir değerlendirme paylaştı. Paylaşılan bilgileri görebilmeniz için önce hesabınızı etkinleştirmeniz gerekiyor.

Hesabınızı etkinleştirmek için aşağıdaki bağlantıyı açın, şifrenizi belirleyin ve KVKK aydınlatma metnini onaylayın:

{baglanti}

Bu bağlantı {_tarih_metni(son_tarih)} tarihine kadar geçerlidir ve yalnızca bir kez kullanılabilir. Size daha önce davet e-postası gönderildiyse önceki bağlantılar artık geçersizdir; lütfen bu e-postadaki bağlantıyı kullanın.

Bu e-postayı beklemiyorsanız dikkate almayabilirsiniz; hesabınız siz şifre belirleyene kadar etkinleşmez.

{TANI_UYARISI}
"""
    return konu, govde


def bildirim_iletisi(
    ad_soyad: str | None,
    uygulama_adresi: str
) -> tuple[str, str]:
    """Şifresi olan (kayıtlı) hasta için: konu ve gövde."""

    konu = "Hekiminiz sizinle yeni bir değerlendirme paylaştı"

    govde = f"""{_selam(ad_soyad)}

Hekiminiz, cilt lezyonu karar destek sistemi üzerinden sizinle yeni bir değerlendirme paylaştı.

Görmek için sisteme giriş yapın:

{uygulama_adresi}

{TANI_UYARISI}
"""
    return konu, govde