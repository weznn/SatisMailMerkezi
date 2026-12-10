"""ERP sipariş raporu aktarımı ("Ürün Sipariş Raporu" formatı).

Kaynak bugün Excel; ileride ERP veritabanından (ör. Logo SQL Server) aynı kolonlarla bir DataFrame çekilip
`erp_aktar()` fonksiyonuna verilmesi yeterli — eşleştirme, gruplama ve güncelleme mantığı aynı kalır.

Beklenen kolonlar (adları farklıysa KOLONLAR sözlüğünden eşlenir):
  Sipariş No, Firma (şirket/şube adı, ör. TURKEY/EUROPE...), Cari Hesap, Ödeme Tipi, Müşteri Tipi, Sipariş Tarihi,
  Ürün Adı, Kullanıcı (satış temsilcisi), Teslimat Tipi, Miktar, Toplam Tutar, Para Birimi, Sipariş Durumu
"""
import json
import re
import secrets
from collections import Counter

import pandas as pd
from sqlalchemy import select

from .db import Kullanici, Mesaj, Musteri, Siparis, kaydet_islem
from .dil import normalize_metin
from .guvenlik import sifre_ozeti
from .kisi import URUN_KODU_RE, clean_company_name, firma_anahtari, tr_baslik

KOLONLAR = {  # iç ad: olası Excel/SQL kolon adları
    "siparis_no": ["Sipariş No", "Siparis No", "SiparisNo", "FICHENO"],
    "sirket": ["Firma"],
    "cari": ["Cari Hesap", "Cari", "Cari Adı", "Cari Hesap Adı"],
    "odeme": ["Ödeme Tipi", "Odeme Tipi"],
    "musteri_tipi": ["Müşteri Tipi", "Musteri Tipi"],
    "tarih": ["Sipariş Tarihi", "Siparis Tarihi", "Tarih"],
    "urun": ["Ürün Adı", "Urun Adi", "Stok Adı"],
    "temsilci": ["Kullanıcı", "Kullanici", "Satış Temsilcisi", "Temsilci"],
    "teslimat": ["Teslimat Tipi"],
    "miktar": ["Miktar", "Adet"],
    "tutar": ["Toplam Tutar", "Tutar"],
    "para": ["Para Birimi", "Döviz"],
    "durum": ["Sipariş Durumu", "Siparis Durumu", "Durum"],
}
IPTAL_DURUMLARI = {"IPTAL EDILDI", "IPTAL", "İPTAL EDİLDİ", "İPTAL"}
HIZMET_KALEMI = re.compile(r"(?i)(transport|artwork|clichet|clich[eé]|sample\s+photo|nakliye|kargo|cost\b)")

# Firma adındaki hukuki ekten dil tahmini (e-posta henüz yokken). E-posta eklenince uzantıdan yeniden bulunur.
_DIL_EKLERI = [
    (r"\b(gmbh|ag|kg|ug|mbh|und|gesellschaft|technik)\b", "de"), (r"\b(sarl|sas|eurl|societe|et cie)\b", "fr"),
    (r"\b(servicios|comercial|distribuidora|seguridad|sociedad|s\.?l\.?u?)\b", "es"),
    (r"\b(s\.?r\.?l|s\.?p\.?a|s\.?n\.?c)\b", "it"), (r"\b(lda|ltda)\b", "pt"),
    (r"\b(b\.?v|n\.?v|v\.?o\.?f)\b", "nl"), (r"\b(sp\.?\s?z\s?o\.?\s?o|spolka)\b", "pl"), (r"\b(s\.?r\.?o)\b", "cs"),
    (r"\b(ooo|ооо|zao|oao|пао)\b", "ru"), (r"\b(тов|tov)\b", "uk"),
]
_TR_EKLERI = r"(ltd\.?\s?sti|\ba\.s\.?|\bsan\.|\btic\.|sanayi|ticaret|limited sirketi|anonim sirketi|\bsti\b)"


