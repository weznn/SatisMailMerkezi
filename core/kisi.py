"""Kişiselleştirme: firma adı temizleme, isimden cinsiyet/hitap, son alım (ürün + tarih) metni."""
import re
from datetime import date, datetime

import pandas as pd

from .dil import doldur, grup_cevirileri, sayi_bicimle

UNLU = set("aeıioöuüAEIİOÖUÜ")
TR_OZEL_HARF = set("ÇĞİÖŞÜçğıöşü")
GENEL_UNLU = set("aeiouyäöüàâéèêëîïôûùáíóúãõąęåæøаеёиоуыэюяіїєάέήίόύώαεηιουω")


def tr_baslik(kelime):
    """Türkçe doğru büyük/küçük harf: İNŞAAT → İnşaat, IŞIK → Işık, TSM-ENERJİ → TSM-Enerji"""
    parcalar = []
    for p in kelime.split("-"):
        if not p:
            continue
        if not any(ch in UNLU for ch in p):
            parcalar.append(p.upper())          # QNB, TFS, GT, TSM gibi kısaltmalar büyük kalsın
            continue
        ingilizce = not any(ch in "ÇĞİÖŞÜçğiöşü" for ch in p) and re.search(r"[QWXJ]|CH|TH|SH|PH|CK|EE|OO|EA", p.upper())
        k = p.lower() if ingilizce else p.replace("I", "ı").replace("İ", "i").lower()   # CHEMICALS → Chemicals
        parcalar.append({"i": "İ", "ı": "I"}.get(k[0], k[0].upper()) + k[1:])
    return "-".join(parcalar)


def genel_baslik(kelime):
    """Türkçe olmayan kelimeler için: LOGISTIK → Logistik (Türkçe 'ı' dönüşümü YAPMADAN), ООО gibi kısaltmalar kalır."""
    parcalar = []
    for p in kelime.split("-"):
        if not p:
            continue
        if not any(ch.lower() in GENEL_UNLU for ch in p) or len(p) <= 2:
            parcalar.append(p)
        else:
            parcalar.append(p[0].upper() + p[1:].lower())
    return "-".join(parcalar)


# ------------------------------------------------------------------
# KİŞİSELLEŞTİRME: İSİM VERİTABANI (hitap için cinsiyet tespiti)
# ------------------------------------------------------------------
_ERKEK = """Abdullah Abdurrahman Adem Adnan Ahmet Akın Alp Alper Altan Ali Arda Arif Asım Atakan Atilla Aykut Ayhan Aziz
Bahadır Barış Batuhan Bayram Berat Berk Bilal Bora Burak Burhan Bülent Bünyamin Can Celal Cem Cemal Cengiz Cenk Cihan
Coşkun Cumhur Cüneyt Davut Dinçer Doğan Doğukan Doğuş Ekrem Emin Emrah Emre Enes Engin Enver Erdal Erdem Eren Ergün
Erhan Erkan Erol Ersin Ertan Ercan Esat Eyüp Faruk Fatih Ferhat Ferit Feridun Fikret Fuat Furkan Gazi Gökay Gökhan
Göksel Gürkan Hakan Halil Haluk Hamdi Harun Hasan Hayati Hikmet Hilmi Hüseyin Hüsnü İbrahim İlhan İlker İrfan İsmail
İsmet Kaan Kadir Kamil Kazım Kemal Kenan Kerem Koray Korkut Kubilay Kutay Kürşat Levent Lütfü Mahmut Mazhar Mehmet
Melih Mert Mesut Metin Muhammed Muhammet Muhsin Murat Musa Mustafa Mücahit Müslüm Nail Necati Nevzat Nihat Nuri Okan
Oktay Onur Orhan Osman Oğuz Oğuzhan Oğuzkaan Ömer Önder Ramazan Rasim Recep Rıdvan Rıza Salih Saim Sait Sami Sayit
Sedat Sefa Selami Selim Semih Serdar Serhat Serkan Sinan Suat Süleyman Şahin Şener Şenol Şükrü Tahir Tamer Taner Tarık
Timur Tolga Tuğrul Tuna Tuncay Turan Turgay Ufuk Utku Uğur Ulaş Uras Vahit Vedat Volkan Yakup Yalçın Yasin Yaşar Yavuz
Yetkin Yiğit Yunus Yusuf Zafer Zeki Ziya"""
_KADIN = """Aleyna Asude Aslı Aslıhan Aylin Aynur Aysel Aysun Ayşe Ayşegül Bahar Berna Betül Birce Buket Burcu Büşra Canan Ceren
Çiğdem Damla Didem Dilara Dilek Duygu Ebru Ecem Elçin Elif Emel Emine Esin Esma Esra Ezgi Fatma Feride Filiz Funda Fügen
Gamze Gaye Gizem Gönül Gözde Gül Gülay Gülçin Gülizar Gülse Gülşen Gülten Handan Hande Hatice Havva Hazal Hilal Hülya
İdil İlknur İpek İrem Kübra Leyla Melek Melike Meltem Merve Mine Nazife Nazlı Nermin Neslihan Nesrin Nihan Nilgün
Nilüfer Nuray Nurhayat Oya Özge Özlem Öznur Pınar Rabia Saadet Seda Sedanur Seher Selda Selin Sema Semra Sena Serap
Sertab Sevda Sevgi Sevim Sibel Sinem Songül Şehnaz Şeyma Şule Tuba Tuğba Tülay Yasemin Yeliz Yeşim Yıldız Zehra Zerrin
Zeynep Zübeyde"""
_UNISEX = "Deniz Umut Özgür Ümit Evren Çağrı Sezer Yücel Erinç Seyhan Derya Nur"


