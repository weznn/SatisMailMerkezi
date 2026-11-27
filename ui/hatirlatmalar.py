from datetime import date, timedelta

import pandas as pd
import streamlit as st
from sqlalchemy import select

from core.crm import HATIRLATMA_KAYNAK, bugun, hatirlatma_durum, hatirlatma_ekle
from core.db import Hatirlatma, kaydet_islem, oturum
from ui import ortak

ONCELIK = {"yuksek": "🔴 Yüksek", "normal": "🟡 Normal", "dusuk": "⚪ Düşük"}


def _kart(h, sahip_adi=""):
    bg = bugun().isoformat()
    gec = h.vade < bg
    with st.container(border=True):
        c1, c2 = st.columns([3.2, 1.4])
        with c1:
            vade_txt = "Bugün" if h.vade == bg else date.fromisoformat(h.vade).strftime("%d.%m.%Y")
            st.markdown(f"{'⚠️ **GECİKTİ** · ' if gec else ''}{ONCELIK.get(h.oncelik, '')[:2]} **{h.baslik}**  \n"
                        f"<small>📅 {vade_txt} · {HATIRLATMA_KAYNAK.get(h.kaynak, h.kaynak)}"
                        f"{' · 👤 ' + sahip_adi if sahip_adi else ''}</small>", unsafe_allow_html=True)
            if h.aciklama:
                st.caption(h.aciklama[:400])
        with c2:
            sahibi = ortak.yonetici_mi() or h.sahip_id == ortak.kullanici().id
            b1, b2 = st.columns(2)
            if b1.button("✅", key=f"tm_{h.id}", help="Tamamlandı", disabled=not sahibi):
                with oturum() as s:
                    hatirlatma_durum(s, s.get(Hatirlatma, h.id), "tamam")
                st.rerun()
            with b2.popover("⏰", help="Ertele / iptal", disabled=not sahibi):
                for etiket, gun in [("Yarın", 1), ("3 gün", 3), ("1 hafta", 7), ("1 ay", 30)]:
                    if st.button(etiket, key=f"er_{h.id}_{gun}"):
                        with oturum() as s:
                            hatirlatma_durum(s, s.get(Hatirlatma, h.id), ertele_gun=gun)
                        st.rerun()
                if st.button("🗑️ Sil", key=f"ip_{h.id}"):
                    from core.silme import hatirlatmalari_sil
                    with oturum() as s:
                        hatirlatmalari_sil(s, [h.id], ortak.kullanici().id, ortak.yonetici_mi())
                    st.rerun()
            if h.musteri_id and st.button("🗂️ Müşteri", key=f"mk_{h.id}"):
                ortak.musteri_kartina_git(h.musteri_id)


def _yeni():
    u = ortak.kullanici()
    with st.form("yeni_hatirlatma", clear_on_submit=True):
        baslik = st.text_input("Ne yapılacak? *", placeholder="ör. Müller'i arayıp teklifi sor")
        c1, c2, c3 = st.columns(3)
        vade = c1.date_input("Tarih", value=bugun() + timedelta(days=1), format="DD.MM.YYYY")
        oncelik = c2.selectbox("Öncelik", list(ONCELIK), index=1, format_func=ONCELIK.get)
        with c3:
            musteri_id = ortak.musteri_secici("Müşteri (isteğe bağlı)", key="ht_musteri", bos_secenek=True)
        aciklama = st.text_area("Not", height=80)
        if st.form_submit_button("➕ Ekle", type="primary"):
            if not baslik.strip():
                st.error("Ne yapılacağını yazın.")
                return
            with oturum() as s:
                hatirlatma_ekle(s, u.id, baslik.strip(), vade, musteri_id, aciklama, "elle", oncelik=oncelik)
                kaydet_islem(s, u.id, "hatirlatma_ekle", baslik)
                s.commit()
            ortak.flash("Hatırlatma eklendi.")
            st.rerun()


def sayfa(baslik=True):
    if baslik:
        st.title("📅 Hatırlatmalar")
    st.caption("Elle eklediğiniz işler + sistemin otomatik açtıkları: müşteri yanıt verdi, fırsat takibi, "
               "sipariş zamanı yaklaştı/geçti, görüşme sonrası takip. Her sabah özet maili gelir (Hesabım'dan kapatılabilir).")
    ortak.flash_goster()
    with st.expander("➕ Yeni hatırlatma"):
        _yeni()

    adlar = ortak.kullanici_adlari()
    bg = bugun().isoformat()
    with oturum() as s:
        hepsi = s.scalars(ortak.kapsa(select(Hatirlatma).order_by(Hatirlatma.vade), Hatirlatma.sahip_id)).all()
        for h in hepsi:
            _ = h.musteri
    coklu = ortak.kapsam() is None or len(ortak.kapsam()) > 1
    acik = [h for h in hepsi if h.durum == "acik"]
    bugunku = [h for h in acik if h.vade <= bg]
    yaklasan = [h for h in acik if h.vade > bg]
    c = st.columns(4)
    c[0].metric("⚠️ Geciken", sum(1 for h in acik if h.vade < bg))
    c[1].metric("📌 Bugün", sum(1 for h in acik if h.vade == bg))
    c[2].metric("🗓️ Önümüzdeki 7 gün", sum(1 for h in yaklasan if h.vade <= (bugun() + timedelta(days=7)).isoformat()))
    c[3].metric("✅ Bu hafta tamamlanan", sum(1 for h in hepsi if h.durum == "tamam" and h.tamamlanma
                                             and h.tamamlanma.date() >= bugun() - timedelta(days=7)))

    kaynaklar = st.multiselect("Tür", list(HATIRLATMA_KAYNAK), format_func=HATIRLATMA_KAYNAK.get, placeholder="Hepsi")
    filtre = lambda l: [h for h in l if not kaynaklar or h.kaynak in kaynaklar]
    t1, t2, t3 = st.tabs([f"📌 Bugün + geciken ({len(filtre(bugunku))})", f"🗓️ Yaklaşan ({len(filtre(yaklasan))})",
                          "✅ Tamamlanan / iptal"])
    with t1:
        if not filtre(bugunku):
            st.success("Bugün için iş yok. 🎉")
        for h in filtre(bugunku):
            _kart(h, adlar.get(h.sahip_id, "") if coklu else "")
    with t2:
        for h in filtre(yaklasan)[:200]:
            _kart(h, adlar.get(h.sahip_id, "") if coklu else "")
    with t3:
        biten = [h for h in hepsi if h.durum != "acik"]
        tablo = pd.DataFrame([{"Durum": "✅" if h.durum == "tamam" else "🗑️", "İş": h.baslik,
                               "Müşteri": h.musteri.firma if h.musteri else "", "Vade": h.vade,
                               "Tamamlanma": ortak.yerel(h.tamamlanma), "Tür": HATIRLATMA_KAYNAK.get(h.kaynak, h.kaynak),
                               "Kişi": adlar.get(h.sahip_id, "")} for h in reversed(biten)])
        if tablo.empty:
            st.caption("Henüz yok.")
        else:
            st.dataframe(tablo, hide_index=True, width="stretch", height=380)
            ortak.excel_butonu("📥 Excel'e aktar", {"Hatırlatmalar": tablo}, "hatirlatmalar")
