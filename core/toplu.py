"""Toplu mail: Excel listesinden kişiselleştirilmiş kampanya + basit takip tablosu.

Akış:  liste_oku → kolon_tahmin → liste_temizle → (şablon) → liste_aktar → kampanya_olustur
Takip: takip_tablosu (mail atılan her müşteri bir satır) → takip_kaydet (durum / sonraki aksiyon / tarih / not)
"""
import io
import json
import re
from collections import Counter
from datetime import date

import pandas as pd
from sqlalchemy import select, update

from .db import Hatirlatma, Kampanya, Mesaj, Musteri, Yanit, kaydet_islem, simdi
from .dil import DIL_ADLARI, dil_tespit, doldur, normalize_metin, selam_olustur, tarih_bicimle
from .kisi import ISIMLER, clean_company_name, hitap_bilgisi, tarih_iso, urun_kalemleri, urun_metni

# ------------------------------------------------------------------
# 1) AMAÇLAR VE HAZIR ŞABLONLAR
# ------------------------------------------------------------------
AMACLAR = {"yeni": "Yeni müşteri kazanımı", "geri": "Eski müşteriyi geri kazanma", "gorsel": "Görselli tanıtım maili"}

# Köşeli parantez [ ... ] içindeki kısım, içindeki alanlardan biri boşsa tamamen çıkarılır.
# Hitap satırı (Dear Mr Smith, / Sayın ...) ve imza otomatik eklenir.
SABLONLAR = {
    "yeni": {
        "en": {
            "konu": "Tamper-evident security seals for {firma}",
            "govde": (
                "I am writing from Gökerplast, a manufacturer of plastic and metal security seals since 1988.\n\n"
                "[I understand that {firma} provides {hizmetler} services, so I thought our products could be relevant to "
                "your team. ]"
                "Our tamper-evident seals are widely used on fire extinguishers, alarm and control panels, fire cabinets, "
                "meters and service equipment – any unauthorised opening is visible at a glance.\n\n"
                "We manufacture in-house with short lead times, offer custom printing and numbering (logo, sequential "
                "numbers, barcodes) and ship worldwide, including regularly to the UK.\n\n"
                "Would you like to receive our catalogue and a few free samples? Simply reply with your delivery "
                "address and I will arrange it.\n\n"
                "Kind regards,"),
        },
        "tr": {
            "konu": "{firma} için güvenlik mühürü çözümleri",
            "govde": (
                "1988'den bu yana plastik ve metal güvenlik mühürleri üreten Gökerplast'tan yazıyorum.\n\n"
                "[{firma} firmasının {hizmetler} hizmetleri verdiğini gördüm; ürünlerimizin işinize yarayabileceğini "
                "düşündüm. ]Mühürlerimiz yangın tüplerinden pano ve dolaplara, sayaçlardan konteyner ve araçlara kadar, "
                "yetkisiz açılmanın tek bakışta anlaşılması gereken her yerde kullanılıyor.\n\n"
                "Kendi tesisimizde üretiyor, kısa terminle teslim ediyor; logo, sıra numarası ve barkod baskısıyla "
                "firmanıza özel mühür hazırlayabiliyoruz.\n\n"
                "Kataloğumuzu ve birkaç ücretsiz numuneyi göndermemi ister misiniz? Bu e-postaya teslimat adresinizi "
                "yazmanız yeterli.\n\n"
                "Saygılarımla,"),
        },
    },
    "geri": {
        "en": {
            "konu": "Gökerplast – checking in with {firma}",
            "govde": (
                "[Your last order with us was {son_urun} in {son_tarih}. ]It has been a while since we last worked "
                "together, and I wanted to check in to see whether we can support you again.\n\n"
                "Since then we have expanded our range of plastic and metal security seals, shortened our lead times "
                "and can offer custom printed and numbered seals at competitive prices.\n\n"
                "If you have any upcoming requirements, simply reply with the model and quantity and we will send you "
                "current pricing and lead time the same day.\n\n"
                "Kind regards,"),
        },
        "tr": {
            "konu": "{firma} – yeni dönem mühür ihtiyaçlarınız",
            "govde": (
                "[En son {son_tarih} tarihinde {son_urun} siparişinizle birlikte çalışmıştık. ]Bir süredir birlikte "
                "çalışmadığımızı fark ettim ve tekrar destek olabileceğimiz bir konu olup olmadığını sormak istedim.\n\n"
                "Bu süreçte ürün yelpazemizi genişlettik, terminlerimizi kısalttık; firmanıza özel baskılı ve numaralı "
                "mühürleri uygun fiyatlarla sunabiliyoruz.\n\n"
                "Yakın zamanda bir ihtiyacınız varsa model ve adedi yazmanız yeterli; güncel fiyat ve termin bilgisini "
                "aynı gün iletiyoruz.\n\n"
                "Saygılarımla,"),
        },
    },
}
ALANLAR = {
    "firma": "Firma adı (sadeleştirilmiş)", "kisi": "Yetkili kişi", "hizmetler": "Faaliyet / hizmetler",
    "bolge": "Bölge", "sehir": "Şehir", "ulke": "Ülke", "son_urun": "Son aldığı ürün", "son_tarih": "Son alım tarihi",
}


from .sablon_metinleri import EK_SABLONLAR  # noqa: E402

for _amac, _diller in EK_SABLONLAR.items():
    for _dil, _metin in _diller.items():
        SABLONLAR[_amac].setdefault(_dil, _metin)


def hazir_dil_var_mi(amac, dil):
    if amac == "gorsel":                               # görselli metin yoksa o dilin "yeni" metni + görseller
        return dil in SABLONLAR["gorsel"] or dil in SABLONLAR["yeni"]
    return dil in (SABLONLAR.get(amac) or {})


