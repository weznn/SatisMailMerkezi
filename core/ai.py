"""Yapay zeka: firmaya özel cümle (mailin dilinde) ve hazır olmayan dillerin şablon çevirisi.
Sağlayıcı (Gemini / Claude), anahtar ve model Yönetim > Ayarlar'dan gelir."""
import hashlib
import json
import re
import time
from datetime import datetime

import requests
from bs4 import BeautifulSoup

from .dil import DIL_ADLARI, DIL_PAKETLERI, PAKET_ALANLARI
from .kisi import URUN_GRUPLARI

try:
    from google import genai      # pip install google-genai
    GENAI_AVAILABLE = True
except ImportError:
    GENAI_AVAILABLE = False
try:
    import anthropic              # pip install anthropic
    ANTHROPIC_AVAILABLE = True
except ImportError:
    ANTHROPIC_AVAILABLE = False

_SITE_ONBELLEK = {}


def scrape_website_text(url):
    """Firmanın sitesinden ilk 2000 karakter. Aynı site 6 saat içinde tekrar okunmaz."""
    if not isinstance(url, str) or not url.strip():
        return ""
    url = url.strip()
    if not url.startswith("http"):
        url = "http://" + url
    kayit = _SITE_ONBELLEK.get(url)
    if kayit and time.time() - kayit[0] < 6 * 3600:
        return kayit[1]
    try:
        r = requests.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=6)
        soup = BeautifulSoup(r.text, "html.parser")
        for s in soup(["script", "style", "noscript"]):
            s.extract()
        metin = soup.get_text(separator=" ", strip=True)[:2000]
    except Exception:
        metin = ""
    _SITE_ONBELLEK[url] = (time.time(), metin)
    return metin


VARSAYILAN_TANITIM = ("Gökerplast, 1988'den beri plastik ve metal güvenlik mühürleri üreten bir firmadır: kayış, kablo, "
                      "konteyner, sayaç ve varil mühürleri, asma kilit mühürler ve güvenlik etiketleri. Mühürlere firmaya "
                      "özel logo baskısı ve seri numaralandırma yapılabilir. Lojistik, gıda, ilaç, enerji, perakende, banka, "
                      "laboratuvar, konteyner taşımacılığı gibi 16 sektöre hizmet verir.")


# ------------------------------------------------------------------
# 🤖 YAPAY ZEKA (firma cümlesi + dil paketi çevirisi)
# ------------------------------------------------------------------
def ai_cagir(prompt, ai_provider, api_key, model_adi, max_tokens=300, temperature=0.7):
    """Döner: (metin, hata)"""
    if not api_key:
        return "", "API anahtarı eksik"
    if ai_provider.startswith("Gemini") and not GENAI_AVAILABLE:
        return "", "google-genai paketi kurulu değil (python -m pip install google-genai)"
    if ai_provider.startswith("Claude") and not ANTHROPIC_AVAILABLE:
        return "", "anthropic paketi kurulu değil (python -m pip install anthropic)"
    try:
        if ai_provider.startswith("Gemini"):
            client = genai.Client(api_key=api_key)
            response = client.models.generate_content(model=model_adi, contents=prompt)
            return (response.text or "").strip(), ""
        client = anthropic.Anthropic(api_key=api_key)
        message = client.messages.create(model=model_adi, max_tokens=max_tokens, temperature=temperature,
                                         messages=[{"role": "user", "content": prompt}])
        return message.content[0].text.strip(), ""
    except Exception as e:
        return "", str(e)


