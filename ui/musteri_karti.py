from datetime import datetime, timedelta, timezone

import streamlit as st
from sqlalchemy import func, select

from core.crm import (GORUSME_SONUCLARI, GORUSME_TURLERI, bugun, gorusme_ekle, hatirlatma_ekle, siparis_dongusu,
                      siparis_ekle, zaman_cizelgesi)
from core.db import Hatirlatma, Mesaj, Musteri, Siparis, Yanit, ayar_oku, kaydet_islem, oturum
from core.dil import dil_etiketi
from ui import ortak
from ui.ceviri import Tp


def sahibi_mi(m, u):
    return ortak.yonetici_mi() or m.sahip_id == u.id


def _takip_kutusu(m, mid, sahibi, mail_sayi):
    """Takip tablosundaki satırın aynısı: burada değişen Takip'te, Takip'te değişen burada görünür."""
    from datetime import date as _date
    from core import toplu
    varsayilan = m.takip_durum or ("Mail gönderildi" if mail_sayi else "")
    with st.container(border=True):
        st.markdown("**📋 Takip**" + (f" · <small>{varsayilan}</small>" if varsayilan else ""), unsafe_allow_html=True)
        with st.form(f"kart_takip_{mid}"):
            c1, c2, c3 = st.columns([1.2, 2, 1])
            durumlar = toplu.TAKIP_DURUMLARI
            durum = c1.selectbox("Durum", durumlar, index=durumlar.index(varsayilan) if varsayilan in durumlar else 1,
                                 disabled=not sahibi)
            aksiyon = c2.text_input("Sonraki aksiyon", value=m.sonraki_aksiyon or "", disabled=not sahibi,
                                    placeholder="ör. Telefonla ara, numune gönder")
            tarih = c3.date_input("Aksiyon tarihi", value=_date.fromisoformat(m.aksiyon_tarihi) if m.aksiyon_tarihi else None,
                                  format="DD.MM.YYYY", disabled=not sahibi)
            notlar = st.text_input("Not", value=m.notlar or "", disabled=not sahibi)
            if st.form_submit_button("💾 Takibi kaydet", disabled=not sahibi):
                degisim = {"id": mid}
                if durum != varsayilan:
                    degisim["Durum"] = durum
                if aksiyon != (m.sonraki_aksiyon or ""):
                    degisim["Sonraki aksiyon"] = aksiyon
                if (tarih.isoformat() if tarih else "") != (m.aksiyon_tarihi or ""):
                    degisim["Aksiyon tarihi"] = tarih
                if notlar != (m.notlar or ""):
                    degisim["Not"] = notlar
                if len(degisim) > 1:
                    with oturum() as s:
                        toplu.takip_kaydet(s, ortak.kullanici().id, [degisim])
                    st.cache_data.clear()
                    ortak.flash("Takip güncellendi; Takip tablosunda da görünür.")
                    st.rerun()


