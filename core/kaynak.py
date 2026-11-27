"""Veri kaynakları: şimdilik Excel dosyaları (veri/kaynak klasörü), ileride ERP sunucusu.

veri/kaynak/ klasörüne konan dosyalar otomatik tanınır:
  • Cari e-posta listesi  (kolonlar: Ünvan, Mail Adresi, Mail Adresi Tipi, Cari Hesap Tipi, Ülke Adı, Cari Hesap Kodu ...)
  • Ürün sipariş raporu   (kolonlar: Sipariş No, Cari Hesap, Sipariş Tarihi, Ürün Adı, Miktar, Kullanıcı ...)
Dosya değişince (yeni rapor kopyalanınca) arka plan servisi ya da Yönetim → Veri kaynakları'ndaki buton
verileri yeniler. Sunucuya bağlanınca aynı fonksiyonlara Excel yerine SQL sorgusundan gelen tablo verilecek.
"""
import glob
import json
import os
from collections import Counter, defaultdict

import pandas as pd
from sqlalchemy import select

from .config import VERI_KLASORU
from .db import Kullanici, Musteri, ayar_oku, ayar_yaz, kaydet_islem
from .dil import dil_tespit, normalize_metin
from .erp import anahtar_al, erp_aktar, hazirla, ozet
from .kisi import clean_company_name

KAYNAK_KLASORU = os.path.join(VERI_KLASORU, "kaynak")
os.makedirs(KAYNAK_KLASORU, exist_ok=True)

SATIS_DISI_TIPLER = {"FATURA", "IRSALIYE", "ODEME HATIRLATMA"}     # bu adreslere satış maili gitmesin
ATLANACAK_KATEGORI = {"TASIYICI FIRMA"}


def _oku(yol):
    if yol.lower().endswith((".csv", ".csv.gz")):
        return pd.read_csv(yol, dtype=str, keep_default_na=False)
    try:
        return pd.read_excel(yol, engine="calamine", dtype=str)
    except Exception:
        return pd.read_excel(yol, dtype=str)


def _norm_kolonlar(df):
    return {normalize_metin(c).strip(): c for c in df.columns}


def dosya_turu(df):
    k = _norm_kolonlar(df)
    if "mail adresi" in k and ("unvan" in k or "cari hesap kodu" in k):
        return "cari"
    if "siparis no" in k and "cari hesap" in k:
        return "siparis"
    return None


def kaynak_dosyalari():
    """Döner: [(yol, tür, değişiklik zamanı)] — tür bilinmeyenler atlanır."""
    sonuc = []
    for yol in sorted(glob.glob(os.path.join(KAYNAK_KLASORU, "*"))):
        if not yol.lower().endswith((".xlsx", ".xls", ".csv", ".csv.gz")) or os.path.basename(yol).startswith("~$"):
            continue
        ad = normalize_metin(os.path.basename(yol))
        tur = "cari" if ("mail" in ad or "cari" in ad) else "siparis" if ("siparis" in ad or "rapor" in ad) else None
        if tur is None:
            try:
                tur = dosya_turu(_oku(yol).head(5))
            except Exception:
                tur = None
        if tur:
            sonuc.append((yol, tur, os.path.getmtime(yol)))
    return sonuc