def _ascii(s):
    s = str(s).replace("İ", "i").replace("I", "ı").lower()
    return s.translate(str.maketrans("ıçşğüö", "icsguo"))


ISIMLER = {}   # "tugrul" → ("Tuğrul", "E")
for _liste, _cins in ((_ERKEK, "E"), (_KADIN, "K"), (_UNISEX, "U")):
    for _ad in _liste.split():
        ISIMLER[_ascii(_ad)] = (_ad, _cins)
ISIMLER["goezde"] = ("Gözde", "K")
_ISIM_ANAHTARLARI = sorted(ISIMLER, key=len, reverse=True)
_TR_ISIM_SET = set(ISIMLER)

# Yabancı müşteriler için yaygın isimler (cinsiyete göre "Mr/Herr/Monsieur" hitabı için).
# Bilinçli olarak birleşik e-posta tahmininde (markets@ → Mark) KULLANILMAZ, sadece tam eşleşmede kullanılır.
_YABANCI_ERKEK = """John James Robert Michael William David Richard Joseph Thomas Charles Christopher Daniel Matthew Mark
Paul Steven Andrew Peter George Brian Kevin Edward Hans Klaus Jürgen Stefan Andreas Wolfgang Frank Uwe Dieter Markus
Lukas Felix Jean Pierre Michel Philippe Alain Nicolas François Laurent Luca Marco Giuseppe Giovanni Francesco Antonio
Alessandro Carlos José Juan Manuel Javier Miguel Pedro Pablo João Paulo Ivan Sergey Sergei Dmitry Dmitri Alexey Alexei
Andrey Andrei Vladimir Nikolai Mikhail Igor Oleg Pavel Yuri Piotr Pawel Tomasz Krzysztof Marek Ahmed Mohammed Mohamed
Mahmoud Khaled Youssef Hussein Abdul Karim Rashid Faisal Saeed Tariq Pieter Johan Erik Lars Anders Ion Mihai Bogdan
Alexandru Florin"""
_YABANCI_KADIN = """Mary Patricia Jennifer Linda Elizabeth Barbara Susan Jessica Sarah Karen Nancy Lisa Anna Maria Sabine Petra
Claudia Monika Ursula Julia Laura Sophie Marie Claire Isabelle Nathalie Camille Giulia Francesca Chiara Sara Paola
Elena Carmen Ana Lucia Isabel Olga Tatiana Natalia Irina Svetlana Ekaterina Anastasia Marina Agnieszka Katarzyna
Magdalena Fatima Aisha Mariam Layla Emma Eva Ingrid Kristina Hanna Ewa Ioana Andreea Mihaela"""
for _liste, _cins in ((_YABANCI_ERKEK, "E"), (_YABANCI_KADIN, "K")):
    for _ad in _liste.split():
        ISIMLER.setdefault(_ascii(_ad), (_ad, _cins))

