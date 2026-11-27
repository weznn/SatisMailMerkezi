"""İş mantığı: müşteri içe aktarma, kampanya taslakları, gönderim kuyruğu, otomatik takip, gelen kutusu taraması.
Arayüz (Streamlit) ve arka plan servisi (worker.py) aynı fonksiyonları kullanır."""
import json
import os
import random
import re
import socket
import smtplib
import time
from collections import Counter
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pandas as pd
from email.utils import parseaddr
from sqlalchemy import func, select, update

from . import ai as ai_mod
from . import gelen as gelen_mod
from .config import VERI_KLASORU, ZAMAN_DILIMI
from .db import (Kampanya, KaraListe, MailHesabi, Mesaj, Musteri, Yanit, ayar_oku, kara_listeye_ekle,
                 kaydet_islem, simdi)
from .dil import PaketDeposu, dil_tespit, paket_kaydet, saat_dilimi, tarih_bicimle
from .guvenlik import coz
from .kisi import UCRETSIZ_DOMAINLER, clean_company_name, firma_anahtari, tarih_iso, urun_kalemleri, urun_metni
from .mailer import (GraphIstemci, gonderici_ac, ilk_mail_icerigi, imza_bilgisi, mime_olustur, takip_icerigi,
                     ref_kodu_uret, yeni_message_id)

LOGO_YOLU = os.path.join(VERI_KLASORU, "logo.png")
EPOSTA_RE = re.compile(r"^[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+$")


# ------------------------------------------------------------------
# Yardımcılar
# ------------------------------------------------------------------
def gecerli_eposta(adres):
    return bool(EPOSTA_RE.match(str(adres).strip()))


def adresleri_ayikla(metin):
    """'a@x.com; Ad <b@y.com>, c@z' → (geçerliler, geçersizler)"""
    if metin is None or (isinstance(metin, float) and pd.isna(metin)) or not str(metin).strip():
        return [], []
    gecerli, gecersiz, gorulen = [], [], set()
    for parca in re.split(r"[;,\n]+", str(metin)):
        parca = parca.strip()
        if not parca:
            continue
        adres = parseaddr(parca)[1].strip() or parca
        if gecerli_eposta(adres):
            if adres.lower() not in gorulen:
                gorulen.add(adres.lower())
                gecerli.append(adres)
        else:
            gecersiz.append(parca)
    return gecerli, gecersiz


def graph_istemcisi(s):
    return GraphIstemci(ayar_oku(s, "graph_tenant"), ayar_oku(s, "graph_client_id"),
                        coz(ayar_oku(s, "graph_client_secret")))


def ai_ayarlari(s):
    return {"saglayici": ayar_oku(s, "ai_saglayici", "Claude (Anthropic)"), "anahtar": coz(ayar_oku(s, "ai_anahtar")),
            "model": ayar_oku(s, "ai_model", "claude-haiku-4-5"),
            "tanitim": ayar_oku(s, "ai_tanitim", ai_mod.VARSAYILAN_TANITIM),
            "sadece_site": ayar_oku(s, "ai_sadece_site", "1") == "1"}


def yerel_gun_baslangici_utc(tz_adi=None):
    tz = ZoneInfo(tz_adi or ZAMAN_DILIMI)
    yerel = datetime.now(tz).replace(hour=0, minute=0, second=0, microsecond=0)
    return yerel.astimezone(timezone.utc).replace(tzinfo=None)


def bugun_ulasilan_alici(s, kullanici_id):
    """Gmail/Outlook limitleri mail değil ALICI sayar → To + CC + BCC."""
    satirlar = s.execute(select(Mesaj.cc, Mesaj.bcc).where(
        Mesaj.sahip_id == kullanici_id, Mesaj.durum == "gonderildi",
        Mesaj.gonderilme >= yerel_gun_baslangici_utc())).all()
    return sum(1 + len([x for x in (cc or "").split(";") if x]) + len([x for x in (bcc or "").split(";") if x])
               for cc, bcc in satirlar)


IMZA_KLASORU = os.path.join(VERI_KLASORU, "imza")


def imza_gorseli_yolu(kullanici_id):
    return os.path.join(IMZA_KLASORU, f"{kullanici_id}.png")


def logo_bytes(kullanici_id=None):
    """İmzadaki görsel: kullanıcının kendi imza görseli varsa o, yoksa yöneticinin yüklediği şirket logosu."""
    for yol in ([imza_gorseli_yolu(kullanici_id)] if kullanici_id else []) + [LOGO_YOLU]:
        try:
            with open(yol, "rb") as f:
                return f.read()
        except Exception:
            continue
    return None


# ------------------------------------------------------------------
# 👥 MÜŞTERİ İÇE AKTARMA
# ------------------------------------------------------------------
def _hucre(satir, kolon):
    if not kolon:
        return ""
    v = satir.get(kolon, "")
    return "" if (v is None or (isinstance(v, float) and pd.isna(v))) else v


