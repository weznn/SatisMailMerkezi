"""Takip: mail atılan her firma bir satır. Durum, sonraki aksiyon, tarih ve not tablodan düzenlenir."""
from datetime import date, timedelta

import pandas as pd
import streamlit as st

from core import toplu
from core.db import oturum
from ui import ortak

DUZENLENEBILIR = ("Durum", "Sonraki aksiyon", "Aksiyon tarihi", "Not")
ANAHTAR = "takip_tablo"


@st.cache_data(ttl=15, show_spinner=False)
def _veri(kapsam_anahtari, surum, tz_adi=None):
    with oturum() as s:
        return toplu.takip_tablosu(s, None if kapsam_anahtari == "hepsi" else list(kapsam_anahtari), tz_adi)


def _yenile():
    st.session_state["takip_surum"] = st.session_state.get("takip_surum", 0) + 1
    deger, surum = st.session_state.get(f"_tumu_{ANAHTAR}", (False, 0))
    st.session_state[f"_tumu_{ANAHTAR}"] = (False, surum + 1)       # tabloyu yeni veriyle baştan çiz


def _kaydet(degisiklikler, mesaj):
    with oturum() as s:
        n = toplu.takip_kaydet(s, ortak.kullanici().id, degisiklikler)
    _yenile()
    ortak.flash(mesaj.format(n=n))
    st.rerun()


def _filtrele(df):
    c1, c2, c3, c4 = st.columns([2, 2, 1.6, 1.2])
    ara = c1.text_input("Ara", placeholder="Firma, e-posta, telefon, not...", key="tk_ara")
    durumlar = c2.multiselect("Durum", toplu.TAKIP_DURUMLARI, key="tk_durum", placeholder="Tümü")
    kampanyalar = ["Tümü"] + sorted(df["Kampanya"].dropna().unique().tolist())
    kampanya = c3.selectbox("Kampanya", kampanyalar, key="tk_kampanya")
    gorunum = c4.selectbox("Göster", ["Tümü", "Aksiyonu gelenler", "Açık olanlar", "Olumlu dönüşler"], key="tk_gorunum")
    t = df
    if ara:
        a = ara.lower()
        maske = pd.Series(False, index=t.index)
        for kol in ("Firma", "E-posta", "Telefon", "Not", "Sonraki aksiyon", "Bölge / ülke"):
            maske |= t[kol].astype(str).str.lower().str.contains(a, regex=False)
        t = t[maske]
    if durumlar:
        t = t[t["Durum"].isin(durumlar)]
    if kampanya != "Tümü":
        t = t[t["Kampanya"] == kampanya]
    if gorunum == "Aksiyonu gelenler":
        t = t[t["Aksiyon tarihi"].notna() & (t["Aksiyon tarihi"] <= date.today())]
    elif gorunum == "Açık olanlar":
        t = t[~t["Durum"].isin(toplu.KAPANMIS)]
    elif gorunum == "Olumlu dönüşler":
        t = t[t["Durum"].isin(toplu.OLUMLU)]
    return t


