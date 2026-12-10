"""Çok dilli şablon sistemi: dil paketleri, dil tespiti, tarih/sayı/ürün biçimleme, hitap seçimi."""
import json
import re
import unicodedata
from datetime import date

import pandas as pd


def normalize_metin(s):
    """Dil bağımsız karşılaştırma: küçük harf + Türkçe harf dönüşümü + aksan temizliği. 'ÇIKAR' → 'cikar'"""
    s = str(s).replace("İ", "i").replace("I", "ı").lower()
    s = s.translate(str.maketrans("ıçşğüö", "icsguo"))
    s = unicodedata.normalize("NFKD", s)
    return "".join(c for c in s if not unicodedata.combining(c))


# kod: (Türkçe adı, İngilizce adı, yerel adı, bayrak, sağdan sola mı)
DIL_ADLARI = {
    "tr": ("Türkçe", "Turkish", "Türkçe", "🇹🇷", False),
    "en": ("İngilizce", "English", "English", "🇬🇧", False),
    "de": ("Almanca", "German", "Deutsch", "🇩🇪", False),
    "fr": ("Fransızca", "French", "Français", "🇫🇷", False),
    "es": ("İspanyolca", "Spanish", "Español", "🇪🇸", False),
    "it": ("İtalyanca", "Italian", "Italiano", "🇮🇹", False),
    "pt": ("Portekizce", "Portuguese", "Português", "🇵🇹", False),
    "nl": ("Felemenkçe", "Dutch", "Nederlands", "🇳🇱", False),
    "pl": ("Lehçe", "Polish", "Polski", "🇵🇱", False),
    "ro": ("Rumence", "Romanian", "Română", "🇷🇴", False),
    "ru": ("Rusça", "Russian", "Русский", "🇷🇺", False),
    "uk": ("Ukraynaca", "Ukrainian", "Українська", "🇺🇦", False),
    "ar": ("Arapça", "Arabic", "العربية", "🇸🇦", True),
    "az": ("Azerbaycanca", "Azerbaijani", "Azərbaycan dili", "🇦🇿", False),
    # ↓ yapay zekayla çevrilenler
    "bg": ("Bulgarca", "Bulgarian", "Български", "🇧🇬", False),
    "el": ("Yunanca", "Greek", "Ελληνικά", "🇬🇷", False),
    "ka": ("Gürcüce", "Georgian", "ქართული", "🇬🇪", False),
    "fa": ("Farsça", "Persian", "فارسی", "🇮🇷", True),
    "he": ("İbranice", "Hebrew", "עברית", "🇮🇱", True),
    "ur": ("Urduca", "Urdu", "اردو", "🇵🇰", True),
    "uz": ("Özbekçe", "Uzbek", "Oʻzbekcha", "🇺🇿", False),
    "kk": ("Kazakça", "Kazakh", "Қазақ тілі", "🇰🇿", False),
    "tk": ("Türkmence", "Turkmen", "Türkmençe", "🇹🇲", False),
    "ky": ("Kırgızca", "Kyrgyz", "Кыргызча", "🇰🇬", False),
    "sr": ("Sırpça", "Serbian", "Srpski", "🇷🇸", False),
    "hr": ("Hırvatça", "Croatian", "Hrvatski", "🇭🇷", False),
    "bs": ("Boşnakça", "Bosnian", "Bosanski", "🇧🇦", False),
    "sq": ("Arnavutça", "Albanian", "Shqip", "🇦🇱", False),
    "mk": ("Makedonca", "Macedonian", "Македонски", "🇲🇰", False),
    "sl": ("Slovence", "Slovenian", "Slovenščina", "🇸🇮", False),
    "hu": ("Macarca", "Hungarian", "Magyar", "🇭🇺", False),
    "cs": ("Çekçe", "Czech", "Čeština", "🇨🇿", False),
    "sk": ("Slovakça", "Slovak", "Slovenčina", "🇸🇰", False),
    "sv": ("İsveççe", "Swedish", "Svenska", "🇸🇪", False),
    "da": ("Danca", "Danish", "Dansk", "🇩🇰", False),
    "no": ("Norveççe", "Norwegian", "Norsk", "🇳🇴", False),
    "fi": ("Fince", "Finnish", "Suomi", "🇫🇮", False),
    "et": ("Estonca", "Estonian", "Eesti", "🇪🇪", False),
    "lv": ("Letonca", "Latvian", "Latviešu", "🇱🇻", False),
    "lt": ("Litvanca", "Lithuanian", "Lietuvių", "🇱🇹", False),
    "zh": ("Çince", "Chinese (Simplified)", "中文", "🇨🇳", False),
    "ja": ("Japonca", "Japanese", "日本語", "🇯🇵", False),
    "ko": ("Korece", "Korean", "한국어", "🇰🇷", False),
    "hi": ("Hintçe", "Hindi", "हिन्दी", "🇮🇳", False),
    "bn": ("Bengalce", "Bengali", "বাংলা", "🇧🇩", False),
    "id": ("Endonezce", "Indonesian", "Bahasa Indonesia", "🇮🇩", False),
    "ms": ("Malayca", "Malay", "Bahasa Melayu", "🇲🇾", False),
    "vi": ("Vietnamca", "Vietnamese", "Tiếng Việt", "🇻🇳", False),
    "th": ("Tayca", "Thai", "ไทย", "🇹🇭", False),
    "sw": ("Svahili", "Swahili", "Kiswahili", "🇰🇪", False),
    "am": ("Amharca", "Amharic", "አማርኛ", "🇪🇹", False),
}


def dil_etiketi(kod):
    a = DIL_ADLARI.get(kod)
    return f"{a[3]} {a[0]}" if a else kod


def dil_rtl(kod):
    return DIL_ADLARI.get(kod, ("", "", "", "", False))[4]


# Düzenlenebilir paket alanları (sıra = arayüzdeki sıra)
PAKET_ALANLARI = {
    "konu": "Konu",
    "selam_erkek": "Erkek — {ad} ve/veya {soyad}",
    "selam_kadin": "Kadın — {ad} ve/veya {soyad}",
    "selam_notr": "Cinsiyet bilinmiyor — {tam} (ad soyad)",
    "selam_ilk_ad": "Sadece ilk ad biliniyor — {ad} (boş = bu dilde kullanma)",
    "selam_ekip": "Kişi yok, firma var — {firma}",
    "selam_genel": "Kişi de firma da yok",
    "giris_urunlu": "Giriş – son alım bilgisi VARSA",
    "giris_urunsuz": "Giriş – son alım bilgisi YOKSA",
    "ana_metin": "Ana Metin",
    "kapanis": "Kapanış",
    "ret_metni": "Ret / çıkış metni (mail altına küçük gri yazı)",
    "cikis_kelimesi": "Çıkış kelimesi (alıcı bunu yazarsa kara listeye alınır)",
    "imza_unvan": "İmza unvanı (boşsa genel unvan kullanılır)",
    "aylar": "Ay adları (virgülle, tarih içindeki hâliyle)",
    "tarih_kalip": "Tarih kalıbı — {g} gün, {ay} ay, {y} yıl",
    "binlik": "Binlik ayıracı",
    "adet": "Adet kalıbı — {n}",
    "grup": "Ürün grubu kalıbı — {grup}",
    "iki_kalip": "İki ürün — {a} ve {b}",
    "diger": "3+ ürün — {a}, {b} ve diğerleri",
    "urun_gruplari": "Ürün grubu çevirileri (her satır: Türkçe=çeviri)",
}
SELAM_ALANLARI = ["selam_erkek", "selam_kadin", "selam_notr", "selam_ilk_ad", "selam_ekip", "selam_genel"]
BICIM_ALANLARI = ["aylar", "tarih_kalip", "binlik", "adet", "grup", "iki_kalip", "diger", "urun_gruplari", "imza_unvan"]
COK_SATIRLI = {"giris_urunlu", "giris_urunsuz", "ana_metin", "kapanis", "urun_gruplari"}

