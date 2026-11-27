import os
import secrets
from datetime import datetime

import pandas as pd
import streamlit as st
from sqlalchemy import delete, select

from core import ai as ai_mod
from core.config import DB_URL, VERI_KLASORU
from core.db import (IslemKaydi, KaraListe, Kullanici, MailHesabi, ayar_oku, ayar_yaz, kara_listeye_ekle, kaydet_islem,
                     oturum)
from core.dil import DIL_PAKETLERI, dil_etiketi
from core.guvenlik import sifre_ozeti, sifrele
from core.servis import LOGO_YOLU, adresleri_ayikla, graph_istemcisi
from core.config import BOLGELER as BOLGE_ADLARI
from ui import ortak


def _gecici_sifre():
    return "Gp-" + secrets.token_urlsafe(6) + "7"


def _kullanicilar():
    u = ortak.kullanici()
    with oturum() as s:
        liste = s.scalars(select(Kullanici).order_by(Kullanici.id)).all()
        hesaplar = {h.kullanici_id: h for h in s.scalars(select(MailHesabi))}
    tablo = pd.DataFrame([{"id": k.id, "Kullanıcı adı": k.kullanici_adi, "Ad Soyad": k.ad_soyad, "E-posta": k.eposta,
                           "Rol": "🛡️ Yönetici" if k.rol == "yonetici" else "💼 Satış", "Aktif": "✅" if k.aktif else "⛔",
                           "ERP adı": k.erp_adi, "Bölge": BOLGE_ADLARI.get(k.saat_dilimi or "", k.saat_dilimi),
                           "Mail hesabı": ("🟢" if hesaplar[k.id].gonderim_ok else "🔴") + " " + hesaplar[k.id].eposta
                           if k.id in hesaplar else "—", "Son giriş": ortak.yerel(k.son_giris)} for k in liste])
    st.dataframe(tablo.drop(columns=["id"]), hide_index=True, width="stretch")
    digerleri = {k.id: f"{k.ad_soyad or k.kullanici_adi} ({k.kullanici_adi})" for k in liste if k.id != u.id}
    if digerleri:
        with st.popover("🗑️ Kullanıcı sil"):
            sil_id = st.selectbox("Silinecek kullanıcı", list(digerleri), format_func=digerleri.get, key="ks_sil")
            kalan = {k.id: f"{k.ad_soyad or k.kullanici_adi} ({k.kullanici_adi})" for k in liste if k.id != sil_id}
            devralan = st.selectbox("Müşterileri ve kayıtları kime geçsin", list(kalan), format_func=kalan.get,
                                    index=list(kalan).index(u.id) if u.id in kalan else 0, key="ks_devralan")
            if st.button("Evet, kullanıcıyı sil", type="primary", key="ks_onay"):
                from core.silme import kullanici_sil
                with oturum() as s:
                    kullanici_sil(s, sil_id, devralan, u.id)
                ortak.flash("Kullanıcı silindi; kayıtları devredildi.")
                st.rerun()

    c1, c2 = st.columns(2)
    with c1, st.form("yeni_kullanici", clear_on_submit=True):
        st.markdown("**➕ Yeni kullanıcı**")
        kadi = st.text_input("Kullanıcı adı").strip().lower()
        ad = st.text_input("Ad Soyad")
        eposta = st.text_input("E-posta")
        rol = st.selectbox("Rol", ["satis", "yonetici"], format_func={"satis": "💼 Satış (sadece kendi verisi)",
                                                                     "yonetici": "🛡️ Yönetici (tüm ekip)"}.get)
        if st.form_submit_button("Oluştur", type="primary"):
            if not kadi:
                st.error("Kullanıcı adı girin.")
            else:
                with oturum() as s:
                    if s.scalar(select(Kullanici).where(Kullanici.kullanici_adi == kadi)):
                        st.error("Bu kullanıcı adı alınmış.")
                    else:
                        gecici = _gecici_sifre()
                        s.add(Kullanici(kullanici_adi=kadi, ad_soyad=ad, eposta=eposta, rol=rol,
                                        sifre_ozeti=sifre_ozeti(gecici), sifre_degismeli=True))
                        kaydet_islem(s, u.id, "kullanici_olustur", f"{kadi} ({rol})")
                        s.commit()
                        ortak.kullanici_adlari.clear()
                        st.success(f"Kullanıcı oluşturuldu. Geçici şifre: **{gecici}** — kişiye iletin; ilk girişte "
                                   "kendi şifresini belirleyecek.")
    with c2:
        st.markdown("**✏️ Kullanıcı düzenle**")
        adlar = {k.id: f"{k.ad_soyad or k.kullanici_adi} ({k.kullanici_adi})" for k in liste}
        kid = st.selectbox("Kullanıcı", list(adlar), format_func=adlar.get, key="duzen_kullanici")
        k = next(x for x in liste if x.id == kid)
        rol = st.selectbox("Rol", ["satis", "yonetici"], index=0 if k.rol == "satis" else 1, key=f"rol_{kid}",
                           format_func={"satis": "💼 Satış", "yonetici": "🛡️ Yönetici"}.get, disabled=kid == u.id)
        aktif = st.checkbox("Aktif (pasif kullanıcı giriş yapamaz, kuyruktaki mailleri gönderilmez)", value=k.aktif,
                            key=f"aktif_{kid}", disabled=kid == u.id)
        erp_adi = st.text_input("ERP'deki adı (sipariş raporundaki 'Kullanıcı')", value=k.erp_adi, key=f"erp_{kid}",
                                placeholder="ör. EROL AYTAR")
        from core.config import BOLGELER
        bolge_listesi = list(BOLGELER)
        bolge = st.selectbox("Bölge (saat dilimi)", bolge_listesi, format_func=BOLGELER.get, key=f"bolge_{kid}",
                             index=bolge_listesi.index(k.saat_dilimi) if k.saat_dilimi in bolge_listesi else 0)
        b1, b2, b3 = st.columns(3)
        if b3.button("👁 Paneline gir", key="k_panel", disabled=kid == u.id or not k.aktif,
                     help="Şifresini bilmeden bu kullanıcının panelini açar: onun gördüğü her şeyi görür, onun adına "
                          "işlem yaparsınız. Sol menüden 'Kendi hesabıma dön' ile çıkarsınız."):
            ortak.adina_calis(kid)
        if b1.button("💾 Kaydet", key="k_kaydet"):
            with oturum() as s:
                db_k = s.get(Kullanici, kid)
                db_k.rol, db_k.aktif, db_k.erp_adi, db_k.saat_dilimi = rol, aktif, erp_adi.strip(), bolge
                if not aktif:
                    h = s.scalar(select(MailHesabi).where(MailHesabi.kullanici_id == kid))
                    if h:
                        h.gonderim_ok = False
                kaydet_islem(s, u.id, "kullanici_duzenle", f"{k.kullanici_adi} rol={rol} aktif={aktif}")
                s.commit()
            ortak.kullanici_adlari.clear()
            ortak.flash("Kullanıcı güncellendi.")
            st.rerun()
        if b2.button("🔑 Şifre sıfırla", key="k_sifre"):
            gecici = _gecici_sifre()
            with oturum() as s:
                db_k = s.get(Kullanici, kid)
                db_k.sifre_ozeti, db_k.sifre_degismeli, db_k.hatali_giris, db_k.kilit_bitis = sifre_ozeti(gecici), True, 0, None
                kaydet_islem(s, u.id, "sifre_sifirla", k.kullanici_adi)
                s.commit()
            st.success(f"Yeni geçici şifre: **{gecici}**")