# E-postada isimle birleşik yazılmış işletme kelimeleri (mervekirtasiye@ → "Merve Hanım" DEME)
_ISLETME_KELIMELERI = ("kirtasiye", "gida", "muhasebe", "optik", "oto", "insaat", "grup", "group", "ticaret", "makine",
                       "tarim", "sulama", "medikal", "market", "kopyalama", "reklam", "temizlik", "matbaa", "elektrik",
                       "kuyum", "turizm", "sistem", "muhendis", "lojistik", "kimya", "yapi", "nalbur", "kitap", "tekstil",
                       "plastik", "ambalaj", "metal", "enerji", "satis", "info", "shop", "store", "ltd", "sti")
_ISLETME_UNVAN_KELIMELERI = ("san", "tic", "ltd", "şti", "a.ş", "aş", "anonim", "limited", "şirket", "sanayi", "ticaret",
                             "optik", "kırtasiye", "gıda", "inşaat", "yapı", "grup", "lojistik", "müdürlüğü", "işletmesi",
                             "yazılım", "otomotiv", "tarım", "kimya", "tekstil", "ambalaj", "market", "mühendislik",
                             "gmbh", "llc", "inc", "corp", "srl", "s.a", "ооо", "group", "trading", "logistics")


def kelime_duzelt(w, dil="tr"):
    """TAMAMI BÜYÜK / tamamı küçük kelimeyi düzeltir; 'McDonald', 'Müller' gibi düzgün yazılmışlara dokunmaz.
    Türkçe isim/kelime ise Türkçe kurallarla (IŞIK → Işık), değilse genel kurallarla (LOGISTIK → Logistik)."""
    if w != w.upper() and w != w.lower():
        return w
    if dil in ("tr", "az") or any(ch in TR_OZEL_HARF for ch in w) or _ascii(w) in _TR_ISIM_SET:
        return tr_baslik(w)
    return genel_baslik(w)


HUKUKI_EKLER = re.compile(
    r"(?i)(?<!\w)(san|tic|ltd|şti|sti|a\.?ş|aş|sanayi|sanayii|ticaret|limited|şirketi|anonim|ve|dış|iç|inc|gmbh|mbh|co"
    r"|corp|llc|llp|plc|ag|kg|ug|ohg|sas|sarl|srl|spa|bv|nv|oy|pte|pty|fze|fzco|fzc|wll|ooo|ооо|оао|зао|пао|тов)(?!\w)\.?")


def clean_company_name(raw_name, dil="tr"):
    """Hitapta kullanılacak kısa firma adı. Bulunamazsa '' döner (hitap 'Merhaba,' / 'Dear Sir or Madam,' olur)."""
    if pd.isna(raw_name) or str(raw_name).strip() == "":
        return ""
    name = re.split(r"\s-\s|/", str(raw_name))[0]   # "FİRMA / KİŞİ ADI" → FİRMA
    name = " ".join(w for w in name.split() if "." not in w.strip("."))   # NAK.SAN.TİC.LTD.ŞTİ. / A.Ş. kısaltmaları
    name = HUKUKI_EKLER.sub(" ", name)
    kelimeler = []
    for w in name.split():
        w = w.strip(" ,.;:&")
        if not w or "." in w or not any(ch.isalnum() for ch in w):
            continue
        kelimeler.append(w)
    sonuc = []
    for w in kelimeler:
        w = kelime_duzelt(w, dil)
        if w and (not sonuc or sonuc[-1] != w):   # "ET ET" gibi tekrarları at
            sonuc.append(w)
        if len(sonuc) == 3:        # hitapta uzun unvan yerine ilk 3 kelime
            break
    while sonuc and (sonuc[-1].lower() in {"und", "and", "et", "y", "e", "ve", "&", "of", "de", "di", "da", "du"}
                     or sonuc[-1].endswith("-")):
        sonuc.pop()                       # "Wagner Mess- Und" → "Wagner"
    return " ".join(sonuc)


def cari_adindan_kisi(cari):
    """'BAYRAK KIRTASİYE / ABDULLAH DÜKME' → 'ABDULLAH DÜKME'; 'ONUR ÇALIŞKAN' → 'ONUR ÇALIŞKAN'"""
    if not isinstance(cari, str):
        return None
    for parca in re.split(r"/", cari):
        kelimeler = [w for w in parca.strip().split() if w]
        if not (2 <= len(kelimeler) <= 3):
            continue
        dusuk = parca.lower()
        if "." in parca or any(k in dusuk for k in _ISLETME_UNVAN_KELIMELERI):
            continue
        if _ascii(kelimeler[0]) in ISIMLER:
            return " ".join(kelimeler)
    return None


