"""Mail içeriği (alıcının dilinde), MIME oluşturma ve gönderim (Microsoft 365 Graph API veya SMTP)."""
import base64
import html
import json
import re
import smtplib
import time
import email as email_lib
from email import encoders
from email.header import Header, decode_header, make_header
from email.mime.base import MIMEBase
from email.mime.image import MIMEImage
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.utils import formataddr, getaddresses, make_msgid

import requests

from .dil import dil_rtl, doldur, selam_olustur, tarih_bicimle
from .guvenlik import coz
from .kisi import hitap_bilgisi, urun_metni


# ------------------------------------------------------------------
# İÇERİK
# ------------------------------------------------------------------
def _bol(metin, deg):
    return [p.strip() for p in re.split(r"\n\s*\n", doldur(metin or "", deg)) if p.strip()]


def _degerler(musteri, paket):
    h = hitap_bilgisi(musteri.kisi, musteri.firma_ham, musteri.eposta or "")
    son_urun, urun_grubu = urun_metni(musteri.urunler, paket)
    son_tarih = tarih_bicimle(musteri.son_siparis, paket)
    hitap, isimle = selam_olustur(paket, h, musteri.firma)
    return {"firma": musteri.firma, "hitap": hitap, "kisi": h["tam"] or h["ad"], "son_tarih": son_tarih,
            "son_urun": son_urun, "urun_grubu": urun_grubu}, isimle


def ilk_mail_icerigi(musteri, paket, ai_text=""):
    """Döner: (konu, paragraflar, isimle_hitap_mi)"""
    deg, isimle = _degerler(musteri, paket)
    giris = paket["giris_urunlu"] if (deg["son_urun"] and deg["son_tarih"]) else paket["giris_urunsuz"]
    paragraflar = ([deg["hitap"]] if deg["hitap"] else []) + _bol(giris, deg)
    if ai_text:
        paragraflar.append(ai_text.strip())
    paragraflar += _bol(paket["ana_metin"], deg) + _bol(paket["kapanis"], deg)
    konu = re.sub(r"^\s*[|\-–:]\s*", "", doldur(paket["konu"], deg)).strip()
    return konu, paragraflar, isimle


def takip_icerigi(musteri, paket, ilk_konu, adim):
    """Otomatik takip maili: aynı konu başlığına 'Re:' ile, kısa hatırlatma."""
    deg, _ = _degerler(musteri, paket)
    metin = paket.get("takip_1") if adim == 1 else (paket.get("takip_2") or paket.get("takip_1"))
    kapanis = _bol(paket["kapanis"], deg)
    paragraflar = ([deg["hitap"]] if deg["hitap"] else []) + _bol(metin, deg) + (kapanis[-1:] if kapanis else [])
    konu = ilk_konu if re.match(r"(?i)^re\s*:", ilk_konu or "") else f"Re: {ilk_konu}"
    return konu, paragraflar


def imza_bilgisi(hesap, paket, dil):
    unvan = (paket or {}).get("imza_unvan") or (hesap.imza_unvan_yabanci if dil != "tr" and hesap.imza_unvan_yabanci
                                               else hesap.imza_unvan)
    return {"ad": hesap.imza_ad or hesap.gorunen_ad, "unvan": unvan, "telefon": hesap.imza_telefon,
            "eposta": hesap.eposta, "web": hesap.imza_web}


GORSEL_ISARETI = "[[GORSELLER]]"


def _gorsel_html(kaynaklar, link=""):
    e = html.escape
    parcalar = []
    for src in kaynaklar:
        img = (f"<img src='{e(src)}' alt='' width='560' style='display:block;max-width:100%;height:auto;border:0;"
               f"margin:6px 0 14px 0;'>")
        parcalar.append(f"<a href='{e(link)}' target='_blank'>{img}</a>" if link else img)
    return "".join(parcalar)