def musterileri_ice_aktar(s, sahip_id, df, kolon, varsayilan_dil="tr", guncelle=True, etiket="", yonetici=False):
    """kolon: {'eposta','firma','kisi','dil','ulke','sehir','web','cc','tarih','urun'} → Excel kolon adı veya None.
    Aynı e-posta başka satışçıdaysa ATLANIR (bir müşteriye iki kişi mail atmasın)."""
    rapor = Counter()
    tum = s.scalars(select(Musteri)).all()
    mevcut = {m.eposta: m for m in tum if m.eposta}
    epostasiz = {}          # ERP'den gelip henüz e-postası olmayan müşteriler → firma adından eşleştir
    for m in tum:
        if not m.eposta:
            for ad in (m.firma_ham, m.firma):
                if firma_anahtari(ad):
                    epostasiz.setdefault(firma_anahtari(ad), m)
    kara = set(s.scalars(select(KaraListe.eposta)))
    gorulen = set()
    for _, satir in df.iterrows():
        adresler, _ = adresleri_ayikla(_hucre(satir, kolon.get("eposta")))
        if not adresler:
            rapor["gecersiz"] += 1
            continue
        eposta = adresler[0].lower()
        if eposta in gorulen:
            rapor["mukerrer"] += 1
            continue
        gorulen.add(eposta)
        if eposta in kara:
            rapor["kara_liste"] += 1
            continue
        dil, dil_kaynak = dil_tespit(_hucre(satir, kolon.get("dil")), _hucre(satir, kolon.get("ulke")), eposta, varsayilan_dil)
        firma_ham = str(_hucre(satir, kolon.get("firma"))).strip()
        web = str(_hucre(satir, kolon.get("web"))).strip()
        if not web:
            alan = eposta.split("@")[1]
            web = "" if alan in UCRETSIZ_DOMAINLER else alan
        satir_cc = adresleri_ayikla(_hucre(satir, kolon.get("cc")))[0] + adresler[1:]
        veri = {
            "firma_ham": firma_ham, "firma": clean_company_name(firma_ham, dil),
            "kisi": str(_hucre(satir, kolon.get("kisi"))).strip(), "ulke": str(_hucre(satir, kolon.get("ulke"))).strip(),
            "sehir": str(_hucre(satir, kolon.get("sehir"))).strip(), "dil": dil, "dil_kaynak": dil_kaynak, "web": web,
            "cc": ";".join(satir_cc), "son_siparis": tarih_iso(_hucre(satir, kolon.get("tarih"))),
            "son_urunler": json.dumps(urun_kalemleri(str(_hucre(satir, kolon.get("urun"))))),
        }
        m = mevcut.get(eposta)
        if not m and firma_ham:
            aday = epostasiz.get(firma_anahtari(firma_ham))
            if aday and not aday.eposta:
                if aday.sahip_id != sahip_id and not yonetici:
                    rapor["baska_satisci"] += 1
                    continue
                aday.eposta = eposta
                for k, v in veri.items():
                    if v not in ("", "[]") and (k not in ("son_siparis", "son_urunler") or not getattr(aday, k)):
                        setattr(aday, k, v)
                if etiket:
                    aday.etiket = etiket
                mevcut[eposta] = aday
                rapor["eposta_eklendi"] += 1
                continue
        if m and m.sahip_id != sahip_id:
            rapor["baska_satisci"] += 1
            continue
        if m:
            if guncelle:
                for k, v in veri.items():
                    if v not in ("", "[]") or k in ("dil", "dil_kaynak"):
                        setattr(m, k, v)
                if etiket:
                    m.etiket = etiket
                rapor["guncellendi"] += 1
            else:
                rapor["zaten_var"] += 1
            continue
        m = Musteri(sahip_id=sahip_id, eposta=eposta, etiket=etiket, **veri)
        s.add(m)
        mevcut[eposta] = m
        rapor["eklendi"] += 1
    kaydet_islem(s, sahip_id, "musteri_ice_aktar", dict(rapor))
    s.commit()
    return rapor


# ------------------------------------------------------------------
# 📤 KAMPANYA TASLAKLARI
# ------------------------------------------------------------------
def dil_paketi_hazirla(s, depo, kod, ai_cfg, kullanici_id=None):
    """Dilin paketi yoksa yapay zekayla Türkçeden çevirir ve kaydeder. Döner: (paket, hata)"""
    paket = depo.al(kod)
    if paket:
        return paket, ""
    if not ai_cfg["anahtar"]:
        return None, "Yapay zeka anahtarı yok"
    yeni, hata = ai_mod.paket_cevir(kod, depo.al("tr"), ai_cfg["saglayici"], ai_cfg["anahtar"], ai_cfg["model"])
    if hata:
        return None, hata
    paket_kaydet(s, kod, yeni, "ai", kullanici_id)
    s.commit()
    depo.db[kod] = (yeni, "ai")
    return depo.al(kod), ""


def alici_listesi(kampanya, musteri, kara):
    cc, gorulen = [], {musteri.eposta.lower()}
    for a in adresleri_ayikla(kampanya.cc)[0] + [x for x in (musteri.cc or "").split(";") if x]:
        if a.lower() not in gorulen and a.lower() not in kara:
            gorulen.add(a.lower())
            cc.append(a)
    bcc = []
    for a in adresleri_ayikla(kampanya.bcc)[0]:
        if a.lower() not in gorulen:
            gorulen.add(a.lower())
            bcc.append(a)
    return cc, bcc


