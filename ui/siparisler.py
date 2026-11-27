from datetime import datetime

import pandas as pd
import streamlit as st
from sqlalchemy import select

from core.crm import dongu_tablosu, siparisleri_ice_aktar
from core.db import Kampanya, Musteri, Siparis, ayar_oku, kaydet_islem, oturum
from core.kisi import kolon_bul
from ui import ortak
from ui.musteriler import tablo_oku


def _dongu():
    st.caption("Her müşterinin geçmiş siparişlerinden **alım döngüsü** (siparişler arası ortanca gün) çıkarılır ve bir "
               "sonraki siparişin ne zaman beklendiği hesaplanır. Zamanı yaklaşanlar için otomatik hatırlatma açılır. "
               "Tek siparişi olan müşteride varsayılan döngü kullanılır (*).")
    with oturum() as s:
        satirlar = dongu_tablosu(s, ortak.kapsam())
        once = int(ayar_oku(s, "onceden_gun", "7"))
    if not satirlar:
        st.info("Sipariş verisi yok. **Excel'den aktar** sekmesinden ERP sipariş/fatura listenizi yükleyin.")
        return
    adlar = ortak.kullanici_adlari()

    def durum(k):
        if k < -120:
            return "😴 Uykuda (120+ gün gecikmiş)"
        if k < 0:
            return "🔴 Gecikti"
        if k <= once:
            return "🟠 Yaklaşıyor"
        if k <= 60:
            return "🟡 2 ay içinde"
        return "🟢 Erken"

    df = pd.DataFrame([{"id": m.id, "Durum": durum(d["kalan_gun"]), "Firma": m.firma or m.firma_ham,
                        "E-posta": m.eposta or "—", "Son sipariş": d["son"].strftime("%d.%m.%Y"), "Sipariş sayısı": d["sayi"],
                        "Döngü (gün)": f"{d['dongu_gun']}{'' if d['kesin'] else '*'}",
                        "Beklenen": d["beklenen"].strftime("%d.%m.%Y"), "Kalan gün": d["kalan_gun"],
                        "Müşteri durumu": ortak.DURUM_MUSTERI.get(m.durum, m.durum), "Sorumlu": adlar.get(m.sahip_id, "")}
                       for m, d in satirlar])
    sayim = df["Durum"].value_counts()
    c = st.columns(5)
    for i, k in enumerate(["🔴 Gecikti", "🟠 Yaklaşıyor", "🟡 2 ay içinde", "🟢 Erken", "😴 Uykuda (120+ gün gecikmiş)"]):
        c[i].metric(k, int(sayim.get(k, 0)))
    sec = st.multiselect("Göster", list(sayim.index), default=[x for x in ["🔴 Gecikti", "🟠 Yaklaşıyor", "🟡 2 ay içinde"]
                                                                 if x in sayim.index] or list(sayim.index))
    goster = df[df["Durum"].isin(sec)].reset_index(drop=True)
    duz, secim = ortak.secim_tablosu(
        goster, "dongu_tablo", yukseklik=440,
        column_order=["Seç", "Durum", "Firma", "E-posta", "Son sipariş", "Sipariş sayısı", "Döngü (gün)", "Beklenen",
                      "Kalan gün", "Müşteri durumu"] + (["Sorumlu"] if ortak.yonetici_mi() else []))
    secili = [int(i) for i in duz.loc[secim, "id"]]
    b1, b2, b3 = st.columns(3)
    etiket = f"yeniden-siparis-{datetime.now():%Y-%m}"
    if b1.button(f"🏷️ Seçilenleri etiketle ({len(secili)})", disabled=not secili,
                 help=f"'{etiket}' etiketi verilir; Kampanyalar → Yeni kampanya'da bu etiketle hedefleyebilirsiniz."):
        u = ortak.kullanici()
        with oturum() as s:
            for i in secili:
                m = s.get(Musteri, i)
                if m and (ortak.yonetici_mi() or m.sahip_id == u.id):
                    m.etiket = etiket
            kaydet_islem(s, u.id, "dongu_etiketle", f"{len(secili)} müşteri → {etiket}")
            s.commit()
        ortak.flash(f"{len(secili)} müşteriye '{etiket}' etiketi verildi. Kampanyalar sayfasında bu etiketi seçerek "
                    "yeniden sipariş hatırlatma maili gönderebilirsiniz.")
        st.rerun()
    if b2.button("🗂️ Müşteri kartını aç", disabled=len(secili) != 1, help="Tek müşteri seçin"):
        ortak.musteri_kartina_git(secili[0])
    with b3:
        ortak.excel_butonu("📥 Excel'e aktar", {"Sipariş Döngüsü": (duz[secim] if secili else duz).drop(columns=["id", "Seç"])},
                           "siparis_dongusu")