# Görselli tanıtım: {gorseller} yazan paragraf, yüklenen ürün görselleriyle değişir
SABLONLAR["gorsel"] = {
    "en": {"konu": "New from Gökerplast: security seals for {firma}", "govde": (
        "I'd like to share a quick look at some of our most popular security seals – we have been manufacturing "
        "plastic and metal seals in-house since 1988.\n\n{gorseller}\n\n"
        "All models can be custom printed and numbered with your logo, sequential numbers or barcodes, and we ship "
        "worldwide with short lead times.\n\n"
        "If any of these could be useful for {firma}, simply reply and I will send prices and free samples.\n\n"
        "Kind regards,")},
    "tr": {"konu": "Gökerplast'tan yeni ürünler – {firma}", "govde": (
        "1988'den bu yana kendi tesisimizde ürettiğimiz plastik ve metal güvenlik mühürlerimizden bazılarını "
        "paylaşmak istedim.\n\n{gorseller}\n\n"
        "Tüm modellerde logo, sıra numarası ve barkod baskısıyla firmanıza özel üretim yapabiliyor, kısa terminle "
        "teslim ediyoruz.\n\n"
        "{firma} için uygun bir model varsa bu e-postaya yanıt vermeniz yeterli; fiyat ve ücretsiz numune "
        "gönderelim.\n\n"
        "Saygılarımla,")},
}


def varsayilan_sablon(amac, dil):
    """Amaç + dil için hazır şablon; o dilde yoksa İngilizce (Türkçe hariç)."""
    if amac == "gorsel" and dil not in SABLONLAR["gorsel"] and dil in SABLONLAR["yeni"]:
        v = dict(SABLONLAR["yeni"][dil])
        parcalar = v["govde"].split("\n\n")
        v["govde"] = "\n\n".join(parcalar[:1] + ["{gorseller}"] + parcalar[1:])
        return v
    grup = SABLONLAR.get(amac) or SABLONLAR["yeni"]
    return dict(grup.get(dil) or grup["en"])


# ------------------------------------------------------------------
# 2) KİŞİSELLEŞTİRME
# ------------------------------------------------------------------
# Faaliyet kolonundaki ifadeler sade isimlere indirgenir: "Designers & Installers" → design, installation
_HIZMET_KOK = [("maint", "maintenance", "bakım"), ("design", "design", "tasarım"), ("install", "installation", "kurulum"),
               ("commission", "commissioning", "devreye alma"), ("consult", "consultancy", "danışmanlık"),
               ("manufactur", "manufacturing", "üretim"), ("supplier", "supply", "tedarik"),
               ("distribut", "distribution", "dağıtım"), ("train", "training", "eğitim"),
               ("monitor", "monitoring", "izleme"), ("risk", "risk assessment", "risk değerlendirme"),
               ("inspect", "inspection", "denetim"), ("servic", "servicing", "servis"), ("test", "testing", "test")]
_VE = {"tr": "ve", "de": "und", "fr": "et", "es": "y", "it": "e", "nl": "en", "pt": "e"}


def hizmet_metni(ham, dil="en"):
    """'Installer & Maintainer,Maintenance,Designers & Installers' → 'installation, maintenance and design'."""
    if not isinstance(ham, str) or not ham.strip():
        return ""
    sonuc = []
    for p in re.split(r"[,;/|]+|\s+(?:&|and|ve)\s+", ham, flags=re.I):
        p = re.sub(r"\s+", " ", p).strip()
        if not p:
            continue
        if p.lower() in ("service provider", "provider", "other", "others", "diğer"):
            continue
        kok = next((k for k in _HIZMET_KOK if k[0] in p.lower()), None)
        if kok:
            ad = kok[2] if dil == "tr" else kok[1]
        else:
            ad = p if (p.isupper() and len(p) <= 5) else p.lower()
        if ad not in sonuc:
            sonuc.append(ad)
    sonuc = sonuc[:4]
    if not sonuc:
        return ""
    return sonuc[0] if len(sonuc) == 1 else ", ".join(sonuc[:-1]) + f" {_VE.get(dil, 'and')} " + sonuc[-1]


def sablon_doldur(metin, degerler):
    """[ ... ] içindeki alanlardan biri boşsa o parça atılır; sonra {alan}'lar doldurulur."""
    def parca(m):
        ic = m.group(1)
        return ic if all(str(degerler.get(a) or "").strip() for a in re.findall(r"\{(\w+)\}", ic)) else ""
    metin = re.sub(r"\[([^\[\]]*)\]", parca, metin or "")
    return doldur(metin, degerler)


def _bol(metin):
    return [p.strip() for p in re.split(r"\n\s*\n", metin or "") if p.strip()]


def musteri_degerleri(m, paket, dil):
    h = hitap_bilgisi(m.kisi, m.firma_ham, m.eposta or "")
    hitap, isimle = selam_olustur(paket, h, m.firma)
    son_urun, urun_grubu = urun_metni(m.urunler, paket)
    return {"firma": m.firma or m.firma_ham, "kisi": h["tam"] or h["ad"], "hizmetler": hizmet_metni(m.sektor, dil),
            "bolge": m.bolge, "sehir": m.sehir, "ulke": m.ulke, "son_urun": son_urun, "urun_grubu": urun_grubu,
            "son_tarih": tarih_bicimle(m.son_siparis, paket), "hitap": hitap}, isimle


def ozel_icerik(m, sablon, paket, dil, ai_text="", gorsel_var=False):
    """Kampanyaya özel şablondan ilk mail. Döner: (konu, paragraflar, isimle_hitap_mi)
    gorsel_var: kampanyada mail içi görsel varsa {gorseller} yerine (yoksa 1. paragraftan sonra) görsel işareti konur."""
    from .mailer import GORSEL_ISARETI
    deg, isimle = musteri_degerleri(m, paket, dil)
    govde = _bol(sablon_doldur(sablon.get("govde", ""), deg))
    govde = [(GORSEL_ISARETI if p.strip() == "{gorseller}" else p.replace("{gorseller}", "")) for p in govde]
    govde = [p for p in govde if p.strip()]
    if gorsel_var and GORSEL_ISARETI not in govde:
        govde = govde[:1] + [GORSEL_ISARETI] + govde[1:]
    if not gorsel_var:
        govde = [p for p in govde if p != GORSEL_ISARETI]
    if ai_text and govde:
        govde = govde[:1] + [ai_text.strip()] + govde[1:]
    paragraflar = ([deg["hitap"]] if deg["hitap"] else []) + govde
    konu = re.sub(r"\s+", " ", sablon_doldur(sablon.get("konu", ""), deg)).strip(" –-|:")
    return konu, paragraflar, isimle