def generate_ai_intro(company_name, website_content, urun_metni_, son_tarih, tanitim, dil, ai_provider, api_key, model_adi):
    """Firmanın sitesine bakıp sektörüne özel TEK sıcak cümleyi MAİLİN DİLİNDE yazar. (metin, hata) döner;
    hata olursa metin boş olur → hata mesajı ASLA müşteriye giden maile girmez."""
    tr_ad, en_ad, yerel_ad = DIL_ADLARI.get(dil, ("", "English", "English"))[:3]
    prompt = f"""Sen Gökerplast'ın satış temsilcisisin ve eski bir müşterine sıcak, samimi ama profesyonel bir e-posta yazıyorsun.

BİZ: {tanitim}

MÜŞTERİ: {company_name or "bilinmiyor"}
Son siparişi: {son_tarih or "bilinmiyor"} — {urun_metni_ or "bilinmiyor"}
Müşterinin web sitesinden alınan metin: {website_content[:1800] if website_content else "yok"}

GÖREV: Mailin ortasına girecek TEK bir cümle yaz. Bu cümle, müşterinin ne iş yaptığına (web sitesinden anladığın kadarıyla)
değinsin ve güvenlik mühürlerinin onların işinde nasıl bir fayda sağladığını (ör. sevkiyat güvenliği, izlenebilirlik,
müdahale tespiti, sayaç/ekipman güvenliği) doğal ve içten bir dille bağlasın.

DİL: Cümleyi {en_ad} ({yerel_ad}) dilinde yaz. O dilin ana dili konuşucusu gibi, o ülkenin resmi iş yazışması üslubuyla yaz
(ör. Almanca'da "Sie", Fransızca'da "vous", Rusça'da "Вы", Türkçe'de "siz"). Çeviri kokan kalıplardan kaçın.

KURALLAR:
- Sadece 1 cümle, 15-28 kelime. Selamlama, kapanış, imza, tırnak işareti YOK. Açıklama ekleme, sadece cümleyi döndür.
- Siparişin tarihini ve adedini TEKRAR ETME (mailde zaten var).
- Web sitesinde olmayan bir bilgiyi UYDURMA. Emin değilsen sektörü genel ifade et.
- Fiyat, indirim, termin sözü VERME. Abartılı reklam dili kullanma ("lider", "en iyi" vb. yok)."""
    metin, hata = ai_cagir(prompt, ai_provider, api_key, model_adi, max_tokens=200)
    return metin.strip().strip('"«»„“”').replace('\n', ' '), hata


ZORUNLU_YER_TUTUCULAR = {"giris_urunlu": {"son_tarih", "son_urun"}, "tarih_kalip": {"g", "ay", "y"}, "adet": {"n"},
                         "grup": {"grup"}, "iki_kalip": {"a", "b"}, "diger": {"a", "b"}}
IZINLI_YER_TUTUCULAR = {"firma", "hitap", "kisi", "son_tarih", "son_urun", "urun_grubu", "ad", "soyad", "tam",
                        "g", "ay", "y", "n", "grup", "a", "b"}


