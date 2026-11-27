import os
import streamlit as st
from sqlalchemy import select

from core.db import Kullanici, MailHesabi, ayar_oku, kaydet_islem, oturum, simdi
from core.guvenlik import sifre_dogru_mu, sifre_kurali, sifre_ozeti, sifrele
from core.mailer import baglanti_testi
from core.servis import graph_istemcisi
from ui import ortak

SAGLAYICILAR = {
    "graph": ("Microsoft 365 (şirket hesabı — önerilen)", "", 0, "", 0),
    "outlook_masaustu": ("Outlook masaüstü programı (bilgisayarımdaki Outlook'tan gönder)", "", 0, "", 0),
    "gmail": ("Gmail / Google Workspace", "smtp.gmail.com", 587, "imap.gmail.com", 993),
    "office365": ("Microsoft 365 – SMTP (şifreyle)", "smtp.office365.com", 587, "outlook.office365.com", 993),
    "outlook": ("Outlook.com (kişisel)", "smtp-mail.outlook.com", 587, "outlook.office365.com", 993),
    "ozel": ("Özel sunucu", "", 587, "", 993),
}


def _imza_gorseli_durumu(u):
    from core.servis import LOGO_YOLU, imza_gorseli_yolu
    yol = imza_gorseli_yolu(u.id)
    if os.path.exists(yol):
        c1, c2 = st.columns([1, 3])
        try:
            c1.image(yol, width=130, caption="İmza görseliniz")
        except Exception:
            c1.warning("Görsel okunamadı; yeniden yükleyin.")
        if c2.button("İmza görselini kaldır", key="imza_gorsel_sil"):
            os.remove(yol)
            st.rerun()
    elif os.path.exists(LOGO_YOLU):
        st.caption("Kendi imza görseliniz yok; maillerde şirket logosu kullanılıyor.")