DIL_PAKETLERI = {
    "tr": {
        "konu": "{firma} | Yeni dönem ihtiyaçlarınız",
        "selam_erkek": "Merhaba {ad} Bey,", "selam_kadin": "Merhaba {ad} Hanım,", "selam_notr": "Merhaba {tam},",
        "selam_ilk_ad": "", "selam_ekip": "Merhaba {firma} Ekibi,", "selam_genel": "Merhaba,",
        "giris_urunlu": "Umarım her şey yolundadır.\n\n{son_tarih} tarihli {son_urun} siparişiniz için tekrar teşekkür ederiz. "
                        "Sizinle çalışmak bizim için her zaman büyük bir memnuniyet.",
        "giris_urunsuz": "Umarım her şey yolundadır.\n\nGeçmiş dönemde bizi tercih ettiğiniz için tekrar teşekkür ederiz. Sizinle çalışmak bizim için her zaman büyük bir memnuniyet.",
        "ana_metin": "Yeni dönem ihtiyaçlarınızı planlıyorsanız, aynı ürünleri sizin için hızlıca hazırlayabilir; güncel fiyat ve termin bilgimizi aynı gün içerisinde paylaşabiliriz.\n\nFarklı bir ihtiyacınız olması durumunda da diğer ürün ve hizmetlerimizle memnuniyetle yardımcı olabiliriz.\n\nİhtiyacınızı ve adedi bu e-postaya kısaca yazmanız yeterli; gerisini biz hallederiz.",
        "kapanis": "Şimdiden iyi çalışmalar ve keyifli günler dilerim.",
        "ret_metni": "Bu e-postayı almak istemiyorsanız bu maile 'ÇIKAR' yazarak yanıtlayabilirsiniz.",
        "cikis_kelimesi": "ÇIKAR", "imza_unvan": "",
        "aylar": "Ocak,Şubat,Mart,Nisan,Mayıs,Haziran,Temmuz,Ağustos,Eylül,Ekim,Kasım,Aralık",
        "tarih_kalip": "{g} {ay} {y}", "binlik": ".", "adet": "{n} adet", "grup": "{grup}",
        "iki_kalip": "{a} ve {b}", "diger": "{a}, {b} ve diğer ürünleri içeren", "urun_gruplari": "",
    },
    "en": {
        "konu": "{firma} | Your requirements for the coming period",
        "selam_erkek": "Dear Mr {soyad},", "selam_kadin": "Dear Ms {soyad},", "selam_notr": "Dear {tam},",
        "selam_ilk_ad": "Dear {ad},", "selam_ekip": "Dear {firma} Team,", "selam_genel": "Dear Sir or Madam,",
        "giris_urunlu": "I hope this email finds you well.\n\nThank you once again for your order of {son_urun}, dated {son_tarih}. "
                        "It is always a pleasure to work with you.",
        "giris_urunsuz": "I hope this email finds you well.\n\nThank you once again for working with us in the past. It is always a pleasure to work with you.",
        "ana_metin": "If you are planning your requirements for the coming period, we can quickly prepare the same products for you and share our current pricing and lead time on the same day.\n\nIf you need something different, we would also be happy to help with the rest of our product and service range.\n\nSimply reply to this email with what you need and the quantity – we will take care of the rest.",
        "kapanis": "Thank you, and have a great day.\n\nBest regards,",
        "ret_metni": "If you would prefer not to receive these emails, simply reply with 'UNSUBSCRIBE'.",
        "cikis_kelimesi": "UNSUBSCRIBE", "imza_unvan": "",
        "aylar": "January,February,March,April,May,June,July,August,September,October,November,December",
        "tarih_kalip": "{g} {ay} {y}", "binlik": ",", "adet": "{n}", "grup": "{grup}",
        "iki_kalip": "{a} and {b}", "diger": "{a}, {b} and other items",
        "urun_gruplari": "",
    },
    "de": {
        "konu": "{firma} | Ihr Bedarf für die kommende Zeit",
        "selam_erkek": "Sehr geehrter Herr {soyad},", "selam_kadin": "Sehr geehrte Frau {soyad},", "selam_notr": "Guten Tag {tam},",
        "selam_ilk_ad": "", "selam_ekip": "Sehr geehrtes {firma}-Team,", "selam_genel": "Sehr geehrte Damen und Herren,",
        "giris_urunlu": "ich hoffe, es geht Ihnen gut.\n\nVielen Dank nochmals für Ihre Bestellung vom {son_tarih}: {son_urun}. "
                        "Es ist uns immer eine große Freude, mit Ihnen zusammenzuarbeiten.",
        "giris_urunsuz": "ich hoffe, es geht Ihnen gut.\n\nVielen Dank nochmals für die bisherige Zusammenarbeit. Es ist uns immer eine Freude, mit Ihnen zu arbeiten.",
        "ana_metin": "Falls Sie Ihren Bedarf für die kommende Zeit planen, können wir dieselben Produkte kurzfristig für Sie vorbereiten und Ihnen aktuelle Preise und Lieferzeiten noch am selben Tag mitteilen.\n\nWenn Sie etwas anderes benötigen, helfen wir Ihnen auch gerne mit unserem übrigen Produkt- und Leistungsangebot weiter.\n\nAntworten Sie einfach kurz auf diese E-Mail mit Ihrem Bedarf und der Menge – um alles Weitere kümmern wir uns.",
        "kapanis": "Wir freuen uns auf Ihre Rückmeldung.\n\nMit freundlichen Grüßen",
        "ret_metni": "Wenn Sie keine weiteren E-Mails von uns erhalten möchten, antworten Sie bitte mit „ABMELDEN“.",
        "cikis_kelimesi": "ABMELDEN", "imza_unvan": "",
        "aylar": "Januar,Februar,März,April,Mai,Juni,Juli,August,September,Oktober,November,Dezember",
        "tarih_kalip": "{g}. {ay} {y}", "binlik": ".", "adet": "{n} Stück", "grup": "({grup})",
        "iki_kalip": "{a} und {b}", "diger": "{a}, {b} und weitere Artikel",
        "urun_gruplari": "",
    },
    "fr": {
        "konu": "{firma} | Vos besoins pour la période à venir",
        "selam_erkek": "Bonjour Monsieur {soyad},", "selam_kadin": "Bonjour Madame {soyad},", "selam_notr": "Bonjour {tam},",
        "selam_ilk_ad": "", "selam_ekip": "Bonjour à l'équipe {firma},", "selam_genel": "Madame, Monsieur,",
        "giris_urunlu": "J'espère que vous allez bien.\n\nNous vous remercions encore pour votre commande du {son_tarih} : {son_urun}. "
                        "C'est toujours un plaisir de travailler avec vous.",
        "giris_urunsuz": "J'espère que vous allez bien.\n\nNous vous remercions encore pour votre confiance passée. C'est toujours un plaisir de travailler avec vous.",
        "ana_metin": "Si vous planifiez vos besoins pour la période à venir, nous pouvons rapidement préparer les mêmes produits et vous communiquer nos prix et délais actuels le jour même.\n\nSi vous avez besoin d'autre chose, nous serons également ravis de vous aider avec le reste de notre gamme de produits et services.\n\nIl vous suffit de répondre à cet e-mail en indiquant votre besoin et la quantité – nous nous occupons du reste.",
        "kapanis": "Dans l'attente de votre retour, je vous souhaite une excellente journée.\n\nCordialement,",
        "ret_metni": "Si vous ne souhaitez plus recevoir nos e-mails, répondez simplement « DÉSINSCRIRE ».",
        "cikis_kelimesi": "DÉSINSCRIRE", "imza_unvan": "",
        "aylar": "janvier,février,mars,avril,mai,juin,juillet,août,septembre,octobre,novembre,décembre",
        "tarih_kalip": "{g} {ay} {y}", "binlik": " ", "adet": "{n} pièces", "grup": "({grup})",
        "iki_kalip": "{a} et {b}", "diger": "{a}, {b} et d'autres articles",
        "urun_gruplari": "",
    },
    "es": {
        "konu": "{firma} | Sus necesidades para el próximo período",
        "selam_erkek": "Estimado Sr. {soyad}:", "selam_kadin": "Estimada Sra. {soyad}:", "selam_notr": "Estimado/a {tam}:",
        "selam_ilk_ad": "", "selam_ekip": "Estimado equipo de {firma}:", "selam_genel": "Estimados señores:",
        "giris_urunlu": "Esperamos que todo vaya muy bien.\n\nLe agradecemos nuevamente su pedido del {son_tarih}: {son_urun}. "
                        "Siempre es un placer trabajar con ustedes.",
        "giris_urunsuz": "Esperamos que todo vaya muy bien.\n\nLe agradecemos nuevamente la confianza depositada en nosotros. Siempre es un placer trabajar con usted.",
        "ana_metin": "Si está planificando sus necesidades para el próximo período, podemos preparar rápidamente los mismos productos y enviarle nuestros precios y plazos actualizados el mismo día.\n\nSi necesita algo diferente, también estaremos encantados de ayudarle con el resto de nuestra gama de productos y servicios.\n\nBasta con responder a este correo indicando lo que necesita y la cantidad; nosotros nos encargamos del resto.",
        "kapanis": "Quedamos a la espera de sus noticias.\n\nUn cordial saludo,",
        "ret_metni": "Si prefiere no recibir más correos nuestros, responda simplemente con «BAJA».",
        "cikis_kelimesi": "BAJA", "imza_unvan": "",
        "aylar": "enero,febrero,marzo,abril,mayo,junio,julio,agosto,septiembre,octubre,noviembre,diciembre",
        "tarih_kalip": "{g} de {ay} de {y}", "binlik": ".", "adet": "{n} uds.", "grup": "({grup})",
        "iki_kalip": "{a} y {b}", "diger": "{a}, {b} y otros artículos",
        "urun_gruplari": "",
    },
    "it": {
        "konu": "{firma} | Le vostre esigenze per il prossimo periodo",
        "selam_erkek": "Gentile Sig. {soyad},", "selam_kadin": "Gentile Sig.ra {soyad},", "selam_notr": "Gentile {tam},",
        "selam_ilk_ad": "", "selam_ekip": "Gentile team {firma},", "selam_genel": "Gentili Signori,",
        "giris_urunlu": "spero che stiate bene.\n\nVi ringraziamo ancora per il vostro ordine del {son_tarih}: {son_urun}. "
                        "È sempre un piacere lavorare con voi.",
        "giris_urunsuz": "spero che stiate bene.\n\nVi ringraziamo ancora per la fiducia accordataci in passato. È sempre un piacere lavorare con voi.",
        "ana_metin": "Se state pianificando le vostre esigenze per il prossimo periodo, possiamo preparare rapidamente gli stessi prodotti e comunicarvi prezzi e tempi di consegna aggiornati in giornata.\n\nSe avete bisogno di qualcosa di diverso, saremo lieti di aiutarvi anche con il resto della nostra gamma di prodotti e servizi.\n\nÈ sufficiente rispondere a questa e-mail indicando la vostra esigenza e la quantità: al resto pensiamo noi.",
        "kapanis": "Restiamo in attesa di un vostro riscontro.\n\nCordiali saluti,",
        "ret_metni": "Se non desiderate ricevere altre e-mail, rispondete semplicemente «CANCELLAMI».",
        "cikis_kelimesi": "CANCELLAMI", "imza_unvan": "",
        "aylar": "gennaio,febbraio,marzo,aprile,maggio,giugno,luglio,agosto,settembre,ottobre,novembre,dicembre",
        "tarih_kalip": "{g} {ay} {y}", "binlik": ".", "adet": "{n} pz", "grup": "({grup})",
        "iki_kalip": "{a} e {b}", "diger": "{a}, {b} e altri articoli",
        "urun_gruplari": "",
    },
    "pt": {
        "konu": "{firma} | As suas necessidades para o próximo período",
        "selam_erkek": "Caro Sr. {soyad},", "selam_kadin": "Cara Sra. {soyad},", "selam_notr": "Caro(a) {tam},",
        "selam_ilk_ad": "", "selam_ekip": "Cara equipa {firma},", "selam_genel": "Exmos. Senhores,",
        "giris_urunlu": "Esperamos que esteja tudo bem.\n\nAgradecemos mais uma vez a sua encomenda de {son_tarih}: {son_urun}. "
                        "É sempre um prazer trabalhar convosco.",
        "giris_urunsuz": "Esperamos que esteja tudo bem.\n\nAgradecemos mais uma vez a confiança que depositou em nós. É sempre um prazer trabalhar consigo.",
        "ana_metin": "Se estiver a planear as suas necessidades para o próximo período, podemos preparar rapidamente os mesmos produtos e enviar-lhe os nossos preços e prazos atualizados no mesmo dia.\n\nSe precisar de algo diferente, teremos também todo o gosto em ajudar com o resto da nossa gama de produtos e serviços.\n\nBasta responder a este e-mail com aquilo de que precisa e a quantidade – nós tratamos do resto.",
        "kapanis": "Ficamos a aguardar o seu contacto.\n\nCom os melhores cumprimentos,",
        "ret_metni": "Se preferir não receber mais e-mails nossos, responda simplesmente «CANCELAR SUBSCRIÇÃO».",
        "cikis_kelimesi": "CANCELAR SUBSCRIÇÃO", "imza_unvan": "",
        "aylar": "janeiro,fevereiro,março,abril,maio,junho,julho,agosto,setembro,outubro,novembro,dezembro",
        "tarih_kalip": "{g} de {ay} de {y}", "binlik": ".", "adet": "{n} un.", "grup": "({grup})",
        "iki_kalip": "{a} e {b}", "diger": "{a}, {b} e outros artigos",
        "urun_gruplari": "",
    },
    "nl": {
        "konu": "{firma} | Uw behoefte voor de komende periode",
        "selam_erkek": "Geachte heer {soyad},", "selam_kadin": "Geachte mevrouw {soyad},", "selam_notr": "Beste {tam},",
        "selam_ilk_ad": "", "selam_ekip": "Beste {firma}-team,", "selam_genel": "Geachte heer/mevrouw,",
        "giris_urunlu": "Ik hoop dat alles goed met u gaat.\n\nNogmaals hartelijk dank voor uw bestelling van {son_tarih}: {son_urun}. "
                        "Het is altijd een genoegen om met u samen te werken.",
        "giris_urunsuz": "Ik hoop dat alles goed met u gaat.\n\nNogmaals hartelijk dank voor de prettige samenwerking in het verleden. Het is altijd een genoegen om met u samen te werken.",
        "ana_metin": "Als u uw behoefte voor de komende periode aan het plannen bent, kunnen wij dezelfde producten snel voor u klaarzetten en u onze actuele prijzen en levertijden nog dezelfde dag doorgeven.\n\nHeeft u iets anders nodig, dan helpen wij u ook graag verder met de rest van ons assortiment producten en diensten.\n\nBeantwoord deze e-mail gewoon kort met wat u nodig heeft en de hoeveelheid – wij regelen de rest.",
        "kapanis": "Wij kijken uit naar uw reactie.\n\nMet vriendelijke groet,",
        "ret_metni": "Wilt u geen e-mails meer van ons ontvangen? Antwoord dan met 'AFMELDEN'.",
        "cikis_kelimesi": "AFMELDEN", "imza_unvan": "",
        "aylar": "januari,februari,maart,april,mei,juni,juli,augustus,september,oktober,november,december",
        "tarih_kalip": "{g} {ay} {y}", "binlik": ".", "adet": "{n} st.", "grup": "({grup})",
        "iki_kalip": "{a} en {b}", "diger": "{a}, {b} en andere artikelen",
        "urun_gruplari": "",
    },
    "pl": {
        "konu": "{firma} | Państwa potrzeby na nadchodzący okres",
        "selam_erkek": "Szanowny Panie,", "selam_kadin": "Szanowna Pani,", "selam_notr": "Dzień dobry,",
        "selam_ilk_ad": "", "selam_ekip": "Szanowni Państwo,", "selam_genel": "Szanowni Państwo,",
        "giris_urunlu": "Mam nadzieję, że wszystko u Państwa w porządku.\n\nJeszcze raz dziękujemy za zamówienie z dnia "
                        "{son_tarih}: {son_urun}. Współpraca z Państwem to dla nas zawsze przyjemność.",
        "giris_urunsuz": "Mam nadzieję, że wszystko u Państwa w porządku.\n\nJeszcze raz dziękujemy za dotychczasową współpracę. Współpraca z Państwem to dla nas zawsze przyjemność.",
        "ana_metin": "Jeśli planują Państwo zapotrzebowanie na nadchodzący okres, możemy szybko przygotować te same produkty i jeszcze tego samego dnia przesłać aktualne ceny oraz terminy realizacji.\n\nJeśli potrzebują Państwo czegoś innego, chętnie pomożemy również w zakresie pozostałej oferty naszych produktów i usług.\n\nWystarczy krótko odpowiedzieć na tę wiadomość, podając potrzebny produkt i ilość – resztą zajmiemy się my.",
        "kapanis": "Czekamy na Państwa odpowiedź.\n\nZ poważaniem,",
        "ret_metni": "Jeśli nie chcą Państwo otrzymywać od nas wiadomości, prosimy odpowiedzieć słowem „WYPISZ”.",
        "cikis_kelimesi": "WYPISZ", "imza_unvan": "",
        "aylar": "stycznia,lutego,marca,kwietnia,maja,czerwca,lipca,sierpnia,września,października,listopada,grudnia",
        "tarih_kalip": "{g} {ay} {y} r.", "binlik": " ", "adet": "{n} szt.", "grup": "({grup})",
        "iki_kalip": "{a} i {b}", "diger": "{a}, {b} i inne produkty",
        "urun_gruplari": "",
    },
    "ro": {
        "konu": "{firma} | Necesitățile dumneavoastră pentru perioada următoare",
        "selam_erkek": "Stimate domnule {soyad},", "selam_kadin": "Stimată doamnă {soyad},", "selam_notr": "Bună ziua, {tam},",
        "selam_ilk_ad": "", "selam_ekip": "Stimată echipă {firma},", "selam_genel": "Stimate doamne și stimați domni,",
        "giris_urunlu": "Sper că sunteți bine.\n\nVă mulțumim încă o dată pentru comanda din {son_tarih}: {son_urun}. "
                        "Este întotdeauna o plăcere să colaborăm cu dumneavoastră.",
        "giris_urunsuz": "Sper că sunteți bine.\n\nVă mulțumim încă o dată pentru colaborarea din trecut. Este întotdeauna o plăcere să lucrăm cu dumneavoastră.",
        "ana_metin": "Dacă vă planificați necesarul pentru perioada următoare, putem pregăti rapid aceleași produse și vă putem comunica prețurile și termenele de livrare actuale în aceeași zi.\n\nDacă aveți nevoie de altceva, vă ajutăm cu plăcere și cu restul gamei noastre de produse și servicii.\n\nEste suficient să răspundeți la acest e-mail precizând ce vă trebuie și cantitatea – de restul ne ocupăm noi.",
        "kapanis": "Așteptăm cu interes răspunsul dumneavoastră.\n\nCu stimă,",
        "ret_metni": "Dacă nu mai doriți să primiți e-mailuri de la noi, răspundeți simplu cu „DEZABONARE”.",
        "cikis_kelimesi": "DEZABONARE", "imza_unvan": "",
        "aylar": "ianuarie,februarie,martie,aprilie,mai,iunie,iulie,august,septembrie,octombrie,noiembrie,decembrie",
        "tarih_kalip": "{g} {ay} {y}", "binlik": ".", "adet": "{n} buc.", "grup": "({grup})",
        "iki_kalip": "{a} și {b}", "diger": "{a}, {b} și alte produse",
        "urun_gruplari": "",
    },
    "ru": {
        "konu": "{firma} | Ваши потребности на ближайший период",
        "selam_erkek": "Уважаемый господин {soyad}!", "selam_kadin": "Уважаемая госпожа {soyad}!", "selam_notr": "Добрый день, {tam}!",
        "selam_ilk_ad": "", "selam_ekip": "Уважаемые коллеги из {firma}!", "selam_genel": "Уважаемые коллеги!",
        "giris_urunlu": "Надеемся, у Вас всё хорошо.\n\nЕщё раз благодарим Вас за заказ от {son_tarih}: {son_urun}. "
                        "Сотрудничать с Вами — всегда большое удовольствие.",
        "giris_urunsuz": "Надеемся, у Вас всё хорошо.\n\nЕщё раз благодарим Вас за сотрудничество в прошлом. Работать с Вами — всегда большое удовольствие.",
        "ana_metin": "Если Вы планируете потребности на ближайший период, мы можем быстро подготовить для Вас те же продукты и в тот же день сообщить актуальные цены и сроки поставки.\n\nЕсли Вам нужно что-то другое, мы также с удовольствием поможем с остальным ассортиментом наших продуктов и услуг.\n\nПросто ответьте на это письмо, указав, что Вам нужно и в каком количестве, — остальное мы возьмём на себя.",
        "kapanis": "Будем рады Вашему ответу.\n\nС уважением,",
        "ret_metni": "Если Вы не хотите получать от нас письма, просто ответьте словом «ОТПИСАТЬСЯ».",
        "cikis_kelimesi": "ОТПИСАТЬСЯ", "imza_unvan": "",
        "aylar": "января,февраля,марта,апреля,мая,июня,июля,августа,сентября,октября,ноября,декабря",
        "tarih_kalip": "{g} {ay} {y} г.", "binlik": " ", "adet": "{n} шт.", "grup": "({grup})",
        "iki_kalip": "{a} и {b}", "diger": "{a}, {b} и другие позиции",
        "urun_gruplari": "",
    },
    "uk": {
        "konu": "{firma} | Ваші потреби на найближчий період",
        "selam_erkek": "Шановний пане {soyad}!", "selam_kadin": "Шановна пані {soyad}!", "selam_notr": "Добрий день, {tam}!",
        "selam_ilk_ad": "", "selam_ekip": "Шановні колеги з {firma}!", "selam_genel": "Шановні колеги!",
        "giris_urunlu": "Сподіваємося, у Вас усе добре.\n\nЩе раз дякуємо Вам за замовлення від {son_tarih}: {son_urun}. "
                        "Співпрацювати з Вами — завжди велике задоволення.",
        "giris_urunsuz": "Сподіваємося, у Вас усе добре.\n\nЩе раз дякуємо Вам за співпрацю в минулому. Працювати з Вами — завжди велике задоволення.",
        "ana_metin": "Якщо Ви плануєте потреби на найближчий період, ми можемо швидко підготувати для Вас ті самі продукти й того ж дня повідомити актуальні ціни та терміни постачання.\n\nЯкщо Вам потрібно щось інше, ми також із задоволенням допоможемо з рештою нашого асортименту продуктів і послуг.\n\nПросто дайте відповідь на цей лист, зазначивши, що Вам потрібно і в якій кількості, — решту ми візьмемо на себе.",
        "kapanis": "Будемо раді Вашій відповіді.\n\nЗ повагою,",
        "ret_metni": "Якщо Ви не бажаєте отримувати від нас листи, просто дайте відповідь словом «ВІДПИСАТИСЯ».",
        "cikis_kelimesi": "ВІДПИСАТИСЯ", "imza_unvan": "",
        "aylar": "січня,лютого,березня,квітня,травня,червня,липня,серпня,вересня,жовтня,листопада,грудня",
        "tarih_kalip": "{g} {ay} {y} р.", "binlik": " ", "adet": "{n} шт.", "grup": "({grup})",
        "iki_kalip": "{a} та {b}", "diger": "{a}, {b} та інші позиції",
        "urun_gruplari": "",
    },
    "ar": {
        "konu": "{firma} | احتياجاتكم للفترة القادمة",
        "selam_erkek": "السيد {soyad} المحترم،", "selam_kadin": "السيدة {soyad} المحترمة،", "selam_notr": "عزيزي/عزيزتي {tam}،",
        "selam_ilk_ad": "", "selam_ekip": "فريق {firma} المحترم،", "selam_genel": "السادة المحترمون،",
        "giris_urunlu": "تحية طيبة وبعد،\n\nنود أن نشكركم مجدداً على طلبيتكم بتاريخ {son_tarih}: {son_urun}. "
                        "ويسعدنا دائماً التعاون معكم.",
        "giris_urunsuz": "تحية طيبة وبعد،\n\nنود أن نشكركم مجدداً على تعاونكم معنا في الفترة الماضية. يسعدنا دائماً العمل معكم.",
        "ana_metin": "إذا كنتم تخططون لاحتياجاتكم للفترة القادمة، يمكننا تجهيز المنتجات نفسها لكم بسرعة وإرسال أسعارنا ومواعيد التسليم الحالية في اليوم نفسه.\n\nوإذا كنتم بحاجة إلى شيء مختلف، يسعدنا أيضاً مساعدتكم من خلال بقية منتجاتنا وخدماتنا.\n\nيكفي أن تردوا على هذه الرسالة بذكر ما تحتاجونه والكمية، ونحن نتولى الباقي.",
        "kapanis": "بانتظار ردكم الكريم.\n\nمع خالص التحية،",
        "ret_metni": "إذا كنتم لا ترغبون في تلقي رسائلنا، يرجى الرد بعبارة «إلغاء الاشتراك».",
        "cikis_kelimesi": "إلغاء الاشتراك", "imza_unvan": "",
        "aylar": "يناير,فبراير,مارس,أبريل,مايو,يونيو,يوليو,أغسطس,سبتمبر,أكتوبر,نوفمبر,ديسمبر",
        "tarih_kalip": "{g} {ay} {y}", "binlik": ",", "adet": "{n} قطعة", "grup": "({grup})",
        "iki_kalip": "{a} و{b}", "diger": "{a}، {b} ومنتجات أخرى",
        "urun_gruplari": "",
    },
    "az": {
        "konu": "{firma} | Yeni dövr üçün ehtiyaclarınız",
        "selam_erkek": "Hörmətli {ad} bəy,", "selam_kadin": "Hörmətli {ad} xanım,", "selam_notr": "Hörmətli {tam},",
        "selam_ilk_ad": "", "selam_ekip": "Hörmətli {firma} komandası,", "selam_genel": "Hörmətli tərəfdaşımız,",
        "giris_urunlu": "Ümid edirəm ki, hər şey qaydasındadır.\n\n{son_tarih} tarixli sifarişiniz üçün bir daha təşəkkür edirik: "
                        "{son_urun}. Sizinlə işləmək bizim üçün həmişə böyük məmnuniyyətdir.",
        "giris_urunsuz": "Ümid edirəm ki, hər şey qaydasındadır.\n\nKeçmişdə bizimlə əməkdaşlıq etdiyiniz üçün bir daha təşəkkür edirik. Sizinlə işləmək bizim üçün həmişə böyük məmnuniyyətdir.",
        "ana_metin": "Yeni dövr üçün ehtiyaclarınızı planlaşdırırsınızsa, eyni məhsulları sizin üçün tez hazırlaya və cari qiymət və çatdırılma müddətlərimizi həmin gün təqdim edə bilərik.\n\nFərqli bir ehtiyacınız olarsa, digər məhsul və xidmətlərimizlə də məmnuniyyətlə kömək edərik.\n\nEhtiyacınızı və miqdarı bu e-poçta qısaca yazmağınız kifayətdir – qalanını biz həll edəcəyik.",
        "kapanis": "Uğurlar və xoş günlər arzulayıram.\n\nHörmətlə,",
        "ret_metni": "Bu məktubları almaq istəmirsinizsə, bu məktuba 'ÇIXAR' yazaraq cavab verə bilərsiniz.",
        "cikis_kelimesi": "ÇIXAR", "imza_unvan": "",
        "aylar": "yanvar,fevral,mart,aprel,may,iyun,iyul,avqust,sentyabr,oktyabr,noyabr,dekabr",
        "tarih_kalip": "{g} {ay} {y}", "binlik": ".", "adet": "{n} ədəd", "grup": "({grup})",
        "iki_kalip": "{a} və {b}", "diger": "{a}, {b} və digər məhsullar",
        "urun_gruplari": "",
    },
}


