import html
import json
import os
from datetime import datetime, time as dtime, timedelta, timezone

import pandas as pd
import streamlit as st
from sqlalchemy import delete, func, select

from core.config import EK_KLASORU
from core.db import Kampanya, MailHesabi, Mesaj, Musteri, ayar_oku, kaydet_islem, oturum, simdi
from core.dil import dil_etiketi, dil_rtl
from core.servis import (adresleri_ayikla, kampanya_durumu_degistir, kampanyayi_baslat, kuyrugu_isle, ornek_gonder,
                         taslagi_yenile, taslaklari_olustur, takipleri_planla)
from ui import ortak


def _hedef_musteriler(s, sahip_id, diller, durumlar, etiketler, temas_gun, ara):
    q = select(Musteri).where(Musteri.sahip_id == sahip_id, Musteri.eposta != None)  # noqa: E711
    if diller:
        q = q.where(Musteri.dil.in_(diller))
    if durumlar:
        q = q.where(Musteri.durum.in_(durumlar))
    if etiketler:
        q = q.where(Musteri.etiket.in_(etiketler))
    if temas_gun:
        sinir = simdi() - timedelta(days=temas_gun)
        q = q.where((Musteri.son_temas == None) | (Musteri.son_temas < sinir))  # noqa: E711
    liste = s.scalars(q).all()
    if ara.strip():
        a = ara.strip().lower()
        liste = [m for m in liste if a in (m.firma or "").lower() or a in (m.firma_ham or "").lower() or a in m.eposta
                 or a in (m.ulke or "").lower()]
    return liste


def _ekleri_kaydet(kampanya_id, dil, dosyalar):
    yollar = []
    klasor = os.path.join(EK_KLASORU, str(kampanya_id), dil)
    os.makedirs(klasor, exist_ok=True)
    for d in dosyalar or []:
        yol = os.path.join(klasor, os.path.basename(d.name))
        with open(yol, "wb") as f:
            f.write(d.getvalue())
        yollar.append(yol)
    return yollar


