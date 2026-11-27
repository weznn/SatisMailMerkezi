"""Müşteri takip listeleri ve satış analizleri (siparişlerden).

İki takip listesi:
  🔁 Düzenli alanlar     — son 3 yılda en az 3 siparişi olan, siparişleri arası ortanca süre ≤ 1 yıl olan müşteriler.
                           Beklenen sipariş tarihine göre: gecikti / yaklaşıyor / zamanı var.
  😴 Uzun süredir almayan — son siparişinin üzerinden (varsayılan) 11 ay – 3 yıl geçmiş müşteriler.
"""
import json
from collections import Counter
from datetime import date

import pandas as pd
from sqlalchemy import select

from .db import Gorusme, Kampanya, Mesaj, Musteri, Siparis, Yanit


def siparis_tablosu(s, sahip_idler=None):
    q = select(Siparis.musteri_id, Siparis.tarih, Siparis.urunler, Siparis.temsilci, Siparis.tutar, Siparis.para_birimi)
    df = pd.DataFrame(s.execute(q).all(), columns=["musteri_id", "tarih", "urunler", "temsilci", "tutar", "para"])
    if df.empty:
        return df
    df["tarih"] = pd.to_datetime(df["tarih"], errors="coerce")
    df = df.dropna(subset=["tarih"])
    if sahip_idler is not None:
        idler = {i for (i,) in s.execute(select(Musteri.id).where(Musteri.sahip_id.in_(sahip_idler)))}
        df = df[df["musteri_id"].isin(idler)]
    return df


def musteri_ozetleri(s, sahip_idler=None, onceden_gun=7, bugun=None):
    """Her müşteri için sipariş istatistikleri + takip durumu. Döner: DataFrame"""
    bugun = pd.Timestamp(bugun or date.today())
    sp = siparis_tablosu(s, sahip_idler)
    q = select(Musteri)
    if sahip_idler is not None:
        q = q.where(Musteri.sahip_id.in_(sahip_idler))
    musteriler = {m.id: m for m in s.scalars(q)}
    son_gorusme = dict(s.execute(select(Gorusme.musteri_id, Gorusme.tarih).order_by(Gorusme.tarih)).all())
    satirlar = []
    if sp.empty:
        return pd.DataFrame()
    uc_yil = bugun - pd.Timedelta(days=3 * 365)
    for mid, g in sp.groupby("musteri_id"):
        m = musteriler.get(mid)
        if m is None:
            continue
        gunler = sorted(set(g["tarih"].dt.normalize()))
        son = gunler[-1]
        yakin = [d for d in gunler if d >= uc_yil]
        araliklar = [(b - a).days for a, b in zip(yakin, yakin[1:]) if (b - a).days >= 7]
        medyan = float(pd.Series(araliklar).median()) if araliklar else None
        # Düzenli: son 3 yılda 3+ sipariş, ortanca aralık ≤ 1 yıl VE son 1 yıl içinde hâlâ almış
        duzenli = len(yakin) >= 3 and medyan is not None and medyan <= 365 and (bugun - son).days <= 365
        beklenen = son + pd.Timedelta(days=int(medyan)) if medyan else None
        kalan = (beklenen - bugun).days if beklenen is not None else None
        urun = Counter()
        for u in g[g["tarih"] >= uc_yil]["urunler"]:
            try:
                for kod, adet in json.loads(u or "[]"):
                    urun[kod] += adet
            except Exception:
                pass
        temas = max([x for x in (m.son_temas, son_gorusme.get(mid)) if x], default=None)
        if duzenli:
            durum = "🔴 Gecikti" if kalan < 0 else ("🟠 Yaklaşıyor" if kalan <= max(onceden_gun, 30) else "🟢 Zamanı var")
        else:
            durum = ""
        satirlar.append({
            "id": mid, "Firma": m.firma or m.firma_ham, "E-posta": m.eposta or "", "sahip_id": m.sahip_id,
            "Toplam sipariş": len(gunler), "Son 3 yıl sipariş": len(yakin), "İlk sipariş": gunler[0].date(),
            "Son sipariş": son.date(), "Geçen gün": (bugun - son).days,
            "Alım aralığı (gün)": int(medyan) if medyan else None,
            "Beklenen": beklenen.date() if beklenen is not None else None, "Kalan gün": kalan,
            "Ana ürün": ", ".join(k for k, _ in urun.most_common(2)), "Son temas": temas.date() if temas else None,
            "Durum": durum, "duzenli": duzenli, "musteri_durum": m.durum, "Ülke": m.ulke, "Şirket": m.kaynak_sirket,
        })
    return pd.DataFrame(satirlar)