def taslaklari_olustur(s, kampanya, musteri_idler, yedek_dil="en", ilerleme=None):
    """Seçilen müşteriler için alıcının dilinde ilk mail taslaklarını üretir (durum = taslak)."""
    depo = PaketDeposu.yukle(s)
    ai_cfg = ai_ayarlari(s)
    kara = set(s.scalars(select(KaraListe.eposta)))
    zaten = set(s.scalars(select(Mesaj.musteri_id).where(Mesaj.kampanya_id == kampanya.id, Mesaj.adim == 0)))
    musteriler = s.scalars(select(Musteri).where(Musteri.id.in_(musteri_idler), Musteri.sahip_id == kampanya.sahip_id)).all()
    rapor_eposta_yok = sum(1 for m in musteriler if not m.eposta)
    musteriler = [m for m in musteriler if m.eposta]
    rapor = Counter()
    ceviri_hata, ai_hata = {}, ""
    for i, m in enumerate(musteriler):
        if ilerleme:
            ilerleme((i + 1) / max(len(musteriler), 1), f"{m.eposta} ({i + 1}/{len(musteriler)})")
        if m.id in zaten:
            rapor["zaten_kampanyada"] += 1
            continue
        if m.eposta in kara or m.durum in ("cikti", "gecersiz"):
            rapor["kara_liste"] += 1
            continue
        ozel = None
        if kampanya.ozel_sablon:
            from .toplu import kampanya_sablonu
            dil, ozel = kampanya_sablonu(s, kampanya, m.dil, ai_cfg)
            if dil != m.dil:
                rapor["yedek_dil"] += 1
            paket = depo.al(dil) or depo.al("en")           # hitap ve tarih biçimi için
        else:
            paket, hata = dil_paketi_hazirla(s, depo, m.dil, ai_cfg, kampanya.sahip_id)
            dil = m.dil
            if not paket:
                ceviri_hata[m.dil] = hata
                dil, paket = yedek_dil, depo.al(yedek_dil)
                rapor["yedek_dil"] += 1
        ai_text = ""
        if kampanya.ai_cumlesi and ai_cfg["anahtar"]:
            site = ai_mod.scrape_website_text(m.web)
            if ai_cfg["sadece_site"] and len(site.strip()) < 200:
                rapor["ai_site_yok"] += 1
            else:
                ai_text, hata = ai_mod.generate_ai_intro(
                    m.firma, site, urun_metni(m.urunler, paket)[0], tarih_bicimle(m.son_siparis, paket),
                    ai_cfg["tanitim"], dil, ai_cfg["saglayici"], ai_cfg["anahtar"], ai_cfg["model"])
                if hata:
                    rapor["ai_hata"] += 1
                    ai_hata = ai_hata or hata
                elif ai_text:
                    rapor["ai_eklendi"] += 1
        if ozel:
            from .toplu import ozel_icerik
            konu, paragraflar, isimle = ozel_icerik(m, ozel, paket, dil, ai_text,
                                                    gorsel_var=bool(json.loads(kampanya.gorseller or "{}").get("yollar")))
        else:
            konu, paragraflar, isimle = ilk_mail_icerigi(m, paket, ai_text)
        cc, bcc = alici_listesi(kampanya, m, kara)
        s.add(Mesaj(kampanya_id=kampanya.id, musteri_id=m.id, sahip_id=kampanya.sahip_id, adim=0, dil=dil,
                    alici=m.eposta, cc=";".join(cc), bcc=";".join(bcc), konu=konu,
                    paragraflar=json.dumps(paragraflar, ensure_ascii=False), ai_cumlesi=ai_text, durum="taslak",
                    ref_kodu=ref_kodu_uret()))
        rapor["taslak"] += 1
        rapor[f"dil:{dil}"] += 1
        rapor["isimle"] += int(isimle)
    rapor["eposta_yok"] = rapor_eposta_yok
    kaydet_islem(s, kampanya.sahip_id, "taslak_olustur", f"kampanya={kampanya.id} {dict(rapor)}")
    s.commit()
    return rapor, ceviri_hata, ai_hata


def taslagi_yenile(s, mesaj):
    """Şablon değiştiyse tek taslağı yeniden üretir (AI cümlesi korunur)."""
    depo = PaketDeposu.yukle(s)
    paket = depo.al(mesaj.dil) or depo.al("en")
    if mesaj.adim == 0 and mesaj.kampanya.ozel_sablon:
        from .toplu import ozel_icerik
        ozel = json.loads(mesaj.kampanya.ozel_sablon).get(mesaj.dil)
        if ozel:
            konu, paragraflar, _ = ozel_icerik(mesaj.musteri, ozel, paket, mesaj.dil, mesaj.ai_cumlesi,
                                               gorsel_var=bool(json.loads(mesaj.kampanya.gorseller or "{}").get("yollar")))
        else:
            konu, paragraflar, _ = ilk_mail_icerigi(mesaj.musteri, paket, mesaj.ai_cumlesi)
    elif mesaj.adim == 0:
        konu, paragraflar, _ = ilk_mail_icerigi(mesaj.musteri, paket, mesaj.ai_cumlesi)
    else:
        ilk = s.scalar(select(Mesaj).where(Mesaj.kampanya_id == mesaj.kampanya_id, Mesaj.musteri_id == mesaj.musteri_id,
                                           Mesaj.adim == 0))
        konu, paragraflar = takip_icerigi(mesaj.musteri, paket, ilk.konu if ilk else mesaj.konu, mesaj.adim)
    mesaj.konu, mesaj.paragraflar = konu, json.dumps(paragraflar, ensure_ascii=False)


