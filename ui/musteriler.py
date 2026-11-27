import io
from collections import Counter

import pandas as pd
import streamlit as st
from sqlalchemy import select

from core.db import Musteri, kara_listeye_ekle, kaydet_islem, oturum
from core.dil import DIL_ADLARI, dil_etiketi, dil_tespit
from core.kisi import clean_company_name, kolon_bul
from core.servis import adresleri_ayikla, musterileri_ice_aktar
from ui import ortak


def tablo_oku(dosya, sayfa_adi=None):
    if dosya.name.lower().endswith(".csv"):
        ham = dosya.getvalue()
        for kodlama in ("utf-8-sig", "cp1254", "latin-1"):
            try:
                return pd.read_csv(io.BytesIO(ham), sep=None, engine="python", encoding=kodlama)
            except Exception:
                continue
        raise ValueError("CSV okunamadı.")
    return pd.read_excel(dosya, sheet_name=sayfa_adi or 0)


def _liste():
    u = ortak.kullanici()
    adlar = ortak.kullanici_adlari()
    with oturum() as s:
        musteriler = s.scalars(ortak.kapsa(select(Musteri).order_by(Musteri.firma), Musteri.sahip_id)).all()
    if not musteriler:
        st.info("Henüz müşteri yok. **Excel'den içe aktar** sekmesinden listenizi yükleyin "
                "(yönetici ERP sipariş raporunu Yönetim → ERP verisi'nden aktarabilir).")
        return
    df = pd.DataFrame([{
        "id": m.id, "Firma": m.firma or m.firma_ham, "E-posta": m.eposta or "", "Kişi": m.kisi, "Dil": m.dil,
        "Ülke": m.ulke, "Durum": m.durum, "Etiket": m.etiket, "Son sipariş": m.son_siparis, "Şirket": m.kaynak_sirket,
        "Son temas": ortak.yerel(m.son_temas, "%d.%m.%Y"), "Notlar": m.notlar, "Sorumlu": adlar.get(m.sahip_id, ""),
        "Cari adı": m.firma_ham,
    } for m in musteriler])

    f1, f2, f3, f4, f5 = st.columns([1.6, 1, 1, 1, 1])
    ara = f1.text_input("🔎 Ara (firma, e-posta, kişi)", key="m_ara")
    diller = f2.multiselect("Dil", sorted(df["Dil"].unique()), format_func=dil_etiketi, key="m_dil", placeholder="Hepsi")
    durumlar = f3.multiselect("Durum", list(ortak.DURUM_MUSTERI), format_func=ortak.DURUM_MUSTERI.get, key="m_durum",
                              placeholder="Hepsi")
    eposta_f = f4.selectbox("E-posta", ["Hepsi", "E-postası olan", "E-postası OLMAYAN"], key="m_eposta")
    sirketler = f5.multiselect("Şirket", sorted(x for x in df["Şirket"].unique() if x), key="m_sirket", placeholder="Hepsi")
    g1, g2 = st.columns([3, 1.6])
    etiketler = g1.multiselect("Etiket", sorted(x for x in df["Etiket"].unique() if x), key="m_etiket", placeholder="Hepsi")
    sorumlular = g2.multiselect("Sorumlu", sorted(x for x in df["Sorumlu"].unique() if x), key="m_sorumlu",
                                placeholder="Hepsi") if ortak.yonetici_mi() else []
    filtre = pd.Series(True, index=df.index)
    if ara.strip():
        a = ara.strip().lower()
        filtre &= df[["Firma", "E-posta", "Kişi", "Cari adı"]].apply(
            lambda c: c.fillna("").str.lower().str.contains(a, regex=False)).any(axis=1)
    for kolon, secim in (("Dil", diller), ("Durum", durumlar), ("Etiket", etiketler), ("Şirket", sirketler),
                         ("Sorumlu", sorumlular)):
        if secim:
            filtre &= df[kolon].isin(secim)
    if eposta_f == "E-postası olan":
        filtre &= df["E-posta"].ne("")
    elif eposta_f == "E-postası OLMAYAN":
        filtre &= df["E-posta"].eq("")
    goster = df[filtre].reset_index(drop=True)
    eksik = int((goster["E-posta"] == "").sum())
    st.caption(f"{len(goster)} / {len(df)} müşteri"
               + (f" · ⚠️ {eksik} müşterinin e-postası yok (mail gönderilemez) — tabloda E-posta hücresine yazıp kaydedin"
                  if eksik else "") + ". Kişi, E-posta, Dil, Durum, Etiket ve Notlar düzenlenebilir.")

    duzen, secim = ortak.secim_tablosu(
        goster, "musteri_tablo", yukseklik=460, duzenlenebilir=("E-posta", "Kişi", "Dil", "Durum", "Etiket", "Notlar"),
        column_order=["Seç", "Firma", "E-posta", "Kişi", "Dil", "Ülke", "Durum", "Etiket", "Son sipariş", "Son temas",
                      "Şirket", "Notlar"] + (["Sorumlu"] if ortak.yonetici_mi() else []),
        column_config={"Dil": st.column_config.SelectboxColumn(options=list(DIL_ADLARI), width="small"),
                       "Durum": st.column_config.SelectboxColumn(options=list(ortak.DURUM_MUSTERI)),
                       "Notlar": st.column_config.TextColumn(width="large")})
    secili = [int(i) for i in duzen.loc[secim, "id"]]

    b1, b2, b3, b4, b5 = st.columns(5)
    if b1.button("💾 Değişiklikleri kaydet", type="primary"):
        alanlar = {"E-posta": "eposta", "Kişi": "kisi", "Dil": "dil", "Durum": "durum", "Etiket": "etiket", "Notlar": "notlar"}
        degisen, hatalar = 0, []
        eski = goster.set_index("id")
        with oturum() as s:
            for _, r in duzen.iterrows():
                mid = int(r["id"])
                if all(str(r[k] or "") == str(eski.at[mid, k] or "") for k in alanlar):
                    continue                                   # bu satır değişmemiş
                m = s.get(Musteri, mid)
                if not m or (not ortak.yonetici_mi() and m.sahip_id != u.id):
                    continue
                yeni_eposta = str(r["E-posta"] or "").strip().lower()
                if yeni_eposta != (m.eposta or ""):
                    if yeni_eposta and not adresleri_ayikla(yeni_eposta)[0]:
                        hatalar.append(f"{m.firma}: geçersiz e-posta '{yeni_eposta}'")
                        continue
                    sahibi = s.scalar(select(Musteri).where(Musteri.eposta == yeni_eposta)) if yeni_eposta else None
                    if sahibi and sahibi.id != m.id:
                        hatalar.append(f"{m.firma}: {yeni_eposta} başka bir müşteride kayıtlı ({sahibi.firma})")
                        continue
                    m.eposta = yeni_eposta or None
                    if yeni_eposta and m.dil_kaynak in ("erp tahmini", "varsayılan", ""):
                        kod, kaynak = dil_tespit("", "", yeni_eposta, "")
                        if kod:
                            r["Dil"], m.dil_kaynak = kod, kaynak
                for etiket_, alan in alanlar.items():
                    if alan == "eposta":
                        continue
                    deger = r[etiket_] or ""
                    if alan == "dil" and deger != m.dil:
                        m.firma = clean_company_name(m.firma_ham, deger)
                        m.dil_kaynak = m.dil_kaynak if m.dil_kaynak == "e-posta uzantısı" else "elle"
                    setattr(m, alan, deger)
                degisen += 1
            kaydet_islem(s, u.id, "musteri_duzenle", f"{degisen} kayıt")
            s.commit()
        ortak.flash(f"{degisen} müşteri güncellendi." + (" ⚠️ " + " · ".join(hatalar[:5]) if hatalar else ""),
                    "warning" if hatalar else "success")
        st.rerun()
    if b2.button("🗂️ Kartını aç", disabled=len(secili) != 1, help="Tek müşteri seçin"):
        ortak.musteri_kartina_git(secili[0])
    if b3.button(f"🚫 Kara listeye al ({len(secili)})", disabled=not secili):
        with oturum() as s:
            for mid in secili:
                m = s.get(Musteri, mid)
                if m and (ortak.yonetici_mi() or m.sahip_id == u.id):
                    if m.eposta:
                        kara_listeye_ekle(s, m.eposta, "elle kara liste", u.id)
                    m.durum = "cikti"
            kaydet_islem(s, u.id, "kara_liste_ekle", f"{len(secili)} müşteri")
            s.commit()
        ortak.flash(f"{len(secili)} müşteri kara listeye alındı; bu adreslere bir daha mail gitmez.")
        st.rerun()
    with b4.popover(f"🗑️ Sil ({len(secili)})", disabled=not secili, use_container_width=True):
        st.write(f"**{len(secili)} müşteri** tüm geçmişiyle (mailler, yanıtlar, görüşmeler, siparişler) kalıcı olarak "
                 "silinecek. Bu işlem geri alınamaz.")
        if st.button("Evet, kalıcı sil", type="primary", key="m_sil_onay"):
            from core.toplu import musterileri_sil
            with oturum() as s:
                n = musterileri_sil(s, secili, u.id, ortak.yonetici_mi())
            st.cache_data.clear()
            ortak.flash(f"{n} müşteri silindi.")
            st.rerun()
    if ortak.yonetici_mi():
        with b5.popover(f"👤 Ata ({len(secili)})", disabled=not secili, use_container_width=True):
            hedef = st.selectbox("Yeni sorumlu", list(adlar), format_func=adlar.get, key="m_ata")
            if st.button("Ata"):
                with oturum() as s:
                    for mid in secili:
                        m = s.get(Musteri, mid)
                        if m:
                            m.sahip_id = hedef
                    kaydet_islem(s, u.id, "musteri_ata", f"{len(secili)} → {hedef}")
                    s.commit()
                ortak.flash(f"{len(secili)} müşteri {adlar[hedef]} kullanıcısına atandı.")
                st.rerun()
    disari = duzen[secim] if secili else duzen
    ortak.excel_butonu(f"📥 {'Seçilenleri' if secili else 'Listeyi'} Excel olarak indir",
                       {"Müşteriler": disari.drop(columns=["id", "Seç"]).assign(
                           Dil=lambda d: d["Dil"].map(dil_etiketi), Durum=lambda d: d["Durum"].map(ortak.DURUM_MUSTERI.get))},
                       "musteriler")