def _hesap_formu():
    u = ortak.kullanici()
    with oturum() as s:
        h = s.scalar(select(MailHesabi).where(MailHesabi.kullanici_id == u.id))
        azami = int(ayar_oku(s, "azami_gunluk_limit", "1000"))
        graph_hazir = graph_istemcisi(s).hazir
    h = h or MailHesabi(kullanici_id=u.id, eposta=u.eposta, gorunen_ad=u.ad_soyad, imza_ad=u.ad_soyad)

    if h.son_test:
        (st.success if h.gonderim_ok else st.error)(f"{'🟢' if h.gonderim_ok else '🔴'} Gönderim — {h.test_mesaji} "
                                                     f"(son test {ortak.yerel(h.son_test)})")
    else:
        st.warning("⚪ Hesabınız henüz test edilmedi. Bilgileri girip **Kaydet ve test et**'e basın.")

    mevcut = h.saglayici if h.saglayici == "graph" else "outlook_masaustu" if h.saglayici == "outlook" else next(
        (k for k, v in SAGLAYICILAR.items() if v[1] and v[1] == h.smtp_host), "ozel")
    tur = st.selectbox("Mail sağlayıcısı", list(SAGLAYICILAR), index=list(SAGLAYICILAR).index(mevcut),
                       format_func=lambda k: SAGLAYICILAR[k][0])
    if tur == "graph" and not graph_hazir:
        st.warning("Microsoft 365 bağlantısını yönetici henüz kurmamış (Yönetim > Ayarlar). Kurulunca sadece e-posta "
                   "adresinizi girmeniz yeterli.")
    if tur == "outlook_masaustu":
        st.info("Mailler bu bilgisayardaki **Outlook** programı üzerinden gider (şifre gerekmez). Uygulama ve Outlook "
                "aynı bilgisayarda açık olmalı; giden mailler Outlook'un 'Gönderilmiş Öğeler'inde de görünür.")
    with st.form("hesap"):
        c1, c2 = st.columns(2)
        eposta = c1.text_input("Gönderen e-posta adresiniz", value=h.eposta).strip()
        gorunen = c2.text_input("Alıcının göreceği ad", value=h.gorunen_ad or u.ad_soyad,
                                help="ör. 'Mert Köse | Gökerplast'")
        if tur not in ("graph", "outlook_masaustu"):
            v = SAGLAYICILAR[tur]
            c1, c2 = st.columns([3, 1])
            smtp_host = c1.text_input("SMTP sunucu", value=h.smtp_host or v[1])
            smtp_port = c2.number_input("SMTP port", value=int(h.smtp_port or v[2] or 587), step=1)
            sifre = st.text_input("Şifre / uygulama şifresi" + (" (değiştirmeyecekseniz boş bırakın)" if h.sifre_sifreli else ""),
                                  type="password")
            if tur in ("gmail", "outlook", "office365"):
                st.caption("Gmail ve Outlook normal şifreyi kabul etmez; hesap güvenliği ayarlarından **uygulama şifresi** "
                           "oluşturup onu girin.")
        limit = st.number_input("Günlük gönderim limiti (alıcı, CC/BCC dahil)", 10, azami, min(int(h.gunluk_limit or 300), azami),
                                help=f"Yönetici en fazla {azami} olarak sınırlamış. Kişisel Gmail ~500, Workspace ~2000.")
        st.markdown("**İmza**")
        c1, c2 = st.columns(2)
        imza_ad = c1.text_input("Ad Soyad", value=h.imza_ad or u.ad_soyad)
        imza_unvan = c2.text_input("Unvan (Türkçe)", value=h.imza_unvan, placeholder="Satış Müdürü")
        imza_unvan_y = c1.text_input("Unvan (yabancı dillerdeki mailler için)", value=h.imza_unvan_yabanci,
                                     placeholder="Sales Manager")
        imza_tel = c2.text_input("Telefon", value=h.imza_telefon)
        imza_web = c1.text_input("Web sitesi", value=h.imza_web or "gokerplast.com.tr")
        imza_gorsel = c2.file_uploader("İmza görseli (PNG/JPG, en fazla 1 MB)", type=["png", "jpg", "jpeg"],
                                       help="Logonuz ya da imza görseliniz; mailin altında imzanın yanında görünür. "
                                            "Yüklemezseniz şirket logosu kullanılır.")
        kaydet = st.form_submit_button("💾 Kaydet ve test et", type="primary")
    _imza_gorseli_durumu(u)
    if kaydet and imza_gorsel is not None:
        if imza_gorsel.size > 1024 * 1024:
            st.error("İmza görseli 1 MB'tan büyük olamaz.")
        else:
            from core.servis import IMZA_KLASORU, imza_gorseli_yolu
            os.makedirs(IMZA_KLASORU, exist_ok=True)
            with open(imza_gorseli_yolu(u.id), "wb") as f:
                f.write(imza_gorsel.getvalue())
    if kaydet:
        with oturum() as s:
            db_h = s.scalar(select(MailHesabi).where(MailHesabi.kullanici_id == u.id))
            if not db_h:
                db_h = MailHesabi(kullanici_id=u.id)
                s.add(db_h)
            db_h.saglayici = {"graph": "graph", "outlook_masaustu": "outlook"}.get(tur, "smtp")
            db_h.eposta, db_h.gorunen_ad, db_h.gunluk_limit = eposta, gorunen, int(limit)
            db_h.imza_ad, db_h.imza_unvan, db_h.imza_unvan_yabanci = imza_ad, imza_unvan, imza_unvan_y
            db_h.imza_telefon, db_h.imza_web = imza_tel, imza_web
            if tur not in ("graph", "outlook_masaustu"):
                db_h.smtp_host, db_h.smtp_port = smtp_host, int(smtp_port)
                if sifre:
                    db_h.sifre_sifreli = sifrele(sifre)
            with st.spinner("Bağlantı test ediliyor..."):
                g_ok, t_ok, mesaj = baglanti_testi(db_h, graph_istemcisi(s))
            db_h.gonderim_ok, db_h.test_mesaji, db_h.son_test = g_ok, mesaj, simdi()
            if t_ok is not None:
                db_h.takip_ok = t_ok
            kaydet_islem(s, u.id, "hesap_kaydet", f"{db_h.saglayici} {eposta} gonderim={g_ok} takip={t_ok}")
            s.commit()
        st.rerun()