def _toplu_islemler(t, secili_idler):
    n = len(secili_idler)
    c1, c2, c3, c4, c5 = st.columns([1.2, 1.2, 1, 1, 1])
    with c1.popover(f"Durumu değiştir ({n})", disabled=not n, use_container_width=True):
        yeni = st.selectbox("Yeni durum", toplu.TAKIP_DURUMLARI, index=1, key="tk_toplu_durum")
        if st.button("Uygula", key="tk_toplu_durum_uygula", type="primary"):
            _kaydet([{"id": i, "Durum": yeni} for i in secili_idler], "{n} firmanın durumu güncellendi.")
    with c2.popover(f"Aksiyon planla ({n})", disabled=not n, use_container_width=True):
        ne = st.text_input("Sonraki aksiyon", placeholder="ör. Telefonla ara, numune gönder", key="tk_toplu_aksiyon")
        ne_zaman = st.date_input("Tarih", value=date.today() + timedelta(days=3), format="DD.MM.YYYY",
                                 key="tk_toplu_tarih")
        if st.button("Uygula", key="tk_toplu_aksiyon_uygula", type="primary"):
            _kaydet([{"id": i, "Sonraki aksiyon": ne, "Aksiyon tarihi": ne_zaman} for i in secili_idler],
                    "{n} firma için aksiyon planlandı.")
    if c3.button("Müşteri kartı", disabled=n != 1, use_container_width=True, key="tk_kart"):
        ortak.musteri_kartina_git(secili_idler[0])
    with c5.popover(f"Kaldır / sil ({n})", disabled=not n, use_container_width=True):
        st.write(f"**Takipten kaldır:** {n} firma bu tablodan çıkar, firma ve geçmişi silinmez.")
        if st.button("Takipten kaldır", key="tk_kaldir"):
            from core.silme import takipten_kaldir
            with oturum() as s:
                k = takipten_kaldir(s, secili_idler, ortak.kullanici().id, ortak.yonetici_mi())
            _yenile()
            ortak.flash(f"{k} firma takipten kaldırıldı.")
            st.rerun()
        st.divider()
        st.write(f"**{n} firma** tüm geçmişiyle (mailler, notlar, aksiyonlar) kalıcı olarak silinecek.")
        if st.button("Evet, kalıcı sil", type="primary", key="tk_sil_onay"):
            with oturum() as s:
                silinen = toplu.musterileri_sil(s, secili_idler, ortak.kullanici().id, ortak.yonetici_mi())
            _yenile()
            ortak.flash(f"{silinen} firma silindi.")
            st.rerun()
    with c4:
        disari = t[t["id"].isin(secili_idler)] if n else t
        ortak.excel_butonu("Excel'e aktar", {"Takip": disari.drop(columns=["id", "sahip_id"], errors="ignore")},
                           "takip", key="tk_excel")


def _firma_ekle():
    with st.expander("Firma ekle (telefonla / fuarda görüşülen vb.)"):
        with st.form("tk_ekle", clear_on_submit=True):
            c1, c2, c3 = st.columns(3)
            firma = c1.text_input("Firma *")
            eposta = c2.text_input("E-posta")
            telefon = c3.text_input("Telefon")
            durum = c1.selectbox("Durum", toplu.TAKIP_DURUMLARI, index=1)
            aksiyon = c2.text_input("Sonraki aksiyon")
            tarih = c3.date_input("Aksiyon tarihi", value=None, format="DD.MM.YYYY")
            notlar = st.text_input("Not")
            if st.form_submit_button("Ekle", type="primary"):
                with oturum() as s:
                    m, mesaj = toplu.musteri_ekle(s, ortak.kullanici().id, {"firma": firma, "eposta": eposta,
                                                                            "telefon": telefon, "notlar": notlar}, durum)
                    if m is not None and (aksiyon or tarih):
                        toplu.takip_kaydet(s, ortak.kullanici().id,
                                           [{"id": m.id, "Sonraki aksiyon": aksiyon, "Aksiyon tarihi": tarih}])
                if m is None:
                    st.error(mesaj)
                else:
                    _yenile()
                    ortak.flash(mesaj)
                    st.rerun()