def sablon_cevir(sablon, hedef, ai_cfg):
    """Kampanya şablonunu yapay zekayla başka dile çevirir ({alan} ve [ ] korunur). Döner: (sablon, hata)"""
    from .ai import ai_cagir
    if not ai_cfg.get("anahtar"):
        return None, "Yapay zeka anahtarı yok"
    dil_adi = DIL_ADLARI.get(hedef, (hedef, hedef))[1]
    prompt = (f"Translate this B2B sales email template into {dil_adi}. Keep it natural and professional for that "
              "market. Keep every placeholder in curly braces exactly as is (e.g. {firma}) and keep square brackets "
              "[ ] around the same parts. Return ONLY JSON: {\"konu\": \"...\", \"govde\": \"...\"} — paragraphs in "
              "govde separated by a blank line.\n\n" + json.dumps(sablon, ensure_ascii=False))
    metin, hata = ai_cagir(prompt, ai_cfg["saglayici"], ai_cfg["anahtar"], ai_cfg["model"], max_tokens=1500,
                           temperature=0.2)
    if hata:
        return None, hata
    try:
        j = json.loads(re.search(r"\{.*\}", metin, re.S).group(0))
        return {"konu": j["konu"], "govde": j["govde"]}, ""
    except Exception:
        return None, "Çeviri okunamadı"


# ------------------------------------------------------------------
# 3) EXCEL LİSTESİ
# ------------------------------------------------------------------
KOLON_ESLER = {
    "eposta": ["e-posta", "eposta", "email", "e-mail", "mail", "mail adresi", "e posta"],
    "firma": ["firma", "firma adı", "firma adi", "company", "company name", "unvan", "ünvan", "cari", "cari hesap",
              "cari adı", "müşteri", "musteri", "organisation", "organization", "name"],
    "kisi": ["yetkili", "yetkili kişi", "kişi", "kisi", "ilgili kişi", "contact", "contact name", "contact person",
             "ad soyad", "full name"],
    "ulke": ["ülke", "ulke", "ülke adı", "country"],
    "sehir": ["şehir", "sehir", "il", "city", "town"],
    "bolge": ["bölge", "bolge", "region", "area", "county"],
    "sektor": ["hizmetler", "hizmet", "sektör", "sektor", "faaliyet", "services", "activity", "industry", "category",
               "kategori"],
    "telefon": ["telefon", "tel", "phone", "telephone", "gsm", "cep"],
    "adres": ["adres", "address"],
    "web": ["web", "web sitesi", "website", "web site", "url", "site"],
    "dil": ["dil", "mail dili", "language"],
    "son_siparis": ["son sipariş tarihi", "son siparis tarihi", "son alım tarihi", "last order", "last order date"],
    "son_urun": ["son alınan ürün", "son urun", "son ürün", "last product"],
}
KOLON_ADLARI = {"eposta": "E-posta *", "firma": "Firma", "kisi": "Yetkili kişi", "ulke": "Ülke", "sehir": "Şehir",
                "bolge": "Bölge", "sektor": "Faaliyet / hizmetler", "telefon": "Telefon", "adres": "Adres",
                "web": "Web sitesi", "dil": "Mail dili", "son_siparis": "Son sipariş tarihi", "son_urun": "Son alınan ürün"}


def liste_oku(veri, dosya_adi):
    """Döner: {sayfa_adı: DataFrame} — başlık satırı otomatik bulunur."""
    if dosya_adi.lower().endswith(".csv"):
        for kod in ("utf-8-sig", "cp1254", "latin-1"):
            try:
                return {"CSV": pd.read_csv(io.BytesIO(veri), dtype=str, sep=None, engine="python", encoding=kod)}
            except Exception:
                continue
        raise ValueError("CSV okunamadı.")
    try:
        sayfalar = pd.read_excel(io.BytesIO(veri), sheet_name=None, dtype=str, header=None, engine="calamine")
    except Exception:
        sayfalar = pd.read_excel(io.BytesIO(veri), sheet_name=None, dtype=str, header=None)
    sonuc = {}
    for ad, ham in sayfalar.items():
        ham = ham.dropna(how="all").dropna(axis=1, how="all")
        if ham.empty:
            continue
        # Başlık: ilk 10 satırdan en çok dolu ve metin olan satır
        bas = max(range(min(10, len(ham))), key=lambda i: ham.iloc[i].notna().sum() - (0.5 if i else 0))
        df = ham.iloc[bas + 1:].copy()
        df.columns = [str(c).strip() if pd.notna(c) else f"Kolon {j + 1}" for j, c in enumerate(ham.iloc[bas])]
        sonuc[str(ad)] = df.reset_index(drop=True)
    return sonuc


def kolon_tahmin(df):
    norm = lambda x: normalize_metin(str(x)).strip().lower()
    kullanilan, sonuc = set(), {}
    kolonlar = list(df.columns)
    for alan, esler in KOLON_ESLER.items():
        esler_n = [norm(e) for e in esler]
        bulunan = next((c for c in kolonlar if norm(c) in esler_n and c not in kullanilan), None)
        if not bulunan:
            bulunan = next((c for c in kolonlar if c not in kullanilan and any(e in norm(c) for e in esler_n if len(e) > 3)),
                           None)
        if alan == "eposta" and not bulunan:     # başlık tanınmadıysa içinde @ olan kolon
            bulunan = max(kolonlar, key=lambda c: df[c].astype(str).str.contains("@", na=False).mean(), default=None)
            if bulunan is not None and df[bulunan].astype(str).str.contains("@", na=False).mean() < 0.3:
                bulunan = None
        if bulunan:
            sonuc[alan] = bulunan
            kullanilan.add(bulunan)
    return sonuc


