"""Gelen kutusu taraması: kampanya maillerine gelen yanıt / otomatik yanıt / geri dönen (bounce) / listeden çıkma
taleplerini bulur ve sınıflandırır. 13 dilde çıkış ve otomatik yanıt ifadelerini tanır. Mailleri okundu YAPMAZ."""
import hashlib
import imaplib
import re
import email as email_lib
from datetime import date, datetime, timedelta, timezone

from bs4 import BeautifulSoup
from email.header import decode_header, make_header
from email.utils import parseaddr, parsedate_to_datetime

from .dil import normalize_metin

AYLAR = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
MSGID_RE = re.compile(r"<([^<>\s]+@[^<>\s]+)>")


def _kelime_re(ifadeler):
    parcalar = sorted({re.escape(normalize_metin(i)) for i in ifadeler if str(i).strip()}, key=len, reverse=True)
    return re.compile(r"(?<!\w)(" + "|".join(parcalar) + r")(?!\w)")


# Mail gövdesinde (kısa yanıtta) geçerse "listeden çıkmak istiyor" sayılır
CIKIS_IFADELERI = [
    "çıkar", "çıkart", "çıkarın", "çıkartın", "çıkarır mısınız", "listeden çıkarın", "listeden çıkar", "abonelikten çık",
    "mail göndermeyin", "göndermeyiniz", "çıxar", "çıxarın",
    "unsubscribe", "remove me", "take me off", "stop sending", "opt out",
    "abmelden", "austragen", "abbestellen", "keine e-mails mehr", "désinscrire", "désabonner", "désinscription",
    "ne plus recevoir", "darse de baja", "darme de baja", "dar de baja", "cancelar suscripción", "no deseo recibir",
    "cancellami", "cancellatemi", "disiscrivi", "disiscrivimi", "cancelar subscrição", "cancelar inscrição", "descadastrar",
    "não quero receber", "afmelden", "uitschrijven", "wypisz", "wypiszcie", "dezabonare", "dezabonați", "отписаться",
    "отпишите", "не присылайте", "удалите из рассылки", "відписатися", "не надсилайте", "إلغاء الاشتراك", "الغاء الاشتراك",
]
# Bunlar günlük dilde de geçebilir → sadece çok kısa yanıtlarda (≤ 60 karakter) veya konuda sayılır
CIKIS_KISA = ["baja", "stop", "remove", "cancel", "désabonnement"]

OTOMATIK_IFADELER = [
    "otomatik yanıt", "otomatik cevap", "ofis dışında", "izindeyim", "automatic reply", "auto reply", "autoreply",
    "auto-reply", "out of office", "out of the office", "autoresponder", "abwesenheit", "automatische antwort",
    "abwesenheitsnotiz", "réponse automatique", "absence du bureau", "absent du bureau", "respuesta automática",
    "fuera de la oficina", "risposta automatica", "fuori ufficio", "resposta automática", "ausente do escritório",
    "automatisch antwoord", "afwezig", "odpowiedź automatyczna", "nieobecność", "răspuns automat", "autoreply",
    "автоответ", "автоматический ответ", "вне офиса", "автовідповідь", "رد تلقائي", "خارج المكتب", "avtomatik cavab",
]

ALINTI_ETIKETLERI = ["from", "kimden", "gönderen", "sent", "gönderildi", "von", "gesendet", "de", "envoyé", "enviado", "da",
                     "inviato", "van", "verzonden", "od", "wysłano", "от", "отправлено", "від", "надіслано", "من", "kimdən"]
ALINTI_BASLIK = ["original message", "orijinal ileti", "özgün ileti", "asıl ileti", "ursprüngliche nachricht",
                 "message d'origine", "mensaje original", "messaggio originale", "mensagem original", "oorspronkelijk bericht",
                 "wiadomość oryginalna", "mesaj original", "исходное сообщение", "пересылаемое сообщение", "вихідне повідомлення",
                 "الرسالة الأصلية"]
ALINTI_YAZDI = ["wrote", "schrieb", "a écrit", "escribió", "ha scritto", "escreveu", "schreef", "napisał", "napisała", "a scris",
                "пишет", "написал", "написала", "пише", "написав", "написала", "كتب", "yazdı", "yazdi"]