def _yeni_kampanya():
    u = ortak.kullanici()
    with oturum() as s:
        hesap = s.scalar(select(MailHesabi).where(MailHesabi.kullanici_id == u.id))
        tum = s.scalars(select(Musteri).where(Musteri.sahip_id == u.id)).all()
        genel_bekleme = int(float(ayar_oku(s, "bekleme_saniye", "4")))
    epostasiz = sum(1 for m in tum if not m.eposta)
    if not tum:
        st.info("Kampanya için önce **Müşteriler** sayfasından müşteri ekleyin.")
        return
    if not hesap or not hesap.gonderim_ok:
        st.warning("Mail hesabınız doğrulanmamış. Taslak hazırlayabilirsiniz ama gönderim için **Hesabım** sayfasından "
                   "hesabınızı kaydedip test etmelisiniz.")

    ad = st.text_input("Kampanya adı *", placeholder="ör. Kasım 2026 – Yeniden sipariş hatırlatma")
    st.markdown("**1️⃣ Kimlere gidecek?**")
    c1, c2, c3, c4 = st.columns(4)
    diller = c1.multiselect("Dil", sorted({m.dil for m in tum}), format_func=dil_etiketi, placeholder="Tümü")
    durumlar = c2.multiselect("Müşteri durumu", list(ortak.DURUM_MUSTERI), default=["aktif"],
                              format_func=ortak.DURUM_MUSTERI.get)
    etiketler = c3.multiselect("Etiket", sorted({m.etiket for m in tum if m.etiket}), placeholder="Tümü")
    temas_gun = c4.number_input("Son kaç günde mail atılmamış olsun?", 0, 365, 30,
                                help="0 = filtre yok. Aynı müşteriye sık mail atmamak için.")
    ara = st.text_input("Firma / e-posta / ülke içinde ara", key="k_ara")
    with oturum() as s:
        hedef = _hedef_musteriler(s, u.id, diller, [d for d in durumlar if d not in ("cikti", "gecersiz")],
                                  etiketler, temas_gun, ara)
    if epostasiz:
        st.caption(f"ℹ️ E-postası olmayan {epostasiz} müşteri listede görünmez (Müşteriler sayfasından e-posta ekleyebilirsiniz).")
    if hedef:
        with st.expander(f"👥 Filtreye uyan {len(hedef)} müşteri — tek tek çıkarabilirsiniz", expanded=len(hedef) <= 200):
            tablo = pd.DataFrame([{"id": m.id, "Firma": m.firma or m.firma_ham, "E-posta": m.eposta, "Dil": dil_etiketi(m.dil),
                                   "Son sipariş": m.son_siparis, "Etiket": m.etiket,
                                   "Son temas": ortak.yerel(m.son_temas, "%d.%m.%Y")} for m in hedef])
            duz, secim = ortak.secim_tablosu(tablo, "kamp_hedef", varsayilan=True, yukseklik=320)
            secili_idler = set(int(i) for i in duz.loc[secim, "id"])
        hedef = [m for m in hedef if m.id in secili_idler]
    hedef_dil = pd.Series([m.dil for m in hedef]).value_counts() if hedef else pd.Series(dtype=int)
    st.info(f"🎯 **{len(hedef)} müşteri** seçildi · " + " · ".join(f"{dil_etiketi(k)} {v}" for k, v in hedef_dil.items()))

    st.markdown("**2️⃣ Ayarlar**")
    c1, c2, c3 = st.columns(3)
    ai_cumlesi = c1.toggle("🤖 Firmaya özel AI cümlesi", value=True, help="Firmanın sitesine bakıp mailin dilinde 1 cümle ekler.")
    takip = c2.toggle("🔁 Yanıt gelmezse otomatik takip maili", value=True)
    alici_saati = c3.toggle("🕘 Alıcının yerel mesai saatinde gönder", value=True,
                            help="Almanya'ya Berlin saatiyle, BAE'ye Dubai saatiyle gönderilir.")
    c1, c2, c3, c4, c5 = st.columns([1, 1, 1.3, 1, 0.9])
    takip_gun = c1.number_input("Takip: kaç gün sonra", 2, 30, 5, disabled=not takip)
    takip_sayisi = c2.number_input("Takip: en fazla kaç kez", 1, 3, 2, disabled=not takip)
    saatler = c3.slider("Gönderim saatleri", 6, 22, (9, 17))
    bekleme = c4.number_input("⏱️ Mailler arası bekleme (sn)", 1, 600, genel_bekleme,
                              help="Her mailden sonra bu kadar saniye beklenir (+0-1 sn rastgele). Kısa aralık spam "
                                   "filtrelerine takılabilir; 20-60 sn güvenlidir. 60 sn ≈ saatte 60 mail.")
    hafta_ici = c5.checkbox("Sadece hafta içi", value=True)
    with st.expander("👥 Bilgi (CC) / Gizli (BCC) ve 📎 ekler", expanded=False):
        cc = st.text_input("Her maile CC", placeholder="mudur@gokerplast.com.tr")
        bcc = st.text_input("Her maile BCC (alıcı görmez)", placeholder="arsiv@gokerplast.com.tr")
        genel_ekler = st.file_uploader("Ekler — tüm dillere (toplam 4 MB'ı geçmesin)", accept_multiple_files=True, key="ek_genel")
        dil_ekleri = {}
        for kod in hedef_dil.index:
            dil_ekleri[kod] = st.file_uploader(f"{dil_etiketi(kod)} için ayrı ek (boşsa genel ekler gider)",
                                               accept_multiple_files=True, key=f"ek_{kod}")
        st.caption("Ekler sadece ilk maile eklenir; takip maillerine eklenmez.")

    if st.button("⚙️ Taslakları oluştur", type="primary", disabled=not (ad.strip() and hedef)):
        cc_ok, cc_hata = adresleri_ayikla(cc)
        bcc_ok, bcc_hata = adresleri_ayikla(bcc)
        if cc_hata or bcc_hata:
            st.error(f"Geçersiz adres: {', '.join(cc_hata + bcc_hata)}")
            return
        bar = st.progress(0.0, text="Hazırlanıyor...")
        with oturum() as s:
            k = Kampanya(sahip_id=u.id, ad=ad.strip(), ai_cumlesi=ai_cumlesi, takip_aktif=takip, takip_gun=int(takip_gun),
                         takip_sayisi=int(takip_sayisi), saat_baslangic=saatler[0], saat_bitis=saatler[1],
                         hafta_ici=hafta_ici, alici_saatine_gore=alici_saati, cc=";".join(cc_ok), bcc=";".join(bcc_ok),
                         bekleme_saniye=int(bekleme))
            s.add(k)
            s.flush()
            ekler = {"genel": _ekleri_kaydet(k.id, "genel", genel_ekler)}
            for kod, dosyalar in dil_ekleri.items():
                if dosyalar:
                    ekler[kod] = _ekleri_kaydet(k.id, kod, dosyalar)
            k.ekler = json.dumps(ekler)
            kaydet_islem(s, u.id, "kampanya_olustur", f"{k.id} {k.ad}")
            s.commit()
            rapor, ceviri_hata, ai_hata = taslaklari_olustur(
                s, k, [m.id for m in hedef], ayar_oku(s, "yedek_dil", "en"),
                ilerleme=lambda o, t: bar.progress(o, text=f"Hazırlanıyor: {t}"))
            kid = k.id
        mesaj = (f"✅ {rapor['taslak']} taslak hazır ({rapor['isimle']} tanesi isimle hitap). "
                 f"AI cümlesi: {rapor['ai_eklendi']} eklendi, {rapor['ai_site_yok']} sitesi olmadığı için atlandı.")
        if rapor["yedek_dil"]:
            mesaj += f" ⚠️ {rapor['yedek_dil']} müşterinin dili çevrilemedi, yedek dilde hazırlandı."
        if ai_hata:
            mesaj += f" ⚠️ AI hatası: {ai_hata[:150]}"
        ortak.flash(mesaj + " Önizleyip **Başlat**'a basın.")
        st.session_state.secili_kampanya = kid
        st.rerun()