def paket_cevir(hedef, kaynak_paket, ai_provider, api_key, model_adi):
    """Türkçe şablonu (İngilizce örnekle birlikte) hedef dile, o dilin iş yazışması kurallarına göre çevirir.
    Döner: (paket, hata)"""
    tr_ad, en_ad, yerel_ad = DIL_ADLARI.get(hedef, (hedef, hedef, hedef))[:3]
    kaynak = {a: kaynak_paket.get(a, "") for a in PAKET_ALANLARI}
    kaynak["urun_gruplari"] = "\n".join(f"{ad}={ad}" for _, ad in URUN_GRUPLARI)
    ornek = {a: DIL_PAKETLERI["en"].get(a, "") for a in PAKET_ALANLARI}
    prompt = f"""You are a senior B2B localization specialist. Localize this Turkish sales e-mail template pack of Gökerplast
(a Turkish manufacturer of plastic and metal security seals) into {en_ad} ({yerel_ad}).
Write as a native speaker writing a polite business e-mail in that country — natural, not a literal translation.

Return ONLY one JSON object with exactly the same keys as the source. No markdown, no comments.

RULES
- Keep every placeholder in curly braces EXACTLY as-is: {{firma}} {{son_tarih}} {{son_urun}} {{urun_grubu}} {{hitap}} {{kisi}}
  {{ad}} {{soyad}} {{tam}} {{g}} {{ay}} {{y}} {{n}} {{grup}} {{a}} {{b}}. Never translate text inside braces.
- Use the formal business register (e.g. Sie / vous / Вы / Lei) and the greeting and closing conventions of that culture.
- Greeting keys are full greeting lines including punctuation:
  selam_erkek / selam_kadin: formal greeting to a man / woman; may use {{soyad}} (surname) and/or {{ad}} (first name);
  selam_notr: gender-neutral greeting with the full name {{tam}};
  selam_ilk_ad: greeting with the first name {{ad}} only — return "" if that is too informal for business in this culture;
  selam_ekip: greeting to the team of company {{firma}}; selam_genel: greeting without any name ("Dear Sir or Madam").
- If the culture writes the sentence after the greeting in lowercase (as in German), start giris_urunlu / giris_urunsuz accordingly.
- giris_urunlu must contain {{son_tarih}} and {{son_urun}}; put {{son_urun}} after a colon so no grammatical case agreement is needed.
- kapanis: closing sentence + the standard sign-off line of that language (the signature follows it).
- takip_1 / takip_2: short, polite follow-up paragraphs sent after the greeting when there was no reply (takip_2 is the last, gentle one).
- aylar: the 12 month names, comma-separated, in the grammatical form used inside a full date (e.g. genitive in Slavic languages).
- tarih_kalip: full date pattern using {{g}} {{ay}} {{y}}. binlik: thousands separator character.
- adet: quantity pattern with {{n}} (e.g. "{{n}} pcs"); grup: product-group pattern with {{grup}}, preferably "({{grup}})".
- iki_kalip: "{{a}} and {{b}}"; diger: "{{a}}, {{b}} and other items".
- urun_gruplari: one line per group "turkish name=translation"; keep the Turkish left side, translate the right side as a plural noun phrase.
- cikis_kelimesi: one short UPPERCASE word or phrase in the target language that recipients reply with to unsubscribe;
  ret_metni must contain exactly that word.
- imza_unvan: translate it if not empty, else "".
- Product codes (GP413 …) and the brand name Gökerplast stay unchanged.

English version for reference (same meaning, already localized):
{json.dumps(ornek, ensure_ascii=False)}

SOURCE (Turkish):
{json.dumps(kaynak, ensure_ascii=False)}"""
    metin, hata = ai_cagir(prompt, ai_provider, api_key, model_adi, max_tokens=4000, temperature=0.3)
    if hata:
        return None, hata
    try:
        paket = json.loads(metin[metin.index("{"): metin.rindex("}") + 1])
    except Exception:
        return None, "Yapay zekanın cevabı JSON olarak okunamadı."
    paket = {a: str(paket.get(a, "") or "") for a in PAKET_ALANLARI}
    for alan, gerekli in ZORUNLU_YER_TUTUCULAR.items():
        if not gerekli <= set(re.findall(r"\{(\w+)\}", paket[alan])):
            return None, f"Çeviride '{alan}' alanındaki yer tutucular bozulmuş."
    for alan, deger in paket.items():
        if set(re.findall(r"\{(\w+)\}", deger)) - IZINLI_YER_TUTUCULAR:
            return None, f"Çeviride '{alan}' alanında bilinmeyen yer tutucu var."
    if len([a for a in paket["aylar"].split(",") if a.strip()]) != 12:
        return None, "Çeviride ay adları 12 tane değil."
    if not paket["selam_genel"].strip():
        paket["selam_genel"] = DIL_PAKETLERI["en"]["selam_genel"]
    paket["_kaynak"] = hashlib.md5(json.dumps(kaynak, ensure_ascii=False).encode()).hexdigest()[:10]
    paket["_tarih"] = datetime.now().isoformat(timespec="seconds")
    return paket, ""