def epostadan_isim(adres):
    """'merve.kaya@firma.com' → 'merve'; 'suleymankisac@' → 'suleyman'; 'info@' → None"""
    yerel = str(adres).split("@")[0].lower()
    ilk = re.split(r"[._\-0-9]+", yerel)[0]
    if ilk in ISIMLER:
        return ilk
    for anahtar in _ISIM_ANAHTARLARI:              # birleşik yazım: ad + soyad
        if len(anahtar) >= 3 and ilk.startswith(anahtar):
            kalan = ilk[len(anahtar):]
            if len(kalan) >= 3 and not any(k in kalan for k in _ISLETME_KELIMELERI):
                return anahtar
            break
    return None


def hitap_bilgisi(kisi_kolonu, cari_ham, email_adr):
    """Hitap için kişi bilgisi. Öncelik: Excel'deki kişi kolonu → e-postanın sahibi → cari adındaki kişi → firma.
    Döner: {'ad', 'soyad', 'tam', 'cins' (E/K/U), 'kaynak'} — hangi dilde nasıl hitap edileceğine dil paketi karar verir."""
    adaylar = [("kişi kolonu", kisi_kolonu, None), ("e-posta", None, epostadan_isim(email_adr)),
               ("cari adı", cari_adindan_kisi(cari_ham), None)]
    for kaynak, tam_ad, anahtar in adaylar:
        if anahtar:
            ad, cins = ISIMLER[anahtar]
            if cins == "U":
                continue          # sadece ad var ve cinsiyeti belirsiz → hitapta kullanma
            return {"ad": ad, "soyad": "", "tam": "", "cins": cins, "kaynak": kaynak}
        tam_ad = "" if tam_ad is None or (isinstance(tam_ad, float) and pd.isna(tam_ad)) else str(tam_ad).strip()
        if tam_ad and tam_ad.lower() != "nan":
            ham = tam_ad.split()
            turkce = _ascii(ham[0]) in _TR_ISIM_SET or any(ch in TR_OZEL_HARF for ch in tam_ad)   # YILMAZ → Yılmaz
            kelimeler = [kelime_duzelt(w, "tr" if turkce else "") for w in ham]
            ad, cins = ISIMLER.get(_ascii(kelimeler[0]), (kelimeler[0], "U"))
            return {"ad": ad, "soyad": kelimeler[-1] if len(kelimeler) > 1 else "",
                    "tam": " ".join([ad] + kelimeler[1:]), "cins": cins, "kaynak": kaynak}
    return {"ad": "", "soyad": "", "tam": "", "cins": "U", "kaynak": "firma"}


def tarih_iso(deger):
    """'14.04.2025', '2025-04-14' veya Excel tarihi → '2025-04-14'. Okunamazsa ''."""
    if deger is None or (isinstance(deger, float) and pd.isna(deger)) or str(deger).strip() in ("", "nan", "NaT"):
        return ""
    if isinstance(deger, (datetime, date)):
        return (deger.date() if isinstance(deger, datetime) else deger).isoformat()
    metin = str(deger).strip()[:10]
    for bicim in ("%d.%m.%Y", "%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y"):
        try:
            return datetime.strptime(metin, bicim).date().isoformat()
        except ValueError:
            continue
    return ""


URUN_GRUPLARI = [   # gokerplast.com.tr ürün grupları (Türkçe adlar; diğer dillere dil paketindeki tabloyla çevrilir)
    (r"^GP41\d|^GP570", "kayış mühürü"), (r"^GP110|^GP130", "sayaç mühürü"),
    (r"^GP433", "plastik kablo mühürü"), (r"^GP434", "alüminyum kablo mühürü"),
    (r"^GP42[23]", "konteyner mühürü"), (r"^GP510", "varil mühürü"), (r"^GP5[23]0", "asma kilit mühürü"),
    (r"^GP540", "boncuk mühür"), (r"^GP640", "güvenlik etiketi"), (r"^GP56[05]", "sabit mesafeli mühür"),
    (r"^GP73[12]", "kasa mühürü"), (r"^GP625", "numune şişesi"), (r"^GP15[23]", "mühür teli"),
]