def en_iyi_sayfa(sayfalar):
    """E-posta kolonu olan ve en çok bilgi içeren sayfa."""
    def puan(df):
        k = kolon_tahmin(df)
        return (1 if "eposta" in k else 0, len(k), len(df))
    return max(sayfalar, key=lambda ad: puan(sayfalar[ad]))


ULKE_UZANTI = {"uk": "United Kingdom", "tr": "Türkiye", "de": "Germany", "fr": "France", "it": "Italy", "es": "Spain",
               "nl": "Netherlands", "be": "Belgium", "pl": "Poland", "ro": "Romania", "ru": "Russia", "ua": "Ukraine",
               "pt": "Portugal", "at": "Austria", "ch": "Switzerland", "se": "Sweden", "no": "Norway", "dk": "Denmark",
               "ie": "Ireland", "gr": "Greece", "bg": "Bulgaria", "az": "Azerbaijan", "ae": "United Arab Emirates",
               "sa": "Saudi Arabia", "eg": "Egypt", "ma": "Morocco", "za": "South Africa", "au": "Australia",
               "us": "United States", "ca": "Canada", "in": "India", "cz": "Czech Republic", "hu": "Hungary"}


def ulke_tahmini(epostalar):
    """E-posta uzantılarından listenin ağırlıklı ülkesi (en az %60 ise). Döner: ülke adı veya ''."""
    say = Counter()
    for e in epostalar:
        uz = str(e).rsplit(".", 1)[-1].lower()
        if uz in ULKE_UZANTI:
            say[ULKE_UZANTI[uz]] += 1
    if not say:
        return ""
    ulke, n = say.most_common(1)[0]
    return ulke if n >= 0.6 * max(len(epostalar), 1) else ""


_GENEL_YEREL = {"info", "sales", "enquiries", "enquiry", "office", "admin", "accounts", "hello", "contact", "projects",
                "service", "services", "support", "mail", "reception", "operations", "fire", "security", "safety",
                "technical", "tech", "help", "team", "general", "orders", "order", "purchasing", "procurement",
                "bilgi", "satis", "muhasebe", "destek", "iletisim", "ofis", "export", "import", "marketing", "hr"}


def epostadan_ad_soyad(eposta):
    """'huw.williams@x.co.uk' → 'Huw Williams' (ad.soyad kalıbı ve genel adres değilse)."""
    yerel = str(eposta).split("@")[0].lower()
    m = re.fullmatch(r"([a-z]{2,})[._-]([a-z]{2,})", yerel)
    if not m:
        return ""
    ad, soyad = m.groups()
    if ad in _GENEL_YEREL or soyad in _GENEL_YEREL:
        return ""
    if ad not in ISIMLER and len(ad) < 3:
        return ""
    return f"{ad.title()} {soyad.title()}"


_HUKUKI = r"(limited|ltd\.?|llp|plc|inc\.?|corp\.?|co\.?|company|gmbh|ag|s\.?a\.?r?\.?l?\.?|s\.?r\.?l\.?|b\.?v\.?|" \
          r"n\.?v\.?|oy|ab|as|a\.s\.?|aps|spa|s\.p\.a\.?|sp\. z o\.o\.|kft|pty|llc)"


def firma_sadelestir(ham, dil):
    """Hitapta/konuda kullanılacak firma adı. Türkçe carilerde mevcut kural; diğerlerinde sadece hukuki ekler atılır."""
    ham = re.sub(r"\s+", " ", str(ham or "")).strip()
    if not ham:
        return ""
    if dil == "tr":
        return clean_company_name(ham, "tr")
    ta = re.search(r"\bT/A\s+(.+)$", ham, re.I)                   # "X Ltd, T/A Y" → Y
    ad = ta.group(1) if ta else ham
    ad = re.sub(r"^\((uk|gb|ltd)\)\s*", "", ad, flags=re.I)
    for _ in range(2):
        ad = re.sub(rf"[\s,]+{_HUKUKI}\s*$", "", ad, flags=re.I).strip(" ,.-")
    if ad.isupper() and len(ad) > 4:
        ad = " ".join(w if len(w) <= 3 else w.title() for w in ad.split())
    return ad or ham


def _metin(v):
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return ""
    v = str(v).strip()
    return "" if v.lower() in ("nan", "none", "-") else v


def liste_temizle(df, kolon, ulke_varsayilan="", dil_varsayilan="en", kara=(), kendi_alanlar=()):
    """Excel satırlarını müşteri kayıtlarına çevirir: e-postaları ayıklar, tekrarları birleştirir.
    Döner: (temiz DataFrame, istatistik Counter)"""
    from .servis import adresleri_ayikla
    ist = Counter(satir=len(df))
    kayitlar, sira = {}, []
    kara = {k.lower() for k in kara}
    for _, r in df.iterrows():
        adresler, gecersiz = adresleri_ayikla(r.get(kolon.get("eposta")) if kolon.get("eposta") else "")
        kendi_say = sum(1 for a in adresler if a.split("@")[1].lower() in kendi_alanlar)
        adresler = [a.lower() for a in adresler if a.split("@")[1].lower() not in kendi_alanlar]
        if not adresler:
            if kendi_say:
                ist["kendi"] += 1
                continue
            ist["gecersiz" if gecersiz else "epostasiz"] += 1
            continue
        al = lambda alan: _metin(r.get(kolon[alan])) if kolon.get(alan) else ""
        eposta = adresler[0]
        if eposta in kayitlar:                                     # aynı adres tekrar: boş alanları tamamla
            ist["tekrar"] += 1
            k = kayitlar[eposta]
            for alan in ("firma_ham", "kisi", "telefon", "adres", "bolge", "sektor", "web", "sehir"):
                yeni = al({"firma_ham": "firma"}.get(alan, alan)) if alan != "firma_ham" else al("firma")
                if yeni and not k[alan]:
                    k[alan] = yeni
                elif yeni and alan in ("bolge", "sektor") and yeni not in k[alan]:
                    k[alan] = f"{k[alan]}, {yeni}"
            continue
        ulke = al("ulke") or ulke_varsayilan
        dil, dil_kaynak = dil_tespit(al("dil"), ulke, eposta, dil_varsayilan)
        firma_ham = al("firma")
        kisi = al("kisi") or epostadan_ad_soyad(eposta)
        web = al("web")
        if not web:
            from .servis import UCRETSIZ_DOMAINLER
            alan = eposta.split("@")[1]
            web = "" if alan in UCRETSIZ_DOMAINLER else alan
        kayitlar[eposta] = {
            "eposta": eposta, "firma_ham": firma_ham, "firma": firma_sadelestir(firma_ham, dil) or eposta.split("@")[1],
            "kisi": kisi, "ulke": ulke, "sehir": al("sehir"), "bolge": al("bolge"), "sektor": al("sektor"),
            "telefon": al("telefon"), "adres": al("adres"), "web": web, "dil": dil, "dil_kaynak": dil_kaynak,
            "cc": ";".join(adresler[1:]), "son_siparis": tarih_iso(al("son_siparis")),
            "son_urunler": json.dumps(urun_kalemleri(al("son_urun"))) if al("son_urun") else "[]",
            "kara_liste": eposta in kara,
        }
        sira.append(eposta)
    t = pd.DataFrame([kayitlar[e] for e in sira])
    ist["gecerli"] = len(t)
    ist["kara_liste"] = int(t["kara_liste"].sum()) if not t.empty else 0
    return t, ist