# ------------------------------------------------------------------
# 👥 CARİ E-POSTA LİSTESİ
# ------------------------------------------------------------------
def cari_listesi_aktar(s, df, yapan_id):
    """Müşteri tipindeki carileri ekler/günceller: cari kodu, ülke (→ mail dili), e-postalar.
    Ana adres: İLETİŞİM, yoksa CARİ tipi adres. Fatura/irsaliye/ödeme adresleri sadece yanıt eşleştirmede kullanılır."""
    k = _norm_kolonlar(df)
    kol = lambda *adlar: next((k[a] for a in adlar if a in k), None)
    c_unvan, c_mail, c_tip = kol("unvan", "cari hesap", "cari adi"), kol("mail adresi", "e-posta", "email"), kol("mail adresi tipi")
    c_cari_tip, c_kat, c_ulke = kol("cari hesap tipi"), kol("cari hesap kategori"), kol("ulke adi", "ulke")
    c_kod, c_sirket = kol("cari hesap kodu", "cari kodu"), kol("firma adi")
    rapor = Counter()
    t = df.fillna("")
    if c_cari_tip:
        t = t[t[c_cari_tip].map(lambda x: normalize_metin(x).upper() != "TEDARIKCI")]
    if c_kat:
        t = t[~t[c_kat].map(lambda x: normalize_metin(x).upper() in ATLANACAK_KATEGORI)]
    anahtar = t[c_kod] if c_kod else t[c_unvan]
    gruplar = defaultdict(list)
    for i, a in zip(t.index, anahtar):
        gruplar[str(a).strip()].append(i)

    mevcut_kod = {m.cari_kodu: m for m in s.scalars(select(Musteri)) if m.cari_kodu}
    mevcut_ad = {}
    for m in s.scalars(select(Musteri)):
        for ad in (m.firma_ham, m.firma):
            if anahtar_al(ad):
                mevcut_ad.setdefault(anahtar_al(ad), m)
    kullanilan = {m.eposta for m in s.scalars(select(Musteri)) if m.eposta}
    from .servis import kendi_alan_adlarimiz
    kendi = kendi_alan_adlarimiz(s)

    for kod, satirlar in gruplar.items():
        g = t.loc[satirlar]
        ilk = g.iloc[0]
        unvan = str(ilk[c_unvan]).strip()
        if not unvan:
            continue
        adresler = []          # (adres, tip)
        for _, r in g.iterrows():
            for parca in str(r[c_mail] if c_mail else "").replace(",", ";").split(";"):
                a = parca.strip().lower()
                if "@" in a and "." in a.split("@")[-1] and a.split("@")[-1] not in kendi \
                        and a not in [x for x, _ in adresler]:
                    adresler.append((a, normalize_metin(r[c_tip]).upper() if c_tip else "CARI"))
        satis = [a for a, tip in adresler if tip not in SATIS_DISI_TIPLER]
        satis.sort(key=lambda a: 0 if dict(adresler)[a] == "ILETISIM" else 1)
        m = mevcut_kod.get(kod) if c_kod else None
        if m is None:
            m = mevcut_ad.get(anahtar_al(unvan))
        ulke = str(ilk[c_ulke]).strip() if c_ulke else ""
        yeni = m is None
        if yeni:
            m = Musteri(sahip_id=yapan_id, eposta=None, firma_ham=unvan, etiket="")
            s.add(m)
            rapor["yeni"] += 1
        else:
            rapor["guncellendi"] += 1
        m.cari_kodu = kod if c_kod else m.cari_kodu
        m.ulke = ulke or m.ulke
        m.kaynak_sirket = (str(ilk[c_sirket]).strip() if c_sirket else "") or m.kaynak_sirket
        m.kategori = (str(ilk[c_kat]).strip() if c_kat else "") or m.kategori
        if "ADAY" in normalize_metin(m.kategori).upper() and not m.etiket:
            m.etiket = "aday"
        # Ana e-posta: henüz yoksa listedeki ilk satış adresi (başka müşteride kullanılmıyorsa)
        if not m.eposta:
            for a in satis:
                if a not in kullanilan:
                    m.eposta = a
                    kullanilan.add(a)
                    rapor["eposta_eklendi"] += 1
                    break
        digerleri = [a for a, _ in adresler if a != m.eposta]
        m.ek_epostalar = ";".join(dict.fromkeys([x for x in (m.ek_epostalar or "").split(";") if x] + digerleri))
        if m.dil_kaynak in ("", "erp tahmini", "varsayılan", "e-posta uzantısı") or yeni:
            kod_dil, kaynak = dil_tespit("", ulke, m.eposta or "", "")
            if kod_dil:
                m.dil, m.dil_kaynak = kod_dil, kaynak
        m.firma = clean_company_name(unvan, m.dil or "tr")
        mevcut_ad.setdefault(anahtar_al(unvan), m)
    kaydet_islem(s, yapan_id, "cari_listesi_aktar", dict(rapor))
    s.commit()
    return rapor


# ------------------------------------------------------------------
# 🔄 KLASÖR SENKRONU
# ------------------------------------------------------------------
def otomatik_eslesme(s, temsilciler, yapan_id):
    """Temsilci adı → kullanıcı: ERP adı / ad soyad eşleşmesi; yoksa son 1 yılda siparişi olan için yeni kullanıcı,
    eski çalışanların müşterileri yöneticiye."""
    kullanicilar = s.scalars(select(Kullanici)).all()
    sinir = pd.Timestamp.now() - pd.Timedelta(days=365)
    esl = {}
    for ad, r in temsilciler.iterrows():
        if not ad:
            continue
        n = normalize_metin(ad)
        bulunan = next((k.id for k in kullanicilar if normalize_metin(k.erp_adi) == n), None) or \
            next((k.id for k in kullanicilar if normalize_metin(k.ad_soyad) == n), None)
        esl[ad] = bulunan or ("yeni" if r["son"] >= sinir else None)
    return esl


