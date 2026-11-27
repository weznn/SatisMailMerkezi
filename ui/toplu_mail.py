"""Toplu mail sihirbazı: 1) Alıcı listesi  2) Mesaj  3) Gönderim."""
import json
import math
import os
from datetime import timedelta

import pandas as pd
import streamlit as st
import streamlit.components.v1 as components
from sqlalchemy import select

from core import toplu
from core.db import MailHesabi, Mesaj, Musteri, ayar_oku, oturum, simdi
from core.dil import PaketDeposu, dil_etiketi
from core.mailer import html_olustur, imza_bilgisi
from core.servis import ai_ayarlari, kendi_alan_adlarimiz, ornek_gonder
from ui import ortak

ULKELER = ["United Kingdom", "Türkiye", "Germany", "France", "Netherlands", "Belgium", "Italy", "Spain", "Poland",
           "Romania", "Ireland", "United States", "United Arab Emirates", "Saudi Arabia", "Azerbaijan", "Russia"]
ALAN_SIRASI = ["eposta", "firma", "kisi", "ulke", "sehir", "bolge", "sektor", "telefon", "adres", "web", "dil",
               "son_siparis", "son_urun"]
ALICI_KOLONLARI = ["eposta", "firma_ham", "firma", "kisi", "ulke", "sehir", "bolge", "sektor", "telefon", "adres", "web",
                   "dil", "dil_kaynak", "cc", "son_siparis", "son_urunler"]


def _sifirla():
    for k in list(st.session_state):
        if k.startswith(("tm_", "_tumu_tm_")):
            del st.session_state[k]
    st.session_state["tm_yukleyici_surum"] = st.session_state.get("tm_yukleyici_surum", 0) + 1


# ------------------------------------------------------------------
# 1) ALICI LİSTESİ
# ------------------------------------------------------------------
@st.cache_data(show_spinner="Liste okunuyor...", max_entries=4)
def _oku(veri, ad):
    return toplu.liste_oku(veri, ad)


def _veritabani_durumu(epostalar, sahip_id, gun=30):
    """Her adres için: Yeni / Kayıtlı müşteri / Başka satışçıda / Listeden çıkmış + son X günde mail atıldı mı."""
    with oturum() as s:
        musteriler = {m.eposta: (m.sahip_id, m.durum) for m in
                      s.scalars(select(Musteri).where(Musteri.eposta.in_(epostalar)))}
        yakin = set(s.scalars(select(Mesaj.alici).where(Mesaj.alici.in_(epostalar), Mesaj.durum == "gonderildi",
                                                        Mesaj.gonderilme >= simdi() - timedelta(days=gun))))
        yakin |= set(s.scalars(select(Mesaj.alici).where(Mesaj.alici.in_(epostalar), Mesaj.adim == 0,
                                                         Mesaj.durum.in_(["kuyrukta", "gonderiliyor"]))))
        kendi = kendi_alan_adlarimiz(s)
    durum = {}
    for e in epostalar:
        if e in musteriler:
            sahip, d = musteriler[e]
            if sahip != sahip_id:
                durum[e] = "Başka satışçıda"
            elif d in ("cikti", "gecersiz"):
                durum[e] = "Listeden çıkmış"
            else:
                durum[e] = "Kayıtlı müşteri"
        else:
            durum[e] = "Yeni"
    return durum, yakin, kendi


def _excel_kaynagi(u):
    dosya = st.file_uploader("Excel ya da CSV dosyası", type=["xlsx", "xls", "csv"],
                             key=f"tm_dosya_{st.session_state.get('tm_yukleyici_surum', 0)}",
                             help="Firma, e-posta, bölge, faaliyet, telefon, web sitesi gibi kolonlar otomatik tanınır.")
    if not dosya:
        return None, ""
    try:
        sayfalar = _oku(dosya.getvalue(), dosya.name)
    except Exception as e:
        st.error(f"Dosya okunamadı: {e}")
        return None, ""
    if not sayfalar:
        st.error("Dosyada veri bulunamadı.")
        return None, ""
    c1, c2 = st.columns(2)
    adlar = list(sayfalar)
    sayfa = c1.selectbox("Sayfa", adlar, index=adlar.index(toplu.en_iyi_sayfa(sayfalar)), key="tm_sayfa",
                         disabled=len(adlar) == 1)
    df = sayfalar[sayfa]
    tahmin = toplu.kolon_tahmin(df)
    kolonlar = ["—"] + list(df.columns)
    kolon = {}
    with st.expander("Kolon eşleştirme", expanded="eposta" not in tahmin):
        st.caption("Otomatik tanındı; yanlışsa düzeltin. Boş bırakılan bilgiler mailde kullanılmaz.")
        cs = st.columns(4)
        for i, alan in enumerate(ALAN_SIRASI):
            v = tahmin.get(alan)
            sec = cs[i % 4].selectbox(toplu.KOLON_ADLARI[alan], kolonlar, index=kolonlar.index(v) if v in kolonlar else 0,
                                      key=f"tm_kolon_{sayfa}_{alan}")
            if sec != "—":
                kolon[alan] = sec
    if "eposta" not in kolon:
        st.warning("E-posta kolonunu seçin.")
        return None, ""
    ulke = ""
    if "ulke" not in kolon:
        tahmin_ulke = toplu.ulke_tahmini(df[kolon["eposta"]].dropna().astype(str).tolist())
        secenek = ["Belirtilmemiş (e-posta uzantısından)"] + ULKELER
        ulke = c2.selectbox("Listenin ülkesi", secenek,
                            index=secenek.index(tahmin_ulke) if tahmin_ulke in secenek else 0, key="tm_ulke",
                            help="Listede ülke kolonu yok. Mail dili ve gönderim saati buna göre belirlenir.")
        ulke = "" if ulke.startswith("Belirtilmemiş") else ulke
    with oturum() as s:
        from core.db import KaraListe
        kara = set(s.scalars(select(KaraListe.eposta)))
        kendi = kendi_alan_adlarimiz(s)
    if st.session_state.get("tm_kendi_dahil"):
        kendi = set()
    temiz, ist = toplu.liste_temizle(df, kolon, ulke, "en", kara, kendi)
    if ist.get("kendi") or st.session_state.get("tm_kendi_dahil"):
        st.info(f"{ist.get('kendi', 0)} satırda şirketimize ait (kendi alan adımız) bir adres var; bu adresler "
                "müşteri sayılmadığı için listeden çıkarılır.")
        st.checkbox("Şirket içi adresleri de dahil et (test için)", key="tm_kendi_dahil")
    st.session_state["tm_ist"] = ist
    return temiz, os.path.splitext(dosya.name)[0].replace("_", " ")