ALINTI_BASLANGIC_RE = re.compile(
    r"^(-{2,}\s*(" + "|".join(re.escape(normalize_metin(x)) for x in ALINTI_BASLIK) + r")"
    r"|(" + "|".join(re.escape(normalize_metin(x)) for x in ALINTI_ETIKETLERI) + r")\s*:"
    r"|.{0,200}(" + "|".join(re.escape(normalize_metin(x)) for x in ALINTI_YAZDI) + r")(\s.{0,150})?\s*:\s*$"
    r"|.+tarihinde.+yazdi:?$)")
OTOMATIK_KONU_RE = _kelime_re(OTOMATIK_IFADELER)


def cikis_desenleri(ek_kelimeler=()):
    """Sabit liste + dil paketlerindeki çıkış kelimeleri (yapay zekayla çevrilenler ve yöneticinin yazdıkları dahil)."""
    kisa = {normalize_metin(k) for k in CIKIS_KISA}
    kelimeler = list(CIKIS_IFADELERI) + [k for k in ek_kelimeler if k.strip() and normalize_metin(k) not in kisa]
    return _kelime_re(kelimeler), _kelime_re(CIKIS_KISA)


def imap_tarih(d):
    return f"{d.day:02d}-{AYLAR[d.month - 1]}-{d.year}"


def header_coz(deger):
    try:
        return str(make_header(decode_header(deger or "")))
    except Exception:
        return str(deger or "")


def govde_metni(msg):
    duz, htm = None, None
    for part in msg.walk():
        if part.is_multipart() or part.get_content_disposition() == "attachment":
            continue
        ct = part.get_content_type()
        if ct not in ("text/plain", "text/html"):
            continue
        payload = part.get_payload(decode=True) or b""
        try:
            txt = payload.decode(part.get_content_charset() or "utf-8", errors="replace")
        except LookupError:
            txt = payload.decode("utf-8", errors="replace")
        if ct == "text/plain" and duz is None:
            duz = txt
        elif ct == "text/html" and htm is None:
            htm = txt
    if duz:
        return duz
    if htm:
        return BeautifulSoup(htm, "html.parser").get_text("\n")
    return ""


def alintisiz_govde(metin):
    """Yanıtın altındaki bizim orijinal mailimizi (alıntıyı) keser — yoksa ret metnindeki 'ÇIKAR / UNSUBSCRIBE'
    yüzünden herkes çıkmak istiyor görünür. Türkçe, İngilizce, Almanca, Fransızca, Rusça… alıntı başlıklarını tanır."""
    satirlar = []
    for s in metin.splitlines():
        ss = s.strip()
        if ss.startswith(">"):
            continue
        if ALINTI_BASLANGIC_RE.search(normalize_metin(ss)):
            break
        satirlar.append(s)
    return "\n".join(satirlar).strip()


def otomatik_yanit_mi(msg, konu):
    auto = (msg.get("Auto-Submitted", "") or "").strip().lower()
    if auto and auto != "no":
        return True
    if msg.get("X-Autoreply") or msg.get("X-Autorespond"):
        return True
    if (msg.get("Precedence", "") or "").lower() in ("auto_reply",):
        return True
    return bool(OTOMATIK_KONU_RE.search(normalize_metin(konu)))


def cikmak_istiyor_mu(konu, govde, desenler=None):
    guclu, kisa = desenler or cikis_desenleri()
    k, g = normalize_metin(konu), normalize_metin(govde)
    if guclu.search(k) or kisa.search(k):
        return True
    if len(g) <= 400 and guclu.search(g):
        return True
    return len(g.strip()) <= 60 and bool(kisa.search(g))


def ilk_tuple(fetch_sonucu):
    return next((p[1] for p in fetch_sonucu if isinstance(p, tuple)), b"")




OKUNDU_KONU_RE = re.compile(r"(?i)^\s*(read|okundu|gelesen|lu|le[ií]do|letto|gelezen|przeczytan[ao]|citit|lido|"
                            r"прочитано|прочитане|تمت القراءة|read receipt|okundu bilgisi)\s*[:：]")