def _ice_aktar():
    u = ortak.kullanici()
    st.caption("Excel/CSV dosyanızdaki müşterileri kendi listenize ekler. Aynı e-posta **başka bir satışçıda** kayıtlıysa "
               "eklenmez (bir müşteriye iki kişinin mail atmaması için). Kara listedeki adresler de atlanır. "
               "ERP'den e-postasız gelmiş müşteriler, dosyadaki **firma adıyla** eşleşirse e-postaları otomatik eklenir.")
    dosya = st.file_uploader("Excel / CSV", type=["xlsx", "csv"], key="ice_dosya")
    if not dosya:
        return
    sayfa_adi = None
    if not dosya.name.lower().endswith(".csv"):
        sayfalar = pd.ExcelFile(dosya).sheet_names
        if len(sayfalar) > 1:
            sayfa_adi = st.selectbox("Excel sayfası", sayfalar)
    try:
        df = tablo_oku(dosya, sayfa_adi)
    except Exception as e:
        st.error(f"Dosya okunamadı: {e}")
        return
    st.success(f"{len(df)} satır okundu.")
    sec = ["(yok)"] + list(df.columns)
    idx = lambda c: sec.index(c) if c in sec else 0
    with st.expander("🧩 Kolon eşleştirme (otomatik tahmin — yanlışsa düzeltin)", expanded=True):
        c1, c2, c3 = st.columns(3)
        kolon = {
            "eposta": c1.selectbox("E-posta *", sec, idx(kolon_bul(df, ["E-Posta", "Email", "E-mail", "Mail"], ["mail", "posta"], haric=["cc", "bilgi"]))),
            "firma": c2.selectbox("Firma", sec, idx(kolon_bul(df, ["Firma Adı", "Firma", "Şirket", "Unvan", "Cari Hesap", "Cari Hesap Adı", "Cari Adı", "Company"], ["firma", "şirket", "company", "unvan", "cari"], haric=["kod", "mail"]))),
            "kisi": c3.selectbox("Yetkili kişi", sec, idx(kolon_bul(df, ["Yetkili", "Yetkili Kişi", "İlgili Kişi", "Kişi", "Ad Soyad", "Contact"], ["yetkili", "ilgili", "ad soyad", "contact"]))),
            "dil": c1.selectbox("Dil", sec, idx(kolon_bul(df, ["Dil", "Language", "Lang", "Mail Dili"], ["language", "mail dili"]))),
            "ulke": c2.selectbox("Ülke", sec, idx(kolon_bul(df, ["Ülke", "Ulke", "Country"], ["ülke", "ulke", "country"]))),
            "sehir": c3.selectbox("Şehir", sec, idx(kolon_bul(df, ["Şehir", "İl", "City"], ["şehir", "sehir", "city"]))),
            "tarih": c1.selectbox("Son sipariş tarihi", sec, idx(kolon_bul(df, ["Son Sipariş Tarihi"], ["son sipariş tarih", "son alım tarih"]))),
            "urun": c2.selectbox("Son alınan ürün", sec, idx(kolon_bul(df, ["Son Alınan Ürün"], ["son alınan", "son ürün"], haric=["grup"]))),
            "web": c3.selectbox("Web sitesi", sec, idx(kolon_bul(df, ["Web Site", "Website", "Web"], ["web", "site", "url"], haric=["mail"]))),
            "cc": c1.selectbox("Bilgi (CC)", sec, idx(kolon_bul(df, ["Bilgi", "CC", "Bilgi (CC)"], ["bilgi (cc)", "cc adres"]))),
        }
        kolon = {k: (None if v == "(yok)" else v) for k, v in kolon.items()}
    if not kolon["eposta"]:
        st.error("E-posta kolonunu seçin.")
        return
    c1, c2, c3 = st.columns(3)
    varsayilan_dil = c1.selectbox("Dili bulunamayanlar için dil", list(DIL_ADLARI), format_func=dil_etiketi)
    etiket = c2.text_input("Etiket (isteğe bağlı)", placeholder="ör. 2025 alıcıları")
    guncelle = c3.checkbox("Listemde zaten olanları güncelle", value=True)
    sahip_id = u.id
    if ortak.yonetici_mi():
        adlar = ortak.kullanici_adlari()
        sahip_id = st.selectbox("Bu müşteriler kime ait olsun?", list(adlar), index=list(adlar).index(u.id),
                                format_func=adlar.get)

    dagilim = Counter()
    for _, r in df.iterrows():
        adr = (adresleri_ayikla(r.get(kolon["eposta"]))[0] or [""])[0]
        dagilim[dil_tespit(r.get(kolon["dil"]) if kolon["dil"] else "", r.get(kolon["ulke"]) if kolon["ulke"] else "",
                           adr, varsayilan_dil)[0]] += 1
    st.markdown("**🌍 Tespit edilen diller:** " + " · ".join(f"{dil_etiketi(k)} {n}" for k, n in dagilim.most_common()))

    if st.button("📥 İçe aktar", type="primary"):
        with st.spinner("Aktarılıyor..."):
            with oturum() as s:
                r = musterileri_ice_aktar(s, sahip_id, df, kolon, varsayilan_dil, guncelle, etiket.strip(), ortak.yonetici_mi())
        mesaj = (f"✅ {r['eklendi']} eklendi · {r['eposta_eklendi']} ERP müşterisine e-posta eklendi (firma adından eşleşti) · "
                 f"{r['guncellendi']} güncellendi · {r['zaten_var']} zaten vardı · "
                 f"{r['gecersiz']} geçersiz e-posta · {r['mukerrer']} dosyada tekrar · {r['kara_liste']} kara listede")
        if r["baska_satisci"]:
            mesaj += f" · ⚠️ {r['baska_satisci']} müşteri başka satışçıda kayıtlı olduğu için eklenmedi"
        ortak.flash(mesaj)
        st.rerun()


