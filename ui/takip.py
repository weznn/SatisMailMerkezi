"""🎯 Müşteri Takibi — iki liste + yapılacaklar + analiz. Sade tutuldu: filtreler kapalı kutularda."""
from datetime import timedelta

import streamlit as st
from sqlalchemy import select

from core import analiz
from core.crm import GORUSME_SONUCLARI, GORUSME_TURLERI, bugun, gorusme_ekle, hatirlatma_ekle
from core.db import Kampanya, Musteri, ayar_oku, kaydet_islem, oturum
from core.servis import ai_ayarlari, taslaklari_olustur
from ui import ortak
from ui.ceviri import T

GOSTER = ["Seç", "Durum", "Firma", "E-posta", "Son sipariş", "Alım aralığı (gün)", "Beklenen", "Kalan gün",
          "Ana ürün", "Son temas"]


@st.cache_data(ttl=120, show_spinner="Müşteriler hesaplanıyor...")
def _ozet(kapsam_anahtari, onceden):
    with oturum() as s:
        return analiz.musteri_ozetleri(s, None if kapsam_anahtari == "hepsi" else list(kapsam_anahtari), onceden)


def _veri():
    kap = ortak.kapsam()
    with oturum() as s:
        onceden = int(ayar_oku(s, "onceden_gun", "7"))
    oz = _ozet("hepsi" if kap is None else tuple(kap), onceden)
    if not oz.empty:
        adlar = ortak.kullanici_adlari()
        oz = oz[~oz["musteri_durum"].isin(["cikti", "gecersiz"])].copy()
        oz["Sorumlu"] = oz["sahip_id"].map(adlar)
    return oz


def _aksiyonlar(t, secili, anahtar, liste_adi):
    """Seçilen müşterilerle iletişim: mail hazırla / görüşme işaretle / hatırlatma / kart."""
    u = ortak.kullanici()
    c1, c2, c3, c4, c5 = st.columns(5)
    epostali = [i for i in secili if t.set_index("id").at[i, "E-posta"]]
    if c1.button(f"📨 Mail hazırla ({len(epostali)})", key=f"{anahtar}_mail", type="primary", disabled=not epostali,
                 help="Seçilen müşterilere kendi dillerinde mail taslağı hazırlar (sorumlu kişinin hesabından gider). "
                      "Sonra Kampanyalar'da önizleyip başlatırsınız."):
        with st.spinner("Taslaklar hazırlanıyor..."):
            with oturum() as s:
                musteriler = s.scalars(select(Musteri).where(Musteri.id.in_(epostali))).all()
                gruplar = {}
                for m in musteriler:
                    if ortak.yonetici_mi() or m.sahip_id == u.id:
                        gruplar.setdefault(m.sahip_id, []).append(m.id)
                ai_var = bool(ai_ayarlari(s)["anahtar"])
                son_kid, toplam = None, 0
                adlar = ortak.kullanici_adlari()
                for sahip, idler in gruplar.items():
                    ad = f"{liste_adi} – {bugun():%d.%m.%Y}" + (f" ({adlar.get(sahip, '')})" if len(gruplar) > 1 else "")
                    k = Kampanya(sahip_id=sahip, ad=ad, ai_cumlesi=ai_var, takip_aktif=True,
                                 bekleme_saniye=int(float(ayar_oku(s, "bekleme_saniye", "30"))))
                    s.add(k)
                    s.commit()
                    rapor, _, _ = taslaklari_olustur(s, k, idler, ayar_oku(s, "yedek_dil", "en"))
                    son_kid, toplam = k.id, toplam + rapor["taslak"]
                kaydet_islem(s, u.id, "takipten_kampanya", f"{liste_adi}: {toplam} taslak")
        ortak.flash(f"✅ {toplam} mail taslağı hazırlandı. Önizleyip **🚀 Başlat**'a basın.")
        st.session_state.secili_kampanya = son_kid
        if "kampanyalar" in ortak.SAYFALAR:
            st.switch_page(ortak.SAYFALAR["kampanyalar"])
        st.rerun()
    with c2.popover(f"📞 Görüşüldü ({len(secili)})", disabled=not secili, use_container_width=True):
        tur = st.selectbox("Nasıl", list(GORUSME_TURLERI), format_func=GORUSME_TURLERI.get, key=f"{anahtar}_tur")
        sonuc = st.selectbox("Sonuç", list(GORUSME_SONUCLARI), index=1, format_func=GORUSME_SONUCLARI.get, key=f"{anahtar}_sonuc")
        notu = st.text_input("Not", key=f"{anahtar}_not")
        sonraki = st.date_input("Tekrar ara (isteğe bağlı)", value=None, format="DD.MM.YYYY", key=f"{anahtar}_sonraki")
        if st.button("Kaydet", key=f"{anahtar}_gkaydet"):
            with oturum() as s:
                for i in secili:
                    m = s.get(Musteri, i)
                    if m and (ortak.yonetici_mi() or m.sahip_id == u.id):
                        gorusme_ekle(s, u.id, m, tur, notu or f"{liste_adi} takibi", notu, sonuc, None, sonraki,
                                     f"{m.firma}: tekrar ara")
            _ozet.clear()
            ortak.flash(f"{len(secili)} müşteri için görüşme kaydedildi.")
            st.rerun()
    with c3.popover(f"📅 Hatırlat ({len(secili)})", disabled=not secili, use_container_width=True):
        tarih = st.date_input("Ne zaman", value=bugun() + timedelta(days=7), format="DD.MM.YYYY", key=f"{anahtar}_ht")
        ne = st.text_input("Ne yapılacak", value=T("Ara / teklif sor"), key=f"{anahtar}_hne")
        if st.button("Ekle", key=f"{anahtar}_hekle"):
            with oturum() as s:
                for i in secili:
                    m = s.get(Musteri, i)
                    if m:
                        hatirlatma_ekle(s, m.sahip_id, f"{m.firma}: {ne}", tarih, m.id, kaynak="elle")
                s.commit()
            ortak.flash(f"{len(secili)} hatırlatma eklendi.")
            st.rerun()
    if c4.button("🗂️ Kartı aç", key=f"{anahtar}_kart", disabled=len(secili) != 1):
        ortak.musteri_kartina_git(secili[0])
    with c5:
        disari = t[t["id"].isin(secili)] if secili else t
        ortak.excel_butonu("📥 Excel", {liste_adi[:30]: disari.drop(columns=[c for c in ("id", "sahip_id", "duzenli",
                                                                                         "musteri_durum") if c in disari])},
                           "takip_listesi", key=f"{anahtar}_excel")