def liste_aktar(s, sahip_id, temiz, etiket, yonetici=False):
    """Temiz listeyi müşterilere yazar (yeni ekler / kendi müşterisini günceller / başkasınınkini atlar).
    Döner: (mail atılabilecek müşteri id'leri, rapor Counter)"""
    rapor = Counter()
    mevcut = {m.eposta: m for m in s.scalars(select(Musteri).where(Musteri.eposta.in_(temiz["eposta"].tolist())))}
    idler = []
    alanlar = ("firma_ham", "firma", "kisi", "ulke", "sehir", "bolge", "sektor", "telefon", "adres", "web", "dil",
               "dil_kaynak", "cc", "son_siparis", "son_urunler")
    for r in temiz.to_dict("records"):
        if r.get("kara_liste"):
            rapor["kara_liste"] += 1
            continue
        m = mevcut.get(r["eposta"])
        if m and m.sahip_id != sahip_id and not yonetici:
            rapor["baska_satisci"] += 1
            continue
        if m:
            for a in alanlar:
                v = r.get(a)
                if v not in (None, "", "[]") and not (a in ("son_siparis", "son_urunler") and getattr(m, a)
                                                       and getattr(m, a) not in ("", "[]")):
                    setattr(m, a, v)
            if m.durum in ("cikti", "gecersiz"):
                rapor["listeden_cikmis"] += 1
                continue
            rapor["guncellendi"] += 1
        else:
            m = Musteri(sahip_id=sahip_id, eposta=r["eposta"], etiket=etiket,
                        **{a: r.get(a) or ("[]" if a == "son_urunler" else "") for a in alanlar})
            s.add(m)
            s.flush()
            rapor["eklendi"] += 1
        m.kaynak_liste = etiket
        if etiket and etiket not in (m.etiket or ""):
            m.etiket = ", ".join(x for x in [m.etiket, etiket] if x)
        idler.append(m.id)
    kaydet_islem(s, sahip_id, "toplu_liste_aktar", f"{etiket}: {dict(rapor)}")
    s.commit()
    return idler, rapor


def ekleri_kaydet(kampanya_id, dosyalar, dil="genel"):
    """dosyalar: [(ad, bytes)] → kampanyanın ek klasörüne yazar. Döner: yol listesi"""
    import os
    from .config import EK_KLASORU
    klasor = os.path.join(EK_KLASORU, str(kampanya_id), dil)
    os.makedirs(klasor, exist_ok=True)
    yollar = []
    for ad, veri in dosyalar:
        yol = os.path.join(klasor, os.path.basename(ad))
        with open(yol, "wb") as f:
            f.write(veri)
        yollar.append(yol)
    return yollar


def kampanya_olustur(s, sahip_id, ad, amac, sablonlar, ayar, musteri_idler, baslat=True, ilerleme=None,
                     baslangic=None, ek_dosyalar=(), gorseller=(), gorsel_link=""):
    """Kampanyayı kurar, kişiselleştirilmiş taslakları üretir, istenirse gönderimi başlatır.
    sablonlar: {dil: {"konu","govde"}}. Döner: (kampanya, rapor, çeviri_hataları)"""
    from .servis import kampanyayi_baslat, taslaklari_olustur
    k = Kampanya(sahip_id=sahip_id, ad=ad, amac=amac, ozel_sablon=json.dumps(sablonlar, ensure_ascii=False),
                 ai_cumlesi=bool(ayar.get("ai_cumlesi")), takip_aktif=bool(ayar.get("takip_aktif", True)),
                 takip_gun=int(ayar.get("takip_gun", 5)), takip_sayisi=int(ayar.get("takip_sayisi", 1)),
                 bekleme_saniye=int(ayar.get("bekleme_saniye", 30)),
                 alici_saatine_gore=bool(ayar.get("alici_saatine_gore", True)),
                 saat_baslangic=int(ayar.get("saat_baslangic", 9)), saat_bitis=int(ayar.get("saat_bitis", 17)),
                 hafta_ici=bool(ayar.get("hafta_ici", True)), cc=ayar.get("cc", ""), bcc=ayar.get("bcc", ""))
    s.add(k)
    s.execute(update(Musteri).where(Musteri.id.in_(list(musteri_idler))).values(takip_gizli=False))
    s.commit()
    k.okundu_bilgisi = bool(ayar.get("okundu_bilgisi", True))
    if gorseller:                                     # mail içi görseller (taslaklar bunu bilerek hazırlanır)
        k.gorseller = json.dumps({"yollar": ekleri_kaydet(k.id, gorseller, "gorsel"), "link": gorsel_link.strip()})
    s.commit()
    if ek_dosyalar:                                   # ekler gönderim başlamadan kampanyaya bağlanır
        k.ekler = json.dumps({"genel": ekleri_kaydet(k.id, ek_dosyalar)})
        s.commit()
    rapor, ceviri_hata, ai_hata = taslaklari_olustur(s, k, musteri_idler, ayar.get("yedek_dil", "en"), ilerleme)
    if baslat and rapor.get("taslak"):
        kampanyayi_baslat(s, k, sahip_id, baslangic)   # baslangic (UTC) verilirse o zamana kadar kuyrukta bekler
    return k, rapor, ceviri_hata or ({"ai": ai_hata} if ai_hata else {})


