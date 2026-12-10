"""Müşteri ilişkileri: siparişler (yeniden sipariş tahmini), görüşmeler, hatırlatmalar, günlük özet maili,
müşteri zaman çizelgesi ve kampanya sonuç hunisi. Arayüz ve arka plan servisi ortak kullanır."""
import json
import re
import statistics
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import pandas as pd
from sqlalchemy import func, select

from .config import ZAMAN_DILIMI
from .db import (Gorusme, Hatirlatma, Kampanya, Kullanici, MailHesabi, Mesaj, Musteri, Siparis, Yanit, ayar_oku,
                 kaydet_islem, simdi)

from .kisi import URUN_KODU_RE, tarih_iso, urun_kalemleri

TZ = ZoneInfo(ZAMAN_DILIMI)

GORUSME_TURLERI = {"telefon": "📞 Telefon", "ziyaret": "🚗 Ziyaret", "toplanti": "💻 Online toplantı",
                   "eposta": "✉️ E-posta", "whatsapp": "💬 WhatsApp", "fuar": "🏛️ Fuar"}
KAYIT_TURLERI = {**GORUSME_TURLERI, "takip": "📋 Takip"}       # geçmişte gösterim için (takip güncellemeleri dahil)
GORUSME_SONUCLARI = {"olumlu": "🟢 Olumlu", "notr": "⚪ Nötr", "olumsuz": "🔴 Olumsuz", "teklif": "📄 Teklif istendi",
                     "siparis": "🛒 Sipariş alındı", "ulasilamadi": "📵 Ulaşılamadı"}
HATIRLATMA_KAYNAK = {"elle": "✍️ Elle", "yanit": "💬 Yanıt geldi", "firsat": "⭐ Fırsat takibi",
                     "siparis_dongusu": "🔄 Sipariş zamanı", "gorusme": "📞 Görüşme takibi",
                     "takip": "📋 Takip aksiyonu", "yanitsiz": "📞 Yanıtsız mail"}


def bugun():
    return datetime.now(TZ).date()


def _sayi(v):
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return 0.0
    if isinstance(v, (int, float)):
        return float(v)
    t = re.sub(r"[^\d,.\-]", "", str(v))
    if not t:
        return 0.0
    if "," in t and "." in t:                       # 1.234,56 (TR) ya da 1,234.56 (EN)
        t = t.replace(".", "").replace(",", ".") if t.rfind(",") > t.rfind(".") else t.replace(",", "")
    elif "," in t:
        t = t.replace(",", ".") if len(t.split(",")[-1]) != 3 else t.replace(",", "")
    elif "." in t and (t.count(".") > 1 or len(t.split(".")[-1]) == 3):
        t = t.replace(".", "")                      # 12.500 / 1.250.000 → binlik ayıracı (Türkçe)
    try:
        return float(t)
    except ValueError:
        return 0.0


# ------------------------------------------------------------------
# 🛒 SİPARİŞLER
# ------------------------------------------------------------------
from .kisi import firma_anahtari as _firma_anahtari  # noqa: E402