def _kayitli_kaynagi(u):
    with oturum() as s:
        q = select(Musteri).where(Musteri.eposta != None, Musteri.sahip_id == u.id,  # noqa: E711
                                  Musteri.durum.notin_(["cikti", "gecersiz"]))
        kayitlar = [{**{k: getattr(m, k) or "" for k in ALICI_KOLONLARI}, "id_db": m.id, "etiket": m.etiket or "",
                     "kaynak_liste": m.kaynak_liste or ""} for m in s.scalars(q)]
    if not kayitlar:
        st.info("Kayıtlı müşteriniz yok. Excel dosyasından başlayın.")
        return None, ""
    df = pd.DataFrame(kayitlar)
    c1, c2, c3 = st.columns([2, 1.2, 1])
    listeler = sorted({x.strip() for e in df["etiket"] for x in e.split(",") if x.strip()} | set(df["kaynak_liste"]) - {""})
    sec_liste = c1.multiselect("Liste / etiket", listeler, key="tm_k_liste")
    ulkeler = sorted(set(df["ulke"]) - {""})
    sec_ulke = c2.multiselect("Ülke", ulkeler, key="tm_k_ulke")
    ay = c3.number_input("Son alımı en az kaç ay önce", 0, 120, 0, key="tm_k_ay",
                         help="Geri kazanım için: 0 = filtre yok. Örn. 12 → son alımı 1 yıldan eski olanlar.")
    ara = st.text_input("Ara (firma, e-posta)", key="tm_k_ara")
    if sec_liste:
        df = df[df.apply(lambda r: any(x in r["etiket"] or x == r["kaynak_liste"] for x in sec_liste), axis=1)]
    if sec_ulke:
        df = df[df["ulke"].isin(sec_ulke)]
    if ay:
        sinir = (pd.Timestamp.today() - pd.DateOffset(months=int(ay))).date().isoformat()
        df = df[(df["son_siparis"] != "") & (df["son_siparis"] <= sinir)]
    if ara:
        a = ara.lower()
        df = df[df["firma"].str.lower().str.contains(a, regex=False) | df["eposta"].str.contains(a, regex=False)]
    return df, ""