def _kampanya_detay(kid):
    u = ortak.kullanici()
    with oturum() as s:
        k = s.get(Kampanya, kid)
        if not k or (not ortak.yonetici_mi() and k.sahip_id != u.id):
            st.error("Bu kampanyaya erişiminiz yok.")
            return
        mesajlar = s.scalars(select(Mesaj).where(Mesaj.kampanya_id == kid).order_by(Mesaj.id)).all()
        for m in mesajlar:
            _ = m.musteri
    say = pd.Series([m.durum for m in mesajlar]).value_counts().to_dict()
    yanit_veren = 0
    with oturum() as s:
        from core.db import Yanit
        yanit_veren = s.scalar(select(func.count(func.distinct(Yanit.musteri_id))).where(
            Yanit.musteri_id.in_({m.musteri_id for m in mesajlar}), Yanit.tur == "yanit",
            Yanit.tarama >= (k.baslangic or k.olusturma))) if mesajlar else 0

    st.subheader(f"{ortak.DURUM_KAMPANYA.get(k.durum, k.durum)} · {k.ad}")
    st.caption(f"Oluşturan: {ortak.kullanici_adlari().get(k.sahip_id, '')} · {ortak.yerel(k.olusturma)} · "
               f"Saat {k.saat_baslangic}:00–{k.saat_bitis}:00 {'(alıcı saatiyle)' if k.alici_saatine_gore else '(TR saati)'}"
               f"{' · hafta içi' if k.hafta_ici else ''} · Takip: "
               f"{f'{k.takip_gun} günde bir, en fazla {k.takip_sayisi} kez' if k.takip_aktif else 'kapalı'} · "
               f"⏱️ mailler arası {k.bekleme_saniye or 'genel ayar'} sn")
    if k.durum in ("taslak", "aktif", "duraklatildi"):
        with st.popover("⚙️ Gönderim ayarlarını değiştir"):
            with st.form(f"kamp_ayar_{kid}"):
                yb = st.number_input("⏱️ Mailler arası bekleme (sn)", 1, 600, int(k.bekleme_saniye or 4))
                ys = st.slider("Gönderim saatleri", 6, 22, (k.saat_baslangic, k.saat_bitis))
                yh = st.checkbox("Sadece hafta içi", value=k.hafta_ici)
                yt = st.checkbox("Otomatik takip açık", value=k.takip_aktif)
                c1_, c2_ = st.columns(2)
                ytg = c1_.number_input("Takip: kaç gün sonra", 2, 30, int(k.takip_gun))
                yts = c2_.number_input("Takip: en fazla kaç kez", 1, 3, int(k.takip_sayisi))
                if st.form_submit_button("💾 Kaydet"):
                    with oturum() as s:
                        kk = s.get(Kampanya, kid)
                        kk.bekleme_saniye, kk.saat_baslangic, kk.saat_bitis = int(yb), ys[0], ys[1]
                        kk.hafta_ici, kk.takip_aktif, kk.takip_gun, kk.takip_sayisi = yh, yt, int(ytg), int(yts)
                        kaydet_islem(s, u.id, "kampanya_ayar", f"{kid} bekleme={yb} saat={ys}")
                        s.commit()
                    ortak.flash("Kampanya ayarları güncellendi; bekleyen mailler yeni ayarla gönderilecek.")
                    st.rerun()
    c = st.columns(6)
    c[0].metric("📝 Taslak", say.get("taslak", 0))
    c[1].metric("⏳ Kuyrukta", say.get("kuyrukta", 0))
    c[2].metric("✅ Gönderildi", say.get("gonderildi", 0))
    c[3].metric("❌ Başarısız", say.get("basarisiz", 0))
    c[4].metric("🔁 Takip maili", sum(1 for m in mesajlar if m.adim > 0 and m.durum == "gonderildi"))
    c[5].metric("💬 Yanıt veren", yanit_veren)

    b = st.columns(4)
    if k.durum == "taslak":
        if b[0].button("🚀 Başlat (hemen)", type="primary", disabled=not say.get("taslak")):
            with oturum() as s:
                n = kampanyayi_baslat(s, s.get(Kampanya, kid), u.id)
            ortak.flash(f"{n} mail kuyruğa alındı. Arka plan servisi mesai saatinde göndermeye başlar "
                        "(beklemek istemezseniz 'Şimdi gönder').")
            st.rerun()
        with b[1].popover("📅 Zamanla"):
            gun = st.date_input("Gün", value=datetime.now().date() + timedelta(days=1))
            saat = st.time_input("Saat (TR)", value=dtime(9, 0))
            if st.button("Zamanla", key="zamanla_ok"):
                yerel = datetime.combine(gun, saat).replace(tzinfo=ortak.tz())
                with oturum() as s:
                    n = kampanyayi_baslat(s, s.get(Kampanya, kid), u.id,
                                          yerel.astimezone(timezone.utc).replace(tzinfo=None))
                ortak.flash(f"{n} mail {gun:%d.%m.%Y} {saat:%H:%M} için zamanlandı.")
                st.rerun()
        if b[2].button("🔄 Taslakları şablona göre yenile", help="Şablonu değiştirdiyseniz taslakları günceller."):
            with oturum() as s:
                for m in s.scalars(select(Mesaj).where(Mesaj.kampanya_id == kid, Mesaj.durum == "taslak")):
                    taslagi_yenile(s, m)
                s.commit()
            ortak.flash("Taslaklar güncel şablonla yenilendi.")
            st.rerun()
        if b[3].button("🗑️ Kampanyayı sil"):
            with oturum() as s:
                s.execute(delete(Mesaj).where(Mesaj.kampanya_id == kid))
                s.delete(s.get(Kampanya, kid))
                kaydet_islem(s, u.id, "kampanya_sil", str(kid))
                s.commit()
            st.session_state.pop("secili_kampanya", None)
            ortak.flash("Kampanya silindi.")
            st.rerun()
    elif k.durum in ("aktif", "duraklatildi"):
        if k.durum == "aktif":
            with b[0].popover("📤 Şimdi gönder", use_container_width=True):
                st.caption("Arka plan servisini beklemeden kuyruktakileri şimdi gönderir. Sayfayı kapatmayın.")
                adet = st.number_input("En fazla kaç mail", 1, 500, 30)
                sn = st.number_input("Mailler arası bekleme (sn)", 1, 600, int(k.bekleme_saniye or 4), key="simdi_sn")
                yoksay = st.checkbox("Mesai saati dışında olsa da gönder")
                if st.button("Gönder", type="primary", key="simdi_gonder"):
                    durum = st.empty()
                    with oturum() as s:
                        r = kuyrugu_isle(s, kullanici_id=k.sahip_id, max_adet=int(adet), saat_penceresini_yoksay=yoksay,
                                         bekleme=float(sn),
                                         ilerleme=lambda n, m: durum.text(f"{n}. {m.alici} → {m.durum}"))
                    ortak.flash(f"Gönderildi: {r['gonderildi']} · Başarısız: {r['basarisiz']} · Mesai dışı bekleyen: "
                                f"{r['pencere_disi']} · Günlük limit nedeniyle bekleyen: {r['limit']}"
                                + (" · ⚠️ Mail hesabı doğrulanmamış!" if r["hesap_yok"] else ""))
                    st.rerun()
            if b[1].button("⏸️ Duraklat"):
                with oturum() as s:
                    kampanya_durumu_degistir(s, s.get(Kampanya, kid), "duraklatildi", u.id)
                st.rerun()
            if b[2].button("🔁 Takipleri şimdi kontrol et", disabled=not k.takip_aktif):
                with oturum() as s:
                    n = takipleri_planla(s, kullanici_id=k.sahip_id)
                ortak.flash(f"{n} takip maili kuyruğa eklendi.")
                st.rerun()
        else:
            if b[0].button("▶️ Devam et", type="primary"):
                with oturum() as s:
                    kampanya_durumu_degistir(s, s.get(Kampanya, kid), "aktif", u.id)
                st.rerun()
        if b[3].button("⛔ İptal et (bekleyenleri gönderme)"):
            with oturum() as s:
                kampanya_durumu_degistir(s, s.get(Kampanya, kid), "iptal", u.id)
            st.rerun()

    if not mesajlar:
        return
    t1, t2 = st.tabs(["👀 Önizleme", "📋 Mailler"])
    with t1:
        diller = list(dict.fromkeys(m.dil for m in mesajlar))
        c1, c2 = st.columns([1, 2])
        dil = c1.selectbox("Dil", diller, format_func=lambda d: f"{dil_etiketi(d)} ({sum(1 for m in mesajlar if m.dil == d)})")
        liste = [m for m in mesajlar if m.dil == dil]
        i = c2.selectbox("Mail", range(len(liste)), format_func=lambda j: f"{liste[j].musteri.firma or liste[j].alici} — "
                         f"{liste[j].alici}{' · takip ' + str(liste[j].adim) if liste[j].adim else ''}")
        m = liste[i]
        st.markdown(f"**Kime:** {m.alici}  \n**CC:** {m.cc.replace(';', ', ') or '-'} · **BCC:** {m.bcc.replace(';', ', ') or '-'}"
                    f"  \n**Konu:** {html.escape(m.konu)}  \n<small>Durum: {ortak.DURUM_MESAJ.get(m.durum)} · "
                    f"AI cümlesi: {'var' if m.ai_cumlesi else 'yok'}</small>", unsafe_allow_html=True)
        yon = "rtl" if dil_rtl(m.dil) else "ltr"
        with st.container(border=True):
            st.markdown(f'<div dir="{yon}" style="text-align:{"right" if yon == "rtl" else "left"}">'
                        + "".join(f"<p>{html.escape(p).replace(chr(10), '<br>')}</p>" for p in m.paragraf_listesi)
                        + "<p style='color:#888'>— imza —</p></div>", unsafe_allow_html=True)
        if st.button("✉️ Bu maili bana test olarak gönder"):
            try:
                with oturum() as s:
                    ornek_gonder(s, u.id, s.get(Mesaj, m.id))
                st.success("Test maili kendi adresinize gönderildi.")
            except Exception as e:
                st.error(str(e))
    with t2:
        tablo = pd.DataFrame([{"Firma": m.musteri.firma, "Alıcı": m.alici, "Dil": dil_etiketi(m.dil),
                               "Adım": "İlk mail" if m.adim == 0 else f"Takip {m.adim}",
                               "Durum": ortak.DURUM_MESAJ.get(m.durum, m.durum),
                               "Planlanan": ortak.yerel(m.planlanan), "Gönderilme": ortak.yerel(m.gonderilme),
                               "Hata": m.hata} for m in mesajlar])
        st.dataframe(tablo, hide_index=True, width="stretch", height=380)
        ortak.excel_butonu("📥 Kampanya maillerini Excel'e aktar", {"Mailler": tablo}, f"kampanya_{kid}")