def html_olustur(paragraflar, imza, dil, ret_metni="", logo_var=False, gorsel_kaynaklari=(), gorsel_link=""):
    """gorsel_kaynaklari: maildeki ürün görsellerinin src'leri ('cid:gorsel1' gönderimde, data: URI önizlemede).
    Paragraflardaki [[GORSELLER]] işaretinin yerine konur."""
    e = html.escape
    rtl = dil_rtl(dil)
    yon, hiza = ("rtl", "right") if rtl else ("ltr", "left")
    govde = "".join(_gorsel_html(gorsel_kaynaklari, gorsel_link) if p == GORSEL_ISARETI else
                    f'<p style="font-size:15px;line-height:1.6;margin:0 0 14px 0;">{e(p).replace(chr(10), "<br>")}</p>'
                    for p in paragraflar)
    web = (imza.get("web") or "").replace("https://", "").replace("http://", "")
    satirlar = []
    if imza.get("ad"):
        satirlar.append(f"<b style='font-size:16px;'>{e(imza['ad'])}</b>")
    if imza.get("unvan"):
        satirlar.append(f"<span style='color:#666;'>{e(imza['unvan'])}</span>")
    if imza.get("telefon"):
        satirlar.append(f"T: {e(imza['telefon'])}")
    if imza.get("eposta"):
        satirlar.append(f"E: {e(imza['eposta'])}")
    if web:
        satirlar.append(f"<a href='https://{e(web)}' style='color:#2563eb;'>{e(web)}</a>")
    logo_td = ("<td style='width:140px;vertical-align:middle;'><img src='cid:imza_logo' width='130' "
               "style='object-fit:contain;'></td>") if logo_var else ""
    imza_td = (f"<td style='padding-{'right' if rtl else 'left'}:16px;line-height:1.5;vertical-align:middle;"
               f"text-align:{hiza};'>{'<br>'.join(satirlar)}</td>")
    ret = f"<p style='font-size:11px;color:#999;margin-top:20px;'>{e(ret_metni)}</p>" if ret_metni else ""
    return (f'<html lang="{dil}" dir="{yon}"><body dir="{yon}" style="font-family:Arial,sans-serif;color:#333;'
            f'text-align:{hiza};">{govde}<div style="margin-top:26px;border-top:1px solid #eee;padding-top:18px;">'
            f'<table dir="{yon}" style="width:100%;"><tr>{logo_td}{imza_td}</tr></table></div>{ret}</body></html>')


def duz_metin_olustur(paragraflar, imza, ret_metni="", gorsel_link=""):
    imza_txt = "\n".join(x for x in [imza.get("ad"), imza.get("unvan"), imza.get("telefon"), imza.get("eposta"),
                                     imza.get("web")] if x)
    paragraflar = [(gorsel_link if p == GORSEL_ISARETI else p) for p in paragraflar]
    return "\n\n".join([p for p in paragraflar if p] + [x for x in [imza_txt, ret_metni] if x])


def mime_olustur(*, gonderen_eposta, gorunen_ad, alici, cc, konu, paragraflar, dil, imza, ret_metni, message_id,
                 ust_message_id="", ekler=(), logo=None, ref="", gorseller=(), gorsel_link="", okundu_iste=False):
    msg = MIMEMultipart("mixed")
    msg["From"] = formataddr((gorunen_ad or gonderen_eposta, gonderen_eposta))
    msg["To"] = alici
    if cc:
        msg["Cc"] = ", ".join(cc)
    msg["Subject"] = Header(konu, "utf-8")
    msg["Message-ID"] = message_id
    msg["Content-Language"] = dil
    msg["List-Unsubscribe"] = f"<mailto:{gonderen_eposta}?subject=UNSUBSCRIBE>"
    if ref:
        msg["X-Entity-Ref-ID"] = ref          # standart dışı ama yaygın, zararsız başlık; alıcıya görünmez
    if okundu_iste:                           # okundu bilgisi (alıcının programı izin isterse gönderir)
        msg["Disposition-Notification-To"] = gonderen_eposta
        msg["Return-Receipt-To"] = gonderen_eposta
    gorsel_var = bool(gorseller) and GORSEL_ISARETI in paragraflar
    if ust_message_id:                      # takip maili ilk mailin yazışma zincirine girsin
        msg["In-Reply-To"] = ust_message_id
        msg["References"] = ust_message_id
    related = MIMEMultipart("related")
    alternatif = MIMEMultipart("alternative")
    alternatif.attach(MIMEText(duz_metin_olustur(paragraflar, imza, ret_metni, gorsel_link), "plain", "utf-8"))
    alternatif.attach(MIMEText(html_olustur(
        paragraflar, imza, dil, ret_metni, logo is not None,
        [f"cid:gorsel{i + 1}" for i in range(len(gorseller))] if gorsel_var else (), gorsel_link), "html", "utf-8"))
    related.attach(alternatif)
    if gorsel_var:
        for i, (ad, veri) in enumerate(gorseller):
            alt = (ad.rsplit(".", 1)[-1].lower() if "." in ad else "png").replace("jpg", "jpeg")
            img = MIMEImage(veri, _subtype=alt if alt in ("png", "jpeg", "gif", "webp") else "png")
            img.add_header("Content-ID", f"<gorsel{i + 1}>")
            img.add_header("Content-Disposition", "inline", filename=ad)
            related.attach(img)
    if logo is not None:
        img = MIMEImage(logo)
        img.add_header("Content-ID", "<imza_logo>")
        img.add_header("Content-Disposition", "inline", filename="logo.png")
        related.attach(img)
    msg.attach(related)
    for ad, icerik in ekler:
        part = MIMEBase("application", "octet-stream")
        part.set_payload(icerik)
        encoders.encode_base64(part)
        part.add_header("Content-Disposition", "attachment", filename=ad)
        msg.attach(part)
    return msg