def _alicilar(u):
    st.markdown("##### 1 · Alıcı listesi")
    kaynak = st.segmented_control("Kaynak", ["Excel / CSV dosyası", "Kayıtlı müşterilerim"], default="Excel / CSV dosyası",
                                  key="tm_kaynak", label_visibility="collapsed") or "Excel / CSV dosyası"
    excel = kaynak.startswith("Excel")
    temiz, liste_adi = (_excel_kaynagi if excel else _kayitli_kaynagi)(u)
    if temiz is None or temiz.empty:
        if temiz is not None:
            st.info("Listede mail gönderilebilecek adres bulunamadı.")
        return None, excel, liste_adi
    durum, yakin, _ = _veritabani_durumu(temiz["eposta"].tolist(), u.id)
    temiz = temiz.copy()
    temiz["Durum"] = temiz["eposta"].map(durum)
    if "kara_liste" in temiz:
        temiz.loc[temiz["kara_liste"] == True, "Durum"] = "Kara liste"  # noqa: E712
    temiz["Son mail"] = temiz["eposta"].map(lambda e: "Son 30 günde" if e in yakin else "")
    yakini_cikar = st.checkbox("Son 30 günde mail attığım ya da gönderim sırasında bekleyen adresleri çıkar", value=True, key="tm_yakin")
    uygun = temiz["Durum"].isin(["Yeni", "Kayıtlı müşteri"]) & ~(yakini_cikar & (temiz["Son mail"] != ""))
    ist = st.session_state.get("tm_ist", {}) if excel else {}
    c = st.columns(5)
    c[0].metric("Gönderilebilir", int(uygun.sum()))
    c[1].metric("Yeni firma", int((temiz["Durum"] == "Yeni").sum()))
    c[2].metric("Kayıtlı müşteri", int((temiz["Durum"] == "Kayıtlı müşteri").sum()))
    c[3].metric("Çıkarılan", int((~uygun).sum()),
                help="Başka satışçıda kayıtlı, kara listede, listeden çıkmış ya da son 30 günde mail atılmış adresler")
    if excel:
        c[4].metric("E-postasız / tekrar", int(ist.get("epostasiz", 0) + ist.get("gecersiz", 0) + ist.get("tekrar", 0)),
                    help=f"{ist.get('satir', 0)} satır okundu · {ist.get('epostasiz', 0)} satırda e-posta yok · "
                         f"{ist.get('gecersiz', 0)} geçersiz · {ist.get('tekrar', 0)} tekrar eden adres birleştirildi")
    if (~uygun).any():
        with st.expander(f"Çıkarılan adresler ({int((~uygun).sum())})"):
            st.dataframe(temiz.loc[~uygun, ["firma", "eposta", "Durum", "Son mail"]].rename(
                columns={"firma": "Firma", "eposta": "E-posta"}), hide_index=True, width="stretch", height=220)
    gosterim = temiz[uygun].copy()
    gosterim["Dil"] = gosterim["dil"].map(dil_etiketi)
    gosterim["Faaliyet"] = gosterim["sektor"].map(lambda x: toplu.hizmet_metni(x, "tr") if x else "")
    gosterim = gosterim.reset_index(drop=True)
    gosterim["id"] = range(len(gosterim))
    gosterim["No"] = gosterim["id"] + 1
    n = len(gosterim)
    if n > 1:
        for k_, v_ in (("tm_aralik_bas", 1), ("tm_aralik_bit", n)):   # liste değişince aralık taşmasın
            if not 1 <= st.session_state.get(k_, v_) <= n:
                st.session_state[k_] = v_
        a, b, c3 = st.columns([1, 1, 2.5])
        bas = a.number_input("Satırdan", 1, n, 1, key="tm_aralik_bas")
        bit = b.number_input("Satıra kadar", 1, n, n, key="tm_aralik_bit",
                             help="Büyük listeleri parça parça gönderin: ör. bugün 1–100, yarın 101–200.")
        bas, bit = int(min(bas, bit)), int(max(bas, bit))
        c3.caption(f"Gönderilebilir {n} adresin **{bas}–{bit}** arası seçili ({bit - bas + 1} mail). "
                   "Sıra numarası tablodaki **No** kolonudur.")
        gosterim = gosterim[(gosterim["No"] >= bas) & (gosterim["No"] <= bit)]
    tablo = gosterim[["id", "No", "firma", "eposta", "kisi", "Faaliyet", "bolge", "ulke", "Dil", "Durum"]].rename(columns={
        "firma": "Firma", "eposta": "E-posta", "kisi": "Yetkili", "bolge": "Bölge", "ulke": "Ülke"})
    duz, secim = ortak.secim_tablosu(tablo, "tm_alicilar", varsayilan=True, yukseklik=330)
    secili = gosterim[gosterim["id"].isin(duz.loc[secim, "id"])]
    return secili, excel, liste_adi


# ------------------------------------------------------------------
# 2) MESAJ
# ------------------------------------------------------------------
def _sablon_yukle(amac, d, kayitlar):
    """Seçilen kayıtlı şablonu metin alanlarına yükler (seçim değişince)."""
    sec = st.session_state.get(f"tm_secsablon_{amac}_{d}")
    kk, kg = f"tm_konu_{amac}_{d}", f"tm_govde_{amac}_{d}"
    if sec == 0:
        v = toplu.varsayilan_sablon(amac, d)
        st.session_state[kk], st.session_state[kg] = v["konu"], v["govde"]
    elif sec in kayitlar:
        st.session_state[kk], st.session_state[kg] = kayitlar[sec]["konu"], kayitlar[sec]["govde"]


def _ai_cevir(amac, d, ai_cfg):
    kk, kg = f"tm_konu_{amac}_{d}", f"tm_govde_{amac}_{d}"
    kaynak = {"konu": st.session_state.get(f"tm_konu_{amac}_en") or toplu.varsayilan_sablon(amac, "en")["konu"],
              "govde": st.session_state.get(f"tm_govde_{amac}_en") or toplu.varsayilan_sablon(amac, "en")["govde"]}
    yeni, hata = toplu.sablon_cevir(kaynak, d, ai_cfg)
    if yeni:
        st.session_state[kk], st.session_state[kg] = yeni["konu"], yeni["govde"]
    else:
        st.session_state["tm_ceviri_hata"] = hata