# ---- Dil tespiti: Excel dil kolonu → ülke kolonu → e-posta uzantısı → varsayılan
ULKE_HAM = """
tr: Türkiye, Turkey, Türkei, Turkiye, Turquie, TR, KKTC, Kıbrıs, Kuzey Kıbrıs
az: Azerbaycan, Azerbaijan, Azərbaycan, AZ
de: Almanya, Germany, Deutschland, DE, Avusturya, Austria, Österreich, AT, İsviçre, Switzerland, Schweiz, CH, Lihtenştayn, Liechtenstein, LI
fr: Fransa, France, FR, Belçika, Belgium, Belgique, BE, Lüksemburg, Luxembourg, LU, Monako, Monaco, MC, Fildişi Sahili, Ivory Coast, Côte d'Ivoire, CI, Senegal, SN, Kamerun, Cameroon, CM, Gabon, GA, Kongo, Congo, CD, CG, Mali, ML, Gine, Guinea, GN, Madagaskar, Madagascar, MG, Benin, BJ, Togo, TG, Burkina Faso, BF, Nijer, Niger, NE, Çad, Chad, TD
es: İspanya, Spain, España, ES, Meksika, Mexico, México, MX, Arjantin, Argentina, AR, Şili, Chile, CL, Kolombiya, Colombia, CO, Peru, PE, Venezuela, VE, Ekvador, Ecuador, EC, Uruguay, UY, Paraguay, PY, Bolivya, Bolivia, BO, Kosta Rika, Costa Rica, CR, Panama, PA, Guatemala, GT, Honduras, HN, El Salvador, SV, Nikaragua, Nicaragua, NI, Dominik Cumhuriyeti, Dominican Republic, DO, Küba, Cuba, CU
it: İtalya, Italy, Italia, IT, San Marino, SM
pt: Portekiz, Portugal, PT, Brezilya, Brazil, Brasil, BR, Angola, AO, Mozambik, Mozambique, MZ
nl: Hollanda, Netherlands, Nederland, NL, Surinam, Suriname, SR
pl: Polonya, Poland, Polska, PL
ro: Romanya, Romania, România, RO, Moldova, MD
ru: Rusya, Russia, Россия, RU, Belarus, Беларусь, BY, Kazakistan, Kazakhstan, KZ, Kırgızistan, Kyrgyzstan, KG, Tacikistan, Tajikistan, TJ, Ermenistan, Armenia, AM
uk: Ukrayna, Ukraine, Україна, UA
ar: Suudi Arabistan, Saudi Arabia, SA, BAE, Birleşik Arap Emirlikleri, UAE, United Arab Emirates, AE, Katar, Qatar, QA, Kuveyt, Kuwait, KW, Bahreyn, Bahrain, BH, Umman, Oman, OM, Ürdün, Jordan, JO, Lübnan, Lebanon, LB, Suriye, Syria, SY, Irak, Iraq, IQ, Mısır, Egypt, EG, Libya, LY, Cezayir, Algeria, DZ, Fas, Morocco, MA, Tunus, Tunisia, TN, Yemen, YE, Sudan, SD, Filistin, Palestine, PS, Moritanya, Mauritania, MR
en: İngiltere, Birleşik Krallık, United Kingdom, UK, GB, England, İrlanda, Ireland, IE, ABD, Amerika, USA, United States, US, Kanada, Canada, CA, Avustralya, Australia, AU, Yeni Zelanda, New Zealand, NZ, Güney Afrika, South Africa, ZA, Nijerya, Nigeria, NG, Kenya, KE, Gana, Ghana, GH, Hindistan, India, IN, Pakistan, PK, Singapur, Singapore, SG, Malta, MT, Güney Kıbrıs, Cyprus, CY, Filipinler, Philippines, PH, Bangladeş, Bangladesh, BD, Sri Lanka, LK, Tanzanya, Tanzania, TZ, Uganda, UG, Etiyopya, Ethiopia, ET, Zambiya, Zambia, ZM, Zimbabve, Zimbabwe, ZW
fa: İran, Iran, IR, Afganistan, Afghanistan, AF
he: İsrail, Israel, IL
el: Yunanistan, Greece, GR
bg: Bulgaristan, Bulgaria, BG
ka: Gürcistan, Georgia, GE
sr: Sırbistan, Serbia, RS, Karadağ, Montenegro, ME
hr: Hırvatistan, Croatia, HR
bs: Bosna Hersek, Bosnia and Herzegovina, Bosnia, BA
sq: Arnavutluk, Albania, AL, Kosova, Kosovo, XK
mk: Kuzey Makedonya, North Macedonia, Macedonia, MK
sl: Slovenya, Slovenia, SI
hu: Macaristan, Hungary, HU
cs: Çekya, Çek Cumhuriyeti, Czechia, Czech Republic, CZ
sk: Slovakya, Slovakia, SK
sv: İsveç, Sweden, SE
da: Danimarka, Denmark, DK
no: Norveç, Norway, NO
fi: Finlandiya, Finland, FI
et: Estonya, Estonia, EE
lv: Letonya, Latvia, LV
lt: Litvanya, Lithuania, LT
uz: Özbekistan, Uzbekistan, UZ
tk: Türkmenistan, Turkmenistan, TM
zh: Çin, China, CN, Tayvan, Taiwan, TW, Hong Kong, HK
ja: Japonya, Japan, JP
ko: Güney Kore, South Korea, Korea, KR
vi: Vietnam, VN
th: Tayland, Thailand, TH
id: Endonezya, Indonesia, ID
ms: Malezya, Malaysia, MY
"""
ULKE_DIL = {}
for _satir in ULKE_HAM.strip().splitlines():
    _kod, _ulkeler = _satir.split(":", 1)
    for _u in _ulkeler.split(","):
        ULKE_DIL[normalize_metin(_u.strip())] = _kod.strip()