OKUNMADI_KONU_RE = re.compile(r"(?i)^\s*(not read|okunmadı|ungelesen|non lu|no leído|non letto)\s*[:：]")


def okundu_bildirimi_mi(h):
    """Alıcının mail programının gönderdiği 'okundu' bilgisi (MDN) mi?"""
    ct = str(h.get("Content-Type", "") or "").lower()
    konu = header_coz(h.get("Subject", "") or "")
    if OKUNMADI_KONU_RE.search(konu):
        return False
    return "disposition-notification" in ct or bool(OKUNDU_KONU_RE.search(konu))


def aday_mi(h, kullanici, msgid_map, adres_map):
    """h: mail başlıkları (email.message.Message). Kampanyamızla ilgili olabilir mi?"""
    kimden = parseaddr(str(h.get("From", "") or ""))[1].lower()
    if not kimden or kimden == kullanici.lower():
        return None
    refs = MSGID_RE.findall(f"{h.get('In-Reply-To', '') or ''} {h.get('References', '') or ''}")
    eslesen = next((msgid_map[r.lower()] for r in refs if r.lower() in msgid_map), None)
    eslesme = "message_id" if eslesen else ""
    if not eslesen:                       # takip kodu: zincirdeki herhangi bir Message-ID'de gp-KOD- varsa
        for r in refs + [str(h.get("X-Entity-Ref-ID", "") or "")]:
            kod = re.search(r"gp-([a-z0-9]{8})-", r.lower()) or re.fullmatch(r"([a-z0-9]{8})", r.lower().strip())
            if kod and "ref:" + kod.group(1) in msgid_map:
                eslesen, eslesme = msgid_map["ref:" + kod.group(1)], "takip kodu"
                break
    if not eslesen and kimden in adres_map:
        eslesen, eslesme = (kimden, adres_map[kimden]), "adres"
    if not eslesen and "@" in kimden:
        # info@firma.com'a gönderdik, yanıt ahmet@firma.com'dan geldi → firmanın alan adından eşleştir
        alan = "@" + kimden.split("@", 1)[1]
        if alan in adres_map:
            eslesen, eslesme = adres_map[alan], "alan adı"
    bounce_aday = ("mailer-daemon" in kimden or "postmaster" in kimden or "microsoftexchange" in kimden
                   or "multipart/report" in str(h.get("Content-Type", "") or "").lower()
                   or bool(re.search(r"(?i)(undeliverable|delivery status notification|teslim edilemedi|"
                                     r"mail delivery failed|returned mail|iletilemedi)", header_coz(h.get("Subject", "") or ""))))
    if okundu_bildirimi_mi(h):
        bounce_aday = "okundu"                # rapor biçimi bounce'a benzer; ayrı ele alınır
    if eslesen or bounce_aday:
        return kimden, eslesen, eslesme, bounce_aday
    return None