def kampanyayi_baslat(s, kampanya, kullanici_id, baslangic=None):
    zaman = baslangic or simdi()
    n = s.execute(update(Mesaj).where(Mesaj.kampanya_id == kampanya.id, Mesaj.durum == "taslak")
                  .values(durum="kuyrukta", planlanan=zaman)).rowcount
    kampanya.durum, kampanya.baslangic = "aktif", zaman
    kaydet_islem(s, kullanici_id, "kampanya_baslat", f"kampanya={kampanya.id} mesaj={n}")
    s.commit()
    return n


def kampanya_durumu_degistir(s, kampanya, yeni, kullanici_id):
    if yeni == "iptal":
        s.execute(update(Mesaj).where(Mesaj.kampanya_id == kampanya.id, Mesaj.durum.in_(["taslak", "kuyrukta"]))
                  .values(durum="iptal", hata="Kampanya iptal edildi"))
    kampanya.durum = yeni
    kaydet_islem(s, kullanici_id, f"kampanya_{yeni}", f"kampanya={kampanya.id}")
    s.commit()


# ------------------------------------------------------------------
# 🚀 GÖNDERİM KUYRUĞU
# ------------------------------------------------------------------
def gonderim_penceresinde_mi(kampanya, dil, ulke, an=None):
    """Alıcının yerel saatine göre (veya Türkiye saatine göre) mesai penceresinde mi?"""
    an = (an or datetime.now(timezone.utc))
    gonderen = getattr(getattr(kampanya, "sahip", None), "saat_dilimi", None) or getattr(kampanya, "gonderen_tz", None)
    tz = ZoneInfo(saat_dilimi(dil, ulke) if kampanya.alici_saatine_gore else (gonderen or ZAMAN_DILIMI))
    yerel = an.astimezone(tz)
    if kampanya.hafta_ici:
        hafta_sonu = {4, 5} if dil in ("ar", "fa", "he") else {5, 6}   # Arap ülkeleri, İran, İsrail: Cuma–Cumartesi
        if yerel.weekday() in hafta_sonu:
            return False
    return kampanya.saat_baslangic <= yerel.hour < kampanya.saat_bitis


def _ekleri_oku(kampanya, dil, onbellek):
    anahtar = (kampanya.id, dil)
    if anahtar not in onbellek:
        try:
            ekler = json.loads(kampanya.ekler or "{}")
        except Exception:
            ekler = {}
        yollar = ekler.get(dil) or ekler.get("genel") or []
        dosyalar = []
        for yol in yollar:
            try:
                with open(yol, "rb") as f:
                    dosyalar.append((os.path.basename(yol), f.read()))
            except Exception:
                continue
        onbellek[anahtar] = dosyalar
    return onbellek[anahtar]


def kampanya_gorselleri(kampanya, onbellek=None):
    """Kampanyanın mail içi görselleri: ([(ad, bytes)], link)."""
    onbellek = onbellek if onbellek is not None else {}
    if kampanya.id not in onbellek:
        try:
            j = json.loads(kampanya.gorseller or "{}")
        except Exception:
            j = {}
        dosyalar = []
        for yol in j.get("yollar", []):
            try:
                with open(yol, "rb") as f:
                    dosyalar.append((os.path.basename(yol), f.read()))
            except Exception:
                continue
        onbellek[kampanya.id] = (dosyalar, j.get("link", ""))
    return onbellek[kampanya.id]


def _takip_iptal_mi(s, mesaj):
    """Takip maili gitmeden önce: müşteri bu arada yanıt verdi mi?"""
    if mesaj.adim == 0:
        return False
    ilk = s.scalar(select(Mesaj.gonderilme).where(Mesaj.kampanya_id == mesaj.kampanya_id,
                                                   Mesaj.musteri_id == mesaj.musteri_id, Mesaj.adim == 0))
    return s.scalar(select(func.count()).select_from(Yanit).where(
        Yanit.musteri_id == mesaj.musteri_id, Yanit.tur.in_(["yanit", "cikmak_istiyor", "geri_dondu"]),
        Yanit.tarama >= (ilk or datetime(2000, 1, 1)))) > 0


