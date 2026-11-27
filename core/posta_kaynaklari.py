"""IMAP'sız gelen kutusu okuma ("yapay IMAP"). İki yol:

1) OUTLOOK MASAÜSTÜ (Windows): Bilgisayarda açık olan Outlook programının gelen kutusu COM ile okunur.
   IT izni / şifre gerekmez; Outlook açık ve hesap bağlı olması yeterli. (pip install pywin32)

2) OUTLOOK WEB: Microsoft Edge ile ayrı bir oturum profili açılır, kullanıcı BİR KEZ kendisi giriş yapar
   (şifre/doğrulama uygulamaya verilmez). Sonra aynı oturumla arka planda gelen kutusu okunur.
   (pip install playwright — Edge Windows'ta zaten kurulu olduğu için ayrıca tarayıcı indirilmez)

Her iki yol da mesajları ham MIME (e-posta) olarak döndürür; sınıflandırma (yanıt / otomatik yanıt / bounce /
listeden çık) ve eşleştirme (Message-ID, adres, ALAN ADI) mevcut gelen kutusu motoruyla aynıdır.

Arayüz ve arka plan servisi bu modülü ayrı bir süreçte çalıştırır (python -m core.posta_kaynaklari ...),
böylece tarayıcı/COM sorunları uygulamayı kilitlemez.
"""
import argparse
import base64
import json
import os
import subprocess
import sys
from datetime import datetime, timedelta
from email.message import EmailMessage
from email.utils import format_datetime

PROJE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PR_HEADERS = "http://schemas.microsoft.com/mapi/proptag/0x007D001E"
KOPYALANACAK = ("Message-ID", "In-Reply-To", "References", "Auto-Submitted", "X-Autoreply", "X-Autorespond",
                "Precedence", "Content-Language")


# ------------------------------------------------------------------
# 1) OUTLOOK MASAÜSTÜ (COM)
# ------------------------------------------------------------------
def _gonderen(item):
    try:
        if getattr(item, "SenderEmailType", "") == "EX":
            u = item.Sender.GetExchangeUser()
            if u:
                return u.PrimarySmtpAddress
        return item.SenderEmailAddress or ""
    except Exception:
        return ""


def _mime_olustur(kimden, ad, konu, zaman, govde, basliklar_txt, varsayilan_id):
    from email.parser import HeaderParser
    eski = HeaderParser().parsestr(basliklar_txt or "") if basliklar_txt else {}
    m = EmailMessage()
    m["From"] = f"{ad} <{kimden}>" if ad and kimden else (kimden or "bilinmiyor@outlook.local")
    m["Subject"] = konu or ""
    try:
        m["Date"] = format_datetime(zaman)
    except Exception:
        pass
    for b in KOPYALANACAK:
        v = eski.get(b) if eski else None
        if v:
            m[b] = " ".join(str(v).split())
    if not m.get("Message-ID"):
        m["Message-ID"] = varsayilan_id
    m.set_content(govde or "", charset="utf-8")
    return m.as_bytes()