def _sablon_alanlari(amac, diller, say=None, ai_cfg=None):
    from core import sablon_kayit
    u = ortak.kullanici()
    say = say if say is not None else {}
    ai_cfg = ai_cfg or {}
    sablonlar = {}
    if st.session_state.get("tm_ceviri_hata"):
        st.error(f"Çeviri yapılamadı: {st.session_state.pop('tm_ceviri_hata')}")
    sekmeler = st.tabs([dil_etiketi(d) + (f" ({int(say[d])})" if d in say else "") for d in diller])
    for sekme, d in zip(sekmeler, diller):
        with sekme:
            with oturum() as s:
                kayitlar = {sb.id: {"ad": sb.ad + (" (ekip)" if sb.ortak and sb.sahip_id != u.id else ""),
                                    "konu": sb.konu, "govde": sb.govde}
                            for sb in sablon_kayit.listele(s, u.id, amac, d)}
            st.selectbox("Şablon", [0] + list(kayitlar), key=f"tm_secsablon_{amac}_{d}",
                         format_func=lambda i, k=kayitlar: "Hazır metin (varsayılan)" if i == 0 else k[i]["ad"],
                         on_change=_sablon_yukle, args=(amac, d, kayitlar),
                         help="Kayıtlı şablonlarınız Şablonlar sayfasından eklenir/silinir ya da buradan kaydedilir.")
            v = toplu.varsayilan_sablon(amac, d)
            kk, kg = f"tm_konu_{amac}_{d}", f"tm_govde_{amac}_{d}"
            if kk not in st.session_state:
                st.session_state[kk], st.session_state[kg] = v["konu"], v["govde"]
            if not toplu.hazir_dil_var_mi(amac, d) and ai_cfg.get("anahtar"):
                st.button("🤖 Yapay zekayla çevir", key=f"tm_cevir_{amac}_{d}", on_click=_ai_cevir, args=(amac, d, ai_cfg),
                          help="İngilizce sekmedeki metni bu dile çevirir.")
            konu = st.text_input("Konu", key=kk)
            govde = st.text_area("Mesaj", key=kg, height=320)
            a, b = st.columns(2)
            if a.button("Varsayılan metne dön", key=f"tm_sifirla_{amac}_{d}", use_container_width=True):
                del st.session_state[kk], st.session_state[kg]
                st.session_state[f"tm_secsablon_{amac}_{d}"] = 0
                st.rerun()
            with b.popover("Şablon olarak kaydet", use_container_width=True):
                ad = st.text_input("Şablon adı", key=f"tm_sbad_{amac}_{d}")
                paylas = st.checkbox("Ekiple paylaş", key=f"tm_sbortak_{amac}_{d}")
                if st.button("Kaydet", type="primary", key=f"tm_sbkaydet_{amac}_{d}"):
                    with oturum() as s:
                        sb, hata = sablon_kayit.kaydet(s, u.id, ad, amac, d, konu, govde, paylas)
                    if hata:
                        st.error(hata)
                    else:
                        st.success("Şablon kaydedildi.")
            sablonlar[d] = {"konu": konu, "govde": govde}
    st.caption("Kullanılabilir alanlar: " + " ".join(f"`{{{a}}}`" for a in toplu.ALANLAR) +
               ". **[ ]** içindeki cümle, o alıcıda bilgi yoksa otomatik çıkarılır. Hitap (Dear Mr Smith / Sayın ...) "
               "ve imzanız otomatik eklenir.")
    return sablonlar


def _onizleme(secili, sablonlar, u):
    if secili.empty:
        with st.container(border=True):
            st.caption("Önizleme: alıcı listesi yüklendiğinde her firmanın kendi bilgileriyle oluşan mail burada görünür.")
        return
    secenekler = list(range(min(len(secili), 300)))
    i = st.selectbox("Önizleme", secenekler, key="tm_onizleme",
                     format_func=lambda j: f"{secili.iloc[j]['firma']} — {secili.iloc[j]['eposta']}")
    r = secili.iloc[i]
    m = Musteri(**{k: (r.get(k) if isinstance(r.get(k), str) else "") for k in ALICI_KOLONLARI})
    m.son_urunler = m.son_urunler or "[]"
    if sablonlar.get("_sabit"):
        dil = sablonlar["_sabit"]
    else:
        dil = r["dil"] if r["dil"] in sablonlar else ("en" if "en" in sablonlar else next(k for k in sablonlar if k != "_sabit"))
    with oturum() as s:
        paket = PaketDeposu.yukle(s).al(dil) or PaketDeposu.yukle(s).al("en")
        hesap = s.scalar(select(MailHesabi).where(MailHesabi.kullanici_id == u.id))
    gorseller = st.session_state.get("tm_gorseller") or []
    konu, paragraflar, _ = toplu.ozel_icerik(m, sablonlar[dil], paket, dil, gorsel_var=bool(gorseller))
    imza = imza_bilgisi(hesap, paket, dil) if hesap else {"ad": u.ad_soyad, "unvan": "", "telefon": "", "eposta": u.eposta,
                                                         "web": ""}
    if r["dil"] != dil and not sablonlar.get("_sabit"):
        st.caption(f"Bu alıcının dili {dil_etiketi(r['dil'])}; yapay zeka anahtarı varsa gönderimde o dile çevrilir, "
                   f"yoksa {dil_etiketi(dil)} gider.")
    with st.container(border=True):
        st.markdown(f"**Kime:** {r['eposta']}  \n**Konu:** {konu}")
        import base64 as _b64
        kaynaklar = [f"data:image/{(ad.rsplit('.', 1)[-1].lower().replace('jpg', 'jpeg'))};base64,"
                     f"{_b64.b64encode(v).decode()}" for ad, v in gorseller]
        components.html(html_olustur(paragraflar, imza, dil, paket.get("ret_metni", ""), False, kaynaklar,
                                     st.session_state.get("tm_gorsel_link", "")), height=560 if gorseller else 430,
                        scrolling=True)
    if st.button("Bu maili bana test olarak gönder", key="tm_test"):
        try:
            with oturum() as s:
                ornek_gonder(s, u.id, Mesaj(alici=r["eposta"], konu=konu, dil=dil,
                                            paragraflar=json.dumps(paragraflar, ensure_ascii=False)),
                             ekler=st.session_state.get("tm_ek_dosyalar", []), gorseller=gorseller,
                             gorsel_link=st.session_state.get("tm_gorsel_link", ""))
            st.success("Test maili kendi adresinize gönderildi.")
        except Exception as e:
            st.error(str(e))