def _liste():
    with oturum() as s:
        siparisler = s.scalars(ortak.kapsa(select(Siparis).order_by(Siparis.tarih.desc()).limit(50000), Siparis.sahip_id)).all()
        kamp = {k.id: k.ad for k in s.scalars(select(Kampanya))}
        firma = dict(s.execute(select(Musteri.id, Musteri.firma)).all())
    if not siparisler:
        st.info("Henüz sipariş kaydı yok.")
        return
    c1, c2 = st.columns([1, 3])
    donem = c1.selectbox("Dönem", ["Son 3 ay", "Son 12 ay", "Son 3 yıl", "Tümü"], index=1)
    gun = {"Son 3 ay": 92, "Son 12 ay": 366, "Son 3 yıl": 1096}.get(donem)
    if gun:
        sinir = (datetime.now() - pd.Timedelta(days=gun)).date().isoformat()
        siparisler = [x for x in siparisler if x.tarih >= sinir]
    ara = c2.text_input("Ara (firma, ürün, belge no, temsilci)")
    df = pd.DataFrame([{"id": x.id, "Tarih": datetime.fromisoformat(x.tarih).strftime("%d.%m.%Y"), "Firma": firma.get(x.musteri_id, ""),
                        "Belge": x.belge_no, "Tutar": x.tutar, "Para": x.para_birimi, "Ürünler": x.urun_metni,
                        "Kampanyadan": kamp.get(x.kampanya_id, "") if x.kampanya_id else "", "Temsilci": x.temsilci,
                        "Durum": x.durum, "Şirket": x.sirket, "Kaynak": x.kaynak}
                       for x in siparisler])
    if ara.strip():
        a = ara.strip().lower()
        df = df[df.apply(lambda r: a in " ".join(map(str, r.values)).lower(), axis=1)]
    if len(df) > 3000:
        st.caption(f"{len(df):,} sipariş — ekranda ilk 3.000 gösteriliyor; tamamı Excel'de.".replace(",", "."))
    duz, secim = ortak.secim_tablosu(df.head(3000), "siparis_liste", yukseklik=420,
                                     column_config={"Tutar": st.column_config.NumberColumn(format="%.2f")})
    secili = [int(i) for i in duz.loc[secim, "id"]]
    b1, b2, _ = st.columns([1, 1, 2])
    with b1:
        ortak.excel_butonu("📥 Excel'e aktar", {"Siparişler": df.drop(columns=["id"])}, "siparisler")
    with b2.popover(f"🗑️ Seçilenleri sil ({len(secili)})", disabled=not secili, use_container_width=True):
        st.write("Seçilen siparişler kalıcı olarak silinir.")
        if st.button("Evet, sil", type="primary", key="siparis_sil"):
            from core.silme import siparisleri_sil
            u = ortak.kullanici()
            with oturum() as s:
                n = siparisleri_sil(s, secili, u.id, ortak.yonetici_mi())
            st.cache_data.clear()
            ortak.flash(f"{n} sipariş silindi.")
            st.rerun()