def senkronize_et(s, yapan_id=None, zorla=False, ilerleme=None):
    """veri/kaynak klasöründeki dosyalar değiştiyse içeri alır. Döner: özet metinleri listesi."""
    if yapan_id is None:
        yonetici = s.scalar(select(Kullanici).where(Kullanici.rol == "yonetici", Kullanici.aktif == True)  # noqa: E712
                            .order_by(Kullanici.id))
        if not yonetici:
            return ["Henüz yönetici hesabı yok."]
        yapan_id = yonetici.id
    son = json.loads(ayar_oku(s, "kaynak_mtime", "{}") or "{}")
    mesajlar = []
    dosyalar = kaynak_dosyalari()
    # Önce cari listesi (e-postalar), sonra siparişler (sahiplik ve son alım bilgisi)
    for yol, tur, mtime in sorted(dosyalar, key=lambda x: 0 if x[1] == "cari" else 1):
        ad = os.path.basename(yol)
        if not zorla and son.get(ad) == mtime:
            continue
        if ilerleme:
            ilerleme(0.05, f"{ad} okunuyor...")
        df = _oku(yol)
        if tur == "cari":
            r = cari_listesi_aktar(s, df, yapan_id)
            mesajlar.append(f"👥 {ad}: {r['yeni']} yeni müşteri, {r['guncellendi']} güncellendi, "
                            f"{r['eposta_eklendi']} müşteriye e-posta eklendi")
        else:
            t, eksik = hazirla(df)
            if eksik:
                mesajlar.append(f"⚠️ {ad}: kolon bulunamadı ({', '.join(eksik)})")
                continue
            esl = otomatik_eslesme(s, ozet(t)["temsilci"], yapan_id)
            r, yeni_k = erp_aktar(s, t, esl, yapan_id, True, ilerleme)
            if yeni_k:
                # Geçici şifreler şifreli saklanır; yönetici iletip listeyi temizler
                from .guvenlik import sifrele
                eski = json.loads(ayar_oku(s, "bekleyen_kullanici_sifreleri", "[]") or "[]")
                yeni_k = [[ad, kadi, sifrele(gecici)] for ad, kadi, gecici in yeni_k]
                ayar_yaz(s, "bekleyen_kullanici_sifreleri", json.dumps(eski + yeni_k, ensure_ascii=False))
            mesajlar.append(f"🛒 {ad}: {r['siparis_yeni']} yeni sipariş, {r['musteri_yeni']} yeni müşteri, "
                            f"{r['sahip_degisti']} müşterinin sorumlusu güncellendi"
                            + (f", {len(yeni_k)} yeni kullanıcı açıldı" if yeni_k else ""))
        son[ad] = mtime
        ayar_yaz(s, "kaynak_mtime", json.dumps(son))
        s.commit()
    if mesajlar:
        from datetime import datetime
        ayar_yaz(s, "kaynak_son_senkron", datetime.now().isoformat(timespec="seconds"))
        s.commit()
    return mesajlar