def kuyrugu_isle(s, kullanici_id=None, max_adet=50, bekleme=None, saat_penceresini_yoksay=False, ilerleme=None,
                 durdur=None):
    """Zamanı gelen mailleri gönderir. kullanici_id verilirse sadece o kullanıcının kuyruğu.
    Döner: Counter (gonderildi, basarisiz, iptal, pencere_disi, limit, hesap_yok)"""
    from .gonderim_yetkisi import engel
    sebep = engel(s)
    if sebep:            # gönderim yetkisi diğer uygulamada → hiçbir mailin durumuna dokunma
        raise RuntimeError(sebep)
    rapor = Counter()
    genel_bekleme = float(ayar_oku(s, "bekleme_saniye", "4"))   # kampanyada ayar yoksa bu kullanılır
    # Yarıda kalmış (servis çökmüş) mailleri tekrar göndermek yerine işaretle → mükerrer gönderim olmasın
    s.execute(update(Mesaj).where(Mesaj.durum == "gonderiliyor", Mesaj.planlanan < simdi() - timedelta(minutes=15))
              .values(durum="basarisiz", hata="Gönderim yarıda kaldı; alıcıya ulaşıp ulaşmadığını kontrol edin."))
    s.commit()

    sorgu = (select(Mesaj).join(Kampanya).where(Mesaj.durum == "kuyrukta", Mesaj.planlanan <= simdi(),
                                                 Kampanya.durum == "aktif")
             .order_by(Mesaj.planlanan, Mesaj.id))
    if kullanici_id:
        sorgu = sorgu.where(Mesaj.sahip_id == kullanici_id)
    mesajlar = s.scalars(sorgu).all()
    kara = set(s.scalars(select(KaraListe.eposta)))
    graph = graph_istemcisi(s)
    logolar = {}
    depo = PaketDeposu.yukle(s)
    ek_onbellek, gorsel_onbellek = {}, {}
    gondericiler, kalan_hak = {}, {}
    toplam = 0

    for mesaj in mesajlar:
        if toplam >= max_adet or (durdur and durdur()):
            break
        sahip = mesaj.sahip_id
        hesap = s.scalar(select(MailHesabi).where(MailHesabi.kullanici_id == sahip))
        if not hesap or not hesap.eposta or not hesap.gonderim_ok:
            rapor["hesap_yok"] += 1
            continue
        m = mesaj.musteri
        if mesaj.alici.lower() in kara or m.durum in ("cikti", "gecersiz"):
            mesaj.durum, mesaj.hata = "iptal", "Kara listede / listeden çıktı"
            rapor["iptal"] += 1
            s.commit()
            continue
        if _takip_iptal_mi(s, mesaj):
            mesaj.durum, mesaj.hata = "iptal", "Müşteri yanıt verdi, takip maili gerekmedi"
            rapor["iptal"] += 1
            s.commit()
            continue
        if not saat_penceresini_yoksay and not gonderim_penceresinde_mi(mesaj.kampanya, mesaj.dil, m.ulke):
            rapor["pencere_disi"] += 1
            continue
        if sahip not in kalan_hak:
            kalan_hak[sahip] = hesap.gunluk_limit - bugun_ulasilan_alici(s, sahip)
        alici_sayisi = 1 + len([x for x in mesaj.cc.split(";") if x]) + len([x for x in mesaj.bcc.split(";") if x])
        if alici_sayisi > kalan_hak[sahip]:
            rapor["limit"] += 1
            continue

        # Mesajı "kilitle": aynı anda başka bir işlem (worker / başka sekme) göndermesin
        kilit = s.execute(update(Mesaj).where(Mesaj.id == mesaj.id, Mesaj.durum == "kuyrukta")
                          .values(durum="gonderiliyor", planlanan=simdi())).rowcount
        s.commit()
        if not kilit:
            continue
        s.refresh(mesaj)

        try:
            if sahip not in gondericiler:
                gondericiler[sahip] = gonderici_ac(hesap, graph)
            paket = depo.al(mesaj.dil) or depo.al("en")
            if not mesaj.ref_kodu:
                mesaj.ref_kodu = ref_kodu_uret()
            msg_id = yeni_message_id(hesap.eposta, mesaj.ref_kodu)
            cc = [x for x in mesaj.cc.split(";") if x]
            bcc = [x for x in mesaj.bcc.split(";") if x]
            msg = mime_olustur(
                gonderen_eposta=hesap.eposta, gorunen_ad=hesap.gorunen_ad, alici=mesaj.alici, cc=cc, konu=mesaj.konu,
                paragraflar=mesaj.paragraf_listesi, dil=mesaj.dil, imza=imza_bilgisi(hesap, paket, mesaj.dil),
                ret_metni=paket.get("ret_metni", ""), message_id=msg_id, ust_message_id=mesaj.ust_message_id,
                ekler=_ekleri_oku(mesaj.kampanya, mesaj.dil, ek_onbellek) if mesaj.adim == 0 else [],
                logo=logolar.setdefault(mesaj.sahip_id, logo_bytes(mesaj.sahip_id)), ref=mesaj.ref_kodu,
                gorseller=kampanya_gorselleri(mesaj.kampanya, gorsel_onbellek)[0] if mesaj.adim == 0 else (),
                gorsel_link=kampanya_gorselleri(mesaj.kampanya, gorsel_onbellek)[1],
                okundu_iste=bool(mesaj.kampanya.okundu_bilgisi))
            try:
                gondericiler[sahip].sendmail(hesap.eposta, [mesaj.alici] + cc + bcc, msg.as_string())
            except (smtplib.SMTPServerDisconnected, socket.error):
                gondericiler[sahip] = gonderici_ac(hesap, graph)     # bağlantı koptuysa bir kez yeniden dene
                gondericiler[sahip].sendmail(hesap.eposta, [mesaj.alici] + cc + bcc, msg.as_string())
            mesaj.durum, mesaj.gonderilme, mesaj.message_id, mesaj.hata = "gonderildi", simdi(), msg_id, ""
            m.son_temas = simdi()
            kalan_hak[sahip] -= alici_sayisi
            rapor["gonderildi"] += 1
        except smtplib.SMTPRecipientsRefused as e:
            mesaj.durum, mesaj.hata = "basarisiz", f"Alıcı reddedildi: {e}"
            rapor["basarisiz"] += 1
        except Exception as e:
            mesaj.durum, mesaj.hata = "basarisiz", str(e)[:500]
            rapor["basarisiz"] += 1
            gondericiler.pop(sahip, None)
        s.commit()
        toplam += 1
        if ilerleme:
            ilerleme(toplam, mesaj)
        # Mailler arası bekleme: elle verilen > kampanya ayarı > genel ayar (+0-1 sn rastgele, robot gibi görünmesin)
        sn = bekleme if bekleme is not None else (mesaj.kampanya.bekleme_saniye or genel_bekleme)
        if sn:
            time.sleep(sn + random.uniform(0, 1))

    # Microsoft 365 / Outlook ile gönderimde sunucu Message-ID'yi değiştirebilir: gerçek kimliği okuyup kaydet
    # (yanıtlar bu gerçek kimliği taşır → takip kodu eşleştirmesi bu hesaplarda da çalışır)
    for g in gondericiler.values():
        if hasattr(g, "gercek_kimlikler"):
            try:
                for bizim, gercek in g.gercek_kimlikler().items():
                    s.execute(update(Mesaj).where(Mesaj.message_id == bizim).values(message_id=gercek))
                s.commit()
            except Exception:
                s.rollback()
    for g in gondericiler.values():
        try:
            g.quit()
        except Exception:
            pass
    return rapor