def outlook_oku(gun=14, eposta=""):
    import pythoncom
    import win32com.client
    pythoncom.CoInitialize()
    ol = win32com.client.Dispatch("Outlook.Application")
    ns = ol.GetNamespace("MAPI")
    depo = None
    hedef = (eposta or "").lower()
    for hs in ns.Accounts:                                   # 1) Outlook'taki hesabın SMTP adresi
        try:
            if (hs.SmtpAddress or "").lower() == hedef:
                depo = hs.DeliveryStore
                break
        except Exception:
            continue
    if depo is None:
        for d in ns.Stores:                                  # 2) paylaşılan / ek posta kutusu adı
            try:
                if hedef and hedef in (d.DisplayName or "").lower():
                    depo = d
                    break
            except Exception:
                continue
    if depo is None:
        acik = ", ".join(filter(None, (getattr(h, "SmtpAddress", "") for h in ns.Accounts)))
        raise RuntimeError(f"Bu bilgisayardaki Outlook'ta {eposta} posta kutusu açık değil (açık olanlar: {acik or '-'}). "
                           "Başka bir kişinin kutusu okunmasın diye tarama yapılmadı.")
    gelen = depo.GetDefaultFolder(6)
    klasorler = [gelen]

    def _alt(k, derinlik=0):                                 # kurallarla taşınan yanıtlar için alt klasörler
        if derinlik > 2:
            return
        for alt in k.Folders:
            klasorler.append(alt)
            _alt(alt, derinlik + 1)
    try:
        _alt(gelen)
    except Exception:
        pass
    try:
        klasorler.append(depo.GetDefaultFolder(23))          # Önemsiz e-posta
    except Exception:
        pass
    sinir = datetime.now() - timedelta(days=int(gun))
    sonuc = []
    for klasor in klasorler:
        items = klasor.Items
        items.Sort("[ReceivedTime]", True)
        for it in items:
            try:
                zaman = it.ReceivedTime
                if zaman.replace(tzinfo=None) < sinir:
                    break
                sinif = it.Class
                if sinif not in (43, 46):                       # 43 = mail, 46 = teslim edilemedi raporu
                    continue
                try:
                    basliklar = it.PropertyAccessor.GetProperty(PR_HEADERS)
                except Exception:
                    basliklar = ""
                entry = it.EntryID
                if sinif == 46:
                    kimden, ad = "postmaster@outlook.local", "Outlook teslim raporu"
                else:
                    kimden, ad = _gonderen(it), getattr(it, "SenderName", "")
                ham = _mime_olustur(kimden, ad, it.Subject, zaman, it.Body, basliklar,
                                    f"<outlook-{entry[-40:]}@outlook.local>")
                sonuc.append(base64.b64encode(ham).decode())
            except Exception:
                continue
    return sonuc