def sayfa():
    st.title("📤 Kampanyalar")
    ortak.flash_goster()
    with st.expander("➕ Yeni kampanya", expanded=st.session_state.get("secili_kampanya") is None):
        _yeni_kampanya()

    with oturum() as s:
        kamp = s.scalars(ortak.kapsa(select(Kampanya).order_by(Kampanya.olusturma.desc()), Kampanya.sahip_id)).all()
        istat = {}
        for k in kamp:
            istat[k.id] = dict(s.execute(select(Mesaj.durum, func.count()).where(Mesaj.kampanya_id == k.id)
                                         .group_by(Mesaj.durum)).all())
    if not kamp:
        st.caption("Henüz kampanya yok.")
        return
    adlar = ortak.kullanici_adlari()
    tablo = pd.DataFrame([{"id": k.id, "Kampanya": k.ad, "Durum": ortak.DURUM_KAMPANYA.get(k.durum, k.durum),
                           "Sahip": adlar.get(k.sahip_id, ""), "Oluşturma": ortak.yerel(k.olusturma, "%d.%m.%Y"),
                           "Gönderildi": istat[k.id].get("gonderildi", 0), "Kuyrukta": istat[k.id].get("kuyrukta", 0),
                           "Taslak": istat[k.id].get("taslak", 0), "Başarısız": istat[k.id].get("basarisiz", 0)}
                          for k in kamp])
    st.subheader("Kampanyalarım" if not ortak.yonetici_mi() else "Kampanyalar")
    gizli = ["id"] + ([] if ortak.yonetici_mi() else ["Sahip"])
    secim = st.dataframe(tablo.drop(columns=gizli), hide_index=True, width="stretch",
        on_select="rerun", selection_mode="multi-row", key="kamp_tablo", height=min(38 * (len(tablo) + 1), 300))
    secilenler = [int(tablo.iloc[i]["id"]) for i in (secim.selection.rows if secim else [])]
    if secilenler:
        st.session_state.secili_kampanya = secilenler[-1]
    with st.popover(f"🗑️ Seçilen kampanyaları sil ({len(secilenler)})", disabled=not secilenler):
        st.write("Seçilen kampanyalar ve tüm mailleri (gönderilmiş kayıtlar, kuyruktakiler, taslaklar) kalıcı olarak "
                 "silinir. Firmalar silinmez.")
        if st.button("Evet, sil", type="primary", key="kamp_toplu_sil"):
            from core.silme import kampanyalari_sil
            with oturum() as s:
                n = kampanyalari_sil(s, secilenler, ortak.kullanici().id, ortak.yonetici_mi())
            st.session_state.pop("secili_kampanya", None)
            st.session_state.pop("kamp_tablo", None)
            ortak.flash(f"{n} kampanya silindi.")
            st.rerun()
    kid = st.session_state.get("secili_kampanya")
    if kid and kid in set(tablo["id"]):
        st.divider()
        _kampanya_detay(kid)
    else:
        st.caption("Detay için tablodan bir kampanya seçin.")