def _silme_araclari(m, mid, u):
    from sqlalchemy import delete as sil_
    from core.db import Gorusme
    from core.toplu import musterileri_sil
    c1, c2, _ = st.columns([1, 1, 3])
    with c1.popover("Müşteriyi sil", use_container_width=True):
        st.write("Bu müşteri tüm geçmişiyle (mailler, yanıtlar, görüşmeler, siparişler, hatırlatmalar) kalıcı olarak "
                 "silinecek. Geri alınamaz.")
        if st.button("Evet, kalıcı sil", type="primary", key=f"kart_sil_{mid}"):
            with oturum() as s:
                musterileri_sil(s, [mid], u.id, ortak.yonetici_mi())
            st.session_state.pop("kart_musteri", None)
            st.cache_data.clear()
            ortak.flash(f"{m.firma or m.eposta} silindi.")
            if "musteriler" in ortak.SAYFALAR:
                st.switch_page(ortak.SAYFALAR["musteriler"])
            st.rerun()
    with c2.popover("Geçmişten kayıt sil", use_container_width=True):
        with oturum() as s:
            kayitlar = [("gorusme", g.id, f"Görüşme · {g.tarih:%d.%m.%Y} · {g.konu[:50]}") for g in
                        s.scalars(select(Gorusme).where(Gorusme.musteri_id == mid).order_by(Gorusme.tarih.desc()))]
            kayitlar += [("siparis", x.id, f"Sipariş · {x.tarih} · {x.belge_no or ''} {x.urun_metni[:40]}") for x in
                         s.scalars(select(Siparis).where(Siparis.musteri_id == mid).order_by(Siparis.tarih.desc()))]
            kayitlar += [("hatirlatma", h.id, f"Hatırlatma · {h.vade} · {h.baslik[:50]}") for h in
                         s.scalars(select(Hatirlatma).where(Hatirlatma.musteri_id == mid))]
            kayitlar += [("yanit", y.id, f"Gelen mail · {y.kimden} · {(y.konu or '')[:40]}") for y in
                         s.scalars(select(Yanit).where(Yanit.musteri_id == mid))]
            kayitlar += [("mesaj", x.id, f"Giden mail · {x.gonderilme or x.olusturma:%d.%m.%Y} · {x.konu[:40]}") for x in
                         s.scalars(select(Mesaj).where(Mesaj.musteri_id == mid))]
        if not kayitlar:
            st.caption("Silinecek kayıt yok.")
        else:
            secim = st.multiselect("Silinecek kayıtlar", range(len(kayitlar)), format_func=lambda i: kayitlar[i][2],
                                   key=f"kart_kayit_{mid}")
            if st.button("Seçilenleri sil", type="primary", disabled=not secim, key=f"kart_kayit_sil_{mid}"):
                from core.db import Gorusme as G
                tablolar = {"gorusme": G, "siparis": Siparis, "hatirlatma": Hatirlatma, "yanit": Yanit, "mesaj": Mesaj}
                with oturum() as s:
                    for i in secim:
                        tur, kid, _ = kayitlar[i]
                        if tur == "mesaj":
                            from sqlalchemy import update as gnc
                            s.execute(gnc(Yanit).where(Yanit.mesaj_id == kid).values(mesaj_id=None))
                        s.execute(sil_(tablolar[tur]).where(tablolar[tur].id == kid))
                    kaydet_islem(s, u.id, "kayit_sil", f"müşteri={mid} {len(secim)} kayıt")
                    s.commit()
                st.cache_data.clear()
                ortak.flash(f"{len(secim)} kayıt silindi.")
                st.rerun()