def mesaji_isle(raw, gelen_id, kimden, eslesen, eslesme, bounce_aday, kullanici, msgid_map, adres_map, kara_adaylari,
                 desenler=None):
    msg = email_lib.message_from_bytes(raw)
    konu = header_coz(msg.get("Subject", ""))
    try:
        alindi = parsedate_to_datetime(msg.get("Date")).isoformat(timespec="seconds")
    except Exception:
        alindi = ""

    if bounce_aday == "okundu":
        raw_txt = raw.decode("utf-8", errors="ignore")
        if not eslesen:                           # Original-Message-ID / alıntılanan kimliklerden bul
            for mid in MSGID_RE.findall(raw_txt):
                kod = re.search(r"gp-([a-z0-9]{8})-", mid.lower())
                if mid.lower() in msgid_map:
                    eslesen, eslesme = msgid_map[mid.lower()], "okundu_message_id"
                    break
                if kod and "ref:" + kod.group(1) in msgid_map:
                    eslesen, eslesme = msgid_map["ref:" + kod.group(1)], "okundu_takip_kodu"
                    break
        if not eslesen:
            return None
        tur, ozet = "okundu", "Alıcı maili okudu (okundu bilgisi)."
    elif bounce_aday:
        raw_txt = raw.decode("utf-8", errors="ignore")
        if not eslesen:
            for mid in MSGID_RE.findall(raw_txt):
                if mid.lower() in msgid_map:
                    eslesen, eslesme = msgid_map[mid.lower()], "bounce_message_id"
                    break
        fr = re.search(r"Final-Recipient:\s*rfc822;\s*<?([^\s>]+)", raw_txt, re.I)
        basarisiz_adres = fr.group(1).lower() if fr else (eslesen[0] if eslesen else "")
        if not eslesen and basarisiz_adres in adres_map:
            eslesen, eslesme = (basarisiz_adres, adres_map[basarisiz_adres]), "final_recipient"
        if not eslesen:
            # Outlook'un Türkçe/İngilizce "teslim edilemedi" raporlarında adres sadece metinde geçer
            for adres in re.findall(r"[\w.+-]+@[\w-]+\.[\w.-]+", raw_txt):
                adres = adres.lower().strip(".")
                if adres in adres_map and not isinstance(adres_map[adres], tuple):
                    eslesen, eslesme, basarisiz_adres = (adres, adres_map[adres]), "rapor metni", adres
                    break
        if not eslesen:
            return None
        status = re.search(r"Status:\s*([245]\.\d{1,3}\.\d{1,3})", raw_txt) or \
            re.search(r"\b([45]\.\d{1,2}\.\d{1,3})\b", raw_txt)
        kalici = bool(status and status.group(1).startswith("5"))
        tur = "geri_dondu"
        ozet = (f"{'KALICI' if kalici else 'Geçici/bilinmiyor'} hata · "
                f"Status {status.group(1) if status else '?'} · Başarısız adres: {basarisiz_adres or '?'}")
        if kalici and basarisiz_adres:
            kara_adaylari.append((basarisiz_adres, "kalıcı geri dönüş (bounce)"))
    else:
        govde = alintisiz_govde(govde_metni(msg))
        if otomatik_yanit_mi(msg, konu):
            tur = "otomatik_yanit"
        elif cikmak_istiyor_mu(konu, govde, desenler):
            tur = "cikmak_istiyor"
            kara_adaylari.append((eslesen[0], "listeden çıkma talebi"))
            if kimden != eslesen[0]:
                kara_adaylari.append((kimden, "listeden çıkma talebi"))
        else:
            tur = "yanit"
        ozet = re.sub(r"\s+", " ", govde)[:300]

    return {
        "alindi": alindi, "tarandi": datetime.now().isoformat(timespec="seconds"),
        "gonderen_hesap": kullanici, "kimden": kimden, "alici": eslesen[0], "firma": eslesen[1],
        "tur": tur, "konu": konu, "ozet": ozet, "eslesme": eslesme, "gelen_id": gelen_id,
    }


def imap_tara(host, port, kullanici, sifre, klasorler, gun_sayisi, msgid_map, adres_map, mevcut_ids, kara_adaylari,
               uyarilar, desenler):
    yeni = []
    M = imaplib.IMAP4_SSL(host, int(port), timeout=30)
    try:
        M.login(kullanici, sifre)
        for klasor in klasorler:
            typ, _ = M.select(f'"{klasor}"', readonly=True)
            if typ != "OK":
                uyarilar.append(f"'{klasor}' klasörü açılamadı.")
                continue
            typ, data = M.search(None, "SINCE", imap_tarih(date.today() - timedelta(days=int(gun_sayisi))))
            ids = data[0].split() if data and data[0] else []
            adaylar = []
            for i in range(0, len(ids), 200):
                parti = b",".join(ids[i:i + 200]).decode()
                typ, hd = M.fetch(parti, "(BODY.PEEK[HEADER.FIELDS (FROM MESSAGE-ID IN-REPLY-TO REFERENCES CONTENT-TYPE)])")
                for p in hd:
                    if not isinstance(p, tuple):
                        continue
                    h = email_lib.message_from_bytes(p[1])
                    gelen_id = (h.get("Message-ID") or "").strip().strip("<>").lower() or hashlib.md5(p[1]).hexdigest()
                    if gelen_id in mevcut_ids:
                        continue
                    aday = aday_mi(h, kullanici, msgid_map, adres_map)
                    if aday:
                        adaylar.append((p[0].split()[0].decode(), gelen_id) + aday)
            for num, gelen_id, kimden, eslesen, eslesme, bounce_aday in adaylar:
                typ, fd = M.fetch(num, "(BODY.PEEK[])")
                kayit = mesaji_isle(ilk_tuple(fd), gelen_id, kimden, eslesen, eslesme, bounce_aday,
                                     kullanici, msgid_map, adres_map, kara_adaylari, desenler)
                if kayit:
                    yeni.append(kayit)
                    mevcut_ids.add(gelen_id)
    finally:
        try:
            M.logout()
        except Exception:
            pass
    return yeni