def _duzenli(oz):
    st.caption("Son 3 yılda **en az 3 kez** alan, siparişleri arası ortalama 1 yıldan kısa olan ve son 1 yılda hâlâ alan "
               "müşteriler. **Beklenen** = son sipariş + her zamanki alım aralığı.")
    t = oz[oz["duzenli"]].copy()
    if t.empty:
        st.info("Düzenli alan müşteri bulunamadı (sipariş verisi yüklü mü?).")
        return
    sayim = t["Durum"].value_counts()
    secenek = ["🔴 Gecikti", "🟠 Yaklaşıyor", "🟢 Zamanı var"]
    sec = st.segmented_control("Göster", secenek, default=["🔴 Gecikti", "🟠 Yaklaşıyor"], selection_mode="multi",
                               format_func=lambda x: f"{x} ({int(sayim.get(x, 0))})", key="duz_durum")
    t = t[t["Durum"].isin(sec or secenek)].sort_values("Kalan gün")
    duz, secim = ortak.secim_tablosu(t[["id"] + GOSTER[1:] + (["Sorumlu"] if ortak.yonetici_mi() else [])], "duzenli_tablo",
                                     yukseklik=420)
    _aksiyonlar(t, [int(i) for i in duz.loc[secim, "id"]], "duz", "Düzenli alanlar")


def uzun_liste(oz, ay=(11, 36), gizle=True):
    """Düzenli olmayan, son alımı ay[0]–ay[1] ay önce olan müşteriler (son 30 günde görüşülenler hariç)."""
    if oz.empty:
        return oz
    t = oz[(~oz["duzenli"]) & (oz["Geçen gün"] >= ay[0] * 30.4) & (oz["Geçen gün"] <= ay[1] * 30.4)].copy()
    if gizle:
        sinir = bugun() - timedelta(days=30)
        t = t[t["Son temas"].isna() | (t["Son temas"] < sinir)]
    return t


def duzenli_say(oz):
    return 0 if oz.empty else int((oz["duzenli"] & oz["Durum"].isin(["🔴 Gecikti", "🟠 Yaklaşıyor"])).sum())


def _uzun(oz):
    a, b = st.columns([2, 1])
    ay = a.slider("Son alımın üzerinden geçen süre (ay)", 6, 60, (11, 36), key="uzun_ay")
    gizle = b.checkbox("Son 30 günde görüşülenleri gizle", value=True, key="uzun_gizle")
    t = uzun_liste(oz, ay, gizle)
    t = t.sort_values(["Toplam sipariş", "Geçen gün"], ascending=[False, True])
    st.caption(f"**{len(t)} müşteri** son {ay[0]}–{ay[1]} aydır sipariş vermedi. Çok sipariş vermiş olanlar üstte "
               "(geri kazanma şansı en yüksek olanlar).")
    kolonlar = ["id", "Firma", "E-posta", "Son sipariş", "Geçen gün", "Toplam sipariş", "Ana ürün", "Son temas", "Ülke"] + \
        (["Sorumlu"] if ortak.yonetici_mi() else [])
    duz, secim = ortak.secim_tablosu(t[kolonlar], "uzun_tablo", yukseklik=420)
    _aksiyonlar(t, [int(i) for i in duz.loc[secim, "id"]], "uzun", "Uzun süredir almayanlar")