def sayfa():
    st.title("🗂️ Müşteri Kartı")
    ortak.flash_goster()
    mid = ortak.musteri_secici("Müşteri seçin", key="kart_secim")
    if not mid:
        return
    st.session_state.kart_musteri = mid
    u = ortak.kullanici()
    with oturum() as s:
        m = s.get(Musteri, mid)
        if not m or (not ortak.yonetici_mi() and m.sahip_id != u.id):
            st.error("Bu müşteriye erişiminiz yok.")
            return
        siparisler = s.scalars(select(Siparis).where(Siparis.musteri_id == mid).order_by(Siparis.tarih)).all()
        tarihler = [x.tarih for x in siparisler] + ([m.son_siparis] if m.son_siparis else [])
        dongu = siparis_dongusu(tarihler, int(ayar_oku(s, "varsayilan_dongu", "180")))
        mail_sayi = s.scalar(select(func.count()).select_from(Mesaj).where(Mesaj.musteri_id == mid, Mesaj.durum == "gonderildi"))
        yanit_sayi = s.scalar(select(func.count()).select_from(Yanit).where(Yanit.musteri_id == mid, Yanit.tur == "yanit"))
        acik = s.scalars(select(Hatirlatma).where(Hatirlatma.musteri_id == mid, Hatirlatma.durum == "acik")
                         .order_by(Hatirlatma.vade)).all()
        olaylar = zaman_cizelgesi(s, mid)
    sahibi = ortak.yonetici_mi() or m.sahip_id == u.id

    st.subheader(f"{m.firma or m.firma_ham or m.eposta}")
    st.caption(f"✉️ {m.eposta or '⚠️ e-posta yok'}{' · CC: ' + m.cc.replace(';', ', ') if m.cc else ''} · 👤 {m.kisi or '-'} · "
               f"🌍 {dil_etiketi(m.dil)} {m.ulke} · {ortak.DURUM_MUSTERI.get(m.durum, m.durum)} · "
               f"Sorumlu: {ortak.kullanici_adlari().get(m.sahip_id, '')}{' · 🏷️ ' + m.etiket if m.etiket else ''}"
               f"{' · 🏢 ' + m.kaynak_sirket if m.kaynak_sirket else ''}{' · 💳 ' + m.odeme_tipi if m.odeme_tipi else ''}")
    if sahibi:
        _silme_araclari(m, mid, u)
    if not m.eposta and sahibi_mi(m, u):
        with st.form(f"eposta_ekle_{mid}"):
            a_, b_ = st.columns([3, 1])
            yeni = a_.text_input("Bu müşterinin e-postası yok — ekleyin (kampanyalarda kullanılabilsin)",
                                 placeholder="satinalma@firma.com")
            if b_.form_submit_button("💾 Ekle"):
                from core.servis import adresleri_ayikla
                from core.dil import dil_tespit
                adres = (adresleri_ayikla(yeni)[0] or [""])[0].lower()
                with oturum() as s:
                    if not adres:
                        st.error("Geçerli bir e-posta girin.")
                    elif s.scalar(select(Musteri.id).where(Musteri.eposta == adres)):
                        st.error("Bu e-posta başka bir müşteride kayıtlı.")
                    else:
                        mm = s.get(Musteri, mid)
                        mm.eposta = adres
                        kod, kaynak = dil_tespit("", "", adres, "")
                        if kod and mm.dil_kaynak in ("erp tahmini", "varsayılan", ""):
                            mm.dil, mm.dil_kaynak = kod, kaynak
                        kaydet_islem(s, u.id, "musteri_eposta", f"{mm.firma_ham} → {adres}")
                        s.commit()
                        ortak.flash("E-posta eklendi.")
                        st.rerun()
    _takip_kutusu(m, mid, sahibi, mail_sayi)
    c = st.columns(6)
    c[0].metric("🛒 Sipariş", len(siparisler) or (1 if m.son_siparis else 0))
    ciro = {}
    for x in siparisler:
        ciro[x.para_birimi] = ciro.get(x.para_birimi, 0) + x.tutar
    c[1].metric("💰 Toplam", " / ".join(f"{v:,.0f} {k}" for k, v in ciro.items()) or "-")
    c[2].metric("🔁 Alım döngüsü", f"{dongu['dongu_gun']} gün{'' if dongu['kesin'] else '*'}" if dongu else "-",
                help="Siparişler arası ortanca gün. * = tek sipariş var, varsayılan döngü kullanıldı.")
    if dongu:
        k = dongu["kalan_gun"]
        c[3].metric("📆 Beklenen sipariş", dongu["beklenen"].strftime("%d.%m.%Y"),
                    delta=f"{abs(k)} gün {'geçti' if k < 0 else 'kaldı'}", delta_color="inverse" if k < 0 else "normal")
    else:
        c[3].metric("📆 Beklenen sipariş", "-")
    c[4].metric("📨 Giden mail", mail_sayi)
    c[5].metric("💬 Yanıt", yanit_sayi)

    sol, sag = st.columns([1.5, 1], gap="large")
    with sol:
        st.markdown("#### 🕓 Geçmiş")
        if not olaylar:
            st.caption("Henüz kayıt yok.")
        for zaman, ikon, baslik, detay in olaylar[:80]:
            with st.container(border=True):
                st.markdown(f"{ikon} **{Tp(baslik, True)}** · <small>{ortak.yerel(zaman, '%d.%m.%Y %H:%M') if zaman.hour or zaman.minute else zaman.strftime('%d.%m.%Y')}</small>",
                            unsafe_allow_html=True)
                if detay:
                    st.caption(detay)
    with sag:
        st.markdown("#### 📅 Açık işler")
        if not acik:
            st.caption("Açık iş yok.")
        for h in acik:
            gec = h.vade < bugun().isoformat()
            st.markdown(f"{'⚠️' if gec else '•'} {h.baslik} <small>({h.vade[8:10]}.{h.vade[5:7]})</small>", unsafe_allow_html=True)

        t1, t2, t3 = st.tabs(["📞 Görüşme ekle", "📅 Hatırlatma", "🛒 Sipariş ekle"])
        with t1, st.form("gorusme", clear_on_submit=True):
            c1, c2 = st.columns(2)
            tur = c1.selectbox("Tür", list(GORUSME_TURLERI), format_func=GORUSME_TURLERI.get)
            sonuc = c2.selectbox("Sonuç", list(GORUSME_SONUCLARI), format_func=GORUSME_SONUCLARI.get, index=1)
            tarih = c1.date_input("Tarih", value=bugun(), format="DD.MM.YYYY")
            saat = c2.time_input("Saat", value=datetime.now(ortak.tz()).time().replace(second=0, microsecond=0))
            konu = st.text_input("Konu *", placeholder="ör. Yeni sezon fiyatları konuşuldu")
            notlar = st.text_area("Notlar", height=90)
            st.markdown("**Sonraki adım** (isteğe bağlı → hatırlatma açılır)")
            c1, c2 = st.columns([1, 2])
            sonraki = c1.date_input("Ne zaman", value=None, format="DD.MM.YYYY")
            sonraki_baslik = c2.text_input("Ne yapılacak", placeholder="ör. Teklifi gönderdikten sonra ara")
            if st.form_submit_button("💾 Görüşmeyi kaydet", type="primary", disabled=not sahibi):
                if not konu.strip():
                    st.error("Konu yazın.")
                else:
                    yerel = datetime.combine(tarih, saat).replace(tzinfo=ortak.tz())
                    with oturum() as s:
                        gorusme_ekle(s, u.id, s.get(Musteri, mid), tur, konu.strip(), notlar, sonuc,
                                     yerel.astimezone(timezone.utc).replace(tzinfo=None), sonraki,
                                     sonraki_baslik.strip() or f"{m.firma}: {konu.strip()[:60]} — takip")
                    ortak.flash("Görüşme kaydedildi" + (" ve hatırlatma açıldı." if sonraki else "."))
                    st.rerun()
        with t2, st.form("kart_hatirlatma", clear_on_submit=True):
            baslik = st.text_input("Ne yapılacak? *")
            vade = st.date_input("Tarih", value=bugun() + timedelta(days=1), format="DD.MM.YYYY")
            if st.form_submit_button("➕ Ekle", disabled=not sahibi):
                if baslik.strip():
                    with oturum() as s:
                        hatirlatma_ekle(s, m.sahip_id, f"{m.firma}: {baslik.strip()}", vade, mid, kaynak="elle")
                        s.commit()
                    ortak.flash("Hatırlatma eklendi.")
                    st.rerun()
        with t3, st.form("kart_siparis", clear_on_submit=True):
            c1, c2 = st.columns(2)
            st_tarih = c1.date_input("Sipariş tarihi", value=bugun(), format="DD.MM.YYYY")
            belge = c2.text_input("Belge / fatura no")
            tutar = c1.number_input("Tutar", min_value=0.0, step=100.0)
            para = c2.selectbox("Para birimi", ["TRY", "USD", "EUR", "GBP"])
            urun = st.text_input("Ürünler", placeholder="ör. AB413 (5.000 adet) + XY625 (500 adet)")
            if st.form_submit_button("🛒 Siparişi kaydet", disabled=not sahibi):
                with oturum() as s:
                    siparis_ekle(s, u.id, s.get(Musteri, mid), st_tarih.isoformat(), tutar, para, urun, belge)
                ortak.flash("Sipariş kaydedildi; müşterinin son sipariş bilgisi ve alım döngüsü güncellendi.")
                st.rerun()