def _ice_aktar():
    u = ortak.kullanici()
    st.caption("ERP'den (Logo, Netsis, Mikro vb.) aldığınız sipariş/fatura listesini yükleyin. Her ürün ayrı satırda "
               "olabilir; aynı belge numarası tek sipariş sayılır. Müşteri, e-postadan ya da **firma adından** eşleştirilir. "
               "Aynı dosyayı tekrar yüklerseniz mükerrer kayıt oluşmaz — her ay güncel listeyi yüklemeniz yeterli.")
    dosya = st.file_uploader("Excel / CSV", type=["xlsx", "csv"], key="sip_dosya")
    if not dosya:
        return
    sayfa_adi = None
    if not dosya.name.lower().endswith(".csv"):
        sayfalar = pd.ExcelFile(dosya).sheet_names
        if len(sayfalar) > 1:
            sayfa_adi = st.selectbox("Excel sayfası", sayfalar, key="sip_sayfa")
    df = tablo_oku(dosya, sayfa_adi)
    st.success(f"{len(df)} satır okundu.")
    sec = ["(yok)"] + list(df.columns)
    idx = lambda c: sec.index(c) if c in sec else 0
    c1, c2, c3 = st.columns(3)
    kolon = {
        "firma": c1.selectbox("Firma / cari adı", sec, idx(kolon_bul(df, ["Cari", "Cari Hesap", "Cari Adı", "Cari Hesap Adı", "Firma", "Müşteri", "Unvan"], ["cari", "firma", "müşteri", "unvan", "customer"], haric=["kod"]))),
        "eposta": c2.selectbox("E-posta (varsa)", sec, idx(kolon_bul(df, ["E-Posta", "Email", "Mail"], ["mail", "posta"]))),
        "tarih": c3.selectbox("Tarih *", sec, idx(kolon_bul(df, ["Tarih", "Sipariş Tarihi", "Fatura Tarihi", "Date"], ["tarih", "date"]))),
        "belge_no": c1.selectbox("Belge / fatura / sipariş no", sec, idx(kolon_bul(df, ["Belge No", "Fatura No", "Sipariş No", "Fiş No", "Evrak No"], ["belge", "fatura no", "sipariş no", "fiş no", "evrak"]))),
        "urun": c2.selectbox("Ürün / stok", sec, idx(kolon_bul(df, ["Stok Adı", "Ürün", "Stok", "Malzeme", "Ürün Adı", "Açıklama"], ["stok ad", "ürün", "malzeme", "stok"], haric=["kod"]))),
        "adet": c3.selectbox("Miktar / adet", sec, idx(kolon_bul(df, ["Miktar", "Adet", "Quantity"], ["miktar", "adet", "qty"]))),
        "tutar": c1.selectbox("Tutar", sec, idx(kolon_bul(df, ["Tutar", "Net Tutar", "Toplam", "Genel Toplam"], ["tutar", "toplam", "amount"], haric=["kdv"]))),
        "para_birimi": c2.selectbox("Para birimi", sec, idx(kolon_bul(df, ["Döviz", "Para Birimi", "Currency"], ["döviz", "para birim", "currency"]))),
    }
    kolon = {k: (None if v == "(yok)" else v) for k, v in kolon.items()}
    if not kolon["tarih"] or not (kolon["firma"] or kolon["eposta"]):
        st.error("Tarih ve firma (ya da e-posta) kolonları gerekli.")
        return
    if st.button("📥 Siparişleri aktar", type="primary"):
        with st.spinner("Aktarılıyor..."):
            with oturum() as s:
                rapor, eslesmeyen = siparisleri_ice_aktar(s, u.id, df, kolon, ortak.yonetici_mi())
        st.success(f"✅ {rapor['eklendi']} sipariş eklendi · {rapor['zaten_var']} zaten vardı · "
                   f"{rapor['tarih_yok']} satırda tarih okunamadı · {rapor['eslesmedi']} satır müşteriyle eşleşmedi.")
        if eslesmeyen:
            st.warning("Eşleşmeyen firmalar (önce Müşteriler sayfasına ekleyin ya da firma adını kontrol edin):")
            st.dataframe(pd.DataFrame(eslesmeyen.most_common(), columns=["Firma", "Satır"]), hide_index=True)


def sayfa():
    st.title("🛒 Siparişler")
    ortak.flash_goster()
    t1, t2, t3 = st.tabs(["🔄 Sipariş zamanı gelenler", "📋 Sipariş listesi", "📥 Excel'den aktar"])
    with t1:
        _dongu()
    with t2:
        _liste()
    with t3:
        _ice_aktar()