def ornek_gonder(s, kullanici_id, mesaj, ekler=(), gorseller=(), gorsel_link=""):
    """Taslağı satışçının kendi adresine [TEST] olarak gönderir (kayda geçmez)."""
    hesap = s.scalar(select(MailHesabi).where(MailHesabi.kullanici_id == kullanici_id))
    if not hesap or not hesap.gonderim_ok:
        raise RuntimeError("Önce Hesabım sayfasından mail hesabınızı kaydedip test edin.")
    paket = PaketDeposu.yukle(s).al(mesaj.dil) or PaketDeposu.yukle(s).al("en")
    msg = mime_olustur(gonderen_eposta=hesap.eposta, gorunen_ad=hesap.gorunen_ad, alici=hesap.eposta, cc=[],
                       konu=f"[TEST → {mesaj.alici}] {mesaj.konu}", paragraflar=mesaj.paragraf_listesi, dil=mesaj.dil,
                       imza=imza_bilgisi(hesap, paket, mesaj.dil), ret_metni=paket.get("ret_metni", ""),
                       message_id=yeni_message_id(hesap.eposta), logo=logo_bytes(kullanici_id), ekler=tuple(ekler),
                       gorseller=tuple(gorseller), gorsel_link=gorsel_link)
    g = gonderici_ac(hesap, graph_istemcisi(s))
    g.sendmail(hesap.eposta, [hesap.eposta], msg.as_string())
    g.quit()


# ------------------------------------------------------------------
# 🔁 OTOMATİK TAKİP
# ------------------------------------------------------------------
def takipleri_planla(s, kullanici_id=None):
    """Yanıt gelmeyen müşterilere, kampanyadaki gün ayarına göre takip maili hazırlayıp kuyruğa koyar."""
    depo = PaketDeposu.yukle(s)
    kara = set(s.scalars(select(KaraListe.eposta)))
    sorgu = select(Kampanya).where(Kampanya.durum == "aktif", Kampanya.takip_aktif == True)  # noqa: E712
    if kullanici_id:
        sorgu = sorgu.where(Kampanya.sahip_id == kullanici_id)
    olusan = 0
    for k in s.scalars(sorgu).all():
        mesajlar = s.scalars(select(Mesaj).where(Mesaj.kampanya_id == k.id)).all()
        musteri_mesaj = {}
        for m in mesajlar:
            musteri_mesaj.setdefault(m.musteri_id, []).append(m)
        for musteri_id, liste in musteri_mesaj.items():
            ilk = next((x for x in liste if x.adim == 0), None)
            if not ilk or ilk.durum != "gonderildi":
                continue
            son = max(liste, key=lambda x: x.adim)
            if son.durum != "gonderildi" or son.adim >= k.takip_sayisi:
                continue
            if son.gonderilme > simdi() - timedelta(days=k.takip_gun):
                continue
            musteri = ilk.musteri
            if musteri.durum in ("cikti", "gecersiz", "firsat") or musteri.eposta in kara:
                continue
            yanit_var = s.scalar(select(func.count()).select_from(Yanit).where(
                Yanit.musteri_id == musteri_id, Yanit.tur.in_(["yanit", "cikmak_istiyor", "geri_dondu"]),
                Yanit.tarama >= ilk.gonderilme)) > 0
            if yanit_var:
                continue
            paket = depo.al(ilk.dil) or depo.al("en")
            konu, paragraflar = takip_icerigi(musteri, paket, ilk.konu, son.adim + 1)
            s.add(Mesaj(kampanya_id=k.id, musteri_id=musteri_id, sahip_id=k.sahip_id, adim=son.adim + 1, dil=ilk.dil,
                        alici=ilk.alici, cc=ilk.cc, bcc=ilk.bcc, konu=konu,
                        paragraflar=json.dumps(paragraflar, ensure_ascii=False), durum="kuyrukta", planlanan=simdi(),
                        ust_message_id=ilk.message_id, ref_kodu=ilk.ref_kodu or ref_kodu_uret()))
            olusan += 1
    s.commit()
    kampanyalari_tamamla(s)
    return olusan


