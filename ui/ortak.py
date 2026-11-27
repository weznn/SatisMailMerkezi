"""Arayüz yardımcıları: oturumdaki kullanıcı, yetki kapsamı, saat biçimi, Excel indirme."""
import io
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import pandas as pd
import streamlit as st
from sqlalchemy import select

from core.config import ZAMAN_DILIMI
from core.db import Kullanici, oturum

TZ = ZoneInfo(ZAMAN_DILIMI)


def tz_adi():
    """Oturumdaki çalışanın bölgesi (profilden). Yoksa Türkiye."""
    try:
        return st.session_state.get("saat_dilimi") or ZAMAN_DILIMI
    except Exception:
        return ZAMAN_DILIMI


def tz():
    return ZoneInfo(tz_adi())


def tz_kisa():
    from core.config import BOLGELER
    from ui.ceviri import T
    return T(BOLGELER.get(tz_adi(), tz_adi())).split(" (")[0]

DURUM_MESAJ = {"taslak": "📝 Taslak", "kuyrukta": "⏳ Kuyrukta", "gonderiliyor": "📤 Gönderiliyor",
               "gonderildi": "✅ Gönderildi", "basarisiz": "❌ Başarısız", "iptal": "⛔ İptal"}
DURUM_KAMPANYA = {"taslak": "📝 Taslak", "aktif": "🟢 Aktif", "duraklatildi": "⏸️ Duraklatıldı",
                  "tamamlandi": "🏁 Tamamlandı", "iptal": "⛔ İptal"}
DURUM_MUSTERI = {"aktif": "⚪ Aktif", "yanit_verdi": "💬 Yanıt verdi", "firsat": "⭐ Fırsat", "cikti": "🚫 Listeden çıktı",
                 "gecersiz": "↩️ Geçersiz adres"}
TUR_YANIT = {"yanit": "💬 Yanıt", "otomatik_yanit": "🤖 Otomatik yanıt", "geri_dondu": "↩️ Geri döndü",
             "cikmak_istiyor": "🚫 Çıkmak istiyor", "okundu": "👁 Okundu bilgisi"}
DURUM_YANIT = {"yeni": "🆕 Yeni", "okundu": "👁️ Okundu", "firsat": "⭐ Fırsat", "kapandi": "✔️ Kapandı"}


def kullanici() -> Kullanici:
    return st.session_state.get("kullanici")


def yonetici_mi():
    k = kullanici()
    return bool(k and k.rol == "yonetici")


def kapsam():
    """Bu sayfada görülecek kullanıcı id'leri. Satışçı: sadece kendisi. Yönetici: seçtiği kişi ya da herkes (None)."""
    k = kullanici()
    if not yonetici_mi():
        return [k.id]
    secim = st.session_state.get("gorunum_kullanici", "hepsi")
    return None if secim == "hepsi" else [secim]


def kapsa(sorgu, kolon):
    ids = kapsam()
    return sorgu if ids is None else sorgu.where(kolon.in_(ids))


@st.cache_data(ttl=30)
def kullanici_adlari():
    with oturum() as s:
        return {u.id: (u.ad_soyad or u.kullanici_adi) for u in s.scalars(select(Kullanici))}


def yerel(dt, bicim="%d.%m.%Y %H:%M"):
    if not dt:
        return ""
    return dt.replace(tzinfo=timezone.utc).astimezone(tz()).strftime(bicim)


def excel_bayt(sayfalar: dict):
    tampon = io.BytesIO()
    with pd.ExcelWriter(tampon, engine="openpyxl") as yazici:
        for ad, tablo in sayfalar.items():
            ad = ad[:31]
            tablo.to_excel(yazici, sheet_name=ad, index=False)
            ws = yazici.sheets[ad]
            ws.freeze_panes = "A2"
            for i, kolon in enumerate(tablo.columns, start=1):
                uzunluk = max([len(str(kolon))] + [len(str(v)) for v in tablo[kolon].head(300)])
                ws.column_dimensions[ws.cell(row=1, column=i).column_letter].width = min(max(10, uzunluk + 2), 60)
    return tampon.getvalue()


