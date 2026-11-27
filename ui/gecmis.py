"""Gönderim geçmişi: her kullanıcının hangi firmalarla, ne zaman, hangi mailleri yazıştığı."""
from datetime import date, datetime, time, timedelta, timezone

import pandas as pd
import streamlit as st
import streamlit.components.v1 as components
from sqlalchemy import select

from core.db import Kampanya, MailHesabi, Mesaj, Musteri, Yanit, oturum
from core.dil import PaketDeposu
from core.mailer import html_olustur, imza_bilgisi
from ui import ortak

DURUM = {"gonderildi": "Gönderildi", "kuyrukta": "Kuyrukta", "basarisiz": "Başarısız", "iptal": "İptal",
         "taslak": "Taslak", "gonderiliyor": "Gönderiliyor"}


def _utc(gun, son=False):
    yerel = datetime.combine(gun, time.max if son else time.min).replace(tzinfo=ortak.tz())
    return yerel.astimezone(timezone.utc).replace(tzinfo=None)


@st.cache_data(ttl=30, show_spinner=False)
def _veri(sahipler, bas, bit, tz_adi):
    with oturum() as s:
        q = (select(Mesaj.id, Mesaj.sahip_id, Mesaj.musteri_id, Mesaj.alici, Mesaj.konu, Mesaj.adim, Mesaj.durum,
                    Mesaj.gonderilme, Mesaj.planlanan, Mesaj.olusturma, Kampanya.ad, Mesaj.ref_kodu)
             .join(Kampanya, Mesaj.kampanya_id == Kampanya.id)
             .where(Mesaj.durum.in_(["gonderildi", "basarisiz", "kuyrukta", "iptal"]),
                    Mesaj.olusturma <= bit, ((Mesaj.gonderilme >= bas) | (Mesaj.gonderilme.is_(None) & (Mesaj.olusturma >= bas)))))
        if sahipler is not None:
            q = q.where(Mesaj.sahip_id.in_(list(sahipler)))
        df = pd.DataFrame(s.execute(q).all(), columns=["id", "sahip_id", "musteri_id", "alici", "konu", "adim", "durum",
                                                       "gonderilme", "planlanan", "olusturma", "kampanya", "ref"])
        firmalar = dict(s.execute(select(Musteri.id, Musteri.firma)).all())
        yanitli = {m for (m,) in s.execute(select(Yanit.musteri_id).where(Yanit.tur == "yanit"))}
    if df.empty:
        return df
    from zoneinfo import ZoneInfo
    tz = ZoneInfo(tz_adi)
    zaman = df["gonderilme"].fillna(df["planlanan"]).fillna(df["olusturma"])
    df["Zaman"] = pd.to_datetime(zaman).dt.tz_localize("UTC").dt.tz_convert(tz).dt.tz_localize(None)
    df["Firma"] = df["musteri_id"].map(firmalar).fillna("")
    df["Yanıt"] = df["musteri_id"].isin(yanitli)
    return df