def _kolon_bul(df):
    norm = {normalize_metin(c).strip(): c for c in df.columns}
    sonuc = {}
    for ic, adaylar in KOLONLAR.items():
        for a in adaylar:
            if normalize_metin(a) in norm:
                sonuc[ic] = norm[normalize_metin(a)]
                break
    return sonuc


def dil_tahmini(cari, sirket, para, teslimat=""):
    """E-posta yokken müşterinin dilini tahmin eder. Yanlışsa Müşteriler sayfasından düzeltilir;
    e-posta eklenince uzantısından (.de, .fr ...) yeniden bulunur."""
    ad = normalize_metin(cari)
    if any(ch in str(cari) for ch in "ğşıİĞŞ") or re.search(_TR_EKLERI, ad) or para == "TRY":
        return "tr"
    for desen, kod in _DIL_EKLERI:
        if re.search(desen, ad):
            return kod
    if "/UK" in str(teslimat).upper() or "UK" in str(sirket).upper() or para == "GBP":
        return "en"
    if "/DE" in str(teslimat).upper() and para == "EUR":
        return "de"
    return "en"


def anahtar_al(ad):
    return firma_anahtari(ad) or re.sub(r"[^a-z0-9]", "", normalize_metin(ad or ""))


def oku(dosya_veya_yol, sayfa=0):
    """Büyük Excel'i hızlı okur (python-calamine kuruluysa ~10 kat hızlı)."""
    try:
        return pd.read_excel(dosya_veya_yol, sheet_name=sayfa, engine="calamine")
    except Exception:
        if hasattr(dosya_veya_yol, "seek"):
            dosya_veya_yol.seek(0)
        return pd.read_excel(dosya_veya_yol, sheet_name=sayfa)


def hazirla(df):
    """Ham raporu satır bazlı temiz tabloya çevirir. Döner: (temiz_df, eksik_kolonlar)"""
    k = _kolon_bul(df)
    eksik = [x for x in ("siparis_no", "cari", "tarih") if x not in k]
    if eksik:
        return None, eksik
    t = pd.DataFrame({ic: df[c] for ic, c in k.items()})
    for ic in KOLONLAR:
        if ic not in t:
            t[ic] = ""
    t = t.fillna("")
    for c in ("siparis_no", "cari", "sirket", "odeme", "musteri_tipi", "urun", "temsilci", "teslimat", "para", "durum"):
        t[c] = t[c].astype(str).str.strip()
    t["tarih"] = pd.to_datetime(t["tarih"], format="%d.%m.%Y", errors="coerce").fillna(
        pd.to_datetime(t["tarih"], errors="coerce", dayfirst=True))
    t = t[t["cari"].ne("") & t["siparis_no"].ne("") & t["tarih"].notna()].copy()
    t["iptal"] = t["durum"].map(lambda d: normalize_metin(d).upper() in {normalize_metin(x).upper() for x in IPTAL_DURUMLARI})
    t["miktar"] = pd.to_numeric(t["miktar"], errors="coerce").fillna(0)
    t["tutar"] = pd.to_numeric(t["tutar"], errors="coerce").fillna(0)       # ***** (gizli fiyat) → 0
    anahtarlar = {c: anahtar_al(c) for c in t["cari"].unique()}
    t["anahtar"] = t["cari"].map(anahtarlar)
    return t, []


def ozet(t):
    """Aktarmadan önce ekranda gösterilecek özet."""
    gecerli = t[~t["iptal"]]
    temsilci = (gecerli.groupby("temsilci").agg(siparis=("siparis_no", "nunique"), cari=("cari", "nunique"),
                                                son=("tarih", "max")).sort_values("siparis", ascending=False))
    return {"satir": len(t), "siparis": gecerli["siparis_no"].nunique(), "cari": gecerli["cari"].nunique(),
            "iptal": t[t["iptal"]]["siparis_no"].nunique(), "ilk": gecerli["tarih"].min(), "son": gecerli["tarih"].max(),
            "temsilci": temsilci}