def _ayarlar():
    u = ortak.kullanici()
    with oturum() as s:
        a = {k: ayar_oku(s, k) for k in ["graph_tenant", "graph_client_id", "ai_saglayici", "ai_model", "ai_tanitim",
                                         "ai_sadece_site", "yedek_dil", "bekleme_saniye", "azami_gunluk_limit",
                                         "onceden_gun", "varsayilan_dongu", "atif_gun", "ozet_saati",
                                         "dongu_hatirlatma", "gecikme_penceresi", "yanitsiz_hatirlatma", "yanitsiz_gun"]}
        secret_var = bool(ayar_oku(s, "graph_client_secret"))
        ai_anahtar_var = bool(ayar_oku(s, "ai_anahtar"))
    with st.form("ayarlar"):
        st.markdown("#### 📮 Microsoft 365 bağlantısı (tüm ekip için tek seferlik)")
        st.caption("IT, Azure'da bir uygulama kaydı açıp **Mail.Send** ve **Mail.Read** (Application) izinlerini verip "
                   "admin onayı yapar. Böylece satışçılar şifre girmeden kendi kutularından gönderir ve yanıtları takip eder.")
        c1, c2, c3 = st.columns(3)
        tenant = c1.text_input("Tenant ID", value=a["graph_tenant"])
        client = c2.text_input("Client ID", value=a["graph_client_id"])
        secret = c3.text_input("Client Secret (Value)" + (" — kayıtlı, değiştirmek için yazın" if secret_var else ""),
                               type="password")
        st.markdown("#### 🤖 Yapay zeka")
        c1, c2, c3 = st.columns(3)
        saglayicilar = ["Claude (Anthropic)", "Gemini (Google)"]
        saglayici = c1.selectbox("Sağlayıcı", saglayicilar,
                                 index=saglayicilar.index(a["ai_saglayici"]) if a["ai_saglayici"] in saglayicilar else 0)
        anahtar = c2.text_input("API anahtarı" + (" — kayıtlı" if ai_anahtar_var else ""), type="password")
        model = c3.text_input("Model", value=a["ai_model"] or "claude-haiku-4-5")
        tanitim = st.text_area("Yapay zekaya verilecek firma tanıtımı", value=a["ai_tanitim"] or ai_mod.VARSAYILAN_TANITIM,
                               height=100)
        sadece_site = st.checkbox("AI cümlesini sadece web sitesi okunabilen firmalara ekle", value=a["ai_sadece_site"] != "0")
        st.markdown("#### 📤 Gönderim")
        c1, c2, c3 = st.columns(3)
        yedek = c1.selectbox("Çeviri yapılamazsa kullanılacak dil", list(DIL_PAKETLERI),
                             index=list(DIL_PAKETLERI).index(a["yedek_dil"] or "en"), format_func=dil_etiketi)
        bekleme = c2.number_input("Mailler arası bekleme (sn)", 1, 60, int(a["bekleme_saniye"] or 4))
        azami = c3.number_input("Satışçı başı azami günlük limit", 10, 10000, int(a["azami_gunluk_limit"] or 1000))
        st.markdown("#### 🛒 Sipariş takibi ve hatırlatmalar")
        c1, c2, c3, c4 = st.columns(4)
        onceden = c1.number_input("Beklenen siparişten kaç gün önce hatırlat", 1, 90, int(a["onceden_gun"] or 7))
        dongu = c2.number_input("Tek siparişi olan müşteri için varsayılan döngü (gün)", 30, 730,
                                int(a["varsayilan_dongu"] or 180))
        atif = c3.number_input("Sipariş, maili izleyen kaç gün içinde gelirse kampanyaya sayılsın", 7, 180,
                               int(a["atif_gun"] or 60))
        ozet = c4.number_input("Günlük özet maili saati", 6, 12, int(a["ozet_saati"] or 8))
        c1, c2 = st.columns(2)
        dongu_h = c1.checkbox("Sipariş zamanı gelen müşteriler için otomatik hatırlatma aç",
                              value=(a["dongu_hatirlatma"] or "1") == "1",
                              help="Sadece 2+ siparişi olan (döngüsü belli) müşteriler için açılır.")
        gecikme = c2.number_input("Kaç güne kadar gecikmişler için de hatırlatma açılsın", 0, 120,
                                  int(a["gecikme_penceresi"] or 14))
        c1, c2 = st.columns(2)
        yanitsiz_h = c1.checkbox("Mail atılıp yanıt gelmeyenler için 'telefonla ara' hatırlatması aç",
                                 value=(a["yanitsiz_hatirlatma"] or "1") == "1",
                                 help="Otomatik takip mailleri de bittikten sonra hâlâ dönüş yoksa açılır.")
        yanitsiz_g = c2.number_input("Son mailden kaç gün sonra", 1, 60, int(a["yanitsiz_gun"] or 5))
        logo = st.file_uploader("İmza logosu (PNG/JPG — tüm maillerde imzada görünür)", type=["png", "jpg", "jpeg"])
        if st.form_submit_button("💾 Ayarları kaydet", type="primary"):
            with oturum() as s:
                for k, v in {"graph_tenant": tenant.strip(), "graph_client_id": client.strip(), "ai_saglayici": saglayici,
                             "ai_model": model.strip(), "ai_tanitim": tanitim, "ai_sadece_site": "1" if sadece_site else "0",
                             "yedek_dil": yedek, "bekleme_saniye": bekleme, "azami_gunluk_limit": azami,
                             "onceden_gun": onceden, "varsayilan_dongu": dongu, "atif_gun": atif, "ozet_saati": ozet,
                             "dongu_hatirlatma": "1" if dongu_h else "0", "gecikme_penceresi": gecikme,
                             "yanitsiz_hatirlatma": "1" if yanitsiz_h else "0", "yanitsiz_gun": yanitsiz_g}.items():
                    ayar_yaz(s, k, v)
                if secret.strip():
                    ayar_yaz(s, "graph_client_secret", sifrele(secret.strip()))
                if anahtar.strip():
                    ayar_yaz(s, "ai_anahtar", sifrele(anahtar.strip()))
                if logo:
                    with open(LOGO_YOLU, "wb") as f:
                        f.write(logo.getvalue())
                kaydet_islem(s, u.id, "ayar_kaydet", "genel ayarlar")
                s.commit()
            ortak.flash("Ayarlar kaydedildi.")
            st.rerun()
    if os.path.exists(LOGO_YOLU):
        st.image(LOGO_YOLU, width=140, caption="Mevcut imza logosu")
    if st.button("🔌 Microsoft 365 bağlantısını test et"):
        with oturum() as s:
            g = graph_istemcisi(s)
        try:
            g.token(yenile=True)
            izin = g.izinler()
            eksik = [i for i in ("Mail.Send", "Mail.Read") if izin and i not in izin]
            (st.warning if eksik else st.success)(
                "Microsoft girişi başarılı. " + (f"Eksik izin: {', '.join(eksik)}" if eksik else f"İzinler: {', '.join(izin) or 'Exchange tarafında'}"))
        except Exception as e:
            st.error(str(e))