def ref_kodu_uret():
    """8 karakterlik benzersiz takip kodu (alıcı görmez; mail başlığındaki Message-ID'nin içinde taşınır)."""
    import secrets
    return "".join(secrets.choice("abcdefghjkmnpqrstuvwxyz23456789") for _ in range(8))


def yeni_message_id(eposta, ref=""):
    """Standart Message-ID. ref verilirse kimliğin içine gömülür: <gp-REF-xxxx@alanadi>.
    Yanıtlar bu kimliği In-Reply-To / References başlığında otomatik geri taşır → mail içeriğine görünür/gizli
    hiçbir şey eklenmez, spam puanını etkilemez."""
    domain = (eposta.split("@")[-1] or "localhost")
    if ref:
        import secrets
        return f"<gp-{ref}-{secrets.token_hex(6)}@{domain}>"
    return make_msgid(domain=domain)


# ------------------------------------------------------------------
# MICROSOFT 365 GRAPH (şirket için tek Azure uygulaması; her satışçı kendi kutusundan gönderir)
# ------------------------------------------------------------------
GRAPH_URL = "https://graph.microsoft.com/v1.0"
_TOKENLAR = {}


class GraphIstemci:
    def __init__(self, tenant, client_id, client_secret):
        self.tenant, self.client_id, self.client_secret = tenant, client_id, client_secret

    @property
    def hazir(self):
        return all([self.tenant, self.client_id, self.client_secret])

    def token(self, yenile=False):
        anahtar = (self.tenant, self.client_id)
        c = _TOKENLAR.get(anahtar)
        if not yenile and c and c[1] > time.time() + 120:
            return c[0]
        if not self.hazir:
            raise RuntimeError("Microsoft 365 ayarları eksik (Yönetim > Ayarlar: Tenant ID, Client ID, Client Secret).")
        r = requests.post(f"https://login.microsoftonline.com/{self.tenant}/oauth2/v2.0/token",
                          data={"client_id": self.client_id, "client_secret": self.client_secret,
                                "scope": "https://graph.microsoft.com/.default", "grant_type": "client_credentials"},
                          timeout=20)
        if r.status_code != 200:
            raise RuntimeError(graph_hata_cevir(r.text))
        j = r.json()
        _TOKENLAR[anahtar] = (j["access_token"], time.time() + int(j.get("expires_in", 3600)))
        return j["access_token"]

    def istek(self, metod, yol, headers=None, **kwargs):
        headers = dict(headers or {})
        url = yol if yol.startswith("http") else GRAPH_URL + yol
        yenile, r = False, None
        for deneme in range(4):
            headers["Authorization"] = f"Bearer {self.token(yenile=yenile)}"
            r = requests.request(metod, url, headers=headers, timeout=60, **kwargs)
            yenile = False
            if r.status_code == 401 and deneme == 0:
                yenile = True
                continue
            if r.status_code in (429, 503, 504):
                time.sleep(min(int(r.headers.get("Retry-After", 10)), 60))
                continue
            return r
        return r

    def izinler(self):
        try:
            govde = self.token().split(".")[1]
            govde += "=" * (-len(govde) % 4)
            return json.loads(base64.urlsafe_b64decode(govde)).get("roles", [])
        except Exception:
            return []