def siparisleri_ice_aktar(s, kullanici_id, df, kolon, yonetici=False):
    """ERP / Excel'den sipariş aktarır. Satır bazlı (her ürün bir satır) dosyalar belge no + müşteri ile gruplanır.
    Müşteri önce e-postadan, bulunamazsa firma adından eşleştirilir. Döner: (rapor, eşleşmeyen firmalar)"""
    q = select(Musteri) if yonetici else select(Musteri).where(Musteri.sahip_id == kullanici_id)
    musteriler = s.scalars(q).all()
    eposta_map = {m.eposta: m for m in musteriler if m.eposta}
    firma_map = {}
    for m in musteriler:
        for ad in (m.firma_ham, m.firma):
            if _firma_anahtari(ad):
                firma_map.setdefault(_firma_anahtari(ad), m)

    def hucre(r, k):
        c = kolon.get(k)
        if not c:
            return ""
        v = r.get(c, "")
        return "" if v is None or (isinstance(v, float) and pd.isna(v)) else v

    gruplar = defaultdict(lambda: {"tutar": 0.0, "kalemler": Counter(), "metin": [], "para": ""})
    rapor, eslesmeyen = Counter(), Counter()
    for _, r in df.iterrows():
        eposta = str(hucre(r, "eposta")).strip().lower()
        m = eposta_map.get(eposta) if eposta else None
        if not m:
            m = firma_map.get(_firma_anahtari(str(hucre(r, "firma"))))
        if not m:
            ad = str(hucre(r, "firma") or eposta or "?").strip()
            eslesmeyen[ad] += 1
            rapor["eslesmedi"] += 1
            continue
        t = tarih_iso(hucre(r, "tarih"))
        if not t:
            rapor["tarih_yok"] += 1
            continue
        belge = str(hucre(r, "belge_no")).strip()
        g = gruplar[(m.id, belge or t)]
        g.update(musteri=m, tarih=t, belge=belge)
        g["tutar"] += _sayi(hucre(r, "tutar"))
        g["para"] = g["para"] or str(hucre(r, "para_birimi")).strip().upper()[:8]
        urun = str(hucre(r, "urun")).strip()
        adet = _sayi(hucre(r, "adet"))
        if urun:
            g["metin"].append(urun + (f" ({int(adet):,} adet)".replace(",", ".") if adet else ""))
            if adet:
                kod = re.search(URUN_KODU_RE, urun)
                if kod:
                    g["kalemler"][kod.group(1).replace(" ", "")] += int(adet)
            else:
                for kod, n in urun_kalemleri(urun):
                    g["kalemler"][kod] += n

    mevcut = {(x.musteri_id, x.belge_no or x.tarih, x.tutar) for x in s.scalars(select(Siparis))}
    mevcut_belge = {(x.musteri_id, x.belge_no) for x in s.scalars(select(Siparis)) if x.belge_no}
    degisen = set()
    for (mid, _), g in gruplar.items():
        if (g["belge"] and (mid, g["belge"]) in mevcut_belge) or (mid, g["belge"] or g["tarih"], round(g["tutar"], 2)) in mevcut:
            rapor["zaten_var"] += 1
            continue
        sp = Siparis(musteri_id=mid, sahip_id=g["musteri"].sahip_id, tarih=g["tarih"], belge_no=g["belge"],
                     tutar=round(g["tutar"], 2), para_birimi=g["para"] or "TRY",
                     urunler=json.dumps(list(g["kalemler"].items())), urun_metni=" + ".join(g["metin"])[:2000],
                     kaynak="excel", kampanya_id=kampanya_atfi(s, mid, g["tarih"]))
        s.add(sp)
        degisen.add(mid)
        rapor["eklendi"] += 1
    s.flush()
    for mid in degisen:
        musteri_son_siparisi_guncelle(s, mid)
    kaydet_islem(s, kullanici_id, "siparis_ice_aktar", dict(rapor))
    s.commit()
    return rapor, eslesmeyen


def siparis_ekle(s, kullanici_id, musteri, tarih, tutar=0.0, para="TRY", urun_metni="", belge_no="", notlar=""):
    sp = Siparis(musteri_id=musteri.id, sahip_id=musteri.sahip_id, tarih=tarih, tutar=float(tutar or 0),
                 para_birimi=para, urun_metni=urun_metni, belge_no=belge_no, notlar=notlar, kaynak="elle",
                 urunler=json.dumps(urun_kalemleri(urun_metni) or
                                    [[k.replace(" ", ""), 0] for k in re.findall(URUN_KODU_RE, urun_metni)]),
                 kampanya_id=kampanya_atfi(s, musteri.id, tarih))
    s.add(sp)
    s.flush()
    musteri_son_siparisi_guncelle(s, musteri.id)
    if musteri.durum in ("yanit_verdi", "firsat"):
        musteri.durum = "aktif"          # sipariş geldi → fırsat kapandı
    kaydet_islem(s, kullanici_id, "siparis_ekle", f"{musteri.eposta} {tarih} {tutar}")
    s.commit()
    return sp


def musteri_son_siparisi_guncelle(s, musteri_id):
    """Müşteri kartındaki 'son sipariş' alanları kampanya maillerinde kullanılır → en güncel siparişle eşitle."""
    son = s.scalar(select(Siparis).where(Siparis.musteri_id == musteri_id).order_by(Siparis.tarih.desc(), Siparis.id.desc()))
    if not son:
        return
    m = s.get(Musteri, musteri_id)
    if not m.son_siparis or son.tarih >= m.son_siparis:
        m.son_siparis = son.tarih
        if son.urunler and son.urunler != "[]":
            m.son_urunler = son.urunler