def _analiz(oz):
    with oturum() as s:
        sp = analiz.siparis_tablosu(s, ortak.kapsam())
    if sp.empty:
        st.info("Sipariş verisi yok.")
        return
    seg = analiz.segmentler(oz)
    c = st.columns(len(seg))
    for i, (ad, n) in enumerate(seg.items()):
        c[i].metric(ad, int(n))
    sol, sag = st.columns(2)
    with sol:
        st.markdown("**📈 Aylık sipariş sayısı (son 24 ay)**")
        st.bar_chart(analiz.aylik_siparis(sp)["Sipariş"], height=260)
    with sag:
        st.markdown("**👥 Yıllara göre müşteri**")
        yil = analiz.yillik_musteri(sp)
        st.dataframe(yil, width="stretch")
        st.caption("2021 verinin başladığı yıl olduğu için o yılın 'yeni müşteri' sayısı yüksek görünür.")
    sol, sag = st.columns(2)
    with sol:
        st.markdown("**📦 Ürünler: son 12 ay vs önceki 12 ay**")
        st.dataframe(analiz.urun_karsilastirma(sp), hide_index=True, width="stretch", height=330,
                     column_config={"Değişim %": st.column_config.NumberColumn(format="%.1f%%")})
    with sag:
        st.markdown("**👤 Sorumluya göre**")
        st.dataframe(analiz.temsilci_tablosu(oz, ortak.kullanici_adlari()), hide_index=True, width="stretch", height=330)


@st.cache_data(ttl=60, show_spinner=False)
def _mail_ozet(kapsam_anahtari):
    with oturum() as s:
        return analiz.mail_ozetleri(s, None if kapsam_anahtari == "hepsi" else list(kapsam_anahtari))


def mail_verisi():
    kap = ortak.kapsam()
    mo = _mail_ozet("hepsi" if kap is None else tuple(kap))
    if not mo.empty:
        mo = mo.copy()
        mo["Sorumlu"] = mo["sahip_id"].map(ortak.kullanici_adlari())
    return mo


MAIL_DURUMLAR = ["🔕 Yanıt yok", "💬 Yanıt verdi", "⭐ Fırsat", "⏳ Takip sürüyor", "↩️ Ulaşmadı", "🚫 Listeden çıktı"]


def _mailler(mo):
    st.caption("Mail attığınız müşteriler ve sonucu. **🔕 Yanıt yok** = otomatik takip mailleri de bitti, dönüş gelmedi "
               "→ telefonla aramak için iyi liste. Yanıtlar gelen kutusu tarandıkça kendiliğinden güncellenir.")
    if mo.empty:
        st.info("Henüz mail atılmış müşteri yok. **Müşteriler**'den müşteri ekleyip **Kampanyalar**'dan mail atınca "
                "burada sonuçlarıyla birlikte görünür.")
        return
    sayim = mo["Durum"].value_counts()
    a, b = st.columns([3, 1])
    sec = a.segmented_control("Göster", MAIL_DURUMLAR, default=["🔕 Yanıt yok", "💬 Yanıt verdi", "⭐ Fırsat"],
                              selection_mode="multi", format_func=lambda x: f"{x} ({int(sayim.get(x, 0))})", key="mail_durum")
    donem = b.selectbox("Son mail", [30, 90, 365, 0], index=1, key="mail_donem",
                        format_func=lambda g: "Tümü" if g == 0 else f"Son {g} gün")
    t = mo[mo["Durum"].isin(sec or MAIL_DURUMLAR)]
    if donem:
        t = t[t["Geçen gün"].isna() | (t["Geçen gün"] <= donem)]
    t = t.sort_values("Son mail", ascending=False)
    kolonlar = ["id", "Durum", "Firma", "E-posta", "Gönderilen mail", "Son mail", "Geçen gün", "Kampanya", "Son temas",
                "Ülke"] + (["Sorumlu"] if ortak.yonetici_mi() else [])
    duz, secim = ortak.secim_tablosu(t[kolonlar], "mail_tablo", yukseklik=420)
    _aksiyonlar(t, [int(i) for i in duz.loc[secim, "id"]], "mail", "Tekrar temas")


def sayfa():
    st.title("Sipariş analizi")
    st.caption("Sipariş geçmişinden: düzenli alanlar, uzun süredir almayanlar ve satış analizleri. Buradan seçtiğiniz "
               "firmalara geri kazanım maili hazırlayabilirsiniz.")
    ortak.flash_goster()
    oz = _veri()
    if oz.empty:
        st.info("Sipariş verisi yok. Müşteri kartından sipariş girildikçe ya da ERP raporu yüklendikçe bu sayfa dolar.")
        return
    duz_n, uzun_n = duzenli_say(oz), len(uzun_liste(oz))
    t1, t2, t4 = st.tabs([f"Düzenli alanlar ({duz_n})", f"1 yıldır almayanlar ({uzun_n})", "Analiz"])
    with t1:
        _duzenli(oz)
    with t2:
        _uzun(oz)
    with t4:
        _analiz(oz)