def aylik_siparis(sp, ay=24):
    if sp.empty:
        return pd.DataFrame()
    baslangic = (pd.Timestamp.today() - pd.DateOffset(months=ay)).to_period("M").to_timestamp()
    t = sp[sp["tarih"] >= baslangic].copy()
    t["Ay"] = t["tarih"].dt.to_period("M").astype(str)
    return (t.groupby("Ay").agg(Sipariş=("musteri_id", "size"), Müşteri=("musteri_id", "nunique"))
            .reindex(pd.period_range(baslangic, pd.Timestamp.today(), freq="M").astype(str), fill_value=0))


def yillik_musteri(sp):
    """Yıla göre aktif müşteri, yeni kazanılan ve bir önceki yıl alıp bu yıl almayan (kaybedilen)."""
    if sp.empty:
        return pd.DataFrame()
    t = sp.assign(Yıl=sp["tarih"].dt.year)
    t = t[t["Yıl"] >= 2021]
    ilk_yil = sp.groupby("musteri_id")["tarih"].min().dt.year
    yil_kume = t.groupby("Yıl")["musteri_id"].apply(set)
    satirlar = []
    for yil, kume in yil_kume.items():
        onceki = yil_kume.get(yil - 1, set())
        satirlar.append({"Yıl": str(yil), "Aktif müşteri": len(kume),
                         "Yeni müşteri": int(sum(1 for m in kume if ilk_yil.get(m) == yil)),
                         "Kaybedilen (önceki yıl alıp bu yıl almayan)": len(onceki - kume) if onceki else 0})
    return pd.DataFrame(satirlar).set_index("Yıl")


def urun_karsilastirma(sp, ay=12):
    """Son 12 ay vs önceki 12 ay ürün adetleri."""
    if sp.empty:
        return pd.DataFrame()
    bugun = pd.Timestamp.today()
    s1, s2 = bugun - pd.DateOffset(months=ay), bugun - pd.DateOffset(months=2 * ay)
    def topla(parca):
        c = Counter()
        for u in parca["urunler"]:
            try:
                for kod, adet in json.loads(u or "[]"):
                    c[kod] += adet
            except Exception:
                pass
        return c
    son, onceki = topla(sp[sp["tarih"] >= s1]), topla(sp[(sp["tarih"] >= s2) & (sp["tarih"] < s1)])
    kodlar = [k for k, _ in (son + onceki).most_common(20)]
    df = pd.DataFrame({"Ürün": kodlar, "Son 12 ay (adet)": [son[k] for k in kodlar],
                       "Önceki 12 ay (adet)": [onceki[k] for k in kodlar]})
    df["Değişim %"] = [round(100 * (a - b) / b, 1) if b else None for a, b in zip(df["Son 12 ay (adet)"], df["Önceki 12 ay (adet)"])]
    return df


def segmentler(oz):
    """Müşterileri gruplara ayırır (analiz özeti)."""
    if oz.empty:
        return pd.Series(dtype=int)
    def seg(r):
        if r["duzenli"]:
            return "🔁 Düzenli alan"
        if r["Geçen gün"] <= 330:
            return "🛒 Son 11 ayda aldı (ara sıra)"
        if r["Geçen gün"] <= 3 * 365:
            return "😴 11 ay – 3 yıldır almıyor"
        return "⚫ 3 yıldan uzun süredir yok"
    return oz.apply(seg, axis=1).value_counts()