OKUMA = {"outlook": "💻 Outlook masaüstü programından (Outlook açık olmalı)",
         "web": "🌐 Outlook web'den (tarayıcıyla bir kez giriş yapılır)"}


def _okuma():
    """IMAP yok: yanıtlar Outlook masaüstü ya da Outlook web'den okunur ("yapay IMAP")."""
    u = ortak.kullanici()
    with oturum() as s:
        h = s.scalar(select(MailHesabi).where(MailHesabi.kullanici_id == u.id))
    if not h:
        st.info("Önce **Mail hesabı ve imza** sekmesinden e-posta adresinizi kaydedin.")
        return
    from core.servis import okuma_yolu
    etkin = okuma_yolu(h)
    if etkin == "graph":
        st.success("🟢 Yanıtlar Microsoft 365 bağlantısıyla okunuyor.")
        return
    if h.son_tarama and h.takip_ok:
        st.success(f"🟢 Son başarılı tarama: {ortak.yerel(h.son_tarama)}.")
    elif h.okuma_hata:
        st.error(f"🔴 Son tarama başarısız: {h.okuma_hata}")
    else:
        st.info("⚪ Henüz taranmadı. Aşağıdan **Taramayı başlat**'a basın.")
    st.caption("IMAP kullanılmıyor. Uygulama Outlook gelen kutunuzu (alt klasörler ve önemsiz e-posta dahil) kendisi "
               "okur; mailleri okundu yapmaz, hiçbir şeyi silmez. Yanıtlar gönderdiğimiz adresin **alan adına** göre de "
               "eşleşir: info@firma.com'a gidip ali@firma.com'dan gelen cevap da yakalanır.")
    yontem = st.radio("Gelen kutusunu nereden okuyayım?", list(OKUMA), index=list(OKUMA).index(etkin if etkin in OKUMA else "outlook"),
                      format_func=OKUMA.get, key="okuma_yontemi")
    if yontem == "outlook":
        st.caption("💡 Uygulamanın çalıştığı bilgisayardaki Outlook'ta **sizin posta kutunuz** açık olmalı. Uygulama "
                   "başka bir bilgisayarda çalışıyorsa Outlook web'i seçin.")
    url = h.web_posta_url or "https://outlook.office.com/mail/"
    if yontem == "web":
        url = st.text_input("Outlook web adresi", value=url,
                            help="Şirketiniz kendi sunucusunu kullanıyorsa (ör. https://mail.gokerplast.com/owa) onu yazın.")
    if yontem != h.okuma_yontemi or (yontem == "web" and url != (h.web_posta_url or "")):
        with oturum() as s:
            db_h = s.get(MailHesabi, h.id)
            db_h.okuma_yontemi, db_h.web_posta_url = yontem, url
            kaydet_islem(s, u.id, "okuma_yontemi", yontem)
            s.commit()
        st.rerun()
    import os
    from core.config import VERI_KLASORU
    profil = os.path.join(VERI_KLASORU, "tarayici", str(u.id))
    c1, c2 = st.columns(2)
    if yontem == "web":
        bagli = os.path.isdir(profil)
        c1.caption("🟢 Daha önce giriş yapıldı" if bagli else "⚪ Henüz giriş yapılmadı")
        if c1.button("🌐 Outlook web'e bağlan", help="Bir tarayıcı penceresi açılır; normal şekilde giriş yapın "
                                                    "(şifreniz uygulamaya kaydedilmez). Gelen kutusu açılınca pencere kapanır."):
            from core.posta_kaynaklari import web_giris_baslat
            with st.spinner("Tarayıcı penceresi açıldı — giriş yapın (en fazla 5 dakika bekler)..."):
                r = web_giris_baslat(h, profil)
            if r.get("hata"):
                st.error(r["hata"])
            else:
                st.success("✅ Bağlandı. Artık arka plan servisi yanıtları otomatik tarar.")
    with c2:
        ortak.tarama_paneli("hesap_tarama")