def graph_hata_cevir(hata):
    if "AADSTS7000215" in hata:
        return "Client Secret hatalı (Secret ID değil, 'Value' alanı girilmeli)."
    if "AADSTS700016" in hata:
        return "Client ID bu şirkette bulunamadı."
    if "AADSTS90002" in hata or "AADSTS900023" in hata:
        return "Tenant ID hatalı."
    if "AADSTS7000222" in hata:
        return "Client Secret'ın süresi dolmuş."
    return f"Microsoft girişi başarısız: {hata[:250]}"


def _gonderim_izi(msg):
    """Gönderilen mailin sonradan Gönderilmiş Öğeler'de bulunması için izi: (bizim Message-ID, konu, alıcı, ref)."""
    alici = next((a.lower() for _, a in getaddresses(msg.get_all("To", []))), "")
    konu = str(make_header(decode_header(msg.get("Subject", "")))).strip()
    return (msg.get("Message-ID", ""), konu, alici, msg.get("X-Entity-Ref-ID", ""))


def _eslestir(gonderilen, ogeler):
    """gonderilen: [(bizim_id, konu, alici, ref)], ogeler: [(gercek_id, konu, {alicilar}) veya + ref]. """
    sonuc, kullanilan = {}, set()
    for bizim, konu, alici, ref in gonderilen:
        for oge in ogeler:
            gercek, o_konu, o_alicilar = oge[0], oge[1], oge[2]
            o_ref = oge[3] if len(oge) > 3 else ""
            if not gercek or gercek in kullanilan:
                continue
            if (ref and o_ref == ref) or (o_konu == konu and alici in o_alicilar):
                kullanilan.add(gercek)
                if gercek.strip("<>").lower() != bizim.strip("<>").lower():
                    sonuc[bizim] = gercek if gercek.startswith("<") else f"<{gercek}>"
                break
    return sonuc


class GraphGonderici:
    def __init__(self, graph, eposta):
        self.graph, self.eposta = graph, eposta
        self.gonderilen = []
        graph.token()

    def sendmail(self, from_addr, alicilar, msg_str):
        msg = email_lib.message_from_string(msg_str)
        gorunen = {a.lower() for _, a in getaddresses(msg.get_all("To", []) + msg.get_all("Cc", []))}
        bcc = [a for a in alicilar if a.lower() not in gorunen]
        if bcc:
            msg["Bcc"] = ", ".join(bcc)
        r = self.graph.istek("POST", f"/users/{self.eposta}/sendMail", headers={"Content-Type": "text/plain"},
                             data=base64.b64encode(msg.as_bytes()))
        if r.status_code != 202:
            raise RuntimeError(f"Graph gönderim hatası {r.status_code}: {r.text[:300]}")
        self.gonderilen.append(_gonderim_izi(msg))
        return {}

    def gercek_kimlikler(self):
        """Exchange Message-ID'yi değiştirmiş olabilir: Gönderilmiş Öğeler'den gerçek kimliği okur.
        Döner: {bizim_message_id: gerçek_message_id}"""
        if not self.gonderilen:
            return {}
        import time as _t
        _t.sleep(5)
        r = self.graph.istek("GET", f"/users/{self.eposta}/mailFolders/sentitems/messages",
                             params={"$top": "100", "$orderby": "sentDateTime desc",
                                     "$select": "internetMessageId,subject,toRecipients"})
        if r.status_code != 200:
            return {}
        ogeler = [(o.get("internetMessageId", ""), (o.get("subject") or "").strip(),
                   {(x.get("emailAddress") or {}).get("address", "").lower() for x in o.get("toRecipients", [])})
                  for o in r.json().get("value", [])]
        return _eslestir(self.gonderilen, ogeler)

    def quit(self):
        pass


