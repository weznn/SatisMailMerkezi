import pandas as pd
import streamlit as st
from sqlalchemy import select

from core.db import MailHesabi, Musteri, Yanit, kara_listeye_ekle, kaydet_islem, oturum
from ui import ortak


def sayfa():
    u = ortak.kullanici()
    st.title("📬 Gelen Kutusu")
    st.caption("Kampanya maillerinize gelen yanıtlar, otomatik yanıtlar, geri dönen (bounce) mailler ve listeden çıkma "
               "talepleri. Tarama mailleri okundu yapmaz. Çıkmak isteyenler ve kalıcı bounce'lar otomatik kara listeye "
               "alınır, yanıt veren müşteriye takip maili gitmez.")
    ortak.flash_goster()

    hedef = u.id
    if ortak.yonetici_mi():
        with oturum() as s:
            hesaplar = {h.kullanici_id: h.eposta for h in s.scalars(select(MailHesabi).where(MailHesabi.eposta != ""))}
        adlar = ortak.kullanici_adlari()
        secenek = ["hepsi"] + [k for k in adlar if k in hesaplar]
        hedef_sec = st.selectbox("Kimin gelen kutusu", secenek, key="gelen_kim",
                                 format_func=lambda i: "Tüm ekip" if i == "hepsi"
                                 else f"{adlar.get(i, i)} — {hesaplar.get(i, '')}",
                                 help="Yönetici olarak ekibin gelen kayıtlarını görebilirsiniz. Tarama sadece kendi kutunuz için yapılır.")
        hedef = None if hedef_sec == "hepsi" else hedef_sec
    # Tarama her zaman kullanıcının KENDİ kutusu için (yönetici başka kişiyi seçse de); diğerleri sadece görüntülenir
    with oturum() as s:
        hesap = s.scalar(select(MailHesabi).where(MailHesabi.kullanici_id == u.id))
        son = hesap.son_tarama if hesap else None
    with st.container(border=True):
        st.caption(f"Kendi gelen kutunuz · son tarama: {ortak.yerel(son) or '—'}")
        ortak.tarama_paneli("gelen_tarama")

    with oturum() as s:
        q = ortak.kapsa(select(Yanit).order_by(Yanit.tarama.desc()), Yanit.sahip_id)
        if ortak.yonetici_mi() and hedef:
            q = q.where(Yanit.sahip_id == hedef)
        yanitlar = s.scalars(q).all()
        for y in yanitlar:
            _ = y.musteri
    if not yanitlar:
        st.info("Henüz kayıt yok.")
        return
    f1, f2, f3 = st.columns([1.2, 1.2, 1.5])
    turler = f1.multiselect("Tür", list(ortak.TUR_YANIT), default=["yanit", "cikmak_istiyor"], format_func=ortak.TUR_YANIT.get)
    durumlar = f2.multiselect("Durum", list(ortak.DURUM_YANIT), default=["yeni", "okundu", "firsat"],
                              format_func=ortak.DURUM_YANIT.get)
    ara = f3.text_input("Ara (firma, e-posta, metin)")
    adlar = ortak.kullanici_adlari()
    kayit = [y for y in yanitlar if (not turler or y.tur in turler) and (not durumlar or y.durum in durumlar)]
    if ara.strip():
        a = ara.strip().lower()
        kayit = [y for y in kayit if a in y.kimden.lower() or a in (y.ozet or "").lower()
                 or (y.musteri and a in (y.musteri.firma or "").lower())]
    tablo = pd.DataFrame([{"id": y.id, "Alındı": ortak.yerel(y.alinma or y.tarama), "Durum": ortak.DURUM_YANIT.get(y.durum),
                           "Tür": ortak.TUR_YANIT.get(y.tur), "Firma": y.musteri.firma if y.musteri else "",
                           "Kimden": y.kimden, "Konu": y.konu, "Mesaj": y.ozet, "Satışçı": adlar.get(y.sahip_id, "")}
                          for y in kayit])
    if tablo.empty:
        st.caption("Filtreye uyan kayıt yok.")
        return
    if not ortak.yonetici_mi():
        tablo = tablo.drop(columns=["Satışçı"])
    duz, secim = ortak.secim_tablosu(tablo, "gelen_tablo", yukseklik=330,
                                     column_config={"Mesaj": st.column_config.TextColumn(width="large")})
    secili = [int(i) for i in duz.loc[secim, "id"]]
    b1, b2, b3, b4 = st.columns(4)
    toplu = None
    if b1.button(f"👁️ Okundu ({len(secili)})", disabled=not secili):
        toplu = "okundu"
    if b2.button(f"✔️ Kapat ({len(secili)})", disabled=not secili):
        toplu = "kapandi"
    if b3.button(f"⭐ Fırsat ({len(secili)})", disabled=not secili):
        toplu = "firsat"
    with b4.popover(f"🗑️ Sil ({len(secili)})", disabled=not secili, use_container_width=True):
        st.write("Seçilen kayıtlar kalıcı olarak silinir.")
        if st.button("Evet, sil", type="primary", key="gelen_sil"):
            from sqlalchemy import delete
            with oturum() as s:
                q = delete(Yanit).where(Yanit.id.in_(secili))
                if not ortak.yonetici_mi():
                    q = q.where(Yanit.sahip_id == u.id)
                n = s.execute(q).rowcount
                kaydet_islem(s, u.id, "yanit_sil", f"{n} kayıt")
                s.commit()
            ortak.flash(f"{n} kayıt silindi.")
            st.rerun()
    if toplu:
        from core.crm import bugun, hatirlatma_ekle
        from datetime import timedelta
        with oturum() as s:
            for yid_ in secili:
                yy = s.get(Yanit, yid_)
                if not yy or (not ortak.yonetici_mi() and yy.sahip_id != u.id):
                    continue
                yy.durum = toplu
                if toplu == "firsat" and yy.musteri_id:
                    s.get(Musteri, yy.musteri_id).durum = "firsat"
                    firma = (yy.musteri.firma if yy.musteri else "") or yy.kimden
                    hatirlatma_ekle(s, yy.sahip_id, f"⭐ {firma}: teklif / fırsat takibi", bugun() + timedelta(days=3),
                                    yy.musteri_id, (yy.ozet or "")[:500], "firsat", f"firsat:{yy.id}", "yuksek")
            kaydet_islem(s, u.id, "yanit_toplu", f"{len(secili)} → {toplu}")
            s.commit()
        ortak.flash(f"{len(secili)} kayıt güncellendi.")
        st.rerun()
    with b4:
        ortak.excel_butonu("📥 Excel'e aktar", {"Gelen Kutusu": (duz[secim] if secili else duz).drop(columns=["id", "Seç"])},
                           "gelen_kutusu")

    st.divider()
    etiketler = {int(r["id"]): f"{r['Alındı']} · {r['Tür']} · {r['Firma'] or r['Kimden']}" for _, r in tablo.iterrows()}
    varsayilan = secili[0] if len(secili) == 1 else list(etiketler)[0]
    yid = st.selectbox("🔍 Ayrıntısını görmek istediğiniz kayıt", list(etiketler), index=list(etiketler).index(varsayilan),
                       format_func=etiketler.get, key="gelen_detay")
    with oturum() as s:
        y = s.get(Yanit, yid)
        m = y.musteri
    st.divider()
    sol, sag = st.columns([1.6, 1])
    with sol:
        st.markdown(f"### {ortak.TUR_YANIT.get(y.tur)} · {m.firma if m else y.kimden}")
        st.markdown(f"**Kimden:** {y.kimden}  \n**Konu:** {y.konu}  \n**Alındı:** {ortak.yerel(y.alinma or y.tarama)}")
        with st.container(border=True):
            st.text(y.ozet or "(metin yok)")
        if m:
            st.caption(f"Müşteri: {m.firma} · {m.eposta} · {m.ulke} · durum: {ortak.DURUM_MUSTERI.get(m.durum)}")
    with sag:
        not_ = st.text_area("Not", value=y.notlar, key=f"not_{yid}")
        sahibi = ortak.yonetici_mi() or y.sahip_id == u.id

        def guncelle(durum=None, musteri_durum=None, kara=False):
            with oturum() as s:
                yy = s.get(Yanit, yid)
                yy.notlar = not_
                if durum:
                    yy.durum = durum
                if yy.musteri_id and musteri_durum:
                    s.get(Musteri, yy.musteri_id).durum = musteri_durum
                if durum == "firsat":
                    from core.crm import bugun, hatirlatma_ekle
                    from datetime import timedelta
                    firma = (yy.musteri.firma if yy.musteri else "") or yy.kimden
                    hatirlatma_ekle(s, yy.sahip_id, f"⭐ {firma}: teklif / fırsat takibi", bugun() + timedelta(days=3),
                                    yy.musteri_id, (yy.ozet or "")[:500], "firsat", f"firsat:{yy.id}", "yuksek")
                if kara:
                    kara_listeye_ekle(s, yy.musteri.eposta if yy.musteri else yy.kimden, "elle (gelen kutusu)", u.id)
                    if yy.musteri_id:
                        s.get(Musteri, yy.musteri_id).durum = "cikti"
                kaydet_islem(s, u.id, "yanit_guncelle", f"{yid} {durum or ''} {musteri_durum or ''} kara={kara}")
                s.commit()
            st.rerun()

        b1, b2 = st.columns(2)
        if b1.button("⭐ Fırsat olarak işaretle", disabled=not sahibi, type="primary"):
            guncelle("firsat", "firsat")
        if b2.button("✔️ Kapat", disabled=not sahibi):
            guncelle("kapandi")
        if b1.button("👁️ Okundu", disabled=not sahibi):
            guncelle("okundu")
        if b2.button("💾 Notu kaydet", disabled=not sahibi):
            guncelle()
        if st.button("🚫 Bu müşteriyi kara listeye al", disabled=not sahibi):
            guncelle("kapandi", kara=True)
        st.caption("Fırsat işaretlenen müşteriye otomatik takip maili gitmez; 3 gün sonrasına teklif takibi hatırlatması açılır.")
        if m and st.button("🗂️ Müşteri kartını aç (görüşme / sipariş ekle)"):
            ortak.musteri_kartina_git(m.id)