def _kullanici_adi_uret(s, ad):
    temel = re.sub(r"[^a-z]", "", normalize_metin(ad.split()[0] if ad.split() else "kullanici"))[:12] or "kullanici"
    soyad = re.sub(r"[^a-z]", "", normalize_metin(ad.split()[-1]))[:1] if len(ad.split()) > 1 else ""
    aday, i = temel + soyad, 1
    while s.scalar(select(Kullanici.id).where(Kullanici.kullanici_adi == aday)):
        i += 1
        aday = f"{temel}{soyad}{i}"
    return aday


def erp_aktar(s, t, eslesme, yapan_id, sahipligi_guncelle=True, ilerleme=None):
    """t: hazirla() çıktısı. eslesme: {ERP temsilci adı: kullanıcı id | 'yeni' | None(=yapan kişiye ata)}
    Döner: (rapor Counter, yeni_kullanicilar [(ad, kullanici_adi, gecici_sifre)])"""
    rapor, yeni_kullanicilar = Counter(), []
    def adim(oran, metin):
        if ilerleme:
            ilerleme(oran, metin)

    # 1) Temsilci → kullanıcı
    adim(0.02, "Temsilciler eşleştiriliyor...")
    temsilci_id = {}
    for ad, hedef in eslesme.items():
        if hedef == "yeni":
            mevcut = s.scalar(select(Kullanici).where(Kullanici.erp_adi == ad))
            if mevcut:
                temsilci_id[ad] = mevcut.id
                continue
            gecici = "Gp-" + secrets.token_urlsafe(6) + "7"
            kadi = _kullanici_adi_uret(s, ad)
            u = Kullanici(kullanici_adi=kadi, ad_soyad=" ".join(tr_baslik(w) for w in ad.split()), erp_adi=ad, rol="satis",
                          sifre_ozeti=sifre_ozeti(gecici), sifre_degismeli=True)
            s.add(u)
            s.flush()
            temsilci_id[ad] = u.id
            yeni_kullanicilar.append((ad, kadi, gecici))
        elif hedef:
            temsilci_id[ad] = int(hedef)
            u = s.get(Kullanici, int(hedef))
            if u and not u.erp_adi:
                u.erp_adi = ad
        else:
            temsilci_id[ad] = yapan_id
    s.flush()

    gecerli = t[~t["iptal"]]
    # 2) Müşteriler: firma adından eşleştir, yoksa (e-postasız) oluştur. Sahip = en son siparişi alan temsilci
    adim(0.1, "Müşteriler eşleştiriliyor...")
    son_satir = gecerli.sort_values("tarih").groupby("anahtar").tail(1).set_index("anahtar")
    mevcut = {}
    for m in s.scalars(select(Musteri)):
        for ad in (m.firma_ham, m.firma):
            a = anahtar_al(ad)
            if a:
                mevcut.setdefault(a, m)
    musteri_id = {}
    for i, (anahtar, r) in enumerate(son_satir.iterrows()):
        if not anahtar:
            continue
        sahip = temsilci_id.get(r["temsilci"], yapan_id)
        m = mevcut.get(anahtar)
        if m is None:
            dil = dil_tahmini(r["cari"], r["sirket"], r["para"], r["teslimat"])
            m = Musteri(sahip_id=sahip, eposta=None, firma_ham=r["cari"], firma=clean_company_name(r["cari"], dil),
                        dil=dil, dil_kaynak="erp tahmini", kaynak_sirket=r["sirket"], odeme_tipi=r["odeme"],
                        musteri_tipi=r["musteri_tipi"], etiket="erp")
            s.add(m)
            mevcut[anahtar] = m
            rapor["musteri_yeni"] += 1
        else:
            if sahipligi_guncelle and m.sahip_id != sahip:
                m.sahip_id = sahip
                rapor["sahip_degisti"] += 1
            m.kaynak_sirket = r["sirket"] or m.kaynak_sirket
            m.odeme_tipi = r["odeme"] or m.odeme_tipi
            m.musteri_tipi = r["musteri_tipi"] or m.musteri_tipi
            rapor["musteri_eslesti"] += 1
        musteri_id[anahtar] = m
    s.flush()

    # 3) Siparişler: Sipariş No ile grupla (her ürün bir satır)
    adim(0.35, "Siparişler hazırlanıyor...")
    var_olan = {sp.belge_no: sp for sp in s.scalars(select(Siparis).where(Siparis.belge_no != ""))}
    ilk_mail = s.scalar(select(Mesaj.gonderilme).where(Mesaj.durum == "gonderildi").order_by(Mesaj.gonderilme).limit(1))
    gruplar = gecerli.groupby("siparis_no", sort=False)
    toplam = gruplar.ngroups
    yeni_siparisler = []
    for i, (no, g) in enumerate(gruplar):
        if i % 2000 == 0:
            adim(0.35 + 0.5 * i / max(toplam, 1), f"Siparişler: {i:,}/{toplam:,}".replace(",", "."))
        ilk = g.iloc[0]
        m = musteri_id.get(ilk["anahtar"])
        if m is None:
            continue
        if no in var_olan:                                   # tekrar yüklemede sadece durumu güncelle
            sp = var_olan[no]
            if ilk["durum"] and sp.durum != ilk["durum"]:
                sp.durum = ilk["durum"]
                rapor["siparis_guncellendi"] += 1
            else:
                rapor["siparis_zaten_var"] += 1
            continue
        kalemler, metin = Counter(), []
        for _, r in g.iterrows():
            urun = r["urun"]
            if not urun or urun == "-":
                continue
            adet = int(r["miktar"]) if r["miktar"] else 0
            if HIZMET_KALEMI.search(urun):
                continue
            metin.append(f"{urun} ({adet:,} adet)".replace(",", ".") if adet else urun)
            kod = re.search(URUN_KODU_RE, urun)
            if kod and adet:
                kalemler[kod.group(1).replace(" ", "")] += adet
        tarih = ilk["tarih"].date().isoformat()
        yeni_siparisler.append(Siparis(
            musteri_id=m.id, sahip_id=temsilci_id.get(ilk["temsilci"], m.sahip_id), tarih=tarih, belge_no=no,
            tutar=float(g["tutar"].sum()), para_birimi=ilk["para"] or "TRY", urunler=json.dumps(list(kalemler.items())),
            urun_metni=" + ".join(metin)[:2000], kaynak="erp", temsilci=ilk["temsilci"], durum=ilk["durum"],
            sirket=ilk["sirket"], teslimat=ilk["teslimat"]))
        rapor["siparis_yeni"] += 1
    adim(0.88, "Kaydediliyor...")
    s.add_all(yeni_siparisler)
    s.flush()

    # 4) Kampanya atfı (sadece ilk kampanya mailinden sonraki siparişler) + müşteri son sipariş bilgisi
    if ilk_mail:
        from .crm import kampanya_atfi
        for sp in yeni_siparisler:
            if sp.tarih >= ilk_mail.date().isoformat():
                sp.kampanya_id = kampanya_atfi(s, sp.musteri_id, sp.tarih)
    adim(0.94, "Müşteri son sipariş bilgileri güncelleniyor...")
    son = {}
    for mid, tarih, urunler in s.execute(select(Siparis.musteri_id, Siparis.tarih, Siparis.urunler).order_by(Siparis.tarih)):
        son[mid] = (tarih, urunler)
    for m in musteri_id.values():
        if m.id in son:
            tarih, urunler = son[m.id]
            if not m.son_siparis or tarih >= m.son_siparis:
                m.son_siparis = tarih
                if urunler and urunler != "[]":
                    m.son_urunler = urunler
    rapor["iptal_atlandi"] = int(t[t["iptal"]]["siparis_no"].nunique())
    kaydet_islem(s, yapan_id, "erp_aktar", dict(rapor))
    s.commit()
    adim(1.0, "Tamamlandı")
    return rapor, yeni_kullanicilar