_OL_REF_PROP = "http://schemas.microsoft.com/mapi/string/{00020386-0000-0000-C000-000000000046}/X-Entity-Ref-ID"


class OutlookGonderici:
    """SMTP de kapalıysa: bilgisayardaki Outlook masaüstü programı üzerinden gönderir (Windows, pywin32).
    Mail, Outlook'un 'Gönderilmiş Öğeler' klasörüne de düşer."""
    def __init__(self, eposta):
        import pythoncom
        import win32com.client
        pythoncom.CoInitialize()
        self.ol = win32com.client.Dispatch("Outlook.Application")
        self.eposta = eposta
        self.gonderilen = []
        self.hesap = None
        for h in self.ol.Session.Accounts:
            if (h.SmtpAddress or "").lower() == (eposta or "").lower():
                self.hesap = h

    def sendmail(self, from_addr, alicilar, msg_str):
        if self.hesap is None:
            raise RuntimeError(f"Outlook'ta {self.eposta} hesabı bulunamadı — başka hesaptan gönderilmedi.")
        import os as _os
        import tempfile
        msg = email_lib.message_from_string(msg_str)
        gorunen_to = [a for _, a in getaddresses(msg.get_all("To", []))]
        gorunen_cc = [a for _, a in getaddresses(msg.get_all("Cc", []))]
        bcc = [a for a in alicilar if a.lower() not in {x.lower() for x in gorunen_to + gorunen_cc}]
        m = self.ol.CreateItem(0)
        if self.hesap is not None:
            m._oleobj_.Invoke(*(64209, 0, 8, 0, self.hesap))       # SendUsingAccount
        m.To, m.CC, m.BCC = "; ".join(gorunen_to), "; ".join(gorunen_cc), "; ".join(bcc)
        m.Subject = str(make_header(decode_header(msg.get("Subject", ""))))
        gecici = tempfile.mkdtemp()
        for parca in msg.walk():
            if parca.is_multipart():
                continue
            ct, disp = parca.get_content_type(), parca.get_content_disposition()
            if ct == "text/html" and disp is None:
                m.HTMLBody = parca.get_payload(decode=True).decode(parca.get_content_charset() or "utf-8")
            elif disp in ("attachment", "inline") or parca.get("Content-ID"):
                ad = parca.get_filename() or "ek.bin"
                yol = _os.path.join(gecici, ad)
                with open(yol, "wb") as f:
                    f.write(parca.get_payload(decode=True) or b"")
                ek = m.Attachments.Add(yol)
                cid = (parca.get("Content-ID") or "").strip("<>")
                if cid:
                    ek.PropertyAccessor.SetProperty("http://schemas.microsoft.com/mapi/proptag/0x3712001F", cid)
        if msg.get("Disposition-Notification-To"):
            try:
                m.ReadReceiptRequested = True
            except Exception:
                pass
        ref = msg.get("X-Entity-Ref-ID", "")
        if ref:                                   # aynı başlığı Outlook mailine de koy (Gönderilmiş Öğeler'de bulmak için)
            try:
                m.PropertyAccessor.SetProperty(_OL_REF_PROP, ref)
            except Exception:
                pass
        m.Send()
        self.gonderilen.append(_gonderim_izi(msg))
        return {}

    def gercek_kimlikler(self):
        """Outlook/Exchange'in verdiği gerçek Message-ID'yi Gönderilmiş Öğeler'den okur."""
        if not self.gonderilen:
            return {}
        import time as _t
        _t.sleep(10)                              # Outlook gönderimi arka planda tamamlar
        try:
            depo = self.hesap.DeliveryStore if self.hesap is not None else None
            klasor = depo.GetDefaultFolder(5) if depo else self.ol.Session.GetDefaultFolder(5)
            items = klasor.Items
            items.Sort("[SentOn]", True)
            ogeler = []
            for i, it in enumerate(items):
                if i >= 150:
                    break
                try:
                    pa = it.PropertyAccessor
                    gercek = pa.GetProperty("http://schemas.microsoft.com/mapi/proptag/0x1035001F")
                    try:
                        o_ref = pa.GetProperty(_OL_REF_PROP)
                    except Exception:
                        o_ref = ""
                    alicilar = set()
                    for r in it.Recipients:
                        try:
                            alicilar.add((r.PropertyAccessor.GetProperty(
                                "http://schemas.microsoft.com/mapi/proptag/0x39FE001F") or r.Address).lower())
                        except Exception:
                            alicilar.add((r.Address or "").lower())
                    ogeler.append((gercek, (it.Subject or "").strip(), alicilar, o_ref))
                except Exception:
                    continue
            return _eslestir(self.gonderilen, ogeler)
        except Exception:
            return {}

    def quit(self):
        pass


