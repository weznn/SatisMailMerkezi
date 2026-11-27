from datetime import date, datetime, time as dtime, timedelta, timezone

import pandas as pd
import streamlit as st
from sqlalchemy import select

from core.db import Kampanya, KaraListe, Mesaj, Musteri, Yanit, ayar_oku, oturum
from core.dil import dil_etiketi
from ui import ortak


def _utc(gun, son=False):
    return datetime.combine(gun, dtime.max if son else dtime.min).replace(tzinfo=ortak.tz()).astimezone(
        timezone.utc).replace(tzinfo=None)


def _ozet(grup_m, grup_y, anahtar, etiket_fn=lambda x: x):
    """grup_m: gönderilen mesaj df, grup_y: yanıt df → anahtar bazında tablo"""
    satirlar = []
    for deger, m in grup_m.groupby(anahtar):
        musteriler = set(m["musteri_id"])
        y = grup_y[grup_y["musteri_id"].isin(musteriler)] if not grup_y.empty else grup_y
        tekil = lambda t: y[y["tur"] == t]["musteri_id"].nunique() if not y.empty else 0
        ulasilan = len(musteriler)
        satirlar.append({anahtar.capitalize(): etiket_fn(deger), "Giden mail": len(m),
                         "İlk mail": int((m["adim"] == 0).sum()), "Takip maili": int((m["adim"] > 0).sum()),
                         "Ulaşılan müşteri": ulasilan, "💬 Yanıt veren": tekil("yanit"),
                         "Yanıt oranı %": round(100 * tekil("yanit") / ulasilan, 1) if ulasilan else 0,
                         "⭐ Fırsat": int((y["durum"] == "firsat").sum()) if not y.empty else 0,
                         "🚫 Çıkan": tekil("cikmak_istiyor"), "↩️ Bounce": tekil("geri_dondu")})
    return pd.DataFrame(satirlar)


def _huni(kampanya_idler, kamp_ad):
    """Mail → ulaştı → yanıt → fırsat → sipariş. Sipariş, mailden sonraki X gün içinde geldiyse kampanyaya yazılır."""
    from core.crm import sonuc_hunisi
    secim = st.multiselect("Kampanya", kampanya_idler, default=kampanya_idler, format_func=lambda i: kamp_ad.get(i, i),
                           key="huni_kamp")
    if not secim:
        return
    with oturum() as s:
        h = sonuc_hunisi(s, secim)
        atif = ayar_oku(s, "atif_gun", "60")
    if not h:
        st.caption("Bu kampanyalarda gönderilmiş mail yok.")
        return
    adimlar = [k for k in h if k not in ("ciro", "siparis_sayisi")]
    ilk = h[adimlar[0]] or 1
    df = pd.DataFrame({"Aşama": adimlar, "Müşteri": [h[k] for k in adimlar],
                       "Oran %": [round(100 * h[k] / ilk, 1) for k in adimlar]})
    a, b = st.columns([1.2, 1])
    with a:
        st.bar_chart(df.set_index("Aşama")["Müşteri"], horizontal=True, height=260)
    with b:
        st.dataframe(df, hide_index=True, width="stretch")
        ciro = " · ".join(f"{v:,.0f} {k}" for k, v in h["ciro"].items()) or "-"
        st.metric("💰 Kampanyadan gelen ciro", ciro, help=f"Mail gönderildikten sonraki {atif} gün içinde gelen siparişler "
                  "(Yönetim → Ayarlar'dan değiştirilebilir). Sipariş verileri Siparişler sayfasından yüklenir.")
    st.caption("💡 Açılma (open) oranı bilinçli olarak ölçülmüyor: Apple Mail ve Gmail'in gizlilik özellikleri yüzünden "
               "güvenilir değil ve AB'de izin gerektiriyor. Asıl sonuç göstergeleri yanıt, fırsat ve siparişdir.")