def _mesaj(secili, u, excel):
    from core.dil import DIL_ADLARI
    st.markdown("##### 2 · Mesaj")
    a, b = st.columns([1.3, 1])
    with a:
        amac = st.segmented_control("Amaç", list(toplu.AMACLAR), format_func=toplu.AMACLAR.get,
                                    default="yeni" if excel else "geri", key="tm_amac") or "yeni"
    tum_diller = list(DIL_ADLARI)
    sabit = b.selectbox("Gönderim dili", ["otomatik"] + tum_diller, key="tm_sabit_dil",
                        format_func=lambda d: "Her alıcıya kendi dilinde (otomatik)" if d == "otomatik" else dil_etiketi(d),
                        help="Otomatik: dil, alıcının ülkesinden / e-posta uzantısından bulunur. Bir dil seçerseniz listedeki "
                             "herkese o dilde gider.")
    say = secili["dil"].value_counts() if not secili.empty else pd.Series(dtype=int)
    with oturum() as s:
        ai_cfg = ai_ayarlari(s)
    if sabit != "otomatik":
        diller = [sabit]
    else:
        diller = list(say.index) or ["en", "tr"]
        ekstra = st.multiselect("Başka dil ekle (metnini önceden hazırlamak için)",
                                [d for d in tum_diller if d not in diller], key="tm_ek_diller", format_func=dil_etiketi)
        diller += ekstra
    hazirsiz = [d for d in diller if not toplu.hazir_dil_var_mi(amac, d)]
    if hazirsiz:
        st.caption("Hazır metni olmayan diller (" + ", ".join(dil_etiketi(d) for d in hazirsiz) + "): sekmesinde İngilizce "
                   "metin açılır; " + ("**Yapay zekayla çevir** düğmesiyle o dile çevirebilir ya da kendiniz yazabilirsiniz."
                                       if ai_cfg["anahtar"] else "kendiniz çevirip yazın (otomatik çeviri için Yönetim → "
                                                                 "Ayarlar'dan yapay zeka anahtarı girin)."))
    sol, sag = st.columns([1.1, 1])
    with sol:
        sablonlar = _sablon_alanlari(amac, diller, say, ai_cfg)
        _gorsel_alani(amac)
    if sabit != "otomatik":
        sablonlar["_sabit"] = sabit
    with sag:
        _onizleme(secili, sablonlar, u)
    return amac, sablonlar


def _gorsel_alani(amac):
    """Görselli tanıtım maili: mailin içinde görünen ürün görselleri (ek değil)."""
    if amac != "gorsel":
        st.session_state["tm_gorseller"] = []
        return
    st.markdown("**Mail içi görseller**")
    dosyalar = st.file_uploader("Ürün görselleri (PNG/JPG/GIF, en fazla 4 görsel, toplam 2 MB)", type=["png", "jpg", "jpeg", "gif"],
                                accept_multiple_files=True, key=f"tm_gorsel_{st.session_state.get('tm_yukleyici_surum', 0)}",
                                help="Görseller mailin içinde, metindeki {gorseller} satırının yerinde görünür (ek olarak "
                                     "değil). Yoksa ilk paragraftan sonra eklenir.")
    gorseller = [(f.name, f.getvalue()) for f in (dosyalar or [])][:4]
    toplam = sum(len(v) for _, v in gorseller) / 1048576
    if toplam > 2:
        st.error(f"Görseller toplam {toplam:.1f} MB; 2 MB'ı geçmesin (büyük görselli mailler spama düşer). "
                 "Görselleri küçültüp tekrar yükleyin.")
        gorseller = []
    st.session_state["tm_gorseller"] = gorseller
    st.text_input("Görsele tıklanınca açılacak link (isteğe bağlı)", key="tm_gorsel_link",
                  placeholder="https://www.gokerplast.com.tr/urunler")
    st.caption("💡 Spama düşmemek için: metin + 1-3 görsel ideal; sadece görselden oluşan mail atmayın.")