def kampanya_atfi(s, musteri_id, tarih_iso_, gun=None):
    """Sipariş, öncesindeki X gün içinde gönderilmiş bir kampanya mailinden mi geldi? (sonuç hunisi için)"""
    gun = gun or int(ayar_oku(s, "atif_gun", "60"))
    try:
        t = datetime.fromisoformat(tarih_iso_)
    except ValueError:
        return None
    return s.scalar(select(Mesaj.kampanya_id).where(
        Mesaj.musteri_id == musteri_id, Mesaj.durum == "gonderildi", Mesaj.gonderilme <= t + timedelta(days=1),
        Mesaj.gonderilme >= t - timedelta(days=gun)).order_by(Mesaj.gonderilme.desc()).limit(1))


def siparis_dongusu(tarihler, varsayilan_dongu=180, bugun_=None):
    """Sipariş tarihlerinden müşterinin alım döngüsünü çıkarır.
    - 2+ sipariş: ardışık siparişler arasındaki günlerin MEDYANI (tek bir uç değer tahmini bozmasın)
    - 1 sipariş: varsayılan döngü (ayarlanabilir), 'tahmini' olarak işaretlenir
    Döner: dict(sayi, dongu_gun, kesin, son, beklenen, kalan_gun)"""
    bugun_ = bugun_ or bugun()
    gunler = sorted({date.fromisoformat(t) for t in tarihler if t})
    if not gunler:
        return None
    araliklar = [(b - a).days for a, b in zip(gunler, gunler[1:]) if (b - a).days >= 7]   # aynı hafta = aynı sipariş
    kesin = len(araliklar) >= 1
    dongu = int(statistics.median(araliklar)) if kesin else int(varsayilan_dongu)
    beklenen = gunler[-1] + timedelta(days=dongu)
    return {"sayi": len(gunler), "dongu_gun": dongu, "kesin": kesin, "son": gunler[-1], "beklenen": beklenen,
            "kalan_gun": (beklenen - bugun_).days}


def dongu_tablosu(s, sahip_idler=None):
    """Tüm müşteriler için beklenen sipariş tarihleri (siparişi olanlar)."""
    q = select(Siparis.musteri_id, Siparis.tarih)
    if sahip_idler is not None:
        q = q.where(Siparis.sahip_id.in_(sahip_idler))
    tarihler = defaultdict(list)
    for mid, t in s.execute(q):
        tarihler[mid].append(t)
    # Müşteri kartındaki 'son sipariş' (Excel'den gelen) de bir sipariş sayılır
    q2 = select(Musteri).where(Musteri.son_siparis != "")
    if sahip_idler is not None:
        q2 = q2.where(Musteri.sahip_id.in_(sahip_idler))
    musteriler = {m.id: m for m in s.scalars(q2)}
    for mid, m in musteriler.items():
        if m.son_siparis not in tarihler[mid]:
            tarihler[mid].append(m.son_siparis)
    eksik = set(tarihler) - set(musteriler)
    if eksik:
        musteriler.update({m.id: m for m in s.scalars(select(Musteri).where(Musteri.id.in_(eksik)))})
    varsayilan = int(ayar_oku(s, "varsayilan_dongu", "180"))
    sonuc = []
    for mid, t in tarihler.items():
        d = siparis_dongusu(t, varsayilan)
        if d and mid in musteriler:
            sonuc.append((musteriler[mid], d))
    return sorted(sonuc, key=lambda x: x[1]["kalan_gun"])