def sayfa():
    st.title("📊 Raporlar")
    c1, c2 = st.columns([1.3, 3])
    aralik = c1.date_input("Dönem", value=(date.today() - timedelta(days=30), date.today()))
    if not (isinstance(aralik, (list, tuple)) and len(aralik) == 2):
        st.stop()
    bas, bit = _utc(aralik[0]), _utc(aralik[1], son=True)
    with oturum() as s:
        mesajlar = s.scalars(ortak.kapsa(select(Mesaj).where(Mesaj.durum == "gonderildi", Mesaj.gonderilme >= bas,
                                                             Mesaj.gonderilme <= bit), Mesaj.sahip_id)).all()
        yanitlar = s.scalars(ortak.kapsa(select(Yanit).where(Yanit.tarama >= bas), Yanit.sahip_id)).all()
        kamp_ad = {k.id: k.ad for k in s.scalars(select(Kampanya))}
        firsat_musteri = s.scalars(ortak.kapsa(select(Musteri).where(Musteri.durum == "firsat"), Musteri.sahip_id)).all()
        kara_sayi = len(s.scalars(select(KaraListe)).all())
    adlar = ortak.kullanici_adlari()
    if not mesajlar:
        st.info("Bu dönemde gönderilmiş mail yok.")
        return
    dm = pd.DataFrame([{"id": m.id, "musteri_id": m.musteri_id, "sahip": m.sahip_id, "dil": m.dil, "adim": m.adim,
                        "kampanya": m.kampanya_id, "gun": ortak.yerel(m.gonderilme, "%Y-%m-%d")} for m in mesajlar])
    dy = pd.DataFrame([{"musteri_id": y.musteri_id, "tur": y.tur, "durum": y.durum, "sahip": y.sahip_id,
                        "gun": ortak.yerel(y.tarama, "%Y-%m-%d")} for y in yanitlar if y.musteri_id])
    if dy.empty:
        dy = pd.DataFrame(columns=["musteri_id", "tur", "durum", "sahip", "gun"])

    ulasilan = dm["musteri_id"].nunique()
    yanit_veren = dy[(dy["tur"] == "yanit") & dy["musteri_id"].isin(set(dm["musteri_id"]))]["musteri_id"].nunique()
    takip_sonrasi = 0
    if not dy.empty:   # takip maili gönderilen müşterilerden yanıt verenler
        takip_alan = set(dm[dm["adim"] > 0]["musteri_id"])
        takip_sonrasi = dy[(dy["tur"] == "yanit") & dy["musteri_id"].isin(takip_alan)]["musteri_id"].nunique()
    c = st.columns(6)
    c[0].metric("📨 Giden mail", len(dm))
    c[1].metric("👥 Ulaşılan müşteri", ulasilan)
    c[2].metric("💬 Yanıt veren", yanit_veren)
    c[3].metric("Yanıt oranı", f"%{100 * yanit_veren / ulasilan:.1f}" if ulasilan else "-")
    c[4].metric("🔁 Takipten sonra yanıt", takip_sonrasi, help="Otomatik takip maili almış ve sonra yanıt vermiş müşteri sayısı")
    c[5].metric("⭐ Açık fırsat", len(firsat_musteri))

    gunluk = pd.DataFrame({"Gün": pd.date_range(aralik[0], aralik[1]).strftime("%Y-%m-%d")})
    gunluk["Gönderilen"] = gunluk["Gün"].map(dm["gun"].value_counts()).fillna(0).astype(int)
    gunluk["Yanıt"] = gunluk["Gün"].map(dy[dy["tur"] == "yanit"]["gun"].value_counts()).fillna(0).astype(int)
    st.bar_chart(gunluk.set_index("Gün"), height=250)

    t0, t1, t2, t3 = st.tabs(["🎯 Sonuç hunisi", "👤 Satışçıya göre", "🌍 Dile göre", "📤 Kampanyaya göre"])
    with t0:
        _huni(sorted(int(x) for x in set(dm["kampanya"])), kamp_ad)
    satisci = _ozet(dm, dy, "sahip", lambda i: adlar.get(i, i)).rename(columns={"Sahip": "Satışçı"})
    dil = _ozet(dm, dy, "dil", dil_etiketi)
    kamp = _ozet(dm, dy, "kampanya", lambda i: kamp_ad.get(i, i))
    with t1:
        st.dataframe(satisci, hide_index=True, width="stretch")
    with t2:
        st.dataframe(dil, hide_index=True, width="stretch")
        st.caption("Bir dilde yanıt oranı düşükse Şablonlar sayfasından o dilin konu ve giriş metnini değiştirip deneyin.")
    with t3:
        st.dataframe(kamp, hide_index=True, width="stretch")
    ortak.excel_butonu("📊 Raporu Excel olarak indir",
                       {"Satışçılar": satisci, "Diller": dil, "Kampanyalar": kamp, "Günlük": gunluk}, "satis_raporu")
    st.caption(f"Kara listedeki toplam adres: {kara_sayi}")