def _ekler():
    st.markdown("##### Dosya eki ekle")
    ek = st.file_uploader("Katalog, teknik doküman, görsel… (PDF, Word, Excel, JPG, PNG — toplam en fazla 8 MB)",
                          accept_multiple_files=True, key=f"tm_ekler_{st.session_state.get('tm_yukleyici_surum', 0)}",
                          type=["pdf", "doc", "docx", "xls", "xlsx", "ppt", "pptx", "jpg", "jpeg", "png", "gif", "zip",
                                "txt", "csv"])
    ek_dosyalar = [(f.name, f.getvalue()) for f in ek or []]
    toplam_mb = sum(len(v) for _, v in ek_dosyalar) / 1048576
    if ek_dosyalar:
        st.caption(f"{len(ek_dosyalar)} dosya · {toplam_mb:.1f} MB · Ekler ilk maile eklenir; hatırlatma maillerine "
                   "eklenmez (aynı yazışma zincirinde zaten görünür).")
        if toplam_mb > 8:
            st.error("Ekler toplam 8 MB'ı geçiyor; birçok mail sunucusu bu boyutu reddeder. Dosyaları küçültün ya da "
                     "katalog için web linki kullanın.")
    st.session_state["tm_ek_dosyalar"] = ek_dosyalar
    st.session_state["tm_ek_asim"] = toplam_mb > 8