def _kara_liste():
    u = ortak.kullanici()
    with oturum() as s:
        kl = s.scalars(select(KaraListe).order_by(KaraListe.tarih.desc())).all()
    tablo = pd.DataFrame([{"E-posta": k.eposta, "Sebep": k.sebep, "Tarih": ortak.yerel(k.tarih)} for k in kl])
    if not tablo.empty:
        duz, secim = ortak.secim_tablosu(tablo, "kara_tablo", yukseklik=300)
        sil = list(duz.loc[secim, "E-posta"])
        if st.button(f"Seçilenleri kara listeden çıkar ({len(sil)})", disabled=not sil):
            with oturum() as s:
                s.execute(delete(KaraListe).where(KaraListe.eposta.in_(sil)))
                kaydet_islem(s, u.id, "kara_liste_cikar", ", ".join(sil))
                s.commit()
            st.rerun()
        ortak.excel_butonu("📥 Kara listeyi indir", {"Kara Liste": tablo}, "kara_liste")
    yeni = st.text_input("Adres ekle (virgülle birden fazla)")
    if st.button("Kara listeye ekle"):
        with oturum() as s:
            n = sum(kara_listeye_ekle(s, a, "yönetici", u.id) for a in adresleri_ayikla(yeni)[0])
            kaydet_islem(s, u.id, "kara_liste_ekle", yeni)
            s.commit()
        ortak.flash(f"{n} adres eklendi.")
        st.rerun()