# Ülke uzantısı → dil (.com / .net gibi genel uzantılar ve .co/.me/.io gibi "moda" uzantılar bilinçli olarak yok)
TLD_DIL = dict(p.split(":") for p in (
    "tr:tr az:az de:de at:de ch:de li:de fr:fr be:fr lu:fr mc:fr es:es mx:es ar:es cl:es pe:es ve:es ec:es uy:es py:es "
    "bo:es cr:es pa:es gt:es hn:es sv:es ni:es do:es cu:es it:it sm:it pt:pt br:pt ao:pt mz:pt nl:nl pl:pl ro:ro md:ro "
    "ru:ru by:ru kz:ru kg:ru tj:ru am:ru ua:uk sa:ar ae:ar qa:ar kw:ar bh:ar om:ar jo:ar lb:ar sy:ar iq:ar eg:ar ly:ar "
    "dz:ar ma:ar tn:ar ye:ar sd:ar ps:ar uk:en ie:en us:en ca:en au:en nz:en za:en ng:en ke:en gh:en in:en pk:en sg:en "
    "mt:en ph:en cy:en ir:fa af:fa il:he gr:el bg:bg ge:ka rs:sr hr:hr ba:bs al:sq mk:mk si:sl hu:hu cz:cs sk:sk "
    "se:sv dk:da no:no fi:fi ee:et lv:lv lt:lt uz:uz tm:tk cn:zh tw:zh hk:zh jp:ja kr:ko vn:vi th:th id:id my:ms"
).split())

