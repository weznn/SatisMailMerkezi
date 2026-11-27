import pandas as pd
import streamlit as st
from sqlalchemy import delete

from core import ai as ai_mod
from core.db import DilSablonu, kaydet_islem, oturum
from core.dil import (BICIM_ALANLARI, COK_SATIRLI, DIL_ADLARI, DIL_PAKETLERI, PAKET_ALANLARI, SELAM_ALANLARI, PaketDeposu, dil_etiketi,
                      dil_rtl, paket_kaydet)
from core.servis import ai_ayarlari
from ui import ortak

YUKSEKLIK = {"ana_metin": 240, "urun_gruplari": 220, "giris_urunlu": 120, "giris_urunsuz": 120}


def _w(kod, alan):
    return f"tpl_{kod}_{alan}"


def _formu_doldur(kod, paket):
    for a in PAKET_ALANLARI:
        st.session_state[_w(kod, a)] = (paket or {}).get(a, "")


def _kaydet_cb(kod):
    u = ortak.kullanici()
    alanlar = {a: st.session_state.get(_w(kod, a), "") for a in PAKET_ALANLARI}
    with oturum() as s:
        paket_kaydet(s, kod, alanlar, "ozel", u.id)
        kaydet_islem(s, u.id, "sablon_kaydet", kod)
        s.commit()
    ortak.flash(f"{dil_etiketi(kod)} şablonu kaydedildi. Yeni taslaklar bu metinle hazırlanır.")


def _varsayilan_cb(kod):
    u = ortak.kullanici()
    with oturum() as s:
        s.execute(delete(DilSablonu).where(DilSablonu.kod == kod))
        kaydet_islem(s, u.id, "sablon_varsayilan", kod)
        s.commit()
        _formu_doldur(kod, PaketDeposu.yukle(s).al(kod))
    ortak.flash(f"{dil_etiketi(kod)} şablonu varsayılana döndü.", "info")


def _cevir_cb(kod):
    u = ortak.kullanici()
    with oturum() as s:
        cfg = ai_ayarlari(s)
        depo = PaketDeposu.yukle(s)
        paket, hata = ai_mod.paket_cevir(kod, depo.al("tr"), cfg["saglayici"], cfg["anahtar"], cfg["model"])
        if hata:
            ortak.flash(f"Çeviri yapılamadı: {hata}", "error")
            return
        paket_kaydet(s, kod, paket, "ai", u.id)
        kaydet_islem(s, u.id, "sablon_ceviri", kod)
        s.commit()
    _formu_doldur(kod, PaketDeposu({kod: (paket, "ai")}).al(kod))
    ortak.flash(f"{dil_etiketi(kod)} şablonu Türkçeden çevrildi. Kontrol edip gerekirse düzeltip kaydedin.")


def _kayitli():
    """Kullanıcının kendi mail metinleri: oluştur / düzenle / sil."""
    from core import sablon_kayit
    from core.toplu import AMACLAR, varsayilan_sablon
    u = ortak.kullanici()
    st.caption("Toplu mail sayfasında **Şablon** kutusundan seçilip kullanılır. Kullanılabilir alanlar: "
               "`{firma}` `{kisi}` `{hizmetler}` `{bolge}` `{sehir}` `{ulke}` `{son_urun}` `{son_tarih}` — "
               "**[ ]** içindeki cümle bilgi yoksa çıkarılır. Hitap ve imza otomatik eklenir.")
    with oturum() as s:
        kayitlar = sablon_kayit.listele(s, u.id)
        adlar = ortak.kullanici_adlari()
        tablo = pd.DataFrame([{"id": sb.id, "Ad": sb.ad, "Amaç": AMACLAR.get(sb.amac, sb.amac), "Dil": dil_etiketi(sb.dil),
                               "Konu": sb.konu, "Paylaşım": "Ekip" if sb.ortak else "Sadece ben",
                               "Oluşturan": adlar.get(sb.sahip_id, ""), "Güncelleme": ortak.yerel(sb.guncelleme)}
                              for sb in kayitlar])
        veri = {sb.id: sb for sb in kayitlar}
        for sb in kayitlar:
            s.expunge(sb)
    secili = []
    if not tablo.empty:
        duz, secim = ortak.secim_tablosu(tablo, "kayitli_sablon", yukseklik=min(80 + 35 * len(tablo), 360))
        secili = [int(i) for i in duz.loc[secim, "id"]]
        silinebilir = [i for i in secili if veri[i].sahip_id == u.id or ortak.yonetici_mi()]
        with st.popover(f"🗑️ Seçilenleri sil ({len(silinebilir)})", disabled=not silinebilir):
            st.write("Seçilen şablonlar kalıcı olarak silinir.")
            if st.button("Evet, sil", type="primary", key="sb_sil"):
                with oturum() as s:
                    n = sablon_kayit.sil(s, u.id, silinebilir, ortak.yonetici_mi())
                ortak.flash(f"{n} şablon silindi.")
                st.rerun()
    else:
        st.info("Henüz kayıtlı şablon yok. Aşağıdan ilk şablonunuzu oluşturun.")
    duzenle = veri.get(secili[0]) if len(secili) == 1 else None
    if duzenle and duzenle.sahip_id != u.id and not ortak.yonetici_mi():
        duzenle = None
    baslik = f"Düzenle: {duzenle.ad}" if duzenle else "Yeni şablon"
    with st.form(f"sb_form_{duzenle.id if duzenle else 'yeni'}", clear_on_submit=not duzenle):
        st.markdown(f"**{baslik}**")
        c1, c2, c3 = st.columns([2, 1.3, 1])
        ad = c1.text_input("Şablon adı", value=duzenle.ad if duzenle else "")
        amac = c2.selectbox("Amaç", list(AMACLAR), format_func=AMACLAR.get,
                            index=list(AMACLAR).index(duzenle.amac) if duzenle and duzenle.amac in AMACLAR else 0)
        diller = ["en", "tr"] + [k for k in DIL_ADLARI if k not in ("en", "tr")]
        dil = c3.selectbox("Dil", diller, format_func=dil_etiketi,
                           index=diller.index(duzenle.dil) if duzenle and duzenle.dil in diller else 0)
        v = varsayilan_sablon(amac, dil)
        konu = st.text_input("Konu", value=duzenle.konu if duzenle else "", placeholder=v["konu"])
        govde = st.text_area("Mesaj", value=duzenle.govde if duzenle else "", height=280, placeholder=v["govde"])
        paylas = st.checkbox("Ekiple paylaş (herkes Toplu mail'de görür)", value=bool(duzenle and duzenle.ortak))
        if st.form_submit_button("Değişiklikleri kaydet" if duzenle else "Şablonu oluştur", type="primary"):
            with oturum() as s:
                sb, hata = sablon_kayit.kaydet(s, u.id, ad, amac, dil, konu or v["konu"], govde, paylas,
                                               duzenle.id if duzenle else None, ortak.yonetici_mi())
            if hata:
                st.error(hata)
            else:
                ortak.flash("Şablon kaydedildi.")
                st.rerun()
    if not duzenle:
        st.caption("Bir şablonu düzenlemek için tablodan tek bir şablon seçin.")


