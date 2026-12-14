"""Genel bilgilendirme sayfasi (FR-61): ABCDE kurali ve dermatologa ne zaman basvurulmali."""
import streamlit as st

from kimlik import rol_gerekli

rol_gerekli("hasta")

st.title("Ben ve cilt lezyonları hakkında")
st.info("Bu sayfa genel bilgi içindir; muayene ya da tanının yerine geçmez. Cildinizdeki bir "
        "değişiklikten endişe ediyorsanız hekiminize başvurun.")

st.subheader("Bu sistem ne yapar, ne yapmaz?")
st.markdown(
    "- Hekiminiz, lezyonunuzun görüntüsüne benzeyen daha önceki vakaları bulmak için bu sistemi "
    "kullanır. Benzer vakalar hekimin değerlendirmesine yardımcı olan bir bilgidir.\n"
    "- **Sistem teşhis koymaz.** Kesin değerlendirmeyi muayene eden hekiminiz yapar; gerekirse "
    "biyopsi gibi ek incelemeler ister.\n"
    "- Hekiminiz bir sonucu sizinle paylaştığında, \"Paylaşılan sonuçlar\" sayfasında onun notunu "
    "ve kontrol önerisini görürsünüz.")

st.subheader("ABCDE kuralı")
st.markdown("Benlerinizi kendiniz incelerken şu beş özelliğe dikkat edebilirsiniz:")
st.markdown(
    "| Harf | Özellik | Dikkat edilecek durum |\n"
    "|---|---|---|\n"
    "| **A** | Asimetri | Benin iki yarısı birbirine benzemiyor. |\n"
    "| **B** | Kenar (İng. *border*) | Kenarları düzensiz, girintili çıkıntılı ya da belirsiz. |\n"
    "| **C** | Renk (İng. *color*) | Aynı ben içinde birden fazla renk ya da ton var "
    "(kahverengi, siyah, kırmızı, beyaz, mavimsi). |\n"
    "| **D** | Çap (İng. *diameter*) | 6 milimetreden büyük (yaklaşık bir kurşun kalem silgisi kadar). "
    "Daha küçük benler de önemli olabilir. |\n"
    "| **E** | Değişim (İng. *evolving*) | Boyutu, şekli ya da rengi zamanla değişiyor; "
    "kaşıntı, kanama ya da kabuklanma başlamış. |")
st.caption("Bu özelliklerden birinin olması benin kötü huylu olduğu anlamına gelmez; ama hekime "
           "gösterilmesi için iyi bir nedendir.")

st.subheader("Ne zaman dermatoloğa başvurmalıyım?")
st.markdown(
    "- ABCDE özelliklerinden biri ya da birkaçı varsa,\n"
    "- yeni çıkan ve büyüyen bir ben fark ettiyseniz (özellikle yetişkinlikte),\n"
    "- bir ben diğer benlerinizden belirgin şekilde farklı görünüyorsa,\n"
    "- bir ben ya da lezyon kanıyor, kaşınıyor, sızıntı yapıyor veya kabuk bağlıyorsa,\n"
    "- birkaç hafta içinde iyileşmeyen bir yara varsa,\n"
    "- hekiminiz paylaşılan sonuçta bir kontrol önerdiyse, önerilen zamanda.")

st.subheader("Kendi kendine inceleme")
st.markdown(
    "Ayda bir, iyi ışıkta ve bir aynayla bütün vücudunuzu (sırt, kafa derisi, ayak tabanı ve "
    "tırnak altları dahil) kontrol etmek değişiklikleri erken fark etmenize yardımcı olur. "
    "Takip ettiğiniz bir benin fotoğrafını çekmek, değişimi karşılaştırmayı kolaylaştırır.")