def kampanyalari_tamamla(s):
    """Kuyruğunda mail kalmayan ve takip beklemeyen kampanyaları 'tamamlandı' yapar."""
    for k in s.scalars(select(Kampanya).where(Kampanya.durum == "aktif")).all():
        bekleyen = s.scalar(select(func.count()).select_from(Mesaj).where(
            Mesaj.kampanya_id == k.id, Mesaj.durum.in_(["taslak", "kuyrukta", "gonderiliyor"])))
        if bekleyen:
            continue
        if k.takip_aktif:
            son_gonderim = s.scalar(select(func.max(Mesaj.gonderilme)).where(Mesaj.kampanya_id == k.id))
            if son_gonderim and son_gonderim > simdi() - timedelta(days=k.takip_gun + 1):
                continue      # hâlâ takip maili çıkabilir
        k.durum = "tamamlandi"
    s.commit()


# ------------------------------------------------------------------
# 📬 GELEN KUTUSU TARAMASI
# ------------------------------------------------------------------
def gelen_kutusunu_tara(s, kullanici_id, gun=14, klasorler=("INBOX",), kayit=None):
    """Döner: (yeni_kayit_sayisi, Counter(tur), kara_listeye_eklenen, uyarilar)"""
    hesap = s.scalar(select(MailHesabi).where(MailHesabi.kullanici_id == kullanici_id))
    if not hesap or not hesap.eposta:
        raise RuntimeError("Mail hesabı tanımlı değil (Hesabım sayfası).")
    kullanici = hesap.eposta
    if hesap.son_tarama and kayit is None:
        gun = min(gun, max(2, (simdi() - hesap.son_tarama).days + 2))
    # Eşleştirme haritaları: Message-ID → (alıcı, mesaj id) ve adres → (adres, son mesaj id)
    msgid_map, adres_map = {}, {}
    for mid, alici, mesaj_id, ref in s.execute(select(Mesaj.message_id, Mesaj.alici, Mesaj.id, Mesaj.ref_kodu).where(
            Mesaj.sahip_id == kullanici_id, Mesaj.durum == "gonderildi")):
        if mid:
            msgid_map[mid.strip("<>").lower()] = (alici.lower(), mesaj_id)
        if ref:
            msgid_map["ref:" + ref.lower()] = (alici.lower(), mesaj_id)
        adres_map[alici.lower()] = (mesaj_id)
    for eposta, in s.execute(select(Musteri.eposta).where(Musteri.sahip_id == kullanici_id, Musteri.eposta != None)):  # noqa: E711
        adres_map.setdefault(eposta.lower(), None)
    # Alan adı haritası: info@firma.com'a gönderip yanıtın ahmet@firma.com'dan gelmesi (ücretsiz/kendi alanlarımız hariç)
    kendi = kendi_alan_adlarimiz(s)
    musteri_son_mesaj = {}
    for mid_, musteri_id, alici in s.execute(select(Mesaj.id, Mesaj.musteri_id, Mesaj.alici).where(
            Mesaj.sahip_id == kullanici_id, Mesaj.durum == "gonderildi").order_by(Mesaj.gonderilme)):
        musteri_son_mesaj[musteri_id] = (alici.lower(), mid_)
    for m in s.scalars(select(Musteri).where(Musteri.id.in_(list(musteri_son_mesaj)))):
        hedef = musteri_son_mesaj[m.id]
        for adres in [m.eposta or ""] + [x for x in (m.ek_epostalar or "").split(";") if x]:
            if "@" not in adres:
                continue
            alan = adres.split("@", 1)[1].lower()
            if alan in UCRETSIZ_DOMAINLER or alan in kendi:
                continue
            adres_map.setdefault(adres.lower(), hedef[1])
            adres_map["@" + alan] = hedef
    mevcut_ids = set(s.scalars(select(Yanit.gelen_id)))
    desenler = gelen_mod.cikis_desenleri(PaketDeposu.yukle(s).tum_cikis_kelimeleri())
    kara_adaylari, uyarilar = [], []
    yontem = okuma_yolu(hesap)
    if not yontem:
        raise RuntimeError("Yanıt okuma kapalı (Hesabım → Yanıt okuma).")
    if yontem in ("outlook", "web"):
        from .posta_kaynaklari import ham_mesajlar
        profil = os.path.join(VERI_KLASORU, "tarayici", str(kullanici_id))
        hamlar, hata = ham_mesajlar(yontem, hesap, profil, gun, kayit)
        if hata:
            hesap.takip_ok, hesap.okuma_hata = False, hata[:500]
            s.commit()
            raise RuntimeError(hata)
        kayitlar = gelen_mod.ham_isle(hamlar, kullanici, msgid_map, adres_map, mevcut_ids, kara_adaylari, desenler)
        hesap.takip_ok, hesap.okuma_hata = True, ""
    elif yontem == "graph":
        kl = ["inbox" if k.upper() == "INBOX" else k for k in klasorler]
        kayitlar = gelen_mod.graph_tara(graph_istemcisi(s), kullanici, kl, gun, msgid_map, adres_map, mevcut_ids,
                                        kara_adaylari, uyarilar, desenler)
    else:
        kayitlar = gelen_mod.imap_tara(hesap.imap_host, hesap.imap_port, kullanici, coz(hesap.sifre_sifreli),
                                       list(klasorler), gun, msgid_map, adres_map, mevcut_ids, kara_adaylari,
                                       uyarilar, desenler)
    musteri_map = {m.eposta: m for m in s.scalars(select(Musteri).where(Musteri.sahip_id == kullanici_id)) if m.eposta}
    turler = Counter()
    for k in kayitlar:
        alici = k["alici"].lower()
        m = musteri_map.get(alici) or musteri_map.get(k["kimden"].lower())
        mesaj_id = k["firma"] if isinstance(k["firma"], int) else None
        try:
            alinma = datetime.fromisoformat(k["alindi"]).astimezone(timezone.utc).replace(tzinfo=None) if k["alindi"] else None
        except Exception:
            alinma = None
        s.add(Yanit(sahip_id=kullanici_id, musteri_id=m.id if m else None, mesaj_id=mesaj_id, gelen_id=k["gelen_id"],
                    kimden=k["kimden"], tur=k["tur"], konu=k["konu"][:500], ozet=k["ozet"], eslesme=k["eslesme"],
                    alinma=alinma, durum="yeni" if k["tur"] in ("yanit", "cikmak_istiyor") else "okundu"))
        turler[k["tur"]] += 1
        if k["tur"] == "okundu" and mesaj_id:            # okundu bilgisi → mailin okunma zamanı (Takip'te görünür)
            okunan = s.get(Mesaj, mesaj_id)
            if okunan and not okunan.okundu:
                okunan.okundu = alinma or simdi()
            continue
        if m and k["eslesme"] == "alan adı" and k["kimden"].lower() not in (m.ek_epostalar or "").lower():
            m.ek_epostalar = ";".join(x for x in [m.ek_epostalar, k["kimden"].lower()] if x)   # yeni kişiyi öğren
        if m:
            if k["tur"] == "yanit" and m.durum == "aktif":
                m.durum = "yanit_verdi"
            elif k["tur"] == "cikmak_istiyor":
                m.durum = "cikti"
            elif k["tur"] == "geri_dondu" and "KALICI" in k["ozet"]:
                m.durum = "gecersiz"
            if k["tur"] in ("yanit", "cikmak_istiyor", "geri_dondu"):
                # Bekleyen takip maillerini iptal et (ilk mailler dahil, çıkma/bounce'ta)
                kosul = [Mesaj.musteri_id == m.id, Mesaj.durum.in_(["kuyrukta", "taslak"])]
                if k["tur"] == "yanit":
                    kosul.append(Mesaj.adim > 0)
                s.execute(update(Mesaj).where(*kosul).values(durum="iptal", hata=f"Müşteriden {k['tur']} geldi"))
    eklenen = sum(kara_listeye_ekle(s, a, sebep, kullanici_id) for a, sebep in kara_adaylari)
    hesap.son_tarama = simdi()
    kaydet_islem(s, kullanici_id, "gelen_tarama", f"{dict(turler)} kara={eklenen}")
    s.commit()
    return len(kayitlar), turler, eklenen, uyarilar