# ------------------------------------------------------------------
# 2) OUTLOOK WEB (Edge oturumu)
# ------------------------------------------------------------------
WEB_JS = r"""
async (gun) => {
  const since = new Date(Date.now() - gun * 864e5).toISOString().slice(0, 19) + "Z";
  const sonuc = {yontem: null, mesajlar: [], denemeler: []};
  // A) Sayfanın kendi erişim anahtarlarıyla Microsoft Graph / Outlook REST
  const anahtarlar = [];
  for (const st of [localStorage, sessionStorage]) {
    for (let i = 0; i < st.length; i++) {
      const k = st.key(i);
      if (!/accesstoken/i.test(k)) continue;
      try { const v = JSON.parse(st.getItem(k)); if (v && v.secret && v.target) anahtarlar.push(v); } catch (e) {}
    }
  }
  const dene = async (taban, token, liste, mime) => {
    const r = await fetch(taban + liste, {headers: {Authorization: "Bearer " + token}});
    if (!r.ok) throw new Error(taban + " " + r.status);
    const j = await r.json();
    const out = [];
    for (const m of (j.value || [])) {
      const id = m.id || m.Id;
      const rr = await fetch(taban + mime(id), {headers: {Authorization: "Bearer " + token}});
      if (rr.ok) {
        const buf = new Uint8Array(await rr.arrayBuffer());
        let s = ""; for (let i = 0; i < buf.length; i += 8192) s += String.fromCharCode.apply(null, buf.subarray(i, i + 8192));
        out.push(btoa(s));
      }
    }
    return out;
  };
  for (const a of anahtarlar) {
    const t = a.target.toLowerCase();
    try {
      if (t.includes("graph.microsoft.com") && t.includes("mail.read")) {
        sonuc.mesajlar = await dene("https://graph.microsoft.com/v1.0/me/",
          a.secret, `mailFolders/inbox/messages?$top=200&$select=id&$filter=receivedDateTime ge ${since}`,
          id => `messages/${id}/$value`);
        sonuc.yontem = "graph"; return sonuc;
      }
      if (t.includes("outlook.office") && t.includes("mail")) {
        sonuc.mesajlar = await dene("https://outlook.office.com/api/v2.0/me/",
          a.secret, `mailfolders/inbox/messages?$top=200&$select=Id&$filter=ReceivedDateTime ge ${since}`,
          id => `messages/${id}/$value`);
        sonuc.yontem = "outlook-rest"; return sonuc;
      }
    } catch (e) { sonuc.denemeler.push(String(e)); }
  }
  // B) Outlook Web'in kendi servis uç noktası (OWA service.svc)
  try {
    const canary = (document.cookie.match(/X-OWA-CANARY=([^;]+)/i) || [])[1] || "";
    const owa = async (action, body) => {
      const r = await fetch(`/owa/service.svc?action=${action}&app=Mail`, {method: "POST", credentials: "include",
        headers: {"Action": action, "Content-Type": "application/json; charset=utf-8", "X-OWA-CANARY": canary},
        body: JSON.stringify(body)});
      if (!r.ok) throw new Error("owa " + action + " " + r.status);
      return r.json();
    };
    const bul = await owa("FindItem", {"__type": "FindItemJsonRequest:#Exchange",
      "Header": {"__type": "JsonRequestHeaders:#Exchange", "RequestServerVersion": "Exchange2013"},
      "Body": {"__type": "FindItemRequest:#Exchange",
        "ItemShape": {"__type": "ItemResponseShape:#Exchange", "BaseShape": "IdOnly",
          "AdditionalProperties": [{"__type": "PropertyUri:#Exchange", "FieldURI": "DateTimeReceived"}]},
        "ParentFolderIds": [{"__type": "DistinguishedFolderId:#Exchange", "Id": "inbox"}], "Traversal": "Shallow",
        "Paging": {"__type": "IndexedPageView:#Exchange", "BasePoint": "Beginning", "Offset": 0, "MaxEntriesReturned": 300},
        "SortOrder": [{"__type": "SortResults:#Exchange", "Order": "Descending",
          "Path": {"__type": "PropertyUri:#Exchange", "FieldURI": "DateTimeReceived"}}]}});
    const kok = bul.Body.ResponseMessages.Items[0].RootFolder;
    const ogeler = (kok.Items || []).filter(x => !x.DateTimeReceived || x.DateTimeReceived >= since);
    for (const o of ogeler) {
      const g = await owa("GetItem", {"__type": "GetItemJsonRequest:#Exchange",
        "Header": {"__type": "JsonRequestHeaders:#Exchange", "RequestServerVersion": "Exchange2013"},
        "Body": {"__type": "GetItemRequest:#Exchange",
          "ItemShape": {"__type": "ItemResponseShape:#Exchange", "BaseShape": "IdOnly", "IncludeMimeContent": true},
          "ItemIds": [{"__type": "ItemId:#Exchange", "Id": o.ItemId.Id}]}});
      const item = g.Body.ResponseMessages.Items[0].Items[0];
      if (item && item.MimeContent) sonuc.mesajlar.push(item.MimeContent.Value);
    }
    sonuc.yontem = "owa"; return sonuc;
  } catch (e) { sonuc.denemeler.push(String(e)); }
  return sonuc;
}
"""


def _edge(p, profil, gorunur):
    secenek = dict(user_data_dir=profil, headless=not gorunur, viewport={"width": 1280, "height": 860})
    for kanal in ("msedge", "chrome", None):
        try:
            return p.chromium.launch_persistent_context(channel=kanal, **secenek) if kanal else \
                p.chromium.launch_persistent_context(**secenek)
        except Exception as e:
            son = e
    raise son


def web_giris(profil, url, bekleme=300):
    """Görünür Edge penceresi açar; kullanıcı giriş yapınca (gelen kutusu yüklenince) kapanır."""
    from playwright.sync_api import sync_playwright
    os.makedirs(profil, exist_ok=True)
    with sync_playwright() as p:
        ctx = _edge(p, profil, gorunur=True)
        sayfa = ctx.pages[0] if ctx.pages else ctx.new_page()
        sayfa.goto(url)
        bitis = datetime.now() + timedelta(seconds=bekleme)
        while datetime.now() < bitis:
            u = sayfa.url.lower()
            if ("/mail" in u or "/owa" in u) and "login" not in u and "oauth" not in u:
                try:
                    sayfa.wait_for_selector("[role='listbox'], [role='grid'], [aria-label*='Inbox'], "
                                            "[aria-label*='Gelen']", timeout=15000)
                    sayfa.wait_for_timeout(3000)
                    ctx.close()
                    return {"ok": True}
                except Exception:
                    pass
            sayfa.wait_for_timeout(2000)
        ctx.close()
        return {"ok": False, "hata": "Süre doldu; giriş tamamlanmadı."}