GRAPH_KLASOR = {"inbox": "inbox", "gelen kutusu": "inbox", "junk email": "junkemail", "junkemail": "junkemail",
                "junk": "junkemail", "önemsiz e-posta": "junkemail", "spam": "junkemail"}


def graph_tara(graph, kullanici, klasorler, gun_sayisi, msgid_map, adres_map, mevcut_ids, kara_adaylari, uyarilar, desenler):
    from email.message import Message
    yeni = []
    baslangic = (datetime.now(timezone.utc) - timedelta(days=int(gun_sayisi))).strftime("%Y-%m-%dT%H:%M:%SZ")
    for klasor in klasorler:
        kid = GRAPH_KLASOR.get(klasor.strip().lower(), klasor.strip())
        url = f"/users/{kullanici}/mailFolders/{kid}/messages"
        params = {"$filter": f"receivedDateTime ge {baslangic}", "$top": "100",
                  "$select": "id,from,internetMessageId,internetMessageHeaders,receivedDateTime"}
        while url:
            r = graph.istek("GET", url, params=params)
            if r.status_code != 200:
                uyarilar.append(f"'{klasor}' okunamadı ({r.status_code}): {r.text[:200]}")
                break
            j = r.json()
            for m in j.get("value", []):
                gelen_id = (m.get("internetMessageId") or "").strip().strip("<>").lower() or m["id"]
                if gelen_id in mevcut_ids:
                    continue
                h = Message()
                for hd in (m.get("internetMessageHeaders") or []):
                    h[hd["name"]] = hd["value"]
                if not h.get("From"):
                    ea = (m.get("from") or {}).get("emailAddress", {})
                    h["From"] = ea.get("address", "")
                aday = aday_mi(h, kullanici, msgid_map, adres_map)
                if not aday:
                    continue
                mr = graph.istek("GET", f"/users/{kullanici}/messages/{m['id']}/$value")   # tam MIME
                if mr.status_code != 200:
                    continue
                kayit = mesaji_isle(mr.content, gelen_id, *aday, kullanici, msgid_map, adres_map, kara_adaylari, desenler)
                if kayit:
                    yeni.append(kayit)
                    mevcut_ids.add(gelen_id)
            url, params = j.get("@odata.nextLink"), None
    return yeni




def ham_isle(hamlar, kullanici, msgid_map, adres_map, mevcut_ids, kara_adaylari, desenler):
    """Outlook masaüstü / Outlook web'den gelen ham MIME listesini aynı motorla işler."""
    yeni = []
    for raw in hamlar:
        try:
            h = email_lib.message_from_bytes(raw)
        except Exception:
            continue
        gelen_id = (h.get("Message-ID") or "").strip().strip("<>").lower() or hashlib.md5(raw[:4000]).hexdigest()
        if gelen_id in mevcut_ids:
            continue
        aday = aday_mi(h, kullanici, msgid_map, adres_map)
        if not aday:
            continue
        kayit = mesaji_isle(raw, gelen_id, *aday, kullanici, msgid_map, adres_map, kara_adaylari, desenler)
        if kayit:
            yeni.append(kayit)
            mevcut_ids.add(gelen_id)
    return yeni