def sayfa():
    st.title("✍️ Mail Şablonları")
    ortak.flash_goster()
    t1, t2 = st.tabs(["Kayıtlı şablonlarım", "Dil paketleri (otomatik metinler)"])
    with t1:
        _kayitli()
    with t2:
        _dil_paketleri()


def _dil_paketleri():
    yonetici = ortak.yonetici_mi()
    st.caption("Her dilin kendi şablonu var: konu, hitap kalıpları, metinler, otomatik takip metinleri, tarih/sayı biçimi. "
               f"{len(DIL_PAKETLERI)} dil "
               "hazır; diğerleri ilk ihtiyaçta yapay zekayla çevrilir. Kullanılabilir alanlar: **{firma} {hitap} {kisi} "
               "{son_tarih} {son_urun} {urun_grubu}**." + ("" if yonetici else " Şablonları sadece yönetici değiştirebilir."))
    with oturum() as s:
        depo = PaketDeposu.yukle(s)
        ai_var = bool(ai_ayarlari(s)["anahtar"])
    kod = st.selectbox("Dil", list(DIL_ADLARI), format_func=lambda k: f"{dil_etiketi(k)} — {depo.durum(k)}", key="sablon_dil")
    paket = depo.al(kod)
    if paket is None:
        st.info(f"{dil_etiketi(kod)} için henüz şablon yok. Bu dildeki müşteriye kampanya hazırlanırken otomatik çevrilir"
                + (" ya da şimdi çevirebilirsiniz." if yonetici else "."))
        if yonetici:
            st.button("🤖 Türkçe şablondan çevir", on_click=_cevir_cb, args=(kod,), disabled=not ai_var)
            if not ai_var:
                st.caption("Yönetim > Ayarlar'dan yapay zeka anahtarını girin.")
        return
    if dil_rtl(kod):
        st.caption("↔️ Sağdan sola yazılan dil; mailler otomatik sağa hizalı gider.")

    def alan(a):
        key = _w(kod, a)
        if key not in st.session_state:
            st.session_state[key] = paket.get(a, "")
        if a in COK_SATIRLI:
            st.text_area(PAKET_ALANLARI[a], key=key, height=YUKSEKLIK.get(a, 100), disabled=not yonetici)
        else:
            st.text_input(PAKET_ALANLARI[a], key=key, disabled=not yonetici)

    with st.container(border=True):
        alan("konu")
        with st.expander("👤 Hitap kalıpları (kişi bilgisine göre otomatik seçilir)"):
            st.caption("Sırayla denenir: cinsiyetli → ad soyad → sadece ad → firma → genel. İçindeki bilgi bilinmiyorsa atlanır.")
            for a in SELAM_ALANLARI:
                alan(a)
        for a in ["giris_urunlu", "giris_urunsuz", "ana_metin", "kapanis"]:
            alan(a)
        with st.expander("🔁 Otomatik takip metinleri"):
            st.caption("Yanıt gelmezse giden kısa hatırlatma. Hitap ve kapanış/imza otomatik eklenir; konu 'Re: ilk konu' olur.")
            alan("takip_1")
            alan("takip_2")
        with st.expander("📪 Ret / çıkış metni"):
            alan("ret_metni")
            alan("cikis_kelimesi")
        with st.expander("🔤 Tarih, sayı, ürün adları, imza unvanı"):
            for a in BICIM_ALANLARI:
                alan(a)
    if yonetici:
        b1, b2, b3 = st.columns(3)
        b1.button("💾 Kaydet", type="primary", on_click=_kaydet_cb, args=(kod,))
        b2.button("↩️ Varsayılana dön", on_click=_varsayilan_cb, args=(kod,), disabled=kod not in depo.db)
        if kod != "tr":
            b3.button("🤖 Türkçeden yeniden çevir", on_click=_cevir_cb, args=(kod,), disabled=not ai_var,
                      help="Türkçe şablonu değiştirdiyseniz bu dili de ona göre günceller.")