def excel_butonu(etiket, sayfalar, dosya_adi, key=None):
    st.download_button(etiket, data=excel_bayt(sayfalar), key=key,
                       file_name=f"{dosya_adi}_{datetime.now():%Y%m%d_%H%M}.xlsx",
                       mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


def flash(metin, tur="success"):
    st.session_state["_flash"] = (tur, metin)


def flash_goster():
    if st.session_state.get("_flash"):
        tur, metin = st.session_state.pop("_flash")
        getattr(st, tur)(metin)


# ---- Sayfalar arası geçiş (app.py doldurur) ve müşteri seçici
SAYFALAR = {}


def musteri_kartina_git(musteri_id):
    st.session_state.kart_musteri = int(musteri_id)
    if "kart" in SAYFALAR:
        st.switch_page(SAYFALAR["kart"])


def musteri_secici(etiket="Müşteri", key="musteri_sec", bos_secenek=False):
    """Kapsamdaki müşterilerden arama yapılabilen seçim kutusu. Döner: müşteri id veya None."""
    from core.db import Musteri
    with oturum() as s:
        liste = s.execute(kapsa(select(Musteri.id, Musteri.firma, Musteri.firma_ham, Musteri.eposta)
                                .order_by(Musteri.firma), Musteri.sahip_id)).all()
    if not liste:
        st.info("Henüz müşteri yok.")
        return None
    adlar = {i: f"{(f or fh or '(firma yok)')[:50]} — {e or 'e-posta yok'}" for i, f, fh, e in liste}
    secenekler = ([None] if bos_secenek else []) + list(adlar)
    onceki = st.session_state.get("kart_musteri")
    idx = secenekler.index(onceki) if onceki in secenekler else 0
    return st.selectbox(etiket, secenekler, index=idx, key=key,
                        format_func=lambda i: "— seçilmedi —" if i is None else adlar[i],
                        placeholder="Firma adı veya e-posta yazın...")


def secim_tablosu(df, key, varsayilan=False, yukseklik=400, duzenlenebilir=(), column_config=None, column_order=None):
    """Tablonun başına 'Seç' kutusu ekler; üstte '☑️ Tümünü seç' ve '✖️ Seçimi kaldır' butonları olur.
    Döner: (düzenlenmiş tablo, seçili satırların maskesi). 'id' kolonu varsa gizlenir."""
    durum_key = f"_tumu_{key}"
    deger, surum = st.session_state.get(durum_key, (varsayilan, 0))
    c1, c2, c3 = st.columns([1, 1, 3])
    if c1.button("☑️ Tümünü seç", key=f"{key}_tum", use_container_width=True):
        deger, surum = True, surum + 1
    if c2.button("✖️ Seçimi kaldır", key=f"{key}_hic", use_container_width=True):
        deger, surum = False, surum + 1
    st.session_state[durum_key] = (deger, surum)
    t = df.copy()
    t.insert(0, "Seç", deger)
    imza = hash(tuple(t["id"])) if "id" in t else len(t)          # liste değişince seçimler karışmasın
    gizli = [c for c in t.columns if c == "id"]
    config = {"Seç": st.column_config.CheckboxColumn("Seç", width="small"), **(column_config or {})}
    for g in gizli:
        config[g] = None
    duz = st.data_editor(t, key=f"{key}_{surum}_{imza}", hide_index=True, width="stretch", height=yukseklik,
                         disabled=[c for c in t.columns if c not in ("Seç", *duzenlenebilir)],
                         column_config=config, column_order=column_order)
    secili = duz["Seç"].fillna(False).astype(bool)
    c3.markdown(f"<div style='padding-top:.45rem'><b>{int(secili.sum())}</b> / {len(t)} seçili</div>", unsafe_allow_html=True)
    return duz, secili


def tarama_paneli(anahtar="tarama", kullanici_id=None):
    """Gelen kutusu taraması: elle başlat → son 7 gün okunur → kendiliğinden biter. Çalışırken 'Durdur'.
    kullanici_id: yönetici başka bir kullanıcının kutusunu tarıyorsa onun id'si."""
    from types import SimpleNamespace
    from core import tarama
    u = SimpleNamespace(id=kullanici_id or kullanici().id)

    @st.fragment(run_every=2 if tarama.calisiyor_mu(u.id) else None)
    def _panel():
        d = tarama.durum(u.id)
        if d["durum"] == "calisiyor":
            gecen = int((datetime.now() - d["baslangic"]).total_seconds())
            a, b = st.columns([4, 1])
            a.info(f"🔄 {d['mesaj']} ({gecen} sn)")
            if b.button("⏹ Durdur", key=f"{anahtar}_durdur", use_container_width=True):
                tarama.durdur(u.id)
                st.rerun()
            return
        if d.get("baslangic") and st.session_state.get(f"{anahtar}_izleniyor"):
            st.session_state.pop(f"{anahtar}_izleniyor")
            st.rerun()                     # tarama bitti: sayfayı yenile, otomatik yenileme dursun
        {"bitti": st.success, "hata": st.error, "durduruldu": st.warning}.get(d["durum"], lambda m: None)(d.get("mesaj"))
        if st.button(f"🔍 Taramayı başlat (son {tarama.GUN} gün)", type="primary", key=f"{anahtar}_baslat"):
            tarama.baslat(u.id)
            st.session_state[f"{anahtar}_izleniyor"] = True
            st.rerun()
        st.caption(f"Tarama sadece siz başlattığınızda yapılır: son {tarama.GUN} günün mailleri bir kez okunur ve "
                   "tarama kendiliğinden durur. Outlook'a sürekli erişilmez.")
    _panel()



def adina_calis(hedef_id):
    """Yönetici seçtiği kullanıcının paneline geçer (şifresiz). Her geçiş işlem kaydına yazılır."""
    from core.db import Kullanici, kaydet_islem
    u = kullanici()
    if u.rol != "yonetici" or st.session_state.get("asil_yonetici_id") or hedef_id == u.id:
        return
    with oturum() as s:
        hedef = s.get(Kullanici, hedef_id)
        if not hedef or not hedef.aktif:
            return
        kaydet_islem(s, u.id, "adina_calis_basla", hedef.kullanici_adi)
        s.commit()
    for k in ("gorunum_kullanici", "secili_kampanya", "kart_musteri"):
        st.session_state.pop(k, None)
    st.session_state.asil_yonetici_id = u.id
    st.session_state.kullanici = hedef
    st.cache_data.clear()
    if "pano" in SAYFALAR:
        st.switch_page(SAYFALAR["pano"])
    st.rerun()