# ------------------------------------------------------------------
# 📞 GÖRÜŞMELER
# ------------------------------------------------------------------
def gorusme_ekle(s, kullanici_id, musteri, tur, konu, notlar, sonuc, tarih=None, sonraki_tarih=None, sonraki_baslik=""):
    g = Gorusme(musteri_id=musteri.id, sahip_id=musteri.sahip_id, tur=tur, konu=konu, notlar=notlar, sonuc=sonuc,
                tarih=tarih or simdi())
    s.add(g)
    musteri.son_temas = max(musteri.son_temas or datetime(2000, 1, 1), g.tarih)
    if sonuc in ("teklif", "olumlu") and musteri.durum in ("aktif", "yanit_verdi"):
        musteri.durum = "firsat"
    s.flush()
    # Takip tablosuyla senkron: durum ilerler, sonraki adım = takip aksiyonu (tek hatırlatma)
    from .toplu import SONUC_TAKIP, _aksiyon_hatirlatmasi
    yeni_durum = SONUC_TAKIP.get(sonuc)
    if tur != "takip" and yeni_durum and (musteri.takip_durum in ("", None, "Mail gönderildi", "Gönderim bekliyor",
                                                                  "İletişime geçildi") or sonuc != "notr"):
        musteri.takip_durum = yeni_durum
    musteri.takip_gizli = False
    if sonraki_tarih:
        musteri.sonraki_aksiyon = (sonraki_baslik or "Görüşme takibi").replace(f"{musteri.firma}: ", "")[:300]
        musteri.aksiyon_tarihi = (sonraki_tarih.isoformat() if hasattr(sonraki_tarih, "isoformat") else str(sonraki_tarih))[:10]
        _aksiyon_hatirlatmasi(s, musteri)
    kaydet_islem(s, kullanici_id, "gorusme_ekle", f"{musteri.eposta} {tur} {sonuc}")
    s.commit()
    return g


# ------------------------------------------------------------------
# 📅 HATIRLATMALAR
# ------------------------------------------------------------------
def hatirlatma_ekle(s, sahip_id, baslik, vade, musteri_id=None, aciklama="", kaynak="elle", anahtar=None,
                    oncelik="normal"):
    """anahtar verilirse aynı otomatik hatırlatma ikinci kez açılmaz (kapatılmış olsa bile)."""
    if anahtar and s.scalar(select(Hatirlatma.id).where(Hatirlatma.anahtar == anahtar)):
        return None
    vade = vade.isoformat() if isinstance(vade, (date, datetime)) else str(vade)
    h = Hatirlatma(sahip_id=sahip_id, musteri_id=musteri_id, baslik=baslik[:300], aciklama=aciklama, vade=vade[:10],
                   kaynak=kaynak, anahtar=anahtar, oncelik=oncelik)
    s.add(h)
    s.flush()
    return h


def hatirlatma_durum(s, h, durum=None, ertele_gun=None):
    if ertele_gun:
        h.vade = (max(date.fromisoformat(h.vade), bugun()) + timedelta(days=ertele_gun)).isoformat()
    if durum:
        h.durum = durum
        h.tamamlanma = simdi() if durum == "tamam" else None
    if h.anahtar and h.anahtar.startswith("aksiyon:") and h.musteri_id:      # Takip tablosundaki aksiyonla eşle
        m = s.get(Musteri, h.musteri_id)
        if m:
            if durum in ("tamam", "iptal"):
                m.aksiyon_tarihi = ""
                if durum == "tamam":
                    m.sonraki_aksiyon, m.son_temas = "", simdi()
            elif ertele_gun:
                m.aksiyon_tarihi = h.vade
    s.commit()


