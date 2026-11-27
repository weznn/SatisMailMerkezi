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
        "konu": "{firma} | Yeni dönem güvenlik mühürü ihtiyaçlarınız",
        "selam_erkek": "Merhaba {ad} Bey,", "selam_kadin": "Merhaba {ad} Hanım,", "selam_notr": "Merhaba {tam},",
        "selam_ilk_ad": "", "selam_ekip": "Merhaba {firma} Ekibi,", "selam_genel": "Merhaba,",
        "giris_urunlu": "Umarım her şey yolundadır.\n\n{son_tarih} tarihli {son_urun} siparişiniz için tekrar teşekkür ederiz. "
                        "Sizinle çalışmak bizim için her zaman büyük bir memnuniyet.",
        "giris_urunsuz": "Umarım her şey yolundadır.\n\nGeçmiş dönemde Gökerplast'ı tercih ettiğiniz için tekrar teşekkür ederiz. "
                         "Sizinle çalışmak bizim için her zaman büyük bir memnuniyet.",
        "ana_metin": "Yeni dönem mühür ihtiyaçlarınızı planlıyorsanız, aynı ürünü logo baskısı ve seri numaralandırma dahil "
                     "olmak üzere hızlıca hazırlayabilir; güncel fiyat ve termin bilgimizi aynı gün içerisinde paylaşabiliriz."
                     "\n\nFarklı bir modele ihtiyacınız olması durumunda ise kayış, kablo, konteyner ve sayaç mühürleri başta "
                     "olmak üzere diğer ürün gruplarımızla da memnuniyetle yardımcı olabiliriz."
                     "\n\nİhtiyacınız olan model ve adedi bu e-postaya kısaca yazmanız yeterli; gerisini biz hallederiz.",
        "kapanis": "Şimdiden iyi çalışmalar ve keyifli günler dilerim.",
        "ret_metni": "Bu e-postayı almak istemiyorsanız bu maile 'ÇIKAR' yazarak yanıtlayabilirsiniz.",
        "cikis_kelimesi": "ÇIKAR", "imza_unvan": "",
        "aylar": "Ocak,Şubat,Mart,Nisan,Mayıs,Haziran,Temmuz,Ağustos,Eylül,Ekim,Kasım,Aralık",
        "tarih_kalip": "{g} {ay} {y}", "binlik": ".", "adet": "{n} adet", "grup": "{grup}",
        "iki_kalip": "{a} ve {b}", "diger": "{a}, {b} ve diğer ürünleri içeren", "urun_gruplari": "",
    },
    "en": {
        "konu": "{firma} | Your security seal needs for the coming period",
        "selam_erkek": "Dear Mr {soyad},", "selam_kadin": "Dear Ms {soyad},", "selam_notr": "Dear {tam},",
        "selam_ilk_ad": "Dear {ad},", "selam_ekip": "Dear {firma} Team,", "selam_genel": "Dear Sir or Madam,",
        "giris_urunlu": "I hope this email finds you well.\n\nThank you once again for your order of {son_urun}, dated {son_tarih}. "
                        "It is always a pleasure to work with you.",
        "giris_urunsuz": "I hope this email finds you well.\n\nThank you once again for choosing Gökerplast in the past. "
                         "It is always a pleasure to work with you.",
        "ana_metin": "If you are planning your seal requirements for the coming period, we can quickly prepare the same product, "
                     "including logo printing and serial numbering, and share our current pricing and lead time on the same day."
                     "\n\nIf you need a different model, we would also be happy to help with our other product groups, "
                     "including strap, cable, container and meter seals."
                     "\n\nSimply reply to this email with the model and quantity you need, and we will take care of the rest.",
        "kapanis": "Thank you, and have a great day.\n\nBest regards,",
        "ret_metni": "If you would prefer not to receive these emails, simply reply with 'UNSUBSCRIBE'.",
        "cikis_kelimesi": "UNSUBSCRIBE", "imza_unvan": "",
        "aylar": "January,February,March,April,May,June,July,August,September,October,November,December",
        "tarih_kalip": "{g} {ay} {y}", "binlik": ",", "adet": "{n}", "grup": "{grup}",
        "iki_kalip": "{a} and {b}", "diger": "{a}, {b} and other items",
        "urun_gruplari": "kayış mühürü=strap seals\nsayaç mühürü=meter seals\nplastik kablo mühürü=plastic cable seals\n"
                         "alüminyum kablo mühürü=aluminium cable seals\nkonteyner mühürü=container seals\nvaril mühürü=drum seals\n"
                         "asma kilit mühürü=padlock seals\nboncuk mühür=bead seals\ngüvenlik etiketi=security labels\n"
                         "sabit mesafeli mühür=fixed-length seals\nkasa mühürü=box seals\nnumune şişesi=sample bottles\n"
                         "mühür teli=sealing wire",
    },
    "de": {
        "konu": "{firma} | Ihr Bedarf an Sicherheitsplomben für die kommende Zeit",
        "selam_erkek": "Sehr geehrter Herr {soyad},", "selam_kadin": "Sehr geehrte Frau {soyad},", "selam_notr": "Guten Tag {tam},",
        "selam_ilk_ad": "", "selam_ekip": "Sehr geehrtes {firma}-Team,", "selam_genel": "Sehr geehrte Damen und Herren,",
        "giris_urunlu": "ich hoffe, es geht Ihnen gut.\n\nVielen Dank nochmals für Ihre Bestellung vom {son_tarih}: {son_urun}. "
                        "Es ist uns immer eine große Freude, mit Ihnen zusammenzuarbeiten.",
        "giris_urunsuz": "ich hoffe, es geht Ihnen gut.\n\nVielen Dank nochmals, dass Sie sich in der Vergangenheit für Gökerplast "
                         "entschieden haben. Es ist uns immer eine große Freude, mit Ihnen zusammenzuarbeiten.",
        "ana_metin": "Wenn Sie Ihren Plombenbedarf für die kommende Zeit planen, können wir dasselbe Produkt – einschließlich "
                     "Logodruck und Seriennummerierung – kurzfristig vorbereiten und Ihnen aktuelle Preise und Lieferzeiten noch "
                     "am selben Tag mitteilen.\n\nFalls Sie ein anderes Modell benötigen, helfen wir Ihnen auch gerne mit unseren "
                     "weiteren Produktgruppen weiter, insbesondere Band-, Kabel-, Container- und Zählerplomben."
                     "\n\nAntworten Sie einfach kurz auf diese E-Mail mit dem gewünschten Modell und der Menge – um alles Weitere "
                     "kümmern wir uns.",
        "kapanis": "Wir freuen uns auf Ihre Rückmeldung.\n\nMit freundlichen Grüßen",
        "ret_metni": "Wenn Sie keine weiteren E-Mails von uns erhalten möchten, antworten Sie bitte mit „ABMELDEN“.",
        "cikis_kelimesi": "ABMELDEN", "imza_unvan": "",
        "aylar": "Januar,Februar,März,April,Mai,Juni,Juli,August,September,Oktober,November,Dezember",
        "tarih_kalip": "{g}. {ay} {y}", "binlik": ".", "adet": "{n} Stück", "grup": "({grup})",
        "iki_kalip": "{a} und {b}", "diger": "{a}, {b} und weitere Artikel",
        "urun_gruplari": "kayış mühürü=Bandplomben\nsayaç mühürü=Zählerplomben\nplastik kablo mühürü=Kunststoff-Kabelplomben\n"
                         "alüminyum kablo mühürü=Aluminium-Kabelplomben\nkonteyner mühürü=Containerplomben\nvaril mühürü=Fassplomben\n"
                         "asma kilit mühürü=Vorhängeschlossplomben\nboncuk mühür=Kugelplomben\ngüvenlik etiketi=Sicherheitsetiketten\n"
                         "sabit mesafeli mühür=Plomben mit fester Länge\nkasa mühürü=Behälterplomben\nnumune şişesi=Probenflaschen\n"
                         "mühür teli=Plombendraht",
    },
    "fr": {
        "konu": "{firma} | Vos besoins en scellés de sécurité pour la période à venir",
        "selam_erkek": "Bonjour Monsieur {soyad},", "selam_kadin": "Bonjour Madame {soyad},", "selam_notr": "Bonjour {tam},",
        "selam_ilk_ad": "", "selam_ekip": "Bonjour à l'équipe {firma},", "selam_genel": "Madame, Monsieur,",
        "giris_urunlu": "J'espère que vous allez bien.\n\nNous vous remercions encore pour votre commande du {son_tarih} : {son_urun}. "
                        "C'est toujours un plaisir de travailler avec vous.",
        "giris_urunsuz": "J'espère que vous allez bien.\n\nNous vous remercions encore d'avoir choisi Gökerplast par le passé. "
                         "C'est toujours un plaisir de travailler avec vous.",
        "ana_metin": "Si vous planifiez vos besoins en scellés pour la période à venir, nous pouvons préparer rapidement le même "
                     "produit, marquage de votre logo et numérotation séquentielle compris, et vous communiquer nos prix et délais "
                     "actualisés dans la journée.\n\nSi vous avez besoin d'un autre modèle, nous serons également ravis de vous "
                     "aider avec nos autres gammes, notamment les scellés à serrage, à câble, pour conteneurs et pour compteurs."
                     "\n\nIl vous suffit de répondre à cet e-mail en indiquant le modèle et la quantité souhaités ; "
                     "nous nous occupons du reste.",
        "kapanis": "Dans l'attente de votre retour, je vous souhaite une excellente journée.\n\nCordialement,",
        "ret_metni": "Si vous ne souhaitez plus recevoir nos e-mails, répondez simplement « DÉSINSCRIRE ».",
        "cikis_kelimesi": "DÉSINSCRIRE", "imza_unvan": "",
        "aylar": "janvier,février,mars,avril,mai,juin,juillet,août,septembre,octobre,novembre,décembre",
        "tarih_kalip": "{g} {ay} {y}", "binlik": " ", "adet": "{n} pièces", "grup": "({grup})",
        "iki_kalip": "{a} et {b}", "diger": "{a}, {b} et d'autres articles",
        "urun_gruplari": "kayış mühürü=scellés à serrage\nsayaç mühürü=scellés pour compteurs\nplastik kablo mühürü=scellés à câble "
                         "plastique\nalüminyum kablo mühürü=scellés à câble aluminium\nkonteyner mühürü=scellés pour conteneurs\n"
                         "varil mühürü=scellés pour fûts\nasma kilit mühürü=scellés cadenas\nboncuk mühür=scellés à bille\n"
                         "güvenlik etiketi=étiquettes de sécurité\nsabit mesafeli mühür=scellés à longueur fixe\n"
                         "kasa mühürü=scellés pour caisses\nnumune şişesi=flacons d'échantillon\nmühür teli=fil à plomber",
    },
    "es": {
        "konu": "{firma} | Sus necesidades de precintos de seguridad para el próximo periodo",
        "selam_erkek": "Estimado Sr. {soyad}:", "selam_kadin": "Estimada Sra. {soyad}:", "selam_notr": "Estimado/a {tam}:",
        "selam_ilk_ad": "", "selam_ekip": "Estimado equipo de {firma}:", "selam_genel": "Estimados señores:",
        "giris_urunlu": "Esperamos que todo vaya muy bien.\n\nLe agradecemos nuevamente su pedido del {son_tarih}: {son_urun}. "
                        "Siempre es un placer trabajar con ustedes.",
        "giris_urunsuz": "Esperamos que todo vaya muy bien.\n\nLe agradecemos nuevamente haber confiado en Gökerplast. "
                         "Siempre es un placer trabajar con ustedes.",
        "ana_metin": "Si está planificando sus necesidades de precintos para el próximo periodo, podemos preparar rápidamente el "
                     "mismo producto, incluida la impresión de su logotipo y la numeración correlativa, y enviarle nuestros precios "
                     "y plazos de entrega actualizados el mismo día.\n\nSi necesita un modelo diferente, también estaremos encantados "
                     "de ayudarle con nuestras otras líneas de producto, como precintos de banda, de cable, para contenedores y "
                     "para contadores.\n\nBasta con responder a este correo indicando el modelo y la cantidad que necesita; "
                     "nosotros nos encargamos del resto.",
        "kapanis": "Quedamos a la espera de sus noticias.\n\nUn cordial saludo,",
        "ret_metni": "Si prefiere no recibir más correos nuestros, responda simplemente con «BAJA».",
        "cikis_kelimesi": "BAJA", "imza_unvan": "",
        "aylar": "enero,febrero,marzo,abril,mayo,junio,julio,agosto,septiembre,octubre,noviembre,diciembre",
        "tarih_kalip": "{g} de {ay} de {y}", "binlik": ".", "adet": "{n} uds.", "grup": "({grup})",
        "iki_kalip": "{a} y {b}", "diger": "{a}, {b} y otros artículos",
        "urun_gruplari": "kayış mühürü=precintos de banda\nsayaç mühürü=precintos para contadores\nplastik kablo mühürü=precintos "
                         "de cable plástico\nalüminyum kablo mühürü=precintos de cable de aluminio\nkonteyner mühürü=precintos para "
                         "contenedores\nvaril mühürü=precintos para bidones\nasma kilit mühürü=precintos tipo candado\n"
                         "boncuk mühür=precintos de bola\ngüvenlik etiketi=etiquetas de seguridad\nsabit mesafeli mühür=precintos "
                         "de longitud fija\nkasa mühürü=precintos para cajas\nnumune şişesi=frascos de muestra\n"
                         "mühür teli=alambre para precintar",
    },
    "it": {
        "konu": "{firma} | Il vostro fabbisogno di sigilli di sicurezza per il prossimo periodo",
        "selam_erkek": "Gentile Sig. {soyad},", "selam_kadin": "Gentile Sig.ra {soyad},", "selam_notr": "Gentile {tam},",
        "selam_ilk_ad": "", "selam_ekip": "Gentile team {firma},", "selam_genel": "Gentili Signori,",
        "giris_urunlu": "spero che stiate bene.\n\nVi ringraziamo ancora per il vostro ordine del {son_tarih}: {son_urun}. "
                        "È sempre un piacere lavorare con voi.",
        "giris_urunsuz": "spero che stiate bene.\n\nVi ringraziamo ancora per aver scelto Gökerplast in passato. "
                         "È sempre un piacere lavorare con voi.",
        "ana_metin": "Se state pianificando il fabbisogno di sigilli per il prossimo periodo, possiamo preparare rapidamente lo "
                     "stesso prodotto, inclusi stampa del logo e numerazione progressiva, e comunicarvi prezzi e tempi di consegna "
                     "aggiornati in giornata.\n\nSe avete bisogno di un modello diverso, saremo lieti di aiutarvi anche con le "
                     "nostre altre linee di prodotto, tra cui sigilli a fascetta, a cavo, per container e per contatori."
                     "\n\nÈ sufficiente rispondere a questa e-mail indicando modello e quantità: al resto pensiamo noi.",
        "kapanis": "Restiamo in attesa di un vostro riscontro.\n\nCordiali saluti,",
        "ret_metni": "Se non desiderate ricevere altre e-mail, rispondete semplicemente «CANCELLAMI».",
        "cikis_kelimesi": "CANCELLAMI", "imza_unvan": "",
        "aylar": "gennaio,febbraio,marzo,aprile,maggio,giugno,luglio,agosto,settembre,ottobre,novembre,dicembre",
        "tarih_kalip": "{g} {ay} {y}", "binlik": ".", "adet": "{n} pz", "grup": "({grup})",
        "iki_kalip": "{a} e {b}", "diger": "{a}, {b} e altri articoli",
        "urun_gruplari": "kayış mühürü=sigilli a fascetta\nsayaç mühürü=sigilli per contatori\nplastik kablo mühürü=sigilli a cavo "
                         "in plastica\nalüminyum kablo mühürü=sigilli a cavo in alluminio\nkonteyner mühürü=sigilli per container\n"
                         "varil mühürü=sigilli per fusti\nasma kilit mühürü=sigilli a lucchetto\nboncuk mühür=sigilli a sfera\n"
                         "güvenlik etiketi=etichette di sicurezza\nsabit mesafeli mühür=sigilli a lunghezza fissa\n"
                         "kasa mühürü=sigilli per casse\nnumune şişesi=flaconi per campioni\nmühür teli=filo per sigilli",
    },
    "pt": {
        "konu": "{firma} | As suas necessidades de selos de segurança para o próximo período",
        "selam_erkek": "Caro Sr. {soyad},", "selam_kadin": "Cara Sra. {soyad},", "selam_notr": "Caro(a) {tam},",
        "selam_ilk_ad": "", "selam_ekip": "Cara equipa {firma},", "selam_genel": "Exmos. Senhores,",
        "giris_urunlu": "Esperamos que esteja tudo bem.\n\nAgradecemos mais uma vez a sua encomenda de {son_tarih}: {son_urun}. "
                        "É sempre um prazer trabalhar convosco.",
        "giris_urunsuz": "Esperamos que esteja tudo bem.\n\nAgradecemos mais uma vez a confiança depositada na Gökerplast. "
                         "É sempre um prazer trabalhar convosco.",
        "ana_metin": "Se está a planear as suas necessidades de selos para o próximo período, podemos preparar rapidamente o mesmo "
                     "produto, incluindo impressão do logótipo e numeração sequencial, e enviar-lhe os preços e prazos de entrega "
                     "atualizados no próprio dia.\n\nSe precisar de um modelo diferente, teremos também todo o gosto em ajudar com "
                     "as nossas outras linhas de produtos, como selos de cinta, de cabo, para contentores e para contadores."
                     "\n\nBasta responder a este e-mail com o modelo e a quantidade pretendidos; nós tratamos do resto.",
        "kapanis": "Ficamos a aguardar o seu contacto.\n\nCom os melhores cumprimentos,",
        "ret_metni": "Se preferir não receber mais e-mails nossos, responda simplesmente «CANCELAR SUBSCRIÇÃO».",
        "cikis_kelimesi": "CANCELAR SUBSCRIÇÃO", "imza_unvan": "",
        "aylar": "janeiro,fevereiro,março,abril,maio,junho,julho,agosto,setembro,outubro,novembro,dezembro",
        "tarih_kalip": "{g} de {ay} de {y}", "binlik": ".", "adet": "{n} un.", "grup": "({grup})",
        "iki_kalip": "{a} e {b}", "diger": "{a}, {b} e outros artigos",
        "urun_gruplari": "kayış mühürü=selos de cinta\nsayaç mühürü=selos para contadores\nplastik kablo mühürü=selos de cabo "
                         "plástico\nalüminyum kablo mühürü=selos de cabo de alumínio\nkonteyner mühürü=selos para contentores\n"
                         "varil mühürü=selos para tambores\nasma kilit mühürü=selos tipo cadeado\nboncuk mühür=selos de esfera\n"
                         "güvenlik etiketi=etiquetas de segurança\nsabit mesafeli mühür=selos de comprimento fixo\n"
                         "kasa mühürü=selos para caixas\nnumune şişesi=frascos de amostra\nmühür teli=arame para selagem",
    },
    "nl": {
        "konu": "{firma} | Uw behoefte aan veiligheidszegels voor de komende periode",
        "selam_erkek": "Geachte heer {soyad},", "selam_kadin": "Geachte mevrouw {soyad},", "selam_notr": "Beste {tam},",
        "selam_ilk_ad": "", "selam_ekip": "Beste {firma}-team,", "selam_genel": "Geachte heer/mevrouw,",
        "giris_urunlu": "Ik hoop dat alles goed met u gaat.\n\nNogmaals hartelijk dank voor uw bestelling van {son_tarih}: {son_urun}. "
                        "Het is altijd een genoegen om met u samen te werken.",
        "giris_urunsuz": "Ik hoop dat alles goed met u gaat.\n\nNogmaals hartelijk dank dat u in het verleden voor Gökerplast hebt "
                         "gekozen. Het is altijd een genoegen om met u samen te werken.",
        "ana_metin": "Als u uw behoefte aan zegels voor de komende periode plant, kunnen wij hetzelfde product – inclusief "
                     "logobedrukking en serienummering – snel voor u klaarzetten en u nog dezelfde dag onze actuele prijzen en "
                     "levertijden doorgeven.\n\nHeeft u een ander model nodig? Dan helpen wij u ook graag met onze andere "
                     "productgroepen, zoals band-, kabel-, container- en meterzegels.\n\nStuur ons gewoon een korte reactie op "
                     "deze e-mail met het gewenste model en aantal; wij regelen de rest.",
        "kapanis": "Wij kijken uit naar uw reactie.\n\nMet vriendelijke groet,",
        "ret_metni": "Wilt u geen e-mails meer van ons ontvangen? Antwoord dan met 'AFMELDEN'.",
        "cikis_kelimesi": "AFMELDEN", "imza_unvan": "",
        "aylar": "januari,februari,maart,april,mei,juni,juli,augustus,september,oktober,november,december",
        "tarih_kalip": "{g} {ay} {y}", "binlik": ".", "adet": "{n} st.", "grup": "({grup})",
        "iki_kalip": "{a} en {b}", "diger": "{a}, {b} en andere artikelen",
        "urun_gruplari": "kayış mühürü=bandzegels\nsayaç mühürü=meterzegels\nplastik kablo mühürü=kunststof kabelzegels\n"
                         "alüminyum kablo mühürü=aluminium kabelzegels\nkonteyner mühürü=containerzegels\nvaril mühürü=vatzegels\n"
                         "asma kilit mühürü=hangslotzegels\nboncuk mühür=kogelzegels\ngüvenlik etiketi=veiligheidsetiketten\n"
                         "sabit mesafeli mühür=zegels met vaste lengte\nkasa mühürü=kratzegels\nnumune şişesi=monsterflesjes\n"
                         "mühür teli=verzegeldraad",
    },
    "pl": {
        "konu": "{firma} | Zapotrzebowanie na plomby zabezpieczające w nadchodzącym okresie",
        "selam_erkek": "Szanowny Panie,", "selam_kadin": "Szanowna Pani,", "selam_notr": "Dzień dobry,",
        "selam_ilk_ad": "", "selam_ekip": "Szanowni Państwo,", "selam_genel": "Szanowni Państwo,",
        "giris_urunlu": "Mam nadzieję, że wszystko u Państwa w porządku.\n\nJeszcze raz dziękujemy za zamówienie z dnia "
                        "{son_tarih}: {son_urun}. Współpraca z Państwem to dla nas zawsze przyjemność.",
        "giris_urunsuz": "Mam nadzieję, że wszystko u Państwa w porządku.\n\nJeszcze raz dziękujemy, że w przeszłości wybrali "
                         "Państwo firmę Gökerplast. Współpraca z Państwem to dla nas zawsze przyjemność.",
        "ana_metin": "Jeżeli planują Państwo zapotrzebowanie na plomby na nadchodzący okres, możemy szybko przygotować ten sam "
                     "produkt – wraz z nadrukiem logo i numeracją seryjną – oraz jeszcze tego samego dnia przesłać aktualne ceny "
                     "i terminy realizacji.\n\nJeśli potrzebują Państwo innego modelu, chętnie pomożemy również w zakresie "
                     "pozostałych grup produktów, m.in. plomb paskowych, linkowych, kontenerowych i do liczników."
                     "\n\nWystarczy krótko odpowiedzieć na tę wiadomość, podając model i ilość – resztą zajmiemy się my.",
        "kapanis": "Czekamy na Państwa odpowiedź.\n\nZ poważaniem,",
        "ret_metni": "Jeśli nie chcą Państwo otrzymywać od nas wiadomości, prosimy odpowiedzieć słowem „WYPISZ”.",
        "cikis_kelimesi": "WYPISZ", "imza_unvan": "",
        "aylar": "stycznia,lutego,marca,kwietnia,maja,czerwca,lipca,sierpnia,września,października,listopada,grudnia",
        "tarih_kalip": "{g} {ay} {y} r.", "binlik": " ", "adet": "{n} szt.", "grup": "({grup})",
        "iki_kalip": "{a} i {b}", "diger": "{a}, {b} i inne produkty",
        "urun_gruplari": "kayış mühürü=plomby paskowe\nsayaç mühürü=plomby do liczników\nplastik kablo mühürü=plomby linkowe "
                         "plastikowe\nalüminyum kablo mühürü=plomby linkowe aluminiowe\nkonteyner mühürü=plomby kontenerowe\n"
                         "varil mühürü=plomby do beczek\nasma kilit mühürü=plomby kłódkowe\nboncuk mühür=plomby kulkowe\n"
                         "güvenlik etiketi=etykiety zabezpieczające\nsabit mesafeli mühür=plomby o stałej długości\n"
                         "kasa mühürü=plomby do skrzynek\nnumune şişesi=butelki na próbki\nmühür teli=drut do plombowania",
    },
    "ro": {
        "konu": "{firma} | Necesarul dumneavoastră de sigilii de securitate pentru perioada următoare",
        "selam_erkek": "Stimate domnule {soyad},", "selam_kadin": "Stimată doamnă {soyad},", "selam_notr": "Bună ziua, {tam},",
        "selam_ilk_ad": "", "selam_ekip": "Stimată echipă {firma},", "selam_genel": "Stimate doamne și stimați domni,",
        "giris_urunlu": "Sper că sunteți bine.\n\nVă mulțumim încă o dată pentru comanda din {son_tarih}: {son_urun}. "
                        "Este întotdeauna o plăcere să colaborăm cu dumneavoastră.",
        "giris_urunsuz": "Sper că sunteți bine.\n\nVă mulțumim încă o dată pentru că ați ales Gökerplast în trecut. "
                         "Este întotdeauna o plăcere să colaborăm cu dumneavoastră.",
        "ana_metin": "Dacă vă planificați necesarul de sigilii pentru perioada următoare, putem pregăti rapid același produs, "
                     "inclusiv imprimarea logoului și numerotarea serială, și vă putem transmite prețurile și termenele de livrare "
                     "actualizate în aceeași zi.\n\nDacă aveți nevoie de un alt model, vă stăm la dispoziție și cu celelalte game "
                     "de produse, printre care sigilii cu bandă, cu cablu, pentru containere și pentru contoare."
                     "\n\nEste suficient să răspundeți la acest e-mail cu modelul și cantitatea dorite; de restul ne ocupăm noi.",
        "kapanis": "Așteptăm cu interes răspunsul dumneavoastră.\n\nCu stimă,",
        "ret_metni": "Dacă nu mai doriți să primiți e-mailuri de la noi, răspundeți simplu cu „DEZABONARE”.",
        "cikis_kelimesi": "DEZABONARE", "imza_unvan": "",
        "aylar": "ianuarie,februarie,martie,aprilie,mai,iunie,iulie,august,septembrie,octombrie,noiembrie,decembrie",
        "tarih_kalip": "{g} {ay} {y}", "binlik": ".", "adet": "{n} buc.", "grup": "({grup})",
        "iki_kalip": "{a} și {b}", "diger": "{a}, {b} și alte produse",
        "urun_gruplari": "kayış mühürü=sigilii cu bandă\nsayaç mühürü=sigilii pentru contoare\nplastik kablo mühürü=sigilii cu "
                         "cablu din plastic\nalüminyum kablo mühürü=sigilii cu cablu din aluminiu\nkonteyner mühürü=sigilii pentru "
                         "containere\nvaril mühürü=sigilii pentru butoaie\nasma kilit mühürü=sigilii tip lacăt\nboncuk mühür=sigilii "
                         "cu bilă\ngüvenlik etiketi=etichete de securitate\nsabit mesafeli mühür=sigilii cu lungime fixă\n"
                         "kasa mühürü=sigilii pentru lăzi\nnumune şişesi=flacoane pentru probe\nmühür teli=sârmă de sigilare",
    },
    "ru": {
        "konu": "{firma} | Ваша потребность в пломбах на предстоящий период",
        "selam_erkek": "Уважаемый господин {soyad}!", "selam_kadin": "Уважаемая госпожа {soyad}!", "selam_notr": "Добрый день, {tam}!",
        "selam_ilk_ad": "", "selam_ekip": "Уважаемые коллеги из {firma}!", "selam_genel": "Уважаемые коллеги!",
        "giris_urunlu": "Надеемся, у Вас всё хорошо.\n\nЕщё раз благодарим Вас за заказ от {son_tarih}: {son_urun}. "
                        "Сотрудничать с Вами — всегда большое удовольствие.",
        "giris_urunsuz": "Надеемся, у Вас всё хорошо.\n\nЕщё раз благодарим Вас за то, что ранее Вы выбрали Gökerplast. "
                         "Сотрудничать с Вами — всегда большое удовольствие.",
        "ana_metin": "Если Вы планируете потребность в пломбах на предстоящий период, мы можем оперативно подготовить ту же "
                     "продукцию — с нанесением логотипа и серийной нумерацией — и в тот же день сообщить актуальные цены и сроки "
                     "поставки.\n\nЕсли Вам нужна другая модель, мы с удовольствием поможем и с другими группами продукции: "
                     "пломбами-стяжками, тросовыми, контейнерными пломбами и пломбами для счётчиков."
                     "\n\nПросто ответьте на это письмо, указав нужную модель и количество, — остальное мы возьмём на себя.",
        "kapanis": "Будем рады Вашему ответу.\n\nС уважением,",
        "ret_metni": "Если Вы не хотите получать от нас письма, просто ответьте словом «ОТПИСАТЬСЯ».",
        "cikis_kelimesi": "ОТПИСАТЬСЯ", "imza_unvan": "",
        "aylar": "января,февраля,марта,апреля,мая,июня,июля,августа,сентября,октября,ноября,декабря",
        "tarih_kalip": "{g} {ay} {y} г.", "binlik": " ", "adet": "{n} шт.", "grup": "({grup})",
        "iki_kalip": "{a} и {b}", "diger": "{a}, {b} и другие позиции",
        "urun_gruplari": "kayış mühürü=пломбы-стяжки\nsayaç mühürü=пломбы для счётчиков\nplastik kablo mühürü=пластиковые тросовые "
                         "пломбы\nalüminyum kablo mühürü=алюминиевые тросовые пломбы\nkonteyner mühürü=контейнерные пломбы\n"
                         "varil mühürü=пломбы для бочек\nasma kilit mühürü=навесные пломбы\nboncuk mühür=шариковые пломбы\n"
                         "güvenlik etiketi=пломбировочные наклейки\nsabit mesafeli mühür=пломбы фиксированной длины\n"
                         "kasa mühürü=пломбы для ящиков\nnumune şişesi=флаконы для проб\nmühür teli=пломбировочная проволока",
    },
    "uk": {
        "konu": "{firma} | Ваша потреба в пломбах на наступний період",
        "selam_erkek": "Шановний пане {soyad}!", "selam_kadin": "Шановна пані {soyad}!", "selam_notr": "Добрий день, {tam}!",
        "selam_ilk_ad": "", "selam_ekip": "Шановні колеги з {firma}!", "selam_genel": "Шановні колеги!",
        "giris_urunlu": "Сподіваємося, у Вас усе добре.\n\nЩе раз дякуємо Вам за замовлення від {son_tarih}: {son_urun}. "
                        "Співпрацювати з Вами — завжди велике задоволення.",
        "giris_urunsuz": "Сподіваємося, у Вас усе добре.\n\nЩе раз дякуємо, що раніше Ви обрали Gökerplast. "
                         "Співпрацювати з Вами — завжди велике задоволення.",
        "ana_metin": "Якщо Ви плануєте потребу в пломбах на наступний період, ми можемо оперативно підготувати той самий продукт — "
                     "із нанесенням логотипа та серійною нумерацією — і того ж дня повідомити актуальні ціни та терміни поставки."
                     "\n\nЯкщо Вам потрібна інша модель, ми з радістю допоможемо й з іншими групами продукції: пломбами-стяжками, "
                     "тросовими, контейнерними пломбами та пломбами для лічильників.\n\nПросто дайте відповідь на цей лист, "
                     "вказавши потрібну модель і кількість, — решту ми візьмемо на себе.",
        "kapanis": "Будемо раді Вашій відповіді.\n\nЗ повагою,",
        "ret_metni": "Якщо Ви не бажаєте отримувати від нас листи, просто дайте відповідь словом «ВІДПИСАТИСЯ».",
        "cikis_kelimesi": "ВІДПИСАТИСЯ", "imza_unvan": "",
        "aylar": "січня,лютого,березня,квітня,травня,червня,липня,серпня,вересня,жовтня,листопада,грудня",
        "tarih_kalip": "{g} {ay} {y} р.", "binlik": " ", "adet": "{n} шт.", "grup": "({grup})",
        "iki_kalip": "{a} та {b}", "diger": "{a}, {b} та інші позиції",
        "urun_gruplari": "kayış mühürü=пломби-стяжки\nsayaç mühürü=пломби для лічильників\nplastik kablo mühürü=пластикові тросові "
                         "пломби\nalüminyum kablo mühürü=алюмінієві тросові пломби\nkonteyner mühürü=контейнерні пломби\n"
                         "varil mühürü=пломби для бочок\nasma kilit mühürü=навісні пломби\nboncuk mühür=кулькові пломби\n"
                         "güvenlik etiketi=пломбувальні наклейки\nsabit mesafeli mühür=пломби фіксованої довжини\n"
                         "kasa mühürü=пломби для ящиків\nnumune şişesi=флакони для проб\nmühür teli=пломбувальний дріт",
    },
    "ar": {
        "konu": "{firma} | احتياجاتكم من أختام الأمان للفترة القادمة",
        "selam_erkek": "السيد {soyad} المحترم،", "selam_kadin": "السيدة {soyad} المحترمة،", "selam_notr": "عزيزي/عزيزتي {tam}،",
        "selam_ilk_ad": "", "selam_ekip": "فريق {firma} المحترم،", "selam_genel": "السادة المحترمون،",
        "giris_urunlu": "تحية طيبة وبعد،\n\nنود أن نشكركم مجدداً على طلبيتكم بتاريخ {son_tarih}: {son_urun}. "
                        "ويسعدنا دائماً التعاون معكم.",
        "giris_urunsuz": "تحية طيبة وبعد،\n\nنود أن نشكركم مجدداً على اختياركم Gökerplast في الفترة الماضية. "
                         "ويسعدنا دائماً التعاون معكم.",
        "ana_metin": "إذا كنتم تخططون لاحتياجاتكم من الأختام للفترة القادمة، يمكننا تجهيز المنتج نفسه بسرعة، بما في ذلك طباعة "
                     "الشعار والترقيم التسلسلي، وإرسال الأسعار ومواعيد التسليم المحدّثة في اليوم نفسه."
                     "\n\nوإذا كنتم بحاجة إلى طراز مختلف، يسعدنا أيضاً مساعدتكم من خلال مجموعات منتجاتنا الأخرى، ومنها الأختام "
                     "الشريطية وأختام الكابل وأختام الحاويات وأختام العدادات."
                     "\n\nيكفي الرد على هذه الرسالة بذكر الطراز والكمية المطلوبة، ونحن نتولى الباقي.",
        "kapanis": "بانتظار ردكم الكريم.\n\nمع خالص التحية،",
        "ret_metni": "إذا كنتم لا ترغبون في تلقي رسائلنا، يرجى الرد بعبارة «إلغاء الاشتراك».",
        "cikis_kelimesi": "إلغاء الاشتراك", "imza_unvan": "",
        "aylar": "يناير,فبراير,مارس,أبريل,مايو,يونيو,يوليو,أغسطس,سبتمبر,أكتوبر,نوفمبر,ديسمبر",
        "tarih_kalip": "{g} {ay} {y}", "binlik": ",", "adet": "{n} قطعة", "grup": "({grup})",
        "iki_kalip": "{a} و{b}", "diger": "{a}، {b} ومنتجات أخرى",
        "urun_gruplari": "kayış mühürü=أختام شريطية\nsayaç mühürü=أختام العدادات\nplastik kablo mühürü=أختام كابل بلاستيكية\n"
                         "alüminyum kablo mühürü=أختام كابل ألومنيوم\nkonteyner mühürü=أختام الحاويات\nvaril mühürü=أختام البراميل\n"
                         "asma kilit mühürü=أختام على شكل قفل\nboncuk mühür=أختام كروية\ngüvenlik etiketi=ملصقات أمان\n"
                         "sabit mesafeli mühür=أختام بطول ثابت\nkasa mühürü=أختام الصناديق\nnumune şişesi=قوارير العينات\n"
                         "mühür teli=سلك الختم",
    },
    "az": {
        "konu": "{firma} | Yeni dövr üçün təhlükəsizlik möhürü ehtiyaclarınız",
        "selam_erkek": "Hörmətli {ad} bəy,", "selam_kadin": "Hörmətli {ad} xanım,", "selam_notr": "Hörmətli {tam},",
        "selam_ilk_ad": "", "selam_ekip": "Hörmətli {firma} komandası,", "selam_genel": "Hörmətli tərəfdaşımız,",
        "giris_urunlu": "Ümid edirəm ki, hər şey qaydasındadır.\n\n{son_tarih} tarixli sifarişiniz üçün bir daha təşəkkür edirik: "
                        "{son_urun}. Sizinlə işləmək bizim üçün həmişə böyük məmnuniyyətdir.",
        "giris_urunsuz": "Ümid edirəm ki, hər şey qaydasındadır.\n\nKeçmişdə Gökerplast-ı seçdiyiniz üçün bir daha təşəkkür edirik. "
                         "Sizinlə işləmək bizim üçün həmişə böyük məmnuniyyətdir.",
        "ana_metin": "Yeni dövr üçün möhür ehtiyaclarınızı planlaşdırırsınızsa, eyni məhsulu loqo çapı və seriya nömrələnməsi "
                     "daxil olmaqla qısa müddətdə hazırlaya, aktual qiymət və təhvil müddəti barədə məlumatı elə həmin gün "
                     "paylaşa bilərik.\n\nFərqli modelə ehtiyacınız olarsa, kəmər, kabel, konteyner və sayğac möhürləri başda "
                     "olmaqla digər məhsul qruplarımızla da məmnuniyyətlə kömək edərik.\n\nSizə lazım olan model və miqdarı bu "
                     "məktuba qısaca yazmağınız kifayətdir, qalanını biz həll edərik.",
        "kapanis": "Uğurlar və xoş günlər arzulayıram.\n\nHörmətlə,",
        "ret_metni": "Bu məktubları almaq istəmirsinizsə, bu məktuba 'ÇIXAR' yazaraq cavab verə bilərsiniz.",
        "cikis_kelimesi": "ÇIXAR", "imza_unvan": "",
        "aylar": "yanvar,fevral,mart,aprel,may,iyun,iyul,avqust,sentyabr,oktyabr,noyabr,dekabr",
        "tarih_kalip": "{g} {ay} {y}", "binlik": ".", "adet": "{n} ədəd", "grup": "({grup})",
        "iki_kalip": "{a} və {b}", "diger": "{a}, {b} və digər məhsullar",
        "urun_gruplari": "kayış mühürü=kəmər möhürləri\nsayaç mühürü=sayğac möhürləri\nplastik kablo mühürü=plastik kabel möhürləri\n"
                         "alüminyum kablo mühürü=alüminium kabel möhürləri\nkonteyner mühürü=konteyner möhürləri\n"
                         "varil mühürü=çəllək möhürləri\nasma kilit mühürü=asma qıfıl möhürləri\nboncuk mühür=muncuq möhürlər\n"
                         "güvenlik etiketi=təhlükəsizlik etiketləri\nsabit mesafeli mühür=sabit uzunluqlu möhürlər\n"
                         "kasa mühürü=qutu möhürləri\nnumune şişesi=nümunə şüşələri\nmühür teli=möhür məftili",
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
    "tr": ("Daha önce gönderdiğim e-postayı kısaca hatırlatmak istedim. Yeni dönem mühür ihtiyacınız varsa model ve adedi "
           "yazmanız yeterli; güncel fiyat ve termin bilgisini aynı gün iletiyoruz.",
           "Son kez kısaca yazıyorum; şu an bir ihtiyacınız yoksa hiç sorun değil. İleride güvenlik mühürü konusunda destek "
           "gerekirse bu e-postaya yanıt vermeniz yeterli, memnuniyetle yardımcı oluruz."),
    "en": ("I just wanted to briefly follow up on my previous email. If you have any upcoming seal requirements, simply reply "
           "with the model and quantity and we will send you current pricing and lead time the same day.",
           "This is my last short follow-up – if there is no need at the moment, that is perfectly fine. Should you need "
           "security seals in the future, just reply to this email and we will be glad to help."),
    "de": ("ich wollte kurz an meine vorherige E-Mail erinnern. Falls Sie demnächst Plomben benötigen, nennen Sie uns einfach "
           "Modell und Menge – Preise und Lieferzeit erhalten Sie noch am selben Tag.",
           "dies ist meine letzte kurze Nachricht – wenn aktuell kein Bedarf besteht, ist das selbstverständlich in Ordnung. "
           "Sollten Sie künftig Sicherheitsplomben benötigen, antworten Sie einfach auf diese E-Mail; wir helfen Ihnen gerne."),
    "fr": ("Je me permets de revenir brièvement vers vous au sujet de mon précédent e-mail. Si vous avez un besoin prochain en "
           "scellés, indiquez-nous simplement le modèle et la quantité : nous vous enverrons prix et délais dans la journée.",
           "Ceci est mon dernier petit message : s'il n'y a pas de besoin pour le moment, aucun souci. Si vous avez besoin de "
           "scellés de sécurité à l'avenir, il vous suffit de répondre à cet e-mail ; nous serons ravis de vous aider."),
    "es": ("Le escribo brevemente para hacer seguimiento a mi correo anterior. Si tiene alguna necesidad próxima de precintos, "
           "indíquenos el modelo y la cantidad y le enviaremos precios y plazos el mismo día.",
           "Este es mi último breve mensaje: si en este momento no tiene necesidad, no hay ningún problema. Si en el futuro "
           "necesita precintos de seguridad, basta con responder a este correo y le ayudaremos con gusto."),
    "it": ("mi permetto di ricontattarvi brevemente in merito alla mia precedente e-mail. Se avete un fabbisogno di sigilli in "
           "arrivo, indicateci semplicemente modello e quantità: vi invieremo prezzi e tempi di consegna in giornata.",
           "questo è il mio ultimo breve messaggio: se al momento non avete necessità, nessun problema. Se in futuro vi "
           "serviranno sigilli di sicurezza, basta rispondere a questa e-mail e saremo lieti di aiutarvi."),
    "pt": ("Escrevo apenas para dar seguimento ao meu e-mail anterior. Se tiver alguma necessidade de selos em breve, basta "
           "indicar o modelo e a quantidade e enviaremos preços e prazos no próprio dia.",
           "Esta é a minha última breve mensagem: se neste momento não houver necessidade, não há qualquer problema. Se no "
           "futuro precisar de selos de segurança, basta responder a este e-mail e teremos todo o gosto em ajudar."),
    "nl": ("Graag kom ik nog even kort terug op mijn vorige e-mail. Heeft u binnenkort zegels nodig? Laat ons het model en "
           "aantal weten, dan ontvangt u dezelfde dag prijzen en levertijden.",
           "Dit is mijn laatste korte bericht: als er op dit moment geen behoefte is, is dat uiteraard geen probleem. Heeft u "
           "in de toekomst veiligheidszegels nodig, reageer dan gewoon op deze e-mail; wij helpen u graag."),
    "pl": ("Pozwolę sobie krótko nawiązać do mojej poprzedniej wiadomości. Jeśli wkrótce będą Państwo potrzebować plomb, "
           "wystarczy podać model i ilość – ceny i terminy prześlemy jeszcze tego samego dnia.",
           "To moja ostatnia krótka wiadomość – jeśli obecnie nie ma takiej potrzeby, nie ma problemu. Gdyby w przyszłości "
           "potrzebowali Państwo plomb zabezpieczających, wystarczy odpowiedzieć na tę wiadomość; chętnie pomożemy."),
    "ro": ("Revin pe scurt la e-mailul meu anterior. Dacă veți avea în curând nevoie de sigilii, este suficient să ne indicați "
           "modelul și cantitatea, iar noi vă trimitem prețurile și termenele în aceeași zi.",
           "Acesta este ultimul meu mesaj scurt: dacă în acest moment nu aveți nevoie, nu este nicio problemă. Dacă pe viitor "
           "veți avea nevoie de sigilii de securitate, răspundeți simplu la acest e-mail și vă vom ajuta cu plăcere."),
    "ru": ("Позвольте кратко напомнить о моём предыдущем письме. Если в ближайшее время Вам понадобятся пломбы, просто "
           "укажите модель и количество — цены и сроки мы пришлём в тот же день.",
           "Это моё последнее короткое письмо: если сейчас потребности нет, ничего страшного. Если в будущем Вам понадобятся "
           "пломбы, просто ответьте на это письмо — мы с удовольствием поможем."),
    "uk": ("Дозвольте коротко нагадати про мій попередній лист. Якщо найближчим часом Вам знадобляться пломби, просто "
           "вкажіть модель і кількість — ціни та терміни ми надішлемо того ж дня.",
           "Це мій останній короткий лист: якщо зараз потреби немає, нічого страшного. Якщо в майбутньому Вам знадобляться "
           "пломби, просто дайте відповідь на цей лист — ми з радістю допоможемо."),
    "ar": ("أود فقط التذكير باختصار برسالتي السابقة. إذا كانت لديكم حاجة قريبة إلى الأختام، يكفي ذكر الطراز والكمية وسنرسل "
           "لكم الأسعار ومواعيد التسليم في اليوم نفسه.",
           "هذه رسالتي القصيرة الأخيرة؛ إذا لم تكن لديكم حاجة حالياً فلا بأس إطلاقاً. وإذا احتجتم مستقبلاً إلى أختام الأمان، "
           "يكفي الرد على هذه الرسالة ويسعدنا مساعدتكم."),
    "az": ("Əvvəlki məktubumu qısaca xatırlatmaq istədim. Yaxın vaxtlarda möhürə ehtiyacınız olarsa, model və miqdarı "
           "yazmağınız kifayətdir; aktual qiymət və təhvil müddətini elə həmin gün göndəririk.",
           "Bu, son qısa məktubumdur; hazırda ehtiyacınız yoxdursa, heç bir problem yoxdur. Gələcəkdə təhlükəsizlik möhürünə "
           "ehtiyacınız olarsa, bu məktuba cavab verməyiniz kifayətdir, məmnuniyyətlə kömək edərik."),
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