DIL_KODU_ESLER = {}
for _kod, (_tr, _en, _yerel, _b, _r) in DIL_ADLARI.items():
    for _ad in (_kod, _tr, _en, _yerel, _en.split(" (")[0]):
        DIL_KODU_ESLER[normalize_metin(_ad)] = _kod
for _ad, _kod in {"eng": "en", "ing": "en", "deu": "de", "ger": "de", "alm": "de", "fra": "fr", "fre": "fr", "spa": "es",
                  "esp": "es", "ita": "it", "por": "pt", "nld": "nl", "dut": "nl", "hollandaca": "nl", "pol": "pl",
                  "ron": "ro", "rum": "ro", "rus": "ru", "ukr": "uk", "ara": "ar", "aze": "az", "tur": "tr",
                  "azerice": "az", "azerbaycan turkcesi": "az", "flemenkce": "nl", "portuguese (brazil)": "pt"}.items():
    DIL_KODU_ESLER[normalize_metin(_ad)] = _kod


def dil_kodu_coz(deger):
    """'EN', 'en-US', 'İngilizce', 'English', 'Deutsch' → kod. Bilinmiyorsa None."""
    if deger is None or (isinstance(deger, float) and pd.isna(deger)):
        return None
    n = normalize_metin(str(deger).strip())
    if not n or n == "nan":
        return None
    if n in DIL_KODU_ESLER:
        return DIL_KODU_ESLER[n]
    kok = re.split(r"[-_ ]", n)[0]          # en-us → en, pt_br → pt
    return DIL_KODU_ESLER.get(kok)