def otomatik_hatirlatmalar(s):
    """Arka plan servisi düzenli çağırır. Döner: açılan hatırlatma sayısı."""
    acilan = 0
    bg = bugun()
    # 1) Yeni gelen yanıtlar → bugün dönüş yap
    for y in s.scalars(select(Yanit).where(Yanit.tur == "yanit", Yanit.durum == "yeni")):
        firma = (y.musteri.firma if y.musteri else "") or y.kimden
        if hatirlatma_ekle(s, y.sahip_id, f"💬 {firma} yanıt verdi — dönüş yapın", bg, y.musteri_id,
                           aciklama=(y.ozet or "")[:500], kaynak="yanit", anahtar=f"yanit:{y.id}", oncelik="yuksek"):
            acilan += 1
    # 2) Fırsat işaretlenen yanıtlar → 3 gün sonra teklif takibi
    for y in s.scalars(select(Yanit).where(Yanit.durum == "firsat")):
        firma = (y.musteri.firma if y.musteri else "") or y.kimden
        if hatirlatma_ekle(s, y.sahip_id, f"⭐ {firma}: teklif / fırsat takibi", bg + timedelta(days=3), y.musteri_id,
                           aciklama=(y.ozet or "")[:500], kaynak="firsat", anahtar=f"firsat:{y.id}", oncelik="yuksek"):
            acilan += 1
    # 3) Mail attık, takip mailleri de bitti, hâlâ yanıt yok → telefonla ara
    if ayar_oku(s, "yanitsiz_hatirlatma", "1") == "1":
        acilan += yanitsiz_hatirlatmalari(s, bg)
    # 4) Sipariş döngüsü: beklenen tarihe X gün kala (30 güne kadar gecikmişler dahil)
    once = int(ayar_oku(s, "onceden_gun", "7"))
    gecikme = int(ayar_oku(s, "gecikme_penceresi", "14"))
    if ayar_oku(s, "dongu_hatirlatma", "1") != "1":
        s.commit()
        return acilan
    for m, d in dongu_tablosu(s):
        # Sadece döngüsü belli (2+ siparişli) ve yakın zamanda gecikmiş/yaklaşan müşteriler — liste taşmasın.
        # Daha eski gecikmişler Siparişler sayfasında "gecikti / uykuda" olarak görünür.
        if m.durum in ("cikti", "gecersiz") or not d["kesin"] or not (-gecikme <= d["kalan_gun"] <= once):
            continue
        gec = d["kalan_gun"] < 0
        baslik = (f"🔄 {m.firma or m.eposta}: sipariş zamanı {'GEÇTİ' if gec else 'yaklaşıyor'} "
                  f"(beklenen {d['beklenen']:%d.%m.%Y})")
        aciklama = (f"Son sipariş {d['son']:%d.%m.%Y} · {d['sayi']} sipariş · ortalama {d['dongu_gun']} günde bir"
                    f"{'' if d['kesin'] else ' (tek sipariş, varsayılan döngü)'}")
        if hatirlatma_ekle(s, m.sahip_id, baslik, max(bg, d["beklenen"] - timedelta(days=once)), m.id, aciklama,
                           kaynak="siparis_dongusu", anahtar=f"dongu:{m.id}:{d['beklenen'].isoformat()}",
                           oncelik="yuksek" if gec else "normal"):
            acilan += 1
    s.commit()
    return acilan


def yanitsiz_hatirlatmalari(s, bg=None):
    """Son maili X gün önce gitmiş, bekleyen takip maili kalmamış ve hiç dönüş gelmemiş müşteriler için 'ara' işi açar."""
    bg = bg or bugun()
    gun = int(ayar_oku(s, "yanitsiz_gun", "5"))
    ust = datetime.utcnow() - timedelta(days=gun)
    alt = datetime.utcnow() - timedelta(days=60)          # çok eski mailler için iş açma (liste taşmasın)
    satirlar = s.execute(select(Mesaj.musteri_id, Mesaj.sahip_id, func.max(Mesaj.gonderilme), func.max(Mesaj.id),
                                func.count()).where(Mesaj.durum == "gonderildi")
                         .group_by(Mesaj.musteri_id, Mesaj.sahip_id)).all()
    bekleyen = {m for (m,) in s.execute(select(Mesaj.musteri_id).where(Mesaj.durum.in_(["kuyrukta", "taslak"])))}
    donus = {m for (m,) in s.execute(select(Yanit.musteri_id).where(
        Yanit.tur.in_(["yanit", "cikmak_istiyor", "geri_dondu"]), Yanit.musteri_id != None))}  # noqa: E711
    acilan = 0
    for mid, sahip, son, son_id, adet in satirlar:
        if not son or not (alt <= son <= ust) or mid in bekleyen or mid in donus:
            continue
        m = s.get(Musteri, mid)
        if not m or m.durum in ("cikti", "gecersiz", "yanit_verdi", "firsat"):
            continue
        if hatirlatma_ekle(s, sahip, f"📞 {m.firma or m.eposta}: {adet} maile yanıt yok — telefonla arayın", bg, mid,
                           aciklama=f"Son mail {son:%d.%m.%Y}. Arayıp ihtiyaçlarını sorun; görüşmeyi müşteri kartına işleyin.",
                           kaynak="yanitsiz", anahtar=f"yanitsiz:{mid}:{son_id}"):
            acilan += 1
    return acilan