def sayfa():
    st.title("Takip")
    st.caption("Mail attığınız firmalar. Durumu, sonraki aksiyonu ve notu doğrudan tabloda değiştirip **Kaydet**'e basın; "
               "aksiyon tarihi gelen işler Genel bakış sayfasında ve sabah özet mailinde görünür.")
    ortak.flash_goster()
    kap = ortak.kapsam()
    df = _veri("hepsi" if kap is None else tuple(kap), st.session_state.get("takip_surum", 0), ortak.tz_adi())
    _firma_ekle()
    if df.empty:
        st.info("Henüz mail atılmış firma yok. **Toplu mail** sayfasından bir liste yükleyip gönderin.")
        return
    ozet = toplu.takip_ozeti(df)
    bugun = int((df["Aksiyon tarihi"].notna() & (df["Aksiyon tarihi"] <= date.today())).sum())
    c = st.columns(6)
    c[0].metric("Mail atılan firma", ozet["toplam"])
    c[5].metric("Okunan", ozet.get("okundu", 0), help="Okundu bilgisi gelen firmalar")
    c[1].metric("İletişime geçilen", ozet["iletisim"])
    c[2].metric("Olumlu dönüş", ozet["olumlu"], help="Yanıt alındı, teklif verildi, görüşme / numune, sipariş")
    c[3].metric("Sipariş", ozet["siparis"])
    c[4].metric("Aksiyonu gelen", bugun, help="Aksiyon tarihi bugün ya da geçmiş olanlar")

    t = _filtrele(df).sort_values(["Aksiyon tarihi", "Son mail"], ascending=[True, False], na_position="last")
    if t["Aksiyon tarihi"].isna().all():
        t = t.sort_values(["Son mail", "Sıradaki gönderim"], ascending=[False, True], na_position="first")
    kolonlar = ["id", "Firma", "E-posta", "Telefon", "Bölge / ülke", "Kampanya", "İlk mail", "Son mail",
                "Okundu", "Sıradaki gönderim", "Mail", "Durum",
                "Sonraki aksiyon", "Aksiyon tarihi", "Not"] + (["Sorumlu"] if ortak.yonetici_mi() else [])
    if ortak.yonetici_mi():
        t = t.assign(Sorumlu=t["sahip_id"].map(ortak.kullanici_adlari()))
    config = {
        "Durum": st.column_config.SelectboxColumn("Durum", options=toplu.TAKIP_DURUMLARI, required=True, width="medium"),
        "Sonraki aksiyon": st.column_config.TextColumn("Sonraki aksiyon", width="medium"),
        "Aksiyon tarihi": st.column_config.DateColumn("Aksiyon tarihi", format="DD.MM.YYYY"),
        "Not": st.column_config.TextColumn("Not", width="large"),
        "İlk mail": st.column_config.DatetimeColumn("İlk mail", format="DD.MM.YYYY HH:mm",
                                                    help="İlk mailin gönderildiği saat (sizin bölgenizin saati)"),
        "Son mail": st.column_config.DatetimeColumn("Son mail", format="DD.MM.YYYY HH:mm",
                                                    help="En son giden mail (hatırlatmalar dahil)"),
        "Okundu": st.column_config.DatetimeColumn("Okundu", format="DD.MM.YYYY HH:mm",
                                                  help="Alıcının okundu bilgisi geldiği zaman (gelen kutusu taramasıyla)"),
        "Sıradaki gönderim": st.column_config.DatetimeColumn("Sıradaki gönderim", format="DD.MM.YYYY HH:mm",
                                                             help="Kuyrukta bekleyen mailin planlanan saati"),
        "Mail": st.column_config.NumberColumn("Mail", width="small", help="Gönderilen mail sayısı (hatırlatmalar dahil)"),
        "E-posta": st.column_config.TextColumn("E-posta", width="medium"),
    }
    duz, secim = ortak.secim_tablosu(t[kolonlar], ANAHTAR, yukseklik=520, duzenlenebilir=DUZENLENEBILIR,
                                     column_config=config)
    secili_idler = [int(i) for i in duz.loc[secim, "id"]]

    # Tablodaki değişiklikler
    once = t.set_index("id")[list(DUZENLENEBILIR)]
    sonra = duz.set_index("id")[list(DUZENLENEBILIR)]
    degisiklikler = []
    for i in sonra.index:
        fark = {}
        for kol in DUZENLENEBILIR:
            a, b = once.at[i, kol], sonra.at[i, kol]
            if (pd.isna(a) and pd.isna(b)) or a == b or (a in (None, "") and b in (None, "")):
                continue
            fark[kol] = None if pd.isna(b) else b
        if fark:
            degisiklikler.append({"id": int(i), **fark})
    a, b = st.columns([1, 4])
    if a.button(f"Kaydet ({len(degisiklikler)})" if degisiklikler else "Kaydet", type="primary",
                disabled=not degisiklikler, key="tk_kaydet", use_container_width=True):
        _kaydet(degisiklikler, "{n} satır kaydedildi.")
    b.caption(f"{len(t)} / {len(df)} firma gösteriliyor" + (" · kaydedilmemiş değişiklik var" if degisiklikler else ""))
    _toplu_islemler(t, secili_idler)