def temsilci_tablosu(oz, adlar):
    if oz.empty:
        return pd.DataFrame()
    g = oz.groupby("sahip_id")
    return pd.DataFrame({
        "Sorumlu": [adlar.get(i, i) for i in g.groups],
        "Müşteri (siparişli)": g.size().values,
        "Son 12 ayda alan": g.apply(lambda x: int((x["Geçen gün"] <= 365).sum())).values,
        "Düzenli alan": g["duzenli"].sum().astype(int).values,
        "Siparişi geciken düzenli": g.apply(lambda x: int((x["Durum"] == "🔴 Gecikti").sum())).values,
        "11 ay – 3 yıldır almayan": g.apply(lambda x: int(((x["Geçen gün"] > 330) & (x["Geçen gün"] <= 1095)).sum())).values,
    }).sort_values("Müşteri (siparişli)", ascending=False)


def mail_ozetleri(s, sahip_idler=None):
    """Mail attığımız her müşteri: kaç mail gitti, son mail ne zaman, dönüş geldi mi. Döner: DataFrame"""
    q = select(Mesaj.musteri_id, Mesaj.durum, Mesaj.gonderilme, Kampanya.ad).join(Kampanya, Mesaj.kampanya_id == Kampanya.id)
    if sahip_idler is not None:
        q = q.where(Mesaj.sahip_id.in_(sahip_idler))
    df = pd.DataFrame(s.execute(q.where(Mesaj.durum.in_(["gonderildi", "kuyrukta"]))).all(),
                      columns=["musteri_id", "durum", "gonderilme", "kampanya"])
    if df.empty:
        return pd.DataFrame()
    yanitlar = {}
    for mid, tur in s.execute(select(Yanit.musteri_id, Yanit.tur).where(Yanit.musteri_id.in_(df["musteri_id"].unique().tolist()))
                              .order_by(Yanit.tarama)):
        if tur in ("yanit", "cikmak_istiyor", "geri_dondu"):
            yanitlar[mid] = "yanit" if yanitlar.get(mid) == "yanit" else tur
    musteriler = {m.id: m for m in s.scalars(select(Musteri).where(Musteri.id.in_(df["musteri_id"].unique().tolist())))}
    son_gorusme = dict(s.execute(select(Gorusme.musteri_id, Gorusme.tarih).order_by(Gorusme.tarih)).all())
    bugun = pd.Timestamp(date.today())
    satirlar = []
    for mid, g in df.groupby("musteri_id"):
        m = musteriler.get(mid)
        if m is None:
            continue
        giden = g[g["durum"] == "gonderildi"]
        son = pd.to_datetime(giden["gonderilme"]).max() if not giden.empty else None
        y = yanitlar.get(mid)
        if m.durum == "firsat":
            durum = "⭐ Fırsat"
        elif y == "yanit" or m.durum == "yanit_verdi":
            durum = "💬 Yanıt verdi"
        elif y == "cikmak_istiyor" or m.durum == "cikti":
            durum = "🚫 Listeden çıktı"
        elif y == "geri_dondu" or m.durum == "gecersiz":
            durum = "↩️ Ulaşmadı"
        elif (g["durum"] == "kuyrukta").any():
            durum = "⏳ Takip sürüyor"
        else:
            durum = "🔕 Yanıt yok"
        temas = max([x for x in (m.son_temas, son_gorusme.get(mid)) if x], default=None)
        satirlar.append({
            "id": mid, "sahip_id": m.sahip_id, "Durum": durum, "Firma": m.firma or m.firma_ham, "E-posta": m.eposta or "",
            "Gönderilen mail": len(giden), "İlk mail": pd.to_datetime(giden["gonderilme"]).min().date() if son is not None else None,
            "Son mail": son.date() if son is not None else None,
            "Geçen gün": (bugun - son.normalize()).days if son is not None else None,
            "Kampanya": g["kampanya"].iloc[-1], "Ülke": m.ulke, "Son temas": temas.date() if temas else None,
        })
    return pd.DataFrame(satirlar)