def okuma_yolu(hesap):
    """IMAP kullanılmıyor: yanıtlar Outlook masaüstü ya da Outlook web'den okunur ("yapay IMAP").
    Microsoft 365 (Graph) yetkisi verilmişse o kullanılır. 'imap' sadece elle seçilirse (geliştirici/test)."""
    if hesap.okuma_yontemi in ("outlook", "web", "imap"):
        return hesap.okuma_yontemi
    if hesap.saglayici == "graph" and hesap.takip_ok:
        return "graph"
    return "outlook"                # tarama sadece elle başlatılır (worker taramaz)


def okumayi_kapat_tek_sefer(s):
    """Outlook masaüstü taraması herkeste kendiliğinden açılmıştı; Outlook'u yormasın diye bir kez kapatılır."""
    from .db import ayar_oku, ayar_yaz
    if ayar_oku(s, "okuma_kapat_2026_11"):
        return
    s.execute(update(MailHesabi).where(MailHesabi.okuma_yontemi == "outlook").values(okuma_yontemi="kapali"))
    ayar_yaz(s, "okuma_kapat_2026_11", "1")
    s.commit()


def kendi_alan_adlarimiz(s):
    alanlar = {"gokerplast.com", "gokerplast.com.tr"}
    for (e,) in s.execute(select(MailHesabi.eposta)):
        if e and "@" in e:
            alanlar.add(e.split("@", 1)[1].lower())
    return alanlar


def tum_hesaplari_tara(s, gun=14):
    sonuc = {}
    for h in s.scalars(select(MailHesabi).where(MailHesabi.eposta != "")).all():
        if not okuma_yolu(h):
            continue
        try:
            sonuc[h.kullanici_id] = gelen_kutusunu_tara(s, h.kullanici_id, gun)[:2]
        except Exception as e:
            s.rollback()
            sonuc[h.kullanici_id] = f"hata: {e}"
    return sonuc