# ------------------------------------------------------------------
# 3) GÖNDERİM
# ------------------------------------------------------------------
def _gonderim(secili, u, excel, liste_adi, amac, sablonlar):
    st.markdown("##### 3 · Gönderim")
    with oturum() as s:
        hesap = s.scalar(select(MailHesabi).where(MailHesabi.kullanici_id == u.id))
        bekleme_vars = int(float(ayar_oku(s, "bekleme_saniye", "30")))
        ai_var = bool(ai_ayarlari(s)["anahtar"])
    c1, c2 = st.columns([2, 1])
    ad = c1.text_input("Kampanya adı", value=f"{liste_adi or toplu.AMACLAR[amac]} · {simdi():%d.%m.%Y}", key="tm_ad")
    bekleme = c2.number_input("Mailler arası bekleme (sn)", 5, 600, max(bekleme_vars, 20), key="tm_bekleme",
                              help="20–60 sn önerilir; çok kısa aralık spam filtrelerine takılabilir.")
    c1, c2, c3, c4 = st.columns(4)
    takip = c1.toggle("Yanıt gelmezse hatırlatma maili", value=True, key="tm_takip",
                      help="Aynı yazışma zincirinde ('Re:') kısa bir hatırlatma gider.")
    takip_gun = c2.number_input("Kaç gün sonra", 2, 30, 5, key="tm_takip_gun", disabled=not takip)
    saat = c3.slider("Gönderim saatleri", 6, 22, (9, 17), key="tm_saat")
    alici_saati = c4.toggle("Alıcının yerel saatine göre", value=True, key="tm_alici_saati")
    c1, c2 = st.columns(2)
    hafta_ici = c1.toggle("Sadece hafta içi", value=True, key="tm_hafta_ici")
    ai_cumle = c2.toggle("Firmaya özel yapay zeka cümlesi", value=False, key="tm_ai", disabled=not ai_var,
                         help="Firmanın web sitesine bakıp mailin dilinde bir cümle ekler." if ai_var else
                         "Yönetim → Ayarlar'dan yapay zeka anahtarı girildiğinde açılır.")
    okundu = st.toggle("Okundu bilgisi iste", value=True, key="tm_okundu",
                       help="Alıcının mail programı maili açınca size 'okundu' bildirimi göndermeyi önerir. Alıcı kabul "
                            "ederse gelen kutusu taramasında tespit edilir ve Takip'te 'Okundu' olarak görünür. Gmail ve "
                            "bazı programlar desteklemez; alıcı reddedebilir.")
    with st.expander("CC / BCC"):
        cc = st.text_input("Her maile CC", key="tm_cc")
        bcc = st.text_input("Her maile BCC", key="tm_bcc")

    n = len(secili)
    if not n:
        st.info("Mail atmak için yukarıdan alıcı listesini (Excel) yükleyin ya da kayıtlı müşterilerinizden seçin.")
    hazir = bool(hesap and hesap.gonderim_ok)
    if not hazir:
        st.warning("Mail hesabınız bağlı değil (Hesabım). Kampanyayı taslak olarak kaydedebilirsiniz; gönderim için "
                   "hesabınızı kaydedip test edin.")
    elif n:
        limit = max(hesap.gunluk_limit or 300, 1)
        sure = math.ceil(n * (bekleme + 1) / 60)
        st.caption(f"{n} alıcı · tahmini gönderim süresi ~{sure} dk" +
                   (f" · günlük limitiniz {limit} olduğu için yaklaşık {math.ceil(n / limit)} günde tamamlanır"
                    if n > limit else ""))
    zaman = st.segmented_control("Ne zaman", ["Hemen", "İleri bir tarihte"], default="Hemen", key="tm_zaman") or "Hemen"
    mesai_yok = False
    if zaman == "Hemen" and n:
        from types import SimpleNamespace
        from core.servis import gonderim_penceresinde_mi
        k_ = SimpleNamespace(gonderen_tz=ortak.tz_adi(), alici_saatine_gore=alici_saati, hafta_ici=hafta_ici, saat_baslangic=saat[0],
                             saat_bitis=saat[1])
        disarida = sum(1 for d, ul in zip(secili["dil"], secili["ulke"])
                       if not gonderim_penceresinde_mi(k_, d, ul if isinstance(ul, str) else ""))
        if disarida:
            st.warning(f"Şu an {disarida} alıcı için mesai saati dışı ({saat[0]}:00–{saat[1]}:00"
                       f"{', alıcının yerel saatiyle' if alici_saati else ''}{', hafta içi' if hafta_ici else ''}). "
                       "Bu mailler kuyrukta bekler ve mesai saati başlayınca kendiliğinden gider.")
            mesai_yok = st.checkbox("Mesai saatini bekleme, hemen gönder", key="tm_mesai_yok")
    baslangic = None
    if zaman != "Hemen":
        from datetime import date, datetime, time
        from zoneinfo import ZoneInfo
        z1, z2, _ = st.columns([1, 1, 2])
        gun = z1.date_input("Gün", value=date.today() + timedelta(days=1), min_value=date.today(), format="DD.MM.YYYY",
                            key="tm_plan_gun")
        saat_ = z2.time_input("Saat", value=time(9, 0), step=900, key="tm_plan_saat")
        yerel = datetime.combine(gun, saat_).replace(tzinfo=ortak.tz())
        baslangic = yerel.astimezone(ZoneInfo("UTC")).replace(tzinfo=None)
        if baslangic <= simdi():
            st.warning("Seçilen zaman geçmişte; gönderim hemen başlar.")
            baslangic = None
        else:
            st.caption(f"Mailler {yerel:%d.%m.%Y %H:%M} ({ortak.tz_kisa()} saati) itibarıyla gönderilmeye başlar. Arka plan servisi "
                       "o saatte çalışıyor olmalı (bilgisayar açık).")
    a, b, _ = st.columns([1.4, 1, 2])
    if st.session_state.get("tm_ek_asim"):
        n = 0
    baslat = a.button((f"Zamanla ({n} alıcı)" if baslangic else f"Kampanyayı başlat ({n} alıcı)"), type="primary", disabled=not (n and hazir), key="tm_baslat")
    taslak = b.button("Taslak olarak kaydet", disabled=not n, key="tm_taslak")
    if not (baslat or taslak):
        return
    ayar = {"ai_cumlesi": ai_cumle, "takip_aktif": takip, "takip_gun": takip_gun, "takip_sayisi": 1,
            "okundu_bilgisi": okundu,
            "bekleme_saniye": bekleme, "alici_saatine_gore": alici_saati, "saat_baslangic": saat[0],
            "saat_bitis": saat[1], "hafta_ici": hafta_ici, "cc": cc, "bcc": bcc}
    if mesai_yok:
        ayar.update({"saat_baslangic": 0, "saat_bitis": 24, "hafta_ici": False, "alici_saatine_gore": False})
    cubuk = st.progress(0.0, "Hazırlanıyor...")
    with oturum() as s:
        if excel:
            kayit = secili[[k for k in ALICI_KOLONLARI if k in secili]].copy()
            idler, rapor_liste = toplu.liste_aktar(s, u.id, kayit, liste_adi or ad)
        else:
            idler, rapor_liste = [int(i) for i in secili["id_db"]], {}
        k, rapor, hatalar = toplu.kampanya_olustur(
            s, u.id, ad.strip() or liste_adi, amac, sablonlar, ayar, idler, baslat=bool(baslat), baslangic=baslangic,
            ek_dosyalar=st.session_state.get("tm_ek_dosyalar", []),
            gorseller=st.session_state.get("tm_gorseller", []), gorsel_link=st.session_state.get("tm_gorsel_link", ""),
            ilerleme=lambda o, m: cubuk.progress(min(max(o, 0.0), 1.0), m))
        kid = k.id
    cubuk.empty()
    st.cache_data.clear()
    durum = (f"{baslangic.replace(tzinfo=ZoneInfo('UTC')).astimezone(ortak.tz()):%d.%m.%Y %H:%M} ({ortak.tz_kisa()} saati) için zamanlandı"
             if baslat and baslangic else "kuyruğa alındı ve gönderim başladı" if baslat else "taslak olarak kaydedildi")
    ek = f" · listeden {rapor_liste.get('eklendi', 0)} yeni firma eklendi" if rapor_liste else ""
    ortak.flash(f"**{ad}**: {rapor.get('taslak', 0)} kişiselleştirilmiş mail {durum}{ek}." +
                (f" Uyarı: {'; '.join(str(v) for v in hatalar.values())[:200]}" if hatalar else ""))
    st.session_state.secili_kampanya = kid
    if baslat:
        st.session_state["tm_izlenen"] = kid
    _sifirla()
    st.rerun()


