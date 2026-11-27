"""Genel bakış: bugünün işleri ve kampanyaların durumu."""
from datetime import date, datetime, timedelta

import pandas as pd
import streamlit as st
from sqlalchemy import func, select

from core import toplu
from core.db import Kampanya, MailHesabi, Mesaj, ayar_oku, oturum
from core.servis import yerel_gun_baslangici_utc
from ui import ortak


def _uyarilar(s, u):
    hesap = s.scalar(select(MailHesabi).where(MailHesabi.kullanici_id == u.id))
    if not hesap or not hesap.gonderim_ok:
        st.warning("Mail hesabınız henüz bağlı değil. **Hesabım** sayfasından kaydedip test edin; aksi halde "
                   "kampanyalarınız gönderilmez.")
    worker = ayar_oku(s, "worker_son_calisma")
    if worker and datetime.now() - datetime.fromisoformat(worker) > timedelta(minutes=5):
        dk = int((datetime.now() - datetime.fromisoformat(worker)).total_seconds() // 60)
        st.warning(f"Arka plan servisi {dk} dakikadır çalışmıyor; kuyruktaki mailler bekliyor. Başlatma dosyasını "
                   "yeniden çalıştırın ya da **Kampanyalar → Şimdi gönder**'i kullanın.")
    elif not worker:
        st.info("Arka plan servisi henüz çalışmadı. Otomatik gönderim için uygulamayı başlatma dosyasıyla açın.")


def sayfa():
    u = ortak.kullanici()
    st.title("Genel bakış")
    st.caption(f"Hoş geldiniz, {(u.ad_soyad or u.kullanici_adi).split()[0]} · {date.today():%d.%m.%Y}")
    ortak.flash_goster()
    kap = ortak.kapsam()
    with oturum() as s:
        _uyarilar(s, u)
        q = lambda sorgu, kolon: s.scalar(ortak.kapsa(sorgu, kolon)) or 0
        bugun_giden = q(select(func.count()).select_from(Mesaj).where(
            Mesaj.durum == "gonderildi", Mesaj.gonderilme >= yerel_gun_baslangici_utc(ortak.tz_adi())), Mesaj.sahip_id)
        kuyruk = q(select(func.count()).select_from(Mesaj).where(Mesaj.durum == "kuyrukta"), Mesaj.sahip_id)
        takip = toplu.takip_tablosu(s, kap, ortak.tz_adi())
        aksiyonlar = [(m.id, m.firma or m.eposta, m.sonraki_aksiyon, m.aksiyon_tarihi, m.takip_durum or "Mail gönderildi")
                      for m in toplu.aksiyonu_gelenler(s, kap)]
        kampanyalar = []
        for k in s.scalars(ortak.kapsa(select(Kampanya).where(Kampanya.durum.in_(["aktif", "duraklatildi", "taslak"]))
                                       .order_by(Kampanya.olusturma.desc()).limit(8), Kampanya.sahip_id)):
            say = dict(s.execute(select(Mesaj.durum, func.count()).where(Mesaj.kampanya_id == k.id, Mesaj.adim == 0)
                                 .group_by(Mesaj.durum)).all())
            kampanyalar.append((k.ad, k.durum, say))
    ozet = toplu.takip_ozeti(takip)

    c = st.columns(5)
    c[0].metric("Bugün gönderilen", bugun_giden)
    c[1].metric("Kuyrukta", kuyruk)
    c[2].metric("Takipteki firma", ozet["toplam"])
    c[3].metric("Olumlu dönüş", ozet["olumlu"])
    c[4].metric("Bugünkü aksiyon", len(aksiyonlar))

    sol, sag = st.columns([1.4, 1])
    with sol, st.container(border=True):
        st.markdown(f"**Bugünkü aksiyonlar** ({len(aksiyonlar)})")
        if aksiyonlar:
            bg = date.today().isoformat()
            st.dataframe(pd.DataFrame([{
                "Tarih": date.fromisoformat(t), "Firma": f, "Aksiyon": a or "Takip et", "Durum": d,
                "Gecikme": "Gecikti" if t < bg else ""} for _, f, a, t, d in aksiyonlar]),
                hide_index=True, width="stretch", height=min(38 + 35 * len(aksiyonlar), 380),
                column_config={"Tarih": st.column_config.DateColumn("Tarih", format="DD.MM.YYYY")})
        else:
            st.caption("Bugün için planlanmış aksiyon yok.")
        if st.button("Takip tablosunu aç", key="pano_takip"):
            st.switch_page(ortak.SAYFALAR["takip"])
    with sag, st.container(border=True):
        st.markdown("**Kampanyalar**")
        if not kampanyalar:
            st.caption("Aktif kampanya yok.")
        etiket = {"aktif": "Gönderiliyor", "duraklatildi": "Duraklatıldı", "taslak": "Taslak"}
        for ad, durum, say in kampanyalar:
            toplam = sum(v for k, v in say.items() if k != "iptal") or 1
            giden = say.get("gonderildi", 0)
            st.markdown(f"{ad}  \n<small>{etiket.get(durum, durum)} · {giden} / {toplam} gönderildi"
                        f"{' · ' + str(say.get('basarisiz')) + ' başarısız' if say.get('basarisiz') else ''}</small>",
                        unsafe_allow_html=True)
            st.progress(min(giden / toplam, 1.0))
        if st.button("Yeni toplu mail", key="pano_toplu", type="primary"):
            st.switch_page(ortak.SAYFALAR["toplu"])
