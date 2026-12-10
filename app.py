"""Satış Mail Merkezi — çok kullanıcılı kampanya, otomatik takip ve geri dönüş takibi.
Çalıştırma:  streamlit run app.py      (arka plan gönderimi için ayrıca:  python worker.py)"""
import hmac
import time
from datetime import timedelta

import streamlit as st
import streamlit.components.v1 as components
from sqlalchemy import func, select

st.set_page_config(page_title="Satış Mail Merkezi", page_icon="📨", layout="wide")

from core.config import FIRMA_ADI  # noqa: E402
from core.db import Kullanici, kaydet_islem, oturum, simdi  # noqa: E402
from core.guvenlik import imzala, sifre_dogru_mu, sifre_kurali, sifre_ozeti  # noqa: E402
from ui import ceviri, ortak  # noqa: E402
from ui.ceviri import T  # noqa: E402

ceviri.kur()          # 🌐 Türkçe / English panel

st.markdown("""<style>
.block-container {padding-top: 1.6rem;}
div[data-testid="stMetricValue"] {font-size: 1.6rem;}
</style>""", unsafe_allow_html=True)

MAKS_HATALI = 5
KILIT_DAKIKA = 15
CEREZ = "smm_oturum"
OTURUM_SAAT = 12


# ---- Oturum çerezi: sayfa yenilenince (F5) tekrar giriş istemesin. Şifre değişince eski çerezler geçersiz olur.
def _token(u):
    bitis = int(time.time()) + OTURUM_SAAT * 3600
    govde = f"{u.id}.{bitis}"
    return f"{govde}.{imzala(govde + u.sifre_ozeti[-24:])}"


def _tokenden_kullanici(token):
    try:
        uid, bitis, imza = token.split(".")
        if int(bitis) < time.time():
            return None
        with oturum() as s:
            u = s.get(Kullanici, int(uid))
        if u and u.aktif and hmac.compare_digest(imza, imzala(f"{uid}.{bitis}" + u.sifre_ozeti[-24:])):
            return u
    except Exception:
        return None
    return None


def _cerez_js(deger, saniye):
    components.html(f"""<script>
window.parent.document.cookie = "{CEREZ}={deger}; path=/; max-age={saniye}; SameSite=Strict";
</script>""", height=0)


def cerezle_giris():
    if st.session_state.get("_cikis"):
        _cerez_js("", 0)
        return
    try:
        token = st.context.cookies.get(CEREZ)
    except Exception:
        token = None
    if token:
        u = _tokenden_kullanici(token)
        if u:
            st.session_state.kullanici = u


def ilk_kurulum():
    st.title(f"📨 {FIRMA_ADI + ' ' if FIRMA_ADI else ''}Satış Mail Merkezi — İlk kurulum")
    st.info("Henüz kullanıcı yok. Yönetici hesabını oluşturun. Satış ekibini daha sonra **Yönetim** sayfasından eklersiniz.")
    with st.form("kurulum"):
        ad = st.text_input("Ad Soyad")
        kadi = st.text_input("Kullanıcı adı").strip().lower()
        eposta = st.text_input("E-posta")
        s1 = st.text_input("Şifre", type="password")
        s2 = st.text_input("Şifre (tekrar)", type="password")
        if st.form_submit_button("Yönetici hesabını oluştur", type="primary"):
            hata = sifre_kurali(s1) or (None if s1 == s2 else "Şifreler aynı değil.") or (None if kadi else "Kullanıcı adı girin.")
            if hata:
                st.error(hata)
            else:
                with oturum() as s:
                    u = Kullanici(kullanici_adi=kadi, ad_soyad=ad, eposta=eposta, sifre_ozeti=sifre_ozeti(s1), rol="yonetici")
                    s.add(u)
                    s.flush()
                    kaydet_islem(s, u.id, "ilk_kurulum", kadi)
                    s.commit()
                st.success("Hesap oluşturuldu, giriş yapabilirsiniz.")
                st.rerun()