def _sifre_degistir():
    u = ortak.kullanici()
    yonetici_adina = bool(st.session_state.get("asil_yonetici_id"))
    if yonetici_adina:
        st.info(f"Yönetici olarak {u.ad_soyad or u.kullanici_adi} adına çalışıyorsunuz; mevcut şifresi gerekmeden yeni şifre "
                "belirleyebilirsiniz.")
    st.caption("Şifre en az 8 karakter olmalı ve hem harf hem rakam içermeli.")
    with st.form("sifre", clear_on_submit=True):
        eski = "" if yonetici_adina else st.text_input("Mevcut şifre", type="password")
        s1 = st.text_input("Yeni şifre", type="password")
        s2 = st.text_input("Yeni şifre (tekrar)", type="password")
        if st.form_submit_button("Şifremi değiştir"):
            with oturum() as s:
                db_u = s.get(Kullanici, u.id)
                if not yonetici_adina and not sifre_dogru_mu(eski, db_u.sifre_ozeti):
                    st.error("Mevcut şifre hatalı.")
                    return
                hata = sifre_kurali(s1) or (None if s1 == s2 else "Yeni şifreler aynı değil.")
                if hata:
                    st.error(hata)
                    return
                db_u.sifre_ozeti, db_u.sifre_degismeli = sifre_ozeti(s1), False
                kaydet_islem(s, st.session_state.get("asil_yonetici_id") or u.id, "sifre_degistir",
                             f"{u.kullanici_adi} (yönetici tarafından)" if yonetici_adina else "")
                s.commit()
            if not yonetici_adina:
                st.session_state["_cerez_yenile"] = True        # oturum çerezi yeni şifreyle yenilensin, çıkış olmasın
            ortak.flash("Şifre değişti. Bir sonraki girişte yeni şifre kullanılacak.")
            st.rerun()


def _bildirim():
    u = ortak.kullanici()
    ac = st.toggle("☀️ Her sabah 'bugünkü işlerim' özet maili gelsin", value=u.gunluk_ozet,
                   help="Arka plan servisi her sabah kendi mail kutunuza geciken + bugünkü hatırlatmaları ve yeni "
                        "müşteri yanıtlarını gönderir. Gönderim için mail hesabınızın bağlı olması gerekir.")
    if ac != u.gunluk_ozet:
        with oturum() as s:
            s.get(Kullanici, u.id).gunluk_ozet = ac
            kaydet_islem(s, u.id, "gunluk_ozet", str(ac))
            s.commit()
        st.rerun()
    if st.button("✉️ Özeti şimdi bana gönder (deneme)"):
        from core.crm import acik_isler, gunluk_ozet_gonder
        with oturum() as s:
            try:
                n = gunluk_ozet_gonder(s, zorla=True, sadece_kullanici=u.id)
            except Exception as e:
                st.error(str(e))
                n = 0
            isler = len(acik_isler(s, u.id))
        st.success("Özet gönderildi, gelen kutunuza bakın.") if n else st.info(
            f"Gönderilecek iş yok ya da mail hesabınız bağlı değil (açık iş: {isler}).")


def _bolge():
    from core.config import BOLGELER
    u = ortak.kullanici()
    liste = list(BOLGELER)
    mevcut = u.saat_dilimi if u.saat_dilimi in liste else liste[0]
    sec = st.selectbox("Bölgem", liste, index=liste.index(mevcut), format_func=BOLGELER.get, key="hesap_bolge",
                       help="Ekrandaki tüm saatler, zamanlanmış gönderimler ve sabah özet maili bu bölgenin saatine göre olur.")
    if sec != mevcut:
        with oturum() as s:
            s.get(Kullanici, u.id).saat_dilimi = sec
            kaydet_islem(s, u.id, "bolge", sec)
            s.commit()
        st.session_state.saat_dilimi = sec
        st.cache_data.clear()
        st.rerun()


def sayfa():
    st.title("👤 Hesabım")
    ortak.flash_goster()
    _bolge()
    t1, t4, t2, t3 = st.tabs(["📮 Mail hesabı ve imza", "📥 Yanıt okuma", "🔔 Bildirimler", "🔑 Şifre"])
    with t1:
        _hesap_formu()
    with t4:
        _okuma()
    with t2:
        _bildirim()
    with t3:
        _sifre_degistir()