def web_oku(profil, url, gun=14):
    from playwright.sync_api import sync_playwright
    if not os.path.isdir(profil):
        return {"hata": "Önce 'Outlook web'e bağlan' ile giriş yapın."}
    with sync_playwright() as p:
        ctx = _edge(p, profil, gorunur=False)
        sayfa = ctx.pages[0] if ctx.pages else ctx.new_page()
        sayfa.goto(url, wait_until="domcontentloaded")
        sayfa.wait_for_timeout(8000)
        if "login" in sayfa.url.lower() or "oauth" in sayfa.url.lower():
            ctx.close()
            return {"hata": "Outlook web oturumu kapanmış. Hesabım → 'Outlook web'e bağlan' ile tekrar giriş yapın."}
        sonuc = sayfa.evaluate(WEB_JS, int(gun))
        ctx.close()
        if not sonuc.get("yontem"):
            return {"hata": "Gelen kutusu okunamadı: " + " | ".join(sonuc.get("denemeler", []))[:400]}
        return sonuc


# ------------------------------------------------------------------
# Uygulamadan çağrılan sarmalayıcılar (ayrı süreç)
# ------------------------------------------------------------------
def _calistir(argumanlar, zaman_asimi, kayit=None):
    """Okumayı ayrı süreçte çalıştırır. kayit(p) verilirse süreç dışarıdan durdurulabilir (p.kill())."""
    p = subprocess.Popen([sys.executable, "-m", "core.posta_kaynaklari"] + argumanlar, cwd=PROJE,
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace")
    if kayit:
        kayit(p)
    try:
        cikti, hata = p.communicate(timeout=zaman_asimi)
    except subprocess.TimeoutExpired:
        p.kill()
        p.communicate()
        return {"hata": f"Tarama {zaman_asimi // 60} dakikada bitmedi, durduruldu."}
    if p.returncode and not (cikti or "").strip():
        return {"hata": (hata or "").strip()[-400:] or "Tarama durduruldu."}
    satir = (cikti or "").strip().splitlines()
    try:
        return json.loads(satir[-1]) if satir else {"hata": (hata or "Bilinmeyen hata")[-400:]}
    except json.JSONDecodeError:
        return {"hata": (hata or cikti or "")[-400:]}


def ham_mesajlar(yontem, hesap, profil, gun, kayit=None):
    """Döner: (ham MIME bytes listesi, hata metni)"""
    if yontem == "outlook":
        if os.name != "nt":
            return [], "Outlook masaüstü okuma sadece Windows'ta çalışır."
        r = _calistir(["outlook", "--gun", str(gun), "--eposta", hesap.eposta or ""], 300, kayit)
    else:
        r = _calistir(["web-oku", "--profil", profil, "--url", hesap.web_posta_url or "https://outlook.office.com/mail/",
                       "--gun", str(gun)], 600, kayit)
    if r.get("hata"):
        return [], r["hata"]
    return [base64.b64decode(x) for x in r.get("mesajlar", [])], ""


def web_giris_baslat(hesap, profil):
    return _calistir(["web-giris", "--profil", profil, "--url", hesap.web_posta_url or "https://outlook.office.com/mail/"],
                     360)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("komut", choices=["outlook", "web-giris", "web-oku"])
    ap.add_argument("--gun", type=int, default=14)
    ap.add_argument("--eposta", default="")
    ap.add_argument("--profil", default="")
    ap.add_argument("--url", default="https://outlook.office.com/mail/")
    a = ap.parse_args()
    try:
        if a.komut == "outlook":
            cikti = {"mesajlar": outlook_oku(a.gun, a.eposta)}
        elif a.komut == "web-giris":
            cikti = web_giris(a.profil, a.url)
        else:
            cikti = web_oku(a.profil, a.url, a.gun)
    except ModuleNotFoundError as e:
        paket = "pywin32" if "win32" in str(e) or "pythoncom" in str(e) else "playwright"
        cikti = {"hata": f"Gerekli paket kurulu değil: {paket} (baslat_windows.bat yeniden çalıştırılınca kurulur)"}
    except Exception as e:
        cikti = {"hata": f"{type(e).__name__}: {e}"[:500]}
    print(json.dumps(cikti))