def acik_isler(s, sahip_id, gun=0):
    """Vadesi bugün + gun içinde olan açık hatırlatmalar (gecikmişler dahil)."""
    sinir = (bugun() + timedelta(days=gun)).isoformat()
    return s.scalars(select(Hatirlatma).where(Hatirlatma.sahip_id == sahip_id, Hatirlatma.durum == "acik",
                                              Hatirlatma.vade <= sinir).order_by(Hatirlatma.vade)).all()


# ------------------------------------------------------------------
# ☀️ GÜNLÜK ÖZET MAİLİ (her sabah satışçının kendi kutusuna)
# ------------------------------------------------------------------
def gunluk_ozet_gonder(s, zorla=False, sadece_kullanici=None):
    from .mailer import gonderici_ac, mime_olustur, yeni_message_id
    from .servis import graph_istemcisi
    from .gonderim_yetkisi import engel
    if engel(s):         # günlük özet maili sadece gönderim yetkisi olan uygulamadan gider
        return 0
    saat = int(ayar_oku(s, "ozet_saati", "8"))
    bg = bugun().isoformat()
    gonderilen = 0
    q = select(Kullanici).where(Kullanici.aktif == True)  # noqa: E712
    q = q.where(Kullanici.id == sadece_kullanici) if sadece_kullanici else q.where(Kullanici.gunluk_ozet == True)  # noqa: E712
    for u in s.scalars(q).all():
        utz = ZoneInfo(u.saat_dilimi or ZAMAN_DILIMI)          # her çalışanın kendi bölgesinin sabahı
        if not zorla and datetime.now(utz).hour < saat:
            continue
        bg = datetime.now(utz).date().isoformat()
        if u.son_ozet == bg and not zorla:
            continue
        h = s.scalar(select(MailHesabi).where(MailHesabi.kullanici_id == u.id))
        if not h or not h.gonderim_ok:
            continue
        isler = acik_isler(s, u.id)
        yaklasan = [x for x in acik_isler(s, u.id, 3) if x.vade > bg]
        yeni_yanit = s.scalar(select(func.count()).select_from(Yanit).where(Yanit.sahip_id == u.id, Yanit.durum == "yeni"))
        u.son_ozet = bg
        if not isler and not yeni_yanit:
            s.commit()
            continue
        satir = lambda x: (f"• {'⚠️ ' if x.vade < bg else ''}{x.baslik}"
                           f"{' (vade ' + date.fromisoformat(x.vade).strftime('%d.%m') + ')' if x.vade != bg else ''}")
        paragraflar = [f"Günaydın {(u.ad_soyad or u.kullanici_adi).split()[0]},",
                       f"Bugün {len(isler)} işiniz var" + (f", {yeni_yanit} yeni müşteri yanıtı bekliyor." if yeni_yanit else ".")]
        if isler:
            paragraflar.append("\n".join(satir(x) for x in isler[:30]))
        if yaklasan:
            paragraflar.append("Önümüzdeki 3 gün:\n" + "\n".join(satir(x) for x in yaklasan[:15]))
        paragraflar.append("Ayrıntılar ve işaretlemek için Satış Mail Merkezi → Hatırlatmalar.")
        try:
            msg = mime_olustur(gonderen_eposta=h.eposta, gorunen_ad="Satış Mail Merkezi", alici=h.eposta, cc=[],
                               konu=f"☀️ Bugünkü işleriniz ({len(isler)}) — {datetime.now(utz):%d.%m.%Y}",
                               paragraflar=paragraflar, dil="tr", imza={}, ret_metni="",
                               message_id=yeni_message_id(h.eposta))
            g = gonderici_ac(h, graph_istemcisi(s))
            g.sendmail(h.eposta, [h.eposta], msg.as_string())
            g.quit()
            gonderilen += 1
        except Exception as e:
            kaydet_islem(s, u.id, "gunluk_ozet_hata", str(e)[:300])
        s.commit()
    return gonderilen