def kampanya_sablonu(s, kampanya, dil, ai_cfg):
    """Kampanyanın o dildeki şablonu; yoksa yapay zekayla çevirip kampanyaya kaydeder, olmazsa İngilizce/Türkçe."""
    sab = json.loads(kampanya.ozel_sablon or "{}")
    sabit = sab.pop("_sabit", None)
    if sabit and sabit in sab:                       # "tüm alıcılara bu dilde gönder"
        return sabit, sab[sabit]
    if dil in sab:
        return dil, sab[dil]
    if dil in SABLONLAR.get(kampanya.amac or "yeni", {}):
        return dil, varsayilan_sablon(kampanya.amac or "yeni", dil)      # hazır metin varsa onu kullan
    kaynak = sab.get("en") or sab.get("tr") or next(iter(sab.values()), None)
    if kaynak and ai_cfg.get("anahtar"):
        yeni, hata = sablon_cevir(kaynak, dil, ai_cfg)
        if yeni:
            sab[dil] = yeni
            kampanya.ozel_sablon = json.dumps({**sab, **({"_sabit": sabit} if sabit else {})}, ensure_ascii=False)
            return dil, yeni
    yedek = "tr" if dil == "tr" and "tr" in sab else ("en" if "en" in sab else next(iter(sab), None))
    if yedek is None:
        return "en", varsayilan_sablon(kampanya.amac or "yeni", "en")
    return yedek, sab.get(yedek)


# ------------------------------------------------------------------
# 4) TAKİP TABLOSU
# ------------------------------------------------------------------
TAKIP_DURUMLARI = ["Gönderim bekliyor", "Mail gönderildi", "Mail okundu", "İletişime geçildi", "Yanıt alındı", "Teklif verildi", "Görüşme / numune",
                   "Sipariş alındı", "İlgilenmiyor", "Abonelikten çıktı", "Ulaşılamadı", "Geçersiz adres"]
ABONELIK_CIKIS = "Abonelikten çıktı"
OLUMLU = {"Yanıt alındı", "Teklif verildi", "Görüşme / numune", "Sipariş alındı"}
KAPANMIS = {"Sipariş alındı", "İlgilenmiyor", "Abonelikten çıktı", "Geçersiz adres"}
TAKIP_SONUC = {"Yanıt alındı": "olumlu", "Görüşme / numune": "olumlu", "Teklif verildi": "teklif",
               "Sipariş alındı": "siparis", "İlgilenmiyor": "olumsuz", "Abonelikten çıktı": "olumsuz",
               "Ulaşılamadı": "ulasilamadi"}
# Karttan girilen görüşmenin sonucu → Takip durumu
SONUC_TAKIP = {"olumlu": "İletişime geçildi", "notr": "İletişime geçildi", "teklif": "Teklif verildi",
               "siparis": "Sipariş alındı", "olumsuz": "İlgilenmiyor", "ulasilamadi": "Ulaşılamadı"}


def _yerel(an, tz_adi=None):
    """Veritabanındaki UTC zamanı Türkiye saatine çevirir (tablo gösterimi için)."""
    if an is None or pd.isna(an):
        return None
    from zoneinfo import ZoneInfo
    from .config import ZAMAN_DILIMI
    return pd.Timestamp(an).tz_localize("UTC").tz_convert(ZoneInfo(tz_adi or ZAMAN_DILIMI)).tz_localize(None).to_pydatetime()


def _okundu_durumu(durum, g):
    return "Mail okundu" if durum == "Mail gönderildi" and g["okundu"].notna().any() else durum


def _otomatik_durum(m, yanit_turu):
    if m.durum == "gecersiz" or yanit_turu == "geri_dondu":
        return "Geçersiz adres"
    if m.durum == "cikti" or yanit_turu == "cikmak_istiyor":
        return "İlgilenmiyor"
    if yanit_turu == "yanit" or m.durum in ("yanit_verdi", "firsat"):
        return "Yanıt alındı"
    return "Mail gönderildi"