def _islem_kaydi():
    adlar = ortak.kullanici_adlari()
    c1, c2 = st.columns(2)
    kim = c1.selectbox("Kullanıcı", ["hepsi"] + list(adlar), format_func=lambda i: "Hepsi" if i == "hepsi" else adlar[i])
    ara = c2.text_input("İşlem / detay ara")
    with oturum() as s:
        q = select(IslemKaydi).order_by(IslemKaydi.zaman.desc()).limit(3000)
        if kim != "hepsi":
            q = q.where(IslemKaydi.kullanici_id == kim)
        kayit = s.scalars(q).all()
    tablo = pd.DataFrame([{"Zaman": ortak.yerel(k.zaman, "%d.%m.%Y %H:%M:%S"), "Kullanıcı": adlar.get(k.kullanici_id, "-"),
                           "İşlem": k.islem, "Detay": k.detay} for k in kayit])
    if ara.strip() and not tablo.empty:
        a = ara.lower()
        tablo = tablo[tablo["İşlem"].str.lower().str.contains(a) | tablo["Detay"].str.lower().str.contains(a)]
    st.dataframe(tablo, hide_index=True, width="stretch", height=420)
    if not tablo.empty:
        ortak.excel_butonu("📥 İşlem kaydını indir", {"İşlem Kaydı": tablo}, "islem_kaydi")
    with st.popover("🗑️ İşlem kaydını temizle"):
        gun = st.selectbox("Silinecekler", [90, 30, 0], format_func=lambda g: "Hepsi" if g == 0 else f"{g} günden eski",
                           key="ik_gun")
        if st.button("Evet, temizle", type="primary", key="ik_temizle"):
            from core.silme import islem_kaydini_temizle
            with oturum() as s:
                n = islem_kaydini_temizle(s, ortak.kullanici().id, gun)
            ortak.flash(f"{n} kayıt silindi.")
            st.rerun()