def dil_tespit(dil_hucre, ulke_hucre, email_adr, varsayilan):
    """Döner: (dil_kodu, kaynak)"""
    kod = dil_kodu_coz(dil_hucre)
    if kod:
        return kod, "dil kolonu"
    if ulke_hucre is not None and not (isinstance(ulke_hucre, float) and pd.isna(ulke_hucre)):
        n = normalize_metin(str(ulke_hucre).strip())
        kod = ULKE_DIL.get(n) or ULKE_DIL.get(re.sub(r"[^a-z ]", "", n).strip()) or ULKE_DIL.get(re.sub(r"[^a-z]", "", n))
        if kod:
            return kod, "ülke kolonu"
    if "@" in str(email_adr):
        tld = str(email_adr).rsplit(".", 1)[-1].strip().lower()
        if tld in TLD_DIL:
            return TLD_DIL[tld], "e-posta uzantısı"
    return varsayilan, "varsayılan"



# ---- Paketten metin üretme
def doldur(kalip, degerler):
    for k, v in degerler.items():
        kalip = kalip.replace("{" + k + "}", str(v or ""))
    return kalip


def sayi_bicimle(n, binlik):
    return f"{int(n):,}".replace(",", binlik or "")


def tarih_bicimle(iso, paket):
    if not iso:
        return ""
    try:
        t = date.fromisoformat(iso)
    except ValueError:
        return iso
    aylar = [a.strip() for a in (paket.get("aylar") or "").split(",")]
    ay = aylar[t.month - 1] if len(aylar) == 12 else str(t.month)
    return doldur(paket.get("tarih_kalip") or "{g}.{ay}.{y}", {"g": t.day, "ay": ay, "y": t.year})


def grup_cevirileri(paket):
    sozluk = {}
    for satir in (paket.get("urun_gruplari") or "").splitlines():
        if "=" in satir:
            tr, ceviri = satir.split("=", 1)
            if tr.strip() and ceviri.strip():
                sozluk[tr.strip().lower()] = ceviri.strip()
    return sozluk