def takip_tablosu(s, sahip_idler=None, tz_adi=None):
    """Mail atılan (ya da kuyrukta olan) her müşteri bir satır."""
    q = (select(Mesaj.musteri_id, Mesaj.durum, Mesaj.gonderilme, Mesaj.planlanan, Mesaj.adim, Kampanya.ad,
                Kampanya.amac, Kampanya.id, Mesaj.okundu)
         .join(Kampanya, Mesaj.kampanya_id == Kampanya.id).where(Mesaj.durum.in_(["gonderildi", "kuyrukta"])))
    if sahip_idler is not None:
        q = q.where(Mesaj.sahip_id.in_(sahip_idler))
    df = pd.DataFrame(s.execute(q).all(), columns=["mid", "durum", "gonderilme", "planlanan", "adim", "kampanya",
                                                  "amac", "kid", "okundu"])
    # Elle takibe eklenen (henüz mail atılmamış) firmalar da listede olsun
    eq = select(Musteri.id).where(Musteri.takip_durum != "", Musteri.takip_durum.isnot(None))
    if sahip_idler is not None:
        eq = eq.where(Musteri.sahip_id.in_(sahip_idler))
    elle = [i for (i,) in s.execute(eq) if i not in set(df["mid"])]
    if elle:
        df = pd.concat([df, pd.DataFrame([{"mid": i, "durum": "elle", "gonderilme": pd.NaT, "planlanan": None, "adim": 0,
                                           "kampanya": "—", "amac": "", "kid": 0, "okundu": None} for i in elle])], ignore_index=True)
    if df.empty:
        return pd.DataFrame()
    df["gonderilme"] = pd.to_datetime(df["gonderilme"])
    idler = df["mid"].unique().tolist()
    musteriler = {m.id: m for m in s.scalars(select(Musteri).where(Musteri.id.in_(idler))) if not m.takip_gizli}
    yanit = {}
    for mid, tur in s.execute(select(Yanit.musteri_id, Yanit.tur).where(Yanit.musteri_id.in_(idler)).order_by(Yanit.tarama)):
        if tur in ("yanit", "cikmak_istiyor", "geri_dondu"):
            yanit[mid] = "yanit" if yanit.get(mid) == "yanit" else tur
    satirlar = []
    for mid, g in df.groupby("mid"):
        m = musteriler.get(mid)
        if m is None:
            continue
        giden = g[g["durum"] == "gonderildi"].sort_values("gonderilme")
        son = g.sort_values("kid").iloc[-1]
        satirlar.append({
            "id": int(mid), "Firma": m.firma or m.firma_ham, "E-posta": m.eposta or "", "Telefon": m.telefon or "",
            "Bölge / ülke": ", ".join(x for x in (m.bolge, m.ulke) if x), "Kampanya": son["kampanya"],
            "Amaç": AMACLAR.get(son["amac"] or "", "—"),
            "İlk mail": _yerel(giden["gonderilme"].iloc[0], tz_adi) if not giden.empty else None,
            "Son mail": _yerel(giden["gonderilme"].iloc[-1], tz_adi) if not giden.empty else None,
            "Sıradaki gönderim": _yerel(g.loc[g["durum"] == "kuyrukta", "planlanan"].min(), tz_adi)
            if (g["durum"] == "kuyrukta").any() else None,
            "Mail": int(len(giden)), "Kuyrukta": int((g["durum"] == "kuyrukta").sum()),
            "Okundu": _yerel(pd.to_datetime(g["okundu"]).max(), tz_adi) if g["okundu"].notna().any() else None,
            "Durum": m.takip_durum or ("Gönderim bekliyor" if giden.empty and (g["durum"] == "kuyrukta").any()
                                       else _okundu_durumu(_otomatik_durum(m, yanit.get(mid)), g)),
            "Sonraki aksiyon": m.sonraki_aksiyon or "",
            "Aksiyon tarihi": date.fromisoformat(m.aksiyon_tarihi) if m.aksiyon_tarihi else None,
            "Not": m.notlar or "", "sahip_id": m.sahip_id,
        })
    return pd.DataFrame(satirlar)


def takip_kaydet(s, kullanici_id, degisiklikler):
    """degisiklikler: [{"id", "Durum", "Sonraki aksiyon", "Aksiyon tarihi", "Not"}] (sadece değişen alanlar da olur).
    Durum 'Mail gönderildi' dışına çıkınca bekleyen otomatik takip mailleri iptal edilir.
    Aksiyon tarihi verilince hatırlatma açılır/güncellenir. Döner: kaydedilen satır sayısı."""
    from .db import Gorusme
    n = 0
    for d in degisiklikler:
        m = s.get(Musteri, int(d["id"]))
        if m is None:
            continue
        eski = {"durum": m.takip_durum or "", "aksiyon": m.sonraki_aksiyon or "", "tarih": m.aksiyon_tarihi or "",
                "not": m.notlar or ""}
        if "Durum" in d and d["Durum"] and d["Durum"] != m.takip_durum:
            m.takip_durum = d["Durum"]
            m.son_temas = simdi()
            if d["Durum"] not in ("Mail gönderildi", "Gönderim bekliyor", "Mail okundu"):
                s.execute(update(Mesaj).where(Mesaj.musteri_id == m.id, Mesaj.durum.in_(["kuyrukta", "taslak"]),
                                              Mesaj.adim > 0)
                          .values(durum="iptal", hata=f"Takip durumu: {d['Durum']}"))
            if d["Durum"] == ABONELIK_CIKIS:          # bir daha hiç mail gitmesin: kuyruktaki her şey iptal + kara liste
                m.durum = "cikti"
                s.execute(update(Mesaj).where(Mesaj.musteri_id == m.id, Mesaj.durum.in_(["kuyrukta", "taslak"]))
                          .values(durum="iptal", hata="Abonelikten çıktı"))
                if m.eposta:
                    from .db import kara_listeye_ekle
                    kara_listeye_ekle(s, m.eposta, "Abonelikten çıktı (Takip)", kullanici_id)
            elif d["Durum"] == "İlgilenmiyor":
                m.durum = "cikti"
            elif d["Durum"] == "Geçersiz adres":
                m.durum = "gecersiz"
            elif d["Durum"] in OLUMLU and m.durum == "aktif":
                m.durum = "yanit_verdi"
        if "Sonraki aksiyon" in d:
            m.sonraki_aksiyon = (d["Sonraki aksiyon"] or "").strip()
        if "Not" in d:
            m.notlar = d["Not"] or ""
        if "Aksiyon tarihi" in d:
            t = d["Aksiyon tarihi"]
            t = t.isoformat() if hasattr(t, "isoformat") and not pd.isna(t) else ""
            m.aksiyon_tarihi = t[:10]
        _aksiyon_hatirlatmasi(s, m)
        m.takip_gizli = False
        # Müşteri kartının geçmişine işle (Takip ↔ Kart aynı veriyi gösterir)
        satirlar = []
        if (m.takip_durum or "") != eski["durum"]:
            satirlar.append(f"Durum: {eski['durum'] or 'Mail gönderildi'} → {m.takip_durum}")
        if (m.sonraki_aksiyon or "") != eski["aksiyon"] or (m.aksiyon_tarihi or "") != eski["tarih"]:
            if m.sonraki_aksiyon or m.aksiyon_tarihi:
                tarih = f" ({m.aksiyon_tarihi[8:10]}.{m.aksiyon_tarihi[5:7]}.{m.aksiyon_tarihi[:4]})" if m.aksiyon_tarihi else ""
                satirlar.append(f"Sonraki aksiyon: {m.sonraki_aksiyon or 'takip et'}{tarih}")
            else:
                satirlar.append("Sonraki aksiyon kaldırıldı")
        if (m.notlar or "") != eski["not"] and m.notlar:
            satirlar.append("Not güncellendi")
        if satirlar:
            sonuc = TAKIP_SONUC.get(m.takip_durum, "notr")
            s.add(Gorusme(musteri_id=m.id, sahip_id=m.sahip_id, tur="takip", konu=" · ".join(satirlar)[:300],
                          notlar=(m.notlar or "") if "Not güncellendi" in satirlar else "", sonuc=sonuc, tarih=simdi()))
        n += 1
    if n:
        kaydet_islem(s, kullanici_id, "takip_guncelle", f"{n} satır")
    s.commit()
    return n