def _yedek():
    st.caption("Veritabanının tam yedeğini indirin. Düzenli (ör. haftalık) yedek almanızı öneririm.")
    if DB_URL.startswith("sqlite:///"):
        yol = DB_URL.replace("sqlite:///", "")
        if os.path.exists(yol):
            hedef = os.path.join(VERI_KLASORU, "yedek_indirme.db")
            if st.button("📦 Yedek hazırla"):
                import sqlite3
                kaynak = sqlite3.connect(yol)
                yedek = sqlite3.connect(hedef)
                kaynak.backup(yedek)
                yedek.close()
                kaynak.close()
                with open(hedef, "rb") as f:
                    st.download_button("📥 Veritabanı yedeğini indir", f.read(),
                                       file_name=f"satis_mail_yedek_{datetime.now():%Y%m%d_%H%M}.db")
    else:
        st.info("PostgreSQL kullanılıyor; yedekleri sunucu tarafında (pg_dump) alın.")


def _erp():
    from core import erp
    from core.dil import normalize_metin
    u = ortak.kullanici()
    st.markdown("#### 📥 ERP sipariş raporu aktar")
    st.caption("ERP'den alınan **Ürün Sipariş Raporu** (Sipariş No, Cari Hesap, Sipariş Tarihi, Ürün Adı, Miktar, Kullanıcı …) "
               "yüklenir. Müşteriler firma adından eşleşir; olmayanlar e-postasız müşteri olarak açılır (e-postayı sonra "
               "Müşteriler'den ya da e-postalı listeyi içe aktararak eklersiniz). Siparişler Sipariş No ile tekilleşir — "
               "aynı raporu her hafta/ay yeniden yüklemek güvenlidir, sadece yeni siparişler eklenir. İptal siparişler atlanır.")
    kaynak = st.radio("Dosya", ["⬆️ Yükle", "📁 Bu bilgisayardaki dosya yolu (büyük dosyalar için hızlı)"], horizontal=True,
                      key="erp_kaynak")
    anahtar, okunacak = None, None
    if kaynak.startswith("⬆️"):
        dosya = st.file_uploader("Excel / CSV", type=["xlsx", "csv"], key="erp_dosya")
        if dosya:
            anahtar, okunacak = (dosya.name, dosya.size), dosya
    else:
        yol = st.text_input("Dosya yolu", placeholder=r"C:\Users\...\Urun_Siparis_Raporu.xlsx", key="erp_yol").strip().strip('"')
        if yol:
            if not os.path.exists(yol):
                st.error("Dosya bulunamadı.")
                return
            anahtar, okunacak = (yol, os.path.getmtime(yol)), yol
    if not anahtar:
        return
    if st.session_state.get("_erp_anahtar") != anahtar:
        with st.spinner("Rapor okunuyor (büyük dosyalarda 10-60 sn)..."):
            try:
                if str(anahtar[0]).lower().endswith(".csv"):
                    from ui.musteriler import tablo_oku
                    ham = tablo_oku(okunacak) if not isinstance(okunacak, str) else pd.read_csv(okunacak, sep=None, engine="python")
                else:
                    ham = erp.oku(okunacak)
            except Exception as e:
                st.error(f"Dosya okunamadı: {e}")
                return
            t, eksik = erp.hazirla(ham)
        if eksik:
            st.error(f"Gerekli kolon(lar) bulunamadı: {', '.join(eksik)}. Beklenen başlıklar: Sipariş No, Cari Hesap, Sipariş Tarihi.")
            return
        st.session_state._erp_anahtar, st.session_state._erp_t = anahtar, t
    t = st.session_state._erp_t
    o = erp.ozet(t)
    c = st.columns(5)
    c[0].metric("Satır", f"{o['satir']:,}".replace(",", "."))
    c[1].metric("Sipariş", f"{o['siparis']:,}".replace(",", "."))
    c[2].metric("Müşteri (cari)", f"{o['cari']:,}".replace(",", "."))
    c[3].metric("Tarih aralığı", f"{o['ilk']:%Y} – {o['son']:%d.%m.%Y}")
    c[4].metric("İptal (atlanacak)", o["iptal"])

    st.markdown("**👥 Satış temsilcisi → uygulama kullanıcısı**  \n<small>Müşteri, en son siparişini alan temsilciye "
                "atanır. Eski çalışanların müşterilerini 'Bana ata' ya da başka bir kullanıcıya verebilirsiniz.</small>",
                unsafe_allow_html=True)
    with oturum() as s:
        kullanicilar = s.scalars(select(Kullanici).where(Kullanici.aktif == True)).all()  # noqa: E712
    secenekler = ["yeni", "bana"] + [k.id for k in kullanicilar]
    etiket = {"yeni": "➕ Yeni kullanıcı oluştur", "bana": f"👤 Bana ata ({u.ad_soyad or u.kullanici_adi})",
              **{k.id: f"{k.ad_soyad or k.kullanici_adi} ({k.kullanici_adi})" for k in kullanicilar}}
    bir_yil_once = pd.Timestamp.now() - pd.Timedelta(days=365)
    eslesme = {}
    for ad, r in o["temsilci"].iterrows():
        if not ad:
            continue
        tahmin = next((k.id for k in kullanicilar if normalize_metin(k.erp_adi) == normalize_metin(ad)), None) or \
            next((k.id for k in kullanicilar if normalize_metin(k.ad_soyad) == normalize_metin(ad)), None) or \
            ("yeni" if r["son"] >= bir_yil_once else "bana")
        a, b = st.columns([1.4, 1.6])
        a.markdown(f"**{ad}**  \n<small>{int(r['siparis']):,} sipariş · {int(r['cari'])} müşteri · son: {r['son']:%d.%m.%Y}</small>"
                   .replace(",", "."), unsafe_allow_html=True)
        sec = b.selectbox(ad, secenekler, index=secenekler.index(tahmin), format_func=etiket.get, key=f"erp_esl_{ad}",
                          label_visibility="collapsed")
        eslesme[ad] = None if sec == "bana" else sec
    sahiplik = st.checkbox("Mevcut müşterilerin sorumlusunu ERP'deki son temsilciye göre güncelle", value=True,
                           help="Kapatırsanız uygulamada elle atadığınız sorumlular korunur; sadece yeni müşteriler atanır.")
    if st.button("📥 ERP verisini aktar", type="primary"):
        bar = st.progress(0.0, text="Başlıyor...")
        with oturum() as s:
            rapor, yeni = erp.erp_aktar(s, t, eslesme, u.id, sahiplik, ilerleme=lambda x, m: bar.progress(min(x, 1.0), text=m))
        ortak.kullanici_adlari.clear()
        st.success(f"✅ {rapor['siparis_yeni']:,} yeni sipariş · {rapor['siparis_guncellendi']} sipariş durumu güncellendi · "
                   f"{rapor['siparis_zaten_var']:,} zaten vardı · {rapor['musteri_yeni']:,} yeni müşteri (e-postasız) · "
                   f"{rapor['musteri_eslesti']:,} mevcut müşteriyle eşleşti · {rapor['sahip_degisti']} müşterinin sorumlusu "
                   f"değişti · {rapor['iptal_atlandi']} iptal sipariş atlandı.".replace(",", "."))
        if yeni:
            tablo = pd.DataFrame(yeni, columns=["ERP adı", "Kullanıcı adı", "Geçici şifre"])
            st.warning("Yeni kullanıcılar oluşturuldu. Geçici şifreleri ilgili kişilere iletin (ilk girişte değiştirecekler). "
                       "Bu liste bir daha gösterilmez — şimdi indirin:")
            st.dataframe(tablo, hide_index=True)
            ortak.excel_butonu("📥 Kullanıcı bilgilerini indir", {"Yeni Kullanıcılar": tablo}, "yeni_kullanicilar")
        st.info("Sıradaki adım: e-postalı müşteri listenizi **Müşteriler → Excel'den içe aktar** ile yükleyin; firma adı "
                "eşleşen ERP müşterilerine e-posta otomatik eklenir. Sipariş zamanı gelenler **Siparişler** sayfasında.")