def selam_olustur(paket, h, firma):
    """Dile uygun hitap satırı. Önce cinsiyetli kalıp, sonra ad soyad, sonra ilk ad, sonra firma, en son genel hitap.
    Bir kalıp ancak içindeki tüm alanlar (ör. {soyad}) biliniyorsa kullanılır. Döner: (satır, isimle_mi)"""
    degerler = {"ad": h.get("ad"), "soyad": h.get("soyad"), "tam": h.get("tam"), "firma": firma}
    sira = {"E": ["selam_erkek"], "K": ["selam_kadin"]}.get(h.get("cins"), [])
    sira += ["selam_notr", "selam_ilk_ad", "selam_ekip", "selam_genel"]
    for alan in sira:
        kalip = (paket.get(alan) or "").strip()
        if not kalip:
            continue
        if all(degerler.get(g) for g in re.findall(r"\{(\w+)\}", kalip)):
            return doldur(kalip, degerler), alan not in ("selam_ekip", "selam_genel")
    return "", False


# ------------------------------------------------------------------
# 🔁 OTOMATİK TAKİP METİNLERİ (yanıt gelmezse X gün sonra giden kısa hatırlatmalar)
# ------------------------------------------------------------------
TAKIP_METINLERI = {
    "tr": ("Önceki e-postamı kısaca hatırlatmak istedim. Yakın zamanda bir ihtiyacınız varsa ürünü ve adedi yazmanız yeterli; güncel fiyat ve termin bilgisini aynı gün iletiyoruz.",
           "Bu son kısa hatırlatmam – şu an bir ihtiyacınız yoksa hiç sorun değil. İleride herhangi bir konuda ihtiyacınız olursa bu e-postaya yanıt vermeniz yeterli, memnuniyetle yardımcı oluruz."),
    "en": ("I just wanted to briefly follow up on my previous email. If you have any upcoming requirements, simply reply with what you need and the quantity, and we will send you current pricing and lead time the same day.",
           "This is my last short follow-up – if there is no need at the moment, that is perfectly fine. Should you need anything in the future, just reply to this email and we will be glad to help."),
    "de": ("ich wollte kurz an meine vorherige E-Mail erinnern. Wenn bei Ihnen demnächst Bedarf besteht, antworten Sie einfach mit Produkt und Menge – wir senden Ihnen noch am selben Tag aktuelle Preise und Lieferzeiten.",
           "Dies ist meine letzte kurze Nachfrage – falls derzeit kein Bedarf besteht, ist das völlig in Ordnung. Sollten Sie in Zukunft etwas benötigen, antworten Sie einfach auf diese E-Mail; wir helfen Ihnen gerne weiter."),
    "fr": ("Je me permets de revenir brièvement vers vous au sujet de mon précédent e-mail. Si vous avez un besoin prochainement, il vous suffit de répondre en indiquant le produit et la quantité ; nous vous enverrons nos prix et délais actuels le jour même.",
           "Ceci est ma dernière courte relance – s'il n'y a pas de besoin pour le moment, ce n'est absolument pas un problème. Si vous avez besoin de quoi que ce soit à l'avenir, répondez simplement à cet e-mail et nous serons ravis de vous aider."),
    "es": ("Solo quería hacer un breve seguimiento de mi correo anterior. Si tiene alguna necesidad próximamente, basta con responder indicando el producto y la cantidad, y le enviaremos precios y plazos actualizados el mismo día.",
           "Este es mi último breve seguimiento: si en este momento no tiene ninguna necesidad, no hay ningún problema. Si en el futuro necesita algo, simplemente responda a este correo y estaremos encantados de ayudarle."),
    "it": ("volevo ricontattarvi brevemente in merito alla mia precedente e-mail. Se avete un'esigenza a breve, è sufficiente rispondere indicando prodotto e quantità e vi invieremo prezzi e tempi di consegna aggiornati in giornata.",
           "Questo è il mio ultimo breve promemoria: se al momento non avete esigenze, nessun problema. Se in futuro doveste avere bisogno di qualcosa, rispondete semplicemente a questa e-mail e saremo lieti di aiutarvi."),
    "pt": ("Gostaria apenas de dar seguimento ao meu e-mail anterior. Se tiver alguma necessidade em breve, basta responder com o produto e a quantidade e enviaremos preços e prazos atualizados no mesmo dia.",
           "Este é o meu último breve contacto – se de momento não houver necessidade, não há qualquer problema. Se precisar de algo no futuro, basta responder a este e-mail e teremos todo o gosto em ajudar."),
    "nl": ("Ik wilde graag kort terugkomen op mijn vorige e-mail. Als u binnenkort iets nodig heeft, beantwoord deze e-mail dan gewoon met het product en de hoeveelheid; wij sturen u dezelfde dag actuele prijzen en levertijden.",
           "Dit is mijn laatste korte herinnering – als er op dit moment geen behoefte is, is dat helemaal geen probleem. Mocht u in de toekomst iets nodig hebben, beantwoord dan gewoon deze e-mail; wij helpen u graag."),
    "pl": ("Pozwolę sobie krótko nawiązać do mojej poprzedniej wiadomości. Jeśli w najbliższym czasie pojawi się zapotrzebowanie, wystarczy odpowiedzieć, podając produkt i ilość – tego samego dnia prześlemy aktualne ceny i terminy realizacji.",
           "To moja ostatnia krótka wiadomość w tej sprawie – jeśli obecnie nie ma takiej potrzeby, nie ma problemu. Gdyby w przyszłości czegoś Państwo potrzebowali, wystarczy odpowiedzieć na tę wiadomość, a chętnie pomożemy."),
    "ro": ("Am dorit să revin pe scurt la e-mailul meu anterior. Dacă aveți o necesitate în perioada următoare, este suficient să răspundeți cu produsul și cantitatea, iar noi vă trimitem prețurile și termenele actuale în aceeași zi.",
           "Acesta este ultimul meu scurt mesaj de revenire – dacă momentan nu aveți nevoie, nu este nicio problemă. Dacă pe viitor veți avea nevoie de ceva, răspundeți simplu la acest e-mail și vă vom ajuta cu plăcere."),
    "ru": ("Позвольте коротко напомнить о моём предыдущем письме. Если в ближайшее время у Вас появится потребность, просто ответьте, указав продукт и количество, — мы в тот же день пришлём актуальные цены и сроки поставки.",
           "Это моё последнее короткое напоминание — если сейчас потребности нет, ничего страшного. Если в будущем Вам что-то понадобится, просто ответьте на это письмо, и мы с удовольствием поможем."),
    "uk": ("Дозвольте коротко нагадати про мій попередній лист. Якщо найближчим часом у Вас з'явиться потреба, просто дайте відповідь, зазначивши продукт і кількість, — ми того ж дня надішлемо актуальні ціни та терміни постачання.",
           "Це моє останнє коротке нагадування — якщо зараз потреби немає, нічого страшного. Якщо в майбутньому Вам щось знадобиться, просто дайте відповідь на цей лист, і ми з радістю допоможемо."),
    "ar": ("أود فقط متابعة رسالتي السابقة باختصار. إذا كانت لديكم أي احتياجات قريباً، يكفي الرد بذكر المنتج والكمية، وسنرسل لكم الأسعار ومواعيد التسليم الحالية في اليوم نفسه.",
           "هذه آخر متابعة قصيرة مني – إذا لم تكن لديكم حاجة في الوقت الحالي فلا بأس على الإطلاق. وإذا احتجتم إلى أي شيء مستقبلاً، يكفي الرد على هذه الرسالة وسيسعدنا مساعدتكم."),
    "az": ("Əvvəlki e-poçtumu qısaca xatırlatmaq istədim. Yaxın vaxtlarda ehtiyacınız olarsa, məhsulu və miqdarı yazmağınız kifayətdir – cari qiymət və çatdırılma müddətini həmin gün göndərəcəyik.",
           "Bu, mənim son qısa xatırlatmamdır – hazırda ehtiyacınız yoxdursa, heç bir problem yoxdur. Gələcəkdə nəyəsə ehtiyacınız olarsa, sadəcə bu e-poçta cavab verin, məmnuniyyətlə kömək edərik."),
}
for _kod, (_t1, _t2) in TAKIP_METINLERI.items():
    DIL_PAKETLERI[_kod].update({"takip_1": _t1, "takip_2": _t2})