# ------------------------------------------------------------------
# 🗂️ MÜŞTERİ ZAMAN ÇİZELGESİ ve 🎯 SONUÇ HUNİSİ
# ------------------------------------------------------------------
def zaman_cizelgesi(s, musteri_id):
    olaylar = []
    for m in s.scalars(select(Mesaj).where(Mesaj.musteri_id == musteri_id, Mesaj.durum.in_(["gonderildi", "basarisiz"]))):
        kamp = s.get(Kampanya, m.kampanya_id)
        olaylar.append((m.gonderilme or m.olusturma, "📨" if m.adim == 0 else "🔁",
                        ("Kampanya maili" if m.adim == 0 else f"Otomatik takip {m.adim}") + f" — {kamp.ad if kamp else ''}",
                        m.konu + (f" ❌ {m.hata[:100]}" if m.durum == "basarisiz" else "")))
    for y in s.scalars(select(Yanit).where(Yanit.musteri_id == musteri_id)):
        ikon = {"yanit": "💬", "otomatik_yanit": "🤖", "geri_dondu": "↩️", "cikmak_istiyor": "🚫"}.get(y.tur, "📩")
        olaylar.append((y.alinma or y.tarama, ikon, {"yanit": "Müşteri yanıtı", "otomatik_yanit": "Otomatik yanıt",
                                                       "geri_dondu": "Mail geri döndü", "cikmak_istiyor": "Listeden çıkma talebi"}
                        .get(y.tur, y.tur), (y.ozet or y.konu)[:400] + (f"\n📝 {y.notlar}" if y.notlar else "")))
    for g in s.scalars(select(Gorusme).where(Gorusme.musteri_id == musteri_id)):
        olaylar.append((g.tarih, KAYIT_TURLERI.get(g.tur, "📞")[:2].strip(),
                        f"{KAYIT_TURLERI.get(g.tur, g.tur)} · {GORUSME_SONUCLARI.get(g.sonuc, g.sonuc)}",
                        (g.konu + ("\n" + g.notlar if g.notlar else ""))[:600]))
    for sp in s.scalars(select(Siparis).where(Siparis.musteri_id == musteri_id)):
        olaylar.append((datetime.fromisoformat(sp.tarih), "🛒",
                        f"Sipariş{' ' + sp.belge_no if sp.belge_no else ''}"
                        f"{f' — {sp.tutar:,.2f} {sp.para_birimi}' if sp.tutar else ''}"
                        f"{' · 🎯 kampanyadan' if sp.kampanya_id else ''}", sp.urun_metni[:400]))
    for h in s.scalars(select(Hatirlatma).where(Hatirlatma.musteri_id == musteri_id, Hatirlatma.durum == "tamam")):
        olaylar.append((h.tamamlanma or h.olusturma, "✅", "Tamamlanan iş", h.baslik))
    return sorted(olaylar, key=lambda x: x[0] or datetime(2000, 1, 1), reverse=True)


def sonuc_hunisi(s, kampanya_idler):
    """Kampanya → gönderilen, ulaşan (bounce hariç), yanıt, fırsat, sipariş, ciro."""
    mesajlar = s.scalars(select(Mesaj).where(Mesaj.kampanya_id.in_(kampanya_idler), Mesaj.durum == "gonderildi")).all()
    musteriler = {m.musteri_id for m in mesajlar}
    if not musteriler:
        return None
    ilk = min(m.gonderilme for m in mesajlar)
    yanitlar = s.scalars(select(Yanit).where(Yanit.musteri_id.in_(musteriler), Yanit.tarama >= ilk)).all()
    bounce = {y.musteri_id for y in yanitlar if y.tur == "geri_dondu"}
    yanit = {y.musteri_id for y in yanitlar if y.tur == "yanit"}
    firsat = {y.musteri_id for y in yanitlar if y.durum == "firsat"} | {
        m.id for m in s.scalars(select(Musteri).where(Musteri.id.in_(musteriler), Musteri.durum == "firsat"))}
    siparisler = s.scalars(select(Siparis).where(Siparis.kampanya_id.in_(kampanya_idler))).all()
    ciro = Counter()
    for sp in siparisler:
        ciro[sp.para_birimi] += sp.tutar
    return {"Mail gönderilen müşteri": len(musteriler), "Ulaşan (geri dönmeyen)": len(musteriler - bounce),
            "Yanıt veren": len(yanit), "Fırsat": len(firsat), "Sipariş veren": len({sp.musteri_id for sp in siparisler}),
            "ciro": dict(ciro), "siparis_sayisi": len(siparisler)}