# ------------------------------------------------------------------
# 🗑️ EXCEL'DEN GELEN VERİLERİ KALDIR
# ------------------------------------------------------------------
def ice_aktarilanlari_kaldir(s, yapan_id, dosyalari_sil=True):
    """Excel/ERP'den yüklenen müşteri, sipariş ve sipariş hatırlatmalarını siler.
    Mail atılmış / yanıt gelmiş müşteriler KORUNUR (sorumlusu maili atan kişiye geri döner).
    Excel'le otomatik açılmış ve hiç giriş yapmamış kullanıcılar da kaldırılır. Otomatik senkron kapatılır."""
    from sqlalchemy import delete, func, update

    from .db import Gorusme, Hatirlatma, Kampanya, MailHesabi, Mesaj, Siparis, Yanit
    rapor = Counter()
    mailli = {}
    for mid, sahip in s.execute(select(Mesaj.musteri_id, Mesaj.sahip_id).order_by(Mesaj.id)):
        mailli[mid] = sahip
    for mid, sahip in s.execute(select(Yanit.musteri_id, Yanit.sahip_id).where(Yanit.musteri_id != None)):  # noqa: E711
        mailli.setdefault(mid, sahip)
    silinecek = [i for (i,) in s.execute(select(Musteri.id)) if i not in mailli]
    rapor["siparis"] = s.execute(delete(Siparis).where(Siparis.kaynak != "elle")).rowcount or 0
    rapor["siparis"] += s.execute(delete(Siparis).where(Siparis.musteri_id.in_(silinecek))).rowcount or 0
    rapor["hatirlatma"] = s.execute(delete(Hatirlatma).where(
        (Hatirlatma.kaynak == "siparis_dongusu") | Hatirlatma.musteri_id.in_(silinecek))).rowcount or 0
    s.execute(delete(Gorusme).where(Gorusme.musteri_id.in_(silinecek)))
    for i in range(0, len(silinecek), 500):
        rapor["musteri"] += s.execute(delete(Musteri).where(Musteri.id.in_(silinecek[i:i + 500]))).rowcount or 0
    # Korunan (mail atılmış) müşteriler: Excel'in değiştirdiği sorumlu ve sipariş bilgisini geri al
    for mid, sahip in mailli.items():
        m = s.get(Musteri, mid)
        if m:
            kalan = s.scalar(select(func.count()).select_from(Siparis).where(Siparis.musteri_id == mid))
            m.sahip_id = sahip
            m.cari_kodu = ""
            if not kalan:
                m.son_siparis, m.son_urunler = "", "[]"
            rapor["korunan"] += 1
    # Excel'le otomatik açılmış, hiç giriş yapmamış ve elinde hiçbir şey olmayan kullanıcılar
    bekleyen = json.loads(ayar_oku(s, "bekleyen_kullanici_sifreleri", "[]") or "[]")
    oto_adlar = {b[1] for b in bekleyen if len(b) > 1}
    for k in s.scalars(select(Kullanici).where(Kullanici.kullanici_adi.in_(oto_adlar))).all():
        dolu = any(s.scalar(select(func.count()).select_from(t).where(kol == k.id)) for t, kol in (
            (Musteri, Musteri.sahip_id), (Kampanya, Kampanya.sahip_id), (Mesaj, Mesaj.sahip_id),
            (MailHesabi, MailHesabi.kullanici_id), (Hatirlatma, Hatirlatma.sahip_id), (Gorusme, Gorusme.sahip_id)))
        if k.son_giris is None and k.rol != "yonetici" and not dolu:
            s.execute(update(Musteri).where(Musteri.sahip_id == k.id).values(sahip_id=yapan_id))
            from .db import IslemKaydi
            s.execute(delete(IslemKaydi).where(IslemKaydi.kullanici_id == k.id))
            s.delete(k)
            rapor["kullanici"] += 1
    ayar_yaz(s, "bekleyen_kullanici_sifreleri", "[]")
    ayar_yaz(s, "kaynak_mtime", "{}")
    ayar_yaz(s, "kaynak_son_senkron", "")
    ayar_yaz(s, "kaynak_otomatik", "0")
    s.commit()
    if dosyalari_sil:
        for yol, _, _ in kaynak_dosyalari():
            try:
                os.remove(yol)
                rapor["dosya"] += 1
            except OSError:
                pass
    kaydet_islem(s, yapan_id, "kaynak_verileri_kaldir", dict(rapor))
    s.commit()
    return rapor


def tek_seferlik_temizlik(s):
    """2 Kasım 2026: kullanıcı Excel'den yüklenen verilerin kaldırılmasını istedi — ilk açılışta bir kez çalışır."""
    if ayar_oku(s, "temizlik_2026_11_kaynak"):
        return None
    ayar_yaz(s, "temizlik_2026_11_kaynak", "calisiyor")
    s.commit()
    yonetici = s.scalar(select(Kullanici).where(Kullanici.rol == "yonetici").order_by(Kullanici.id))
    if not yonetici:
        ayar_yaz(s, "temizlik_2026_11_kaynak", "gerek yok")
        s.commit()
        return None
    r = ice_aktarilanlari_kaldir(s, yonetici.id)
    ayar_yaz(s, "temizlik_2026_11_kaynak", json.dumps(dict(r)))
    s.commit()
    return r