def _aksiyon_hatirlatmasi(s, m):
    """Müşterinin 'sonraki aksiyon'u = tek açık hatırlatma (Pano ve sabah özet mailinde görünür)."""
    anahtar = f"aksiyon:{m.id}"
    h = s.scalar(select(Hatirlatma).where(Hatirlatma.anahtar == anahtar))
    if not m.aksiyon_tarihi or (m.takip_durum in KAPANMIS and not m.sonraki_aksiyon):
        if h and h.durum == "acik":
            h.durum = "iptal"
        return
    baslik = f"{m.firma or m.eposta}: {m.sonraki_aksiyon or 'takip et'}"
    if h is None:
        s.add(Hatirlatma(sahip_id=m.sahip_id, musteri_id=m.id, baslik=baslik[:300], vade=m.aksiyon_tarihi,
                         kaynak="takip", anahtar=anahtar, durum="acik"))
    else:
        h.baslik, h.vade, h.durum = baslik[:300], m.aksiyon_tarihi, "acik"


def aksiyonu_gelenler(s, sahip_idler=None, gun=0):
    """Aksiyon tarihi bugün (+gun) ya da geçmiş olan müşteriler."""
    from datetime import timedelta
    sinir = (date.today() + timedelta(days=gun)).isoformat()
    q = select(Musteri).where(Musteri.aksiyon_tarihi != "", Musteri.aksiyon_tarihi <= sinir)
    if sahip_idler is not None:
        q = q.where(Musteri.sahip_id.in_(sahip_idler))
    return s.scalars(q.order_by(Musteri.aksiyon_tarihi)).all()


def takip_ozeti(df):
    if df.empty:
        return {"toplam": 0, "iletisim": 0, "olumlu": 0, "siparis": 0, "okundu": 0}
    return {"toplam": len(df), "okundu": int(df["Okundu"].notna().sum()) if "Okundu" in df else 0,
            "iletisim": int((~df["Durum"].isin(["Mail gönderildi", "Gönderim bekliyor", "Mail okundu"])).sum()),
            "olumlu": int(df["Durum"].isin(OLUMLU).sum()), "siparis": int((df["Durum"] == "Sipariş alındı").sum())}


# ------------------------------------------------------------------
# 5) ELLE EKLE / KALICI SİL
# ------------------------------------------------------------------
def musteri_ekle(s, sahip_id, veri, takip_durum=""):
    """Tek firma ekler (e-posta isteğe bağlı). Aynı e-posta kendi listende varsa günceller/yeniden aktif eder.
    Döner: (musteri, mesaj) — eklenemezse musteri None."""
    from .db import KaraListe
    from .servis import adresleri_ayikla
    eposta = ((adresleri_ayikla(veri.get("eposta") or "")[0] or [""])[0]).lower() or None
    if not eposta and not (veri.get("firma") or "").strip():
        return None, "Firma adı ya da e-posta girin."
    m = s.scalar(select(Musteri).where(Musteri.eposta == eposta)) if eposta else None
    if m and m.sahip_id != sahip_id:
        return None, "Bu e-posta başka bir satışçının listesinde."
    yeni = m is None
    if yeni:
        m = Musteri(sahip_id=sahip_id, eposta=eposta, son_urunler="[]")
        s.add(m)
    ulke = (veri.get("ulke") or "").strip()
    dil, kaynak = dil_tespit(veri.get("dil") or "", ulke, eposta or "", "tr")
    for alan in ("kisi", "telefon", "web", "sehir", "bolge", "sektor", "notlar", "etiket"):
        if (veri.get(alan) or "").strip():
            setattr(m, alan, veri[alan].strip())
    if (veri.get("firma") or "").strip():
        m.firma_ham = veri["firma"].strip()
        m.firma = firma_sadelestir(m.firma_ham, dil)
    m.ulke = ulke or m.ulke
    if yeni or not m.dil_kaynak:
        m.dil, m.dil_kaynak = dil, kaynak
    if m.durum in ("cikti", "gecersiz"):
        m.durum = "aktif"
    if eposta:                                                  # elle eklenen adres kara listedeyse çıkar
        for k in s.scalars(select(KaraListe).where(KaraListe.eposta == eposta)):
            s.delete(k)
    if takip_durum:
        m.takip_durum, m.takip_gizli = takip_durum, False
    s.flush()
    kaydet_islem(s, sahip_id, "musteri_ekle" if yeni else "musteri_guncelle", m.eposta or m.firma)
    s.commit()
    return m, ("Firma eklendi." if yeni else "Firma zaten listenizdeydi; bilgileri güncellendi ve yeniden aktif edildi.")


def musterileri_sil(s, idler, kullanici_id, yonetici=False):
    """Müşteriyi tüm geçmişiyle (mailler, yanıtlar, görüşmeler, hatırlatmalar, siparişler) KALICI siler.
    Döner: silinen sayısı."""
    from sqlalchemy import delete
    from .db import Gorusme, Siparis
    izinli = [m.id for m in s.scalars(select(Musteri).where(Musteri.id.in_(list(idler))))
              if yonetici or m.sahip_id == kullanici_id]
    if not izinli:
        return 0
    for tablo in (Yanit, Gorusme, Hatirlatma, Siparis, Mesaj):
        s.execute(delete(tablo).where(tablo.musteri_id.in_(izinli)))
    s.execute(delete(Musteri).where(Musteri.id.in_(izinli)))
    kaydet_islem(s, kullanici_id, "musteri_kalici_sil", f"{len(izinli)} müşteri")
    s.commit()
    return len(izinli)