def sayfa():
    st.title("Gönderim geçmişi")
    st.caption("Kimin hangi firmaya, ne zaman, hangi maili gönderdiği. Yönetici tüm ekibi ya da tek bir kişiyi görür.")
    adlar = ortak.kullanici_adlari()
    c1, c2, c3 = st.columns([1.3, 1.4, 2])
    if ortak.yonetici_mi():
        kisi = c1.selectbox("Kullanıcı", ["hepsi"] + list(adlar), key="gg_kisi",
                            format_func=lambda i: "Tüm ekip" if i == "hepsi" else adlar.get(i, i))
        sahipler = None if kisi == "hepsi" else (kisi,)
    else:
        sahipler = (ortak.kullanici().id,)
        c1.text_input("Kullanıcı", value=ortak.kullanici().ad_soyad or ortak.kullanici().kullanici_adi, disabled=True)
    aralik = c2.date_input("Tarih aralığı", value=(date.today() - timedelta(days=30), date.today()), format="DD.MM.YYYY",
                           key="gg_aralik")
    ara = c3.text_input("Ara", placeholder="Firma, e-posta, konu, kampanya, takip kodu...", key="gg_ara")
    if not isinstance(aralik, (list, tuple)) or len(aralik) != 2:
        st.info("Başlangıç ve bitiş tarihini seçin.")
        return
    df = _veri(sahipler, _utc(aralik[0]), _utc(aralik[1], True), ortak.tz_adi())
    if df.empty:
        st.info("Bu aralıkta gönderilmiş mail yok.")
        return
    if ara:
        a = ara.lower()
        df = df[df[["Firma", "alici", "konu", "kampanya", "ref"]].astype(str).apply(
            lambda k: k.str.lower().str.contains(a, regex=False)).any(axis=1)]
    giden = df[df["durum"] == "gonderildi"]
    c = st.columns(4)
    c[0].metric("Gönderilen mail", len(giden))
    c[1].metric("İletişime geçilen firma", giden["musteri_id"].nunique())
    c[2].metric("Yanıt veren firma", giden.loc[giden["Yanıt"], "musteri_id"].nunique())
    c[3].metric("Başarısız", int((df["durum"] == "basarisiz").sum()))

    t1, t2, t3 = st.tabs(["Firmalara göre", "Tüm mailler", "Kullanıcılara göre"])
    with t1:
        g = df.groupby(["musteri_id", "sahip_id"])
        firma = pd.DataFrame({
            "Firma": g["Firma"].first(), "E-posta": g["alici"].first(), "Gönderen": g["sahip_id"].first().map(adlar),
            "İlk mail": g["Zaman"].min(), "Son mail": g["Zaman"].max(),
            "Mail sayısı": g.apply(lambda x: int((x["durum"] == "gonderildi").sum())),
            "Kampanyalar": g["kampanya"].apply(lambda x: ", ".join(dict.fromkeys(x))),
            "Yanıt verdi": g["Yanıt"].first().map({True: "Evet", False: ""}),
        }).reset_index(drop=True).sort_values("Son mail", ascending=False)
        st.dataframe(firma, hide_index=True, width="stretch", height=430, column_config={
            "İlk mail": st.column_config.DatetimeColumn(format="DD.MM.YYYY HH:mm"),
            "Son mail": st.column_config.DatetimeColumn(format="DD.MM.YYYY HH:mm")})
        ortak.excel_butonu("Excel'e aktar", {"Firmalar": firma}, "gonderim_gecmisi_firmalar", key="gg_x1")
    with t2:
        tum = df.sort_values("Zaman", ascending=False)
        tablo = pd.DataFrame({
            "id": tum["id"], "Zaman": tum["Zaman"], "Gönderen": tum["sahip_id"].map(adlar), "Firma": tum["Firma"],
            "E-posta": tum["alici"], "Konu": tum["konu"], "Tür": tum["adim"].map(lambda a: "İlk mail" if a == 0 else
                                                                                   f"Hatırlatma {a}"),
            "Durum": tum["durum"].map(DURUM), "Kampanya": tum["kampanya"],
            "Takip kodu": tum["ref"].fillna("").str.upper()})
        st.dataframe(tablo.drop(columns=["id"]), hide_index=True, width="stretch", height=430, column_config={
            "Zaman": st.column_config.DatetimeColumn(format="DD.MM.YYYY HH:mm")})
        ortak.excel_butonu("Excel'e aktar", {"Mailler": tablo.drop(columns=["id"])}, "gonderim_gecmisi", key="gg_x2")
        secenek = {int(r.id): f"{r.Zaman:%d.%m.%Y %H:%M} · {r.Firma} · {str(r.Konu)[:60]}"
                   for r in tablo.head(500).itertuples()}
        mid = st.selectbox("Mail içeriğini göster", [None] + list(secenek), key="gg_mail",
                           format_func=lambda i: "— seçin —" if i is None else secenek[i])
        if mid:
            with oturum() as s:
                m = s.get(Mesaj, mid)
                hesap = s.scalar(select(MailHesabi).where(MailHesabi.kullanici_id == m.sahip_id))
                paket = PaketDeposu.yukle(s).al(m.dil) or PaketDeposu.yukle(s).al("en")
                imza = imza_bilgisi(hesap, paket, m.dil) if hesap else {}
                st.markdown(f"**Kime:** {m.alici}  \n**Konu:** {m.konu}")
                components.html(html_olustur(m.paragraf_listesi, imza, m.dil, "", False), height=420, scrolling=True)
    with t3:
        g = df.groupby("sahip_id")
        kisi_tablo = pd.DataFrame({
            "Kullanıcı": [adlar.get(i, i) for i in g.groups],
            "Gönderilen mail": g.apply(lambda x: int((x["durum"] == "gonderildi").sum())).values,
            "Firma": g["musteri_id"].nunique().values,
            "Yanıt veren firma": g.apply(lambda x: x.loc[x["Yanıt"], "musteri_id"].nunique()).values,
            "Son gönderim": g["Zaman"].max().values,
        }).sort_values("Gönderilen mail", ascending=False)
        st.dataframe(kisi_tablo, hide_index=True, width="stretch", column_config={
            "Son gönderim": st.column_config.DatetimeColumn(format="DD.MM.YYYY HH:mm")})