def giris_ekrani():
    sol, orta, sag = st.columns([1, 1.2, 1])
    with sag:
        ceviri.secici()
    with orta:
        st.title("📨 Satış Mail Merkezi")
        st.caption(FIRMA_ADI)
        with st.form("giris"):
            kadi = st.text_input("Kullanıcı adı").strip().lower()
            sifre = st.text_input("Şifre", type="password")
            gonder = st.form_submit_button("Giriş yap", type="primary")
        if gonder:
            with oturum() as s:
                u = s.scalar(select(Kullanici).where(Kullanici.kullanici_adi == kadi))
                if u and u.kilit_bitis and u.kilit_bitis > simdi():
                    kalan = int((u.kilit_bitis - simdi()).total_seconds() // 60) + 1
                    st.error(f"Çok fazla hatalı deneme. Hesap {kalan} dakika kilitli.")
                elif not u or not u.aktif or not sifre_dogru_mu(sifre, u.sifre_ozeti):
                    if u:
                        u.hatali_giris += 1
                        if u.hatali_giris >= MAKS_HATALI:
                            u.kilit_bitis, u.hatali_giris = simdi() + timedelta(minutes=KILIT_DAKIKA), 0
                        kaydet_islem(s, u.id, "hatali_giris", "")
                        s.commit()
                    st.error("Kullanıcı adı veya şifre hatalı.")
                else:
                    u.hatali_giris, u.kilit_bitis, u.son_giris = 0, None, simdi()
                    kaydet_islem(s, u.id, "giris", "")
                    s.commit()
                    st.session_state.kullanici = u
                    st.session_state._cerez_yaz = _token(u)
                    st.session_state.pop("_cikis", None)
                    st.rerun()


def sifre_degistir_zorunlu():
    u = ortak.kullanici()
    st.title("🔑 Yeni şifre belirleyin")
    st.info("Yönetici şifrenizi sıfırladı veya ilk girişiniz. Devam etmek için kendi şifrenizi belirleyin.")
    with st.form("zorunlu_sifre"):
        s1 = st.text_input("Yeni şifre", type="password")
        s2 = st.text_input("Yeni şifre (tekrar)", type="password")
        if st.form_submit_button("Kaydet", type="primary"):
            hata = sifre_kurali(s1) or (None if s1 == s2 else "Şifreler aynı değil.")
            if hata:
                st.error(hata)
            else:
                with oturum() as s:
                    db_u = s.get(Kullanici, u.id)
                    db_u.sifre_ozeti, db_u.sifre_degismeli = sifre_ozeti(s1), False
                    kaydet_islem(s, u.id, "sifre_degistir", "zorunlu")
                    s.commit()
                    st.session_state.kullanici = db_u
                    st.session_state._cerez_yaz = _token(db_u)
                st.rerun()


# ---- Giriş kapısı
with oturum() as _s:
    kullanici_var = _s.scalar(select(func.count()).select_from(Kullanici)) > 0
if not kullanici_var:
    ilk_kurulum()
    st.stop()
if not ortak.kullanici():
    cerezle_giris()
if not ortak.kullanici():
    giris_ekrani()
    st.stop()

def _adina_calis_paneli(u, asil_id):
    """Yönetici, şifre girmeden bir kullanıcının hesabıyla çalışır (onun kayıtlı mail hesabından gönderir)."""
    if asil_id:
        st.warning(f"**{u.ad_soyad or u.kullanici_adi}** adına çalışıyorsunuz. Gönderilen mailler bu kişinin "
                   "hesabından gider.")
        if st.button("↩ Kendi hesabıma dön", use_container_width=True, key="adina_don"):
            with oturum() as s:
                asil = s.get(Kullanici, asil_id)
                kaydet_islem(s, asil_id, "adina_calis_bitir", u.kullanici_adi)
                s.commit()
            for k in ("asil_yonetici_id", "gorunum_kullanici", "secili_kampanya", "kart_musteri"):
                st.session_state.pop(k, None)
            st.session_state.kullanici = asil
            st.cache_data.clear()
            st.rerun()
        return
    if u.rol != "yonetici":
        return
    with oturum() as s:
        digerleri = {k.id: f"{k.ad_soyad or k.kullanici_adi} ({k.kullanici_adi})" for k in
                     s.scalars(select(Kullanici).where(Kullanici.id != u.id, Kullanici.aktif == True)  # noqa: E712
                               .order_by(Kullanici.ad_soyad))}
    if not digerleri:
        return
    with st.popover("👁 Kullanıcı paneline gir", use_container_width=True):
        st.caption("Şifresini bilmeden seçtiğiniz kullanıcının hesabıyla çalışırsınız: onun müşterileri, kampanyaları ve "
                   "kayıtlı mail hesabı (SMTP/Outlook bilgileri) kullanılır. Her geçiş işlem kaydına yazılır.")
        hedef = st.selectbox("Kullanıcı", list(digerleri), format_func=digerleri.get, key="adina_hedef")
        if st.button("Bu kullanıcının paneline gir", type="primary", key="adina_basla"):
            ortak.adina_calis(hedef)


# Oturumdaki kullanıcı hâlâ aktif mi? (yönetici pasif yaptıysa anında düşsün)
with oturum() as _s:
    _u = _s.get(Kullanici, ortak.kullanici().id)
if not _u or not _u.aktif:
    st.session_state.clear()
    st.rerun()
# Yönetici başka bir kullanıcı adına çalışıyorsa: asıl yönetici hâlâ aktif ve yönetici mi?
_asil_id = st.session_state.get("asil_yonetici_id")
if _asil_id:
    with oturum() as _s:
        _asil = _s.get(Kullanici, _asil_id)
    if not _asil or not _asil.aktif or _asil.rol != "yonetici":
        st.session_state.clear()
        st.rerun()
st.session_state.kullanici = _u
# Panel dili: girişte seçildiyse kullanıcıya kaydet, yoksa kullanıcının kayıtlı tercihini kullan
st.session_state.saat_dilimi = _u.saat_dilimi or "Europe/Istanbul"
if "panel_dili" not in st.session_state:
    st.session_state.panel_dili = _u.panel_dili or "tr"
elif not _asil_id and st.session_state.panel_dili != (_u.panel_dili or "tr"):
    with oturum() as _s:
        _s.get(Kullanici, _u.id).panel_dili = st.session_state.panel_dili
        _s.commit()
if st.session_state.pop("_cerez_yenile", None) and not _asil_id:
    st.session_state["_cerez_yaz"] = _token(_u)
if st.session_state.get("_cerez_yaz"):
    _cerez_js(st.session_state.pop("_cerez_yaz"), OTURUM_SAAT * 3600)
if _u.sifre_degismeli and not _asil_id:
    sifre_degistir_zorunlu()
    st.stop()

# ---- Sayfalar
@st.cache_resource
def _tek_seferlik():
    from core.kaynak import tek_seferlik_temizlik
    with oturum() as s:
        from core.servis import okumayi_kapat_tek_sefer
        okumayi_kapat_tek_sefer(s)
        r = tek_seferlik_temizlik(s)
    if r:
        st.cache_data.clear()
    return r


_tek_seferlik()
from ui import (gecmis, gelen, gonderilenler, hatirlatmalar, hesabim, kampanyalar, musteri_karti,  # noqa: E402
                musteriler, pano, raporlar, sablonlar, siparisler, takip, takip_tablosu, toplu_mail, yonetim)


def _sayfa(fonk, baslik, ikon, yol, **kw):
    return st.Page(fonk, title=T(baslik), icon=f":material/{ikon}:", url_path=yol, **kw)


ortak.SAYFALAR.update({
    "pano": _sayfa(pano.sayfa, "Genel bakış", "dashboard", "pano", default=True),
    "toplu": _sayfa(toplu_mail.sayfa, "Toplu mail", "forward_to_inbox", "toplu-mail"),
    "takip": _sayfa(takip_tablosu.sayfa, "Takip", "fact_check", "takip"),
    "gecmis": _sayfa(gecmis.sayfa, "Gönderim geçmişi", "history", "gonderim-gecmisi"),
    "kampanyalar": _sayfa(kampanyalar.sayfa, "Kampanyalar", "campaign", "kampanyalar"),
    "musteriler": _sayfa(musteriler.sayfa, "Müşteriler", "groups", "musteriler"),
    "kart": _sayfa(musteri_karti.sayfa, "Müşteri kartı", "badge", "musteri-karti"),
    "hatirlatmalar": _sayfa(hatirlatmalar.sayfa, "Hatırlatmalar", "event", "hatirlatmalar"),
    "analiz": _sayfa(takip.sayfa, "Sipariş analizi", "insights", "siparis-analizi"),
    "siparisler": _sayfa(siparisler.sayfa, "Siparişler", "receipt_long", "siparisler"),
    "gonderilenler": _sayfa(gonderilenler.sayfa, "Gönderilenler", "outbox", "gonderilenler"),
    "raporlar": _sayfa(raporlar.sayfa, "Raporlar", "bar_chart", "raporlar"),
    "gelen": _sayfa(gelen.sayfa, "Gelen kutusu", "inbox", "gelen"),
    "sablonlar": _sayfa(sablonlar.sayfa, "Şablonlar", "edit_note", "sablonlar"),
    "hesabim": _sayfa(hesabim.sayfa, "Hesabım", "person", "hesabim"),
})
_S = ortak.SAYFALAR
sayfalar = {
    "": [_S["pano"], _S["toplu"], _S["takip"], _S["gelen"], _S["gecmis"], _S["kampanyalar"], _S["musteriler"]],
    T("Diğer"): [_S["kart"], _S["hatirlatmalar"], _S["analiz"], _S["siparisler"], _S["gonderilenler"], _S["raporlar"],
                 _S["sablonlar"], _S["hesabim"]],
}
if _u.rol == "yonetici":
    sayfalar[T("Diğer")].append(_sayfa(yonetim.sayfa, "Yönetim", "admin_panel_settings", "yonetim"))

with st.sidebar:
    st.markdown(f"**👤 {_u.ad_soyad or _u.kullanici_adi}**  \n"
                f"<small>{'🛡️ Yönetici' if _u.rol == 'yonetici' else '💼 Satış'}</small>", unsafe_allow_html=True)
    from datetime import datetime as _dt
    st.caption(f"{ortak.tz_kisa()} · {_dt.now(ortak.tz()):%H:%M}")
    _adina_calis_paneli(_u, _asil_id)
    if _u.rol == "yonetici":
        adlar = ortak.kullanici_adlari()
        st.selectbox("Görünüm", ["hepsi"] + list(adlar), key="gorunum_kullanici",
                     format_func=lambda i: "👥 Tüm ekip" if i == "hepsi" else adlar.get(i, i),
                     help="Sayfalarda kimin verilerini göreceğinizi seçin.")
    ceviri.secici()
    if st.button("Çıkış yap", use_container_width=True):
        with oturum() as s:
            kaydet_islem(s, _u.id, "cikis", "")
            s.commit()
        panel_dili = st.session_state.get("panel_dili", "tr")
        st.session_state.clear()
        st.session_state._cikis = True     # çerezi sil, otomatik giriş yapma
        st.session_state.panel_dili = panel_dili
        st.rerun()

# Mail gönderimi yeni sürüme devredildiyse kullanıcıya göster (veriler iki uygulamada ortak)
try:
    from core import gonderim_yetkisi as _gy  # noqa: E402
    with oturum() as _s:
        if _gy.engel(_s):
            st.sidebar.info("📤 Mail gönderimi **yeni sürümde** (raporlar + Fırsat Radarı). Bu uygulama mail "
                            "göndermez; kampanyalarınız ortak kuyruktan yeni sürüm tarafından gönderilir.")
except Exception:  # noqa: BLE001
    pass
st.navigation(sayfalar).run()