def sayfa():
    u = ortak.kullanici()
    st.title("Toplu mail")
    st.caption("Listeyi yükleyin, mesajı düzenleyin, gönderin. Gönderilen her firma **Takip** sayfasına düşer.")
    ortak.flash_goster()
    with st.container(border=True):
        secili, excel, liste_adi = _alicilar(u)
    if secili is None or secili.empty:
        secili = pd.DataFrame(columns=ALICI_KOLONLARI + ["id"])
    with st.container(border=True):
        amac, sablonlar = _mesaj(secili, u, excel)
    with st.container(border=True):
        _ekler()
    with st.container(border=True):
        _gonderim(secili, u, excel, liste_adi, amac, sablonlar)
    _gonderim_takibi(u)


def _izlenecek_kampanya(s, u):
    """Önce bu oturumda başlatılan kampanya, yoksa kullanıcının kuyruğu süren en son kampanyası."""
    from core.db import Kampanya, Mesaj
    kid = st.session_state.get("tm_izlenen")
    if kid:
        k = s.get(Kampanya, kid)
        if k is not None:
            return k
    kid = s.scalar(select(Mesaj.kampanya_id).where(Mesaj.sahip_id == u.id, Mesaj.adim == 0,
                                                   Mesaj.durum.in_(["kuyrukta", "gonderiliyor"]))
                   .order_by(Mesaj.kampanya_id.desc()).limit(1))
    return s.get(Kampanya, kid) if kid else None


@st.fragment(run_every=4)
def _gonderim_takibi(u):
    from sqlalchemy import func
    from core.db import Mesaj
    from core.servis import kampanya_durumu_degistir
    with oturum() as s:
        k = _izlenecek_kampanya(s, u)
        if k is None:
            return
        say = dict(s.execute(select(Mesaj.durum, func.count()).where(Mesaj.kampanya_id == k.id, Mesaj.adim == 0)
                             .group_by(Mesaj.durum)).all())
        ad, kid, kdurum = k.ad, k.id, k.durum
    giden, hata = say.get("gonderildi", 0), say.get("basarisiz", 0)
    bekleyen = say.get("kuyrukta", 0) + say.get("gonderiliyor", 0) + say.get("taslak", 0)
    iptal = say.get("iptal", 0)
    toplam = giden + hata + bekleyen + iptal
    if not toplam:
        return
    bitti = bekleyen == 0
    with st.container(border=True):
        st.subheader(f"Gönderim durumu: {ad}")
        st.progress((giden + hata + iptal) / toplam,
                    f"{giden + hata + iptal} / {toplam} işlendi" + (" · tamamlandı" if bitti else " · gönderiliyor..."))
        c = st.columns(4)
        c[0].metric("Gönderildi", giden)
        c[1].metric("Gönderilemedi", hata)
        c[2].metric("Bekliyor", bekleyen, help="Kuyrukta; alıcının mesai saati ya da planlanan saat bekleniyor olabilir")
        c[3].metric("Durduruldu", iptal)
        if not bitti and kdurum == "aktif":
            if not st.session_state.get("tm_durdur_onay") and \
                    st.button("⏹ Gönderimi durdur", key="tm_durdur_ac", type="primary"):
                st.session_state["tm_durdur_onay"] = True
            if st.session_state.get("tm_durdur_onay"):
                st.warning(f"Bekleyen **{bekleyen}** mail iptal edilecek. Gönderilmiş mailler geri alınamaz.")
                a, b = st.columns([1, 1])
                if a.button("Evet, durdur", key="tm_durdur", type="primary", use_container_width=True):
                    with oturum() as s:
                        from core.db import Kampanya
                        kampanya_durumu_degistir(s, s.get(Kampanya, kid), "iptal", u.id)
                    st.session_state.pop("tm_durdur_onay", None)
                    st.session_state["tm_izlenen"] = kid
                    st.cache_data.clear()
                    st.rerun()
                if b.button("Vazgeç", key="tm_durdur_vazgec", use_container_width=True):
                    st.session_state.pop("tm_durdur_onay", None)
                    st.rerun()
        elif kdurum == "iptal":
            st.caption("Gönderim durduruldu.")
        if hata:
            with oturum() as s:
                hatalar = s.execute(select(Mesaj.alici, Mesaj.hata).where(Mesaj.kampanya_id == kid,
                                                                         Mesaj.durum == "basarisiz")).all()
            with st.expander(f"Gönderilemeyenler ({hata})"):
                st.dataframe(pd.DataFrame(hatalar, columns=["E-posta", "Hata"]), hide_index=True, width="stretch")
        if bitti and st.button("Kapat", key="tm_takip_kapat"):
            st.session_state.pop("tm_izlenen", None)
            st.rerun(scope="app")