def _kaynaklar():
    """📂 veri/kaynak klasöründeki Excel'ler = şimdilik veritabanı. Yeni rapor gelince dosyayı değiştirmek yeterli."""
    import json
    import os
    from datetime import datetime

    from core import kaynak
    st.caption("Uygulama artık sadece **sizin eklediğiniz müşteriler ve mail attıklarınız** üzerinden çalışır. "
               "İsterseniz ERP'den alınan cari e-posta listesi / sipariş raporu bu klasörden yüklenebilir "
               "(ileride ERP sunucusuna bağlanınca bu adım kendiliğinden olacak).")
    with oturum() as s:
        oto = ayar_oku(s, "kaynak_otomatik", "0") == "1"
    yeni_oto = st.toggle("Klasöre konan Excel'leri saatte bir otomatik yükle", value=oto, key="kaynak_oto")
    if yeni_oto != oto:
        with oturum() as s:
            ayar_yaz(s, "kaynak_otomatik", "1" if yeni_oto else "0")
            kaydet_islem(s, ortak.kullanici().id, "kaynak_otomatik", str(yeni_oto))
            s.commit()
        st.rerun()
    st.code(kaynak.KAYNAK_KLASORU, language=None)
    with oturum() as s:
        son = ayar_oku(s, "kaynak_son_senkron")
        mt = json.loads(ayar_oku(s, "kaynak_mtime", "{}") or "{}")
        bekleyen = json.loads(ayar_oku(s, "bekleyen_kullanici_sifreleri", "[]") or "[]")
    dosyalar = kaynak.kaynak_dosyalari()
    if dosyalar:
        st.dataframe(pd.DataFrame([{
            "Dosya": os.path.basename(y), "Tür": "👥 Müşteri e-posta listesi" if tur == "cari" else "🛒 Sipariş raporu",
            "Dosya tarihi": datetime.fromtimestamp(m).strftime("%d.%m.%Y %H:%M"),
            "Durum": "✅ Yüklü" if mt.get(os.path.basename(y)) == m else "🕓 Yüklenmeyi bekliyor"} for y, tur, m in dosyalar]),
            hide_index=True, width="stretch")
    else:
        st.warning("Klasörde tanınan dosya yok.")
    st.caption(f"Son yükleme: {son.replace('T', ' ') if son else 'hiç'}")
    yuklenen = st.file_uploader("Yeni dosya yükle / değiştir (.xlsx, .csv)", type=["xlsx", "xls", "csv"],
                                accept_multiple_files=True, key="kaynak_yukle")
    c1, c2 = st.columns(2)
    if c1.button("🔄 Şimdi yükle / yenile", type="primary"):
        for f in yuklenen or []:
            with open(os.path.join(kaynak.KAYNAK_KLASORU, os.path.basename(f.name)), "wb") as h:
                h.write(f.getbuffer())
        cubuk = st.progress(0.0, "Başlıyor...")
        with oturum() as s:
            mesajlar = kaynak.senkronize_et(s, ortak.kullanici().id, zorla=not yuklenen,
                                            ilerleme=lambda o, m: cubuk.progress(min(max(o, 0.0), 1.0), m))
        cubuk.empty()
        st.cache_data.clear()
        ortak.flash("\n\n".join(mesajlar) or "Değişiklik yok.")
        st.rerun()
    with st.expander("🗑️ Excel'den yüklenen verileri kaldır"):
        st.write("Excel/ERP'den gelen tüm müşteriler, siparişler ve sipariş hatırlatmaları silinir; klasördeki dosyalar "
                 "da kaldırılır. **Mail attığınız ya da yanıt veren müşteriler korunur.** Excel'le otomatik açılıp hiç "
                 "giriş yapmamış kullanıcılar da kaldırılır.")
        onay = st.checkbox("Anladım, silinsin", key="kaynak_sil_onay")
        if st.button("🗑️ Verileri kaldır", disabled=not onay, key="kaynak_sil"):
            with st.spinner("Siliniyor..."):
                with oturum() as s:
                    r = kaynak.ice_aktarilanlari_kaldir(s, ortak.kullanici().id)
            st.cache_data.clear()
            ortak.flash(f"Kaldırıldı: {r['musteri']} müşteri, {r['siparis']} sipariş, {r['hatirlatma']} hatırlatma, "
                        f"{r['kullanici']} kullanıcı, {r['dosya']} dosya. Korunan (mail atılmış) müşteri: {r['korunan']}.")
            st.rerun()
    if bekleyen:
        st.markdown("**🔑 Siparişlerden otomatik açılan kullanıcılar** — giriş bilgilerini ilgili kişilere iletin "
                    "(ilk girişte şifrelerini değiştirmeleri istenir):")
        from core.guvenlik import coz
        st.dataframe(pd.DataFrame([[a, k, coz(sf)] for a, k, sf in bekleyen],
                                  columns=["Ad", "Kullanıcı adı", "Geçici şifre"]), hide_index=True, width="stretch")
        if c2.button("✔️ İlettim, listeyi temizle"):
            with oturum() as s:
                ayar_yaz(s, "bekleyen_kullanici_sifreleri", "[]")
                s.commit()
            st.rerun()


def sayfa():
    if not ortak.yonetici_mi():
        st.error("Bu sayfa sadece yöneticiler içindir.")
        st.stop()
    st.title("🛡️ Yönetim")
    ortak.flash_goster()
    t = st.tabs(["👥 Kullanıcılar", "📂 Veri kaynakları", "⚙️ Ayarlar", "🚫 Kara liste", "📜 İşlem kaydı", "💾 Yedek"])
    with t[0]:
        _kullanicilar()
    with t[1]:
        _kaynaklar()
        with st.expander("Elle ERP raporu içe aktar (gelişmiş: temsilci eşleştirmesini kendiniz seçin)"):
            _erp()
    with t[2]:
        _ayarlar()
    with t[3]:
        _kara_liste()
    with t[4]:
        _islem_kaydi()
    with t[5]:
        _yedek()