def _tek_ekle():
    u = ortak.kullanici()
    with st.form("tek_musteri", clear_on_submit=True):
        c1, c2 = st.columns(2)
        firma = c1.text_input("Firma")
        eposta = c2.text_input("E-posta")
        kisi = c1.text_input("Yetkili kişi (Ad Soyad)")
        telefon = c2.text_input("Telefon")
        ulke = c1.text_input("Ülke")
        dil = c2.selectbox("Dil", ["(otomatik)"] + list(DIL_ADLARI), format_func=lambda k: k if k == "(otomatik)" else dil_etiketi(k))
        etiket = c1.text_input("Etiket")
        notlar = c2.text_input("Not")
        if st.form_submit_button("Ekle", type="primary"):
            from core.toplu import musteri_ekle
            with oturum() as s:
                m, mesaj = musteri_ekle(s, u.id, {"firma": firma, "eposta": eposta, "kisi": kisi, "telefon": telefon,
                                                  "ulke": ulke, "dil": "" if dil == "(otomatik)" else dil,
                                                  "etiket": etiket, "notlar": notlar})
            if m is None:
                st.error(mesaj)
            else:
                st.cache_data.clear()
                ortak.flash(mesaj)
                st.rerun()


def sayfa():
    st.title("👥 Müşteriler")
    ortak.flash_goster()
    t1, t2, t3 = st.tabs(["📋 Liste", "📥 Excel'den içe aktar", "➕ Tek müşteri ekle"])
    with t1:
        _liste()
    with t2:
        _ice_aktar()
    with t3:
        _tek_ekle()