def urun_grubu_bul(kod):
    for desen, ad in URUN_GRUPLARI:
        if re.match(desen, kod):
            return ad
    return ""


def urun_kalemleri(son_urun_ham):
    """'GP413 PASTEL RED (1.000 adet) + GP625 ... (500 adet)' → [('GP413', 1000), ('GP625', 500)]"""
    if not isinstance(son_urun_ham, str) or not son_urun_ham.strip():
        return []
    kalemler = {}                                   # aynı kodun farklı renklerini birleştir: {kod: adet}
    for kalem in re.findall(r"(.*?\(\s*[\d.]+\s*adet\))(?:\s*\+\s*|\s*$)", son_urun_ham) or [son_urun_ham]:
        kod_m = re.search(r"\b(GP\s?\d+)", kalem)
        if not kod_m:
            continue
        kod = kod_m.group(1).replace(" ", "")
        adet_m = re.search(r"\(([\d.]+)\s*adet\)", kalem)
        adet = int(adet_m.group(1).replace(".", "")) if adet_m else 0
        kalemler[kod] = kalemler.get(kod, 0) + adet
    return list(kalemler.items())


def urun_metni(kalemler, paket):
    """Kalemleri mail dilinde cümleye çevirir.
    TR: '1.000 adet GP413 kayış mühürü ve 500 adet GP625 numune şişesi'
    DE: '1.000 Stück GP413 (Bandplomben) und 500 Stück GP625 (Probenflaschen)'  → (metin, ilk ürün grubu)"""
    if not kalemler:
        return "", ""
    ceviri = grup_cevirileri(paket)
    parcalar, gruplar = [], []
    for kod, adet in kalemler:
        grup_tr = urun_grubu_bul(kod)
        grup = ceviri.get(grup_tr, grup_tr) if grup_tr else ""
        if grup and grup not in gruplar:
            gruplar.append(grup)
        adet_txt = doldur(paket.get("adet") or "{n}", {"n": sayi_bicimle(adet, paket.get("binlik"))}) if adet else ""
        grup_txt = doldur(paket.get("grup") or "{grup}", {"grup": grup}) if grup else ""
        parcalar.append(" ".join(x for x in (adet_txt, kod, grup_txt) if x))
    if len(parcalar) == 1:
        metin = parcalar[0]
    elif len(parcalar) == 2:
        metin = doldur(paket.get("iki_kalip") or "{a}, {b}", {"a": parcalar[0], "b": parcalar[1]})
    else:
        metin = doldur(paket.get("diger") or "{a}, {b}…", {"a": parcalar[0], "b": parcalar[1]})
    return metin, (gruplar[0] if gruplar else "")


UCRETSIZ_DOMAINLER = {
    "gmail.com", "googlemail.com", "hotmail.com", "hotmail.com.tr", "outlook.com", "outlook.com.tr", "live.com",
    "windowslive.com", "msn.com", "yahoo.com", "yahoo.com.tr", "yandex.com", "yandex.com.tr", "icloud.com",
    "me.com", "mynet.com", "superonline.com", "ttmail.com", "gmx.com", "gmx.de", "web.de", "aol.com", "proton.me",
    "protonmail.com", "mail.ru", "yandex.ru", "bk.ru", "list.ru", "inbox.ru", "ukr.net", "wp.pl", "o2.pl", "libero.it",
    "orange.fr", "free.fr", "laposte.net", "t-online.de", "qq.com", "163.com", "126.com",
}


def kolon_bul(df, tam_adlar, anahtarlar, haric=()):
    """Önce birebir kolon adı, sonra anahtar kelime ile tahmin (kullanıcı yine de arayüzden değiştirebilir)."""
    norm = lambda s: str(s).strip().lower()
    tamlar = [norm(t) for t in tam_adlar]
    for c in df.columns:
        if norm(c) in tamlar:
            return c
    for c in df.columns:
        n = norm(c)
        if any(h in n for h in haric):
            continue
        if any(a in n for a in anahtarlar):
            return c
    return None




def firma_anahtari(metin):
    """Firma adlarını karşılaştırmak için: 'ABC İNŞAAT SAN.VE TİC.LTD.ŞTİ.' ve 'Abc İnşaat' → 'abcinsaat'"""
    from .dil import normalize_metin
    return re.sub(r"[^a-z0-9]", "", normalize_metin(clean_company_name(metin or "")))