def gonderici_ac(hesap, graph):
    if hesap.saglayici == "graph":
        return GraphGonderici(graph, hesap.eposta)
    if hesap.saglayici == "outlook":
        return OutlookGonderici(hesap.eposta)
    sifre = coz(hesap.sifre_sifreli)
    if int(hesap.smtp_port) == 465:
        s = smtplib.SMTP_SSL(hesap.smtp_host, int(hesap.smtp_port), timeout=25)
    else:
        s = smtplib.SMTP(hesap.smtp_host, int(hesap.smtp_port), timeout=25)
        s.starttls()
    s.login(hesap.eposta, sifre)
    return s


def baglanti_testi(hesap, graph):
    """Döner: (gonderim_ok, takip_ok, mesaj)"""
    if not hesap.eposta:
        return False, False, "E-posta adresi girilmedi."
    if hesap.saglayici == "outlook":
        try:
            g = OutlookGonderici(hesap.eposta)
            hesaplar = [h.SmtpAddress for h in g.ol.Session.Accounts]
            if g.hesap is None:
                return False, None, (f"Bu bilgisayardaki Outlook'ta {hesap.eposta} hesabı yok (açık hesaplar: "
                                     f"{', '.join(hesaplar) or '-'}). Başkasının adına gönderilmesin diye gönderim kapalı.")
            return True, None, "Outlook masaüstü bağlı, mailler bu hesaptan gider."
        except ModuleNotFoundError:
            return False, False, "pywin32 kurulu değil (baslat_windows.bat yeniden çalıştırın)."
        except Exception as e:
            return False, False, f"Outlook açılamadı (Outlook masaüstü kurulu ve açık mı?): {e}"
    if hesap.saglayici == "graph":
        try:
            graph.token(yenile=True)
        except Exception as e:
            return False, False, str(e)
        izinler = graph.izinler()
        r = graph.istek("GET", f"/users/{hesap.eposta}/mailFolders/inbox")
        if r.status_code == 200:
            t_ok, t_msg = True, f"Gelen kutusu okunabiliyor ({r.json().get('totalItemCount', '?')} mail)."
        elif r.status_code == 404:
            t_ok, t_msg = False, f"'{hesap.eposta}' posta kutusu bulunamadı."
        elif r.status_code == 403:
            t_ok, t_msg = False, "Gelen kutusunu okuma izni yok (Mail.Read) — yöneticinize/IT'ye iletin."
        else:
            t_ok, t_msg = False, f"Gelen kutusu okunamadı ({r.status_code})."
        g_ok = not izinler or "Mail.Send" in izinler
        g_msg = "Gönderim izni var." if g_ok else "Mail.Send izni yok — IT'den izin + admin onayı gerekli."
        return g_ok and r.status_code != 404, t_ok, f"{g_msg} {t_msg}"
    mesajlar = []
    try:
        s = gonderici_ac(hesap, graph)
        s.quit()
        g_ok = True
        mesajlar.append("SMTP girişi başarılı.")
    except smtplib.SMTPAuthenticationError:
        g_ok = False
        mesajlar.append("SMTP: kullanıcı adı/şifre reddedildi (Gmail/Outlook'ta uygulama şifresi gerekir).")
    except Exception as e:
        g_ok = False
        mesajlar.append(f"SMTP sunucusuna bağlanılamadı: {e}")
    t_ok = None          # yanıtlar IMAP ile değil Outlook (masaüstü/web) üzerinden okunur → "Yanıt okuma" sekmesi
    return g_ok, t_ok, " ".join(mesajlar)