# Takip alanlarını editörde "Kapanış"tan sonra göster
_yeni = {}
for _a, _e in PAKET_ALANLARI.items():
    _yeni[_a] = _e
    if _a == "kapanis":
        _yeni["takip_1"] = "1. otomatik takip maili (yanıt gelmezse)"
        _yeni["takip_2"] = "2. ve sonraki takip mailleri (son, nazik hatırlatma)"
PAKET_ALANLARI = _yeni
COK_SATIRLI = COK_SATIRLI | {"takip_1", "takip_2"}


# ------------------------------------------------------------------
# 🕘 ALICININ SAAT DİLİMİ (mailler alıcının mesai saatinde gitsin)
# ------------------------------------------------------------------
DIL_SAAT_DILIMI = {
    "tr": "Europe/Istanbul", "en": "Europe/London", "de": "Europe/Berlin", "fr": "Europe/Paris", "es": "Europe/Madrid",
    "it": "Europe/Rome", "pt": "Europe/Lisbon", "nl": "Europe/Amsterdam", "pl": "Europe/Warsaw", "ro": "Europe/Bucharest",
    "ru": "Europe/Moscow", "uk": "Europe/Kyiv", "ar": "Asia/Riyadh", "az": "Asia/Baku", "bg": "Europe/Sofia",
    "el": "Europe/Athens", "ka": "Asia/Tbilisi", "fa": "Asia/Tehran", "he": "Asia/Jerusalem", "ur": "Asia/Karachi",
    "uz": "Asia/Tashkent", "kk": "Asia/Almaty", "tk": "Asia/Ashgabat", "ky": "Asia/Bishkek", "sr": "Europe/Belgrade",
    "hr": "Europe/Zagreb", "bs": "Europe/Sarajevo", "sq": "Europe/Tirane", "mk": "Europe/Skopje", "sl": "Europe/Ljubljana",
    "hu": "Europe/Budapest", "cs": "Europe/Prague", "sk": "Europe/Bratislava", "sv": "Europe/Stockholm",
    "da": "Europe/Copenhagen", "no": "Europe/Oslo", "fi": "Europe/Helsinki", "et": "Europe/Tallinn", "lv": "Europe/Riga",
    "lt": "Europe/Vilnius", "zh": "Asia/Shanghai", "ja": "Asia/Tokyo", "ko": "Asia/Seoul", "hi": "Asia/Kolkata",
    "bn": "Asia/Dhaka", "id": "Asia/Jakarta", "ms": "Asia/Kuala_Lumpur", "vi": "Asia/Ho_Chi_Minh", "th": "Asia/Bangkok",
    "sw": "Africa/Nairobi", "am": "Africa/Addis_Ababa",
}
ULKE_SAAT_DILIMI_HAM = {
    "America/New_York": "abd, amerika, usa, united states, us", "America/Toronto": "kanada, canada, ca",
    "America/Sao_Paulo": "brezilya, brazil, brasil, br", "America/Mexico_City": "meksika, mexico, mexico, mx",
    "America/Argentina/Buenos_Aires": "arjantin, argentina", "America/Santiago": "sili, chile, cl",
    "America/Bogota": "kolombiya, colombia, co", "America/Lima": "peru, pe",
    "Asia/Dubai": "bae, birlesik arap emirlikleri, uae, united arab emirates, ae, umman, oman, om",
    "Asia/Qatar": "katar, qatar, qa, bahreyn, bahrain, bh", "Asia/Kuwait": "kuveyt, kuwait, kw",
    "Asia/Baghdad": "irak, iraq, iq", "Asia/Amman": "urdun, jordan, jo", "Asia/Beirut": "lubnan, lebanon, lb",
    "Africa/Cairo": "misir, egypt, eg", "Africa/Casablanca": "fas, morocco, ma", "Africa/Algiers": "cezayir, algeria, dz",
    "Africa/Tunis": "tunus, tunisia, tn", "Africa/Tripoli": "libya, ly", "Asia/Kolkata": "hindistan, india, in",
    "Asia/Karachi": "pakistan, pk", "Australia/Sydney": "avustralya, australia, au", "Africa/Lagos": "nijerya, nigeria, ng",
    "Africa/Johannesburg": "guney afrika, south africa, za", "Europe/Dublin": "irlanda, ireland, ie",
    "Europe/Vienna": "avusturya, austria, osterreich, at", "Europe/Zurich": "isvicre, switzerland, schweiz, ch",
    "Europe/Brussels": "belcika, belgium, belgique, be", "Europe/Chisinau": "moldova, md",
    "Europe/Minsk": "belarus, by", "Asia/Almaty": "kazakistan, kazakhstan, kz", "Europe/Nicosia": "guney kibris, cyprus, cy",
    "Asia/Kabul": "afganistan, afghanistan, af", "Asia/Yerevan": "ermenistan, armenia, am",
}
ULKE_SAAT_DILIMI = {u.strip(): tz for tz, liste in ULKE_SAAT_DILIMI_HAM.items() for u in liste.split(",")}


def saat_dilimi(dil, ulke=""):
    return ULKE_SAAT_DILIMI.get(normalize_metin(str(ulke or "").strip())) or DIL_SAAT_DILIMI.get(dil, "Europe/Istanbul")


# ------------------------------------------------------------------
# 📦 PAKET DEPOSU: hazır paket ⊕ veritabanındaki düzeltme/çeviri
# ------------------------------------------------------------------
class PaketDeposu:
    """Veritabanındaki DilSablonu kayıtlarını bir kez okur. .al(kod) → birleşik paket veya None."""

    def __init__(self, satirlar):
        # satirlar: {kod: (alanlar_dict, kaynak)}
        self.db = satirlar

    @classmethod
    def yukle(cls, s):
        from .db import DilSablonu
        from sqlalchemy import select
        satirlar = {}
        for r in s.scalars(select(DilSablonu)):
            try:
                satirlar[r.kod] = (json.loads(r.alanlar or "{}"), r.kaynak)
            except Exception:
                continue
        return cls(satirlar)

    def al(self, kod):
        hazir = DIL_PAKETLERI.get(kod)
        db = self.db.get(kod, ({}, ""))[0]
        if not hazir and not db:
            return None
        paket = {a: "" for a in PAKET_ALANLARI}
        if hazir:
            paket.update(hazir)
        paket.update({a: str(v) for a, v in db.items() if a in PAKET_ALANLARI})
        if not paket.get("takip_1"):                     # eski yapay zeka çevirilerinde takip metni yoksa
            paket["takip_1"] = DIL_PAKETLERI["en"]["takip_1"] if kod != "tr" else DIL_PAKETLERI["tr"]["takip_1"]
        if not paket.get("takip_2"):
            paket["takip_2"] = paket["takip_1"]
        return paket

    def durum(self, kod):
        if kod in self.db:
            return "✏️ düzenlenmiş" if self.db[kod][1] == "ozel" else "🤖 AI çevirisi"
        if kod in DIL_PAKETLERI:
            return "✅ hazır"
        return "⚪ AI ile çevrilecek"

    def tum_cikis_kelimeleri(self):
        kelimeler = []
        for kod in set(DIL_PAKETLERI) | set(self.db):
            p = self.al(kod)
            if p and p.get("cikis_kelimesi", "").strip():
                kelimeler.append(p["cikis_kelimesi"])
        return kelimeler


def paket_kaydet(s, kod, alanlar, kaynak, kullanici_id=None):
    from .db import DilSablonu, simdi
    r = s.get(DilSablonu, kod)
    temiz = {a: str(alanlar.get(a, "")) for a in PAKET_ALANLARI if a in alanlar}
    if r:
        r.alanlar, r.kaynak, r.guncelleyen_id, r.guncelleme = json.dumps(temiz, ensure_ascii=False), kaynak, kullanici_id, simdi()
    else:
        s.add(DilSablonu(kod=kod, alanlar=json.dumps(temiz, ensure_ascii=False), kaynak=kaynak, guncelleyen_id=kullanici_id))
