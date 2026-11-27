import html
from datetime import date, datetime, time as dtime, timedelta, timezone

import pandas as pd
import streamlit as st
from sqlalchemy import select, update

from core.db import Kampanya, Mesaj, kaydet_islem, oturum, simdi
from core.dil import dil_etiketi, dil_rtl
from ui import ortak


def _utc(gun, son=False):
    yerel = datetime.combine(gun, dtime.max if son else dtime.min).replace(tzinfo=ortak.tz())
    return yerel.astimezone(timezone.utc).replace(tzinfo=None)


def sayfa():
    u = ortak.kullanici()
    st.title("📨 Gönderilenler")
    st.caption("Tüm maillerin kaydı: kime, ne zaman, hangi dilde, hangi kampanyadan gitti; başarısız olanlar ve nedeni.")
    ortak.flash_goster()

    f1, f2, f3, f4 = st.columns([1.3, 1.2, 1, 1.5])
    aralik = f1.date_input("Tarih aralığı", value=(date.today() - timedelta(days=30), date.today()))
    durumlar = f2.multiselect("Durum", ["gonderildi", "basarisiz", "kuyrukta", "iptal"], default=["gonderildi", "basarisiz"],
                              format_func=ortak.DURUM_MESAJ.get)
    adim = f3.selectbox("Mail türü", ["hepsi", "ilk", "takip"], format_func={"hepsi": "Hepsi", "ilk": "İlk mail",
                                                                             "takip": "Otomatik takip"}.get)
    ara = f4.text_input("Ara (firma, e-posta, konu)")

    with oturum() as s:
        q = select(Mesaj).where(Mesaj.durum.in_(durumlar or ["gonderildi"]))
        if isinstance(aralik, (list, tuple)) and len(aralik) == 2:
            bas, bit = _utc(aralik[0]), _utc(aralik[1], son=True)
            q = q.where(((Mesaj.gonderilme >= bas) & (Mesaj.gonderilme <= bit))
                        | ((Mesaj.gonderilme == None) & (Mesaj.olusturma >= bas) & (Mesaj.olusturma <= bit)))  # noqa: E711
        if adim == "ilk":
            q = q.where(Mesaj.adim == 0)
        elif adim == "takip":
            q = q.where(Mesaj.adim > 0)
        mesajlar = s.scalars(ortak.kapsa(q.order_by(Mesaj.gonderilme.desc().nullslast(), Mesaj.id.desc()).limit(5000),
                                         Mesaj.sahip_id)).all()
        kamp_ad = {k.id: k.ad for k in s.scalars(select(Kampanya))}
        for m in mesajlar:
            _ = m.musteri
    if ara.strip():
        a = ara.strip().lower()
        mesajlar = [m for m in mesajlar if a in m.alici or a in m.konu.lower() or a in (m.musteri.firma or "").lower()]
    adlar = ortak.kullanici_adlari()
    tablo = pd.DataFrame([{"id": m.id, "Gönderilme": ortak.yerel(m.gonderilme) or ortak.yerel(m.planlanan),
                           "Firma": m.musteri.firma, "Alıcı": m.alici, "Dil": dil_etiketi(m.dil),
                           "Tür": "İlk mail" if m.adim == 0 else f"Takip {m.adim}", "Konu": m.konu,
                           "Durum": ortak.DURUM_MESAJ.get(m.durum), "Kampanya": kamp_ad.get(m.kampanya_id, ""),
                           "CC": m.cc.replace(";", ", "), "Hata": m.hata, "Satışçı": adlar.get(m.sahip_id, "")}
                          for m in mesajlar])
    c = st.columns(4)
    c[0].metric("Kayıt", len(tablo))
    c[1].metric("✅ Gönderildi", sum(1 for m in mesajlar if m.durum == "gonderildi"))
    c[2].metric("❌ Başarısız", sum(1 for m in mesajlar if m.durum == "basarisiz"))
    c[3].metric("🔁 Otomatik takip", sum(1 for m in mesajlar if m.adim > 0 and m.durum == "gonderildi"))
    if tablo.empty:
        st.info("Filtreye uyan mail yok.")
        return
    if not ortak.yonetici_mi():
        tablo = tablo.drop(columns=["Satışçı"])
    duz, secim = ortak.secim_tablosu(tablo, "gonderilen_tablo", yukseklik=400)
    secili = set(int(i) for i in duz.loc[secim, "id"])
    b1, b2, b3, b4 = st.columns(4)
    with b1:
        ortak.excel_butonu(f"📥 {'Seçilenleri' if secili else 'Hepsini'} Excel'e aktar",
                           {"Gönderilenler": (duz[secim] if secili else duz).drop(columns=["id", "Seç"])}, "gonderilenler")
    yetkili = lambda m: ortak.yonetici_mi() or m.sahip_id == u.id
    basarisiz = [m.id for m in mesajlar if m.durum == "basarisiz" and yetkili(m) and (not secili or m.id in secili)]
    if b2.button((f"🔁 Seçilen başarısızları yeniden dene ({len(basarisiz)})" if secili else f"🔁 Tüm başarısızları yeniden dene ({len(basarisiz)})"), disabled=not basarisiz,
                 help="Hata nedenini (ör. bağlantı) giderdiyseniz tekrar kuyruğa alır."):
        with oturum() as s:
            s.execute(update(Mesaj).where(Mesaj.id.in_(basarisiz)).values(durum="kuyrukta", planlanan=simdi(), hata=""))
            kaydet_islem(s, u.id, "yeniden_kuyruk", f"{len(basarisiz)} mail")
            s.commit()
        ortak.flash(f"{len(basarisiz)} mail yeniden kuyruğa alındı.")
        st.rerun()
    bekleyen = [m.id for m in mesajlar if m.durum == "kuyrukta" and yetkili(m) and m.id in secili]
    if b3.button(f"⛔ Seçilen bekleyenleri iptal et ({len(bekleyen)})", disabled=not bekleyen):
        with oturum() as s:
            s.execute(update(Mesaj).where(Mesaj.id.in_(bekleyen)).values(durum="iptal", hata="Elle iptal edildi"))
            kaydet_islem(s, u.id, "mail_iptal", f"{len(bekleyen)} mail")
            s.commit()
        ortak.flash(f"{len(bekleyen)} bekleyen mail iptal edildi.")
        st.rerun()

    silinebilir = [m.id for m in mesajlar if yetkili(m) and m.id in secili]
    with b4.popover(f"🗑️ Seçilenleri sil ({len(silinebilir)})", disabled=not silinebilir, use_container_width=True):
        st.write("Seçilen mail kayıtları kalıcı olarak silinir (kuyruktakiler de gönderilmez).")
        if st.button("Evet, sil", type="primary", key="gonderilen_sil"):
            from sqlalchemy import delete
            from core.db import Yanit
            with oturum() as s:
                s.execute(update(Yanit).where(Yanit.mesaj_id.in_(silinebilir)).values(mesaj_id=None))
                s.execute(delete(Mesaj).where(Mesaj.id.in_(silinebilir)))
                kaydet_islem(s, u.id, "mail_kaydi_sil", f"{len(silinebilir)} mail")
                s.commit()
            st.cache_data.clear()
            ortak.flash(f"{len(silinebilir)} mail kaydı silindi.")
            st.rerun()

    st.divider()
    etiketler = {int(r["id"]): f"{r['Gönderilme']} · {r['Firma']} · {r['Konu'][:60]}" for _, r in tablo.head(2000).iterrows()}
    ilk = next(iter(secili), None)
    mid = st.selectbox("🔍 İçeriğini görmek istediğiniz mail", list(etiketler),
                       index=list(etiketler).index(ilk) if ilk in etiketler else 0, format_func=etiketler.get)
    if mid:
        m = next(x for x in mesajlar if x.id == mid)
        st.markdown(f"**Konu:** {html.escape(m.konu)}  \n**Kime:** {m.alici} · **Message-ID:** `{m.message_id or '-'}`")
        yon = "rtl" if dil_rtl(m.dil) else "ltr"
        with st.container(border=True):
            st.markdown(f'<div dir="{yon}">' + "".join(f"<p>{html.escape(p).replace(chr(10), '<br>')}</p>"
                                                       for p in m.paragraf_listesi) + "</div>", unsafe_allow_html=True)
