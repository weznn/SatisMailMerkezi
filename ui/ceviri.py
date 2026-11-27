"""🌐 Panel dili (Türkçe / English).

Kod içindeki Türkçe metinler değiştirilmeden, ekrana basılırken çevrilir: Streamlit'in yazı ve widget fonksiyonları
sarmalanır, metin `panel_en.json` sözlüğünden İngilizceye çevrilir. Sözlükte birebir yoksa içindeki bilinen
parçalar çevrilir (ör. "📨 Mail hazırla (12)" → "📨 Prepare mail (12)"). Müşteri adları, mail içerikleri gibi
veriler çevrilmez: tablolarda sadece başlıklar ve durum gibi kısa sabit değerler çevrilir.
Seçim kutularında dönen değer değişmez (sadece görünen yazı çevrilir), bu yüzden iş mantığı etkilenmez.
"""
import functools
import json
import os
import re

import pandas as pd
import streamlit as st
from streamlit.delta_generator import DeltaGenerator

DILLER = {"tr": "🇹🇷 Türkçe", "en": "🇬🇧 English"}


def _sozluk_yukle():
    yol = os.path.join(os.path.dirname(os.path.abspath(__file__)), "panel_en.json")
    with open(yol, encoding="utf-8") as f:
        ham = json.load(f)
    # Farklı Türkçe metinler aynı İngilizceye düşerse (Tümü/Hepsi → All) widget kimlikleri çakışmasın:
    # görünmez bir boşlukla ayrıştır.
    try:                                                     # dil adları: "🇩🇪 Almanca" → "🇩🇪 German"
        from core.dil import DIL_ADLARI
        for _, (tr_ad, en_ad, _y, bayrak, _r) in DIL_ADLARI.items():
            ham.setdefault(f"{bayrak} {tr_ad}", f"{bayrak} {en_ad}")
            ham.setdefault(tr_ad, en_ad)
    except Exception:
        pass
    goruldu, sozluk = {}, {}
    for tr, en in ham.items():
        n = goruldu.get(en, 0)
        goruldu[en] = n + 1
        sozluk[tr] = en + "​" * n
    return sozluk


SOZLUK = _sozluk_yukle()


def _desen(k):
    on = r"(?<!\w)" if re.match(r"\w", k[0]) else ""
    son = r"(?!\w)" if re.match(r"\w", k[-1]) else ""
    return on + re.escape(k) + son


# Metin içinde parça olarak sadece "tek kelime olmayan" ifadeler aranır (" müşteri, ", "📨 Mail hazırla (").
# Tek kelimeler (ör. "Etiket") sadece birebir çevrilir — firma adının içindeki kelime bozulmasın.
_PARCALAR = sorted((k for k in SOZLUK if len(k.strip()) >= 3 and re.search(r"\W", k)), key=len, reverse=True)
_RE = re.compile("|".join(_desen(k) for k in _PARCALAR))
# Önek olarak kullanılabilecekler: 2+ kelimelik ya da emojili ifadeler + bilinen sabit tek kelimeler
_ONEKLER = sorted((k for k in SOZLUK if len(k.strip()) >= 4 and k == k.strip() and re.search(r"\W", k)),
                  key=len, reverse=True)
_TEK_KELIME = sorted((k for k in SOZLUK if len(k) >= 4 and re.fullmatch(r"\w+", k)), key=len, reverse=True)
_HTML_ATLA = ("<div dir=", "<style", "<script", "<html")


def dil():
    try:
        return st.session_state.get("panel_dili", "tr")
    except Exception:
        return "tr"


@functools.lru_cache(maxsize=50000)
def _cevir(m):
    if m in SOZLUK:
        return SOZLUK[m]
    s = m.strip()
    if s and s in SOZLUK:
        return m.replace(s, SOZLUK[s])
    if any(h in m for h in _HTML_ATLA):
        return m
    return _RE.sub(lambda x: SOZLUK[x.group(0)], m)


def T(m):
    """Panel İngilizceyse metni çevirir; değilse aynen döner."""
    if not isinstance(m, str) or not m or dil() != "en":
        return m
    return _cevir(m)


def _tam(m):
    """Sadece birebir eşleşme (tablo hücreleri için — müşteri verisine dokunma)."""
    if isinstance(m, str) and m in SOZLUK:
        return SOZLUK[m]
    return m


# ------------------------------------------------------------------
# Sarmalayıcılar
# ------------------------------------------------------------------
_METIN_KW = ("label", "help", "placeholder", "body", "text")
_ILK_ARG_METIN = ["title", "header", "subheader", "markdown", "caption", "info", "success", "warning", "error", "toast",
                  "expander", "popover", "button", "download_button", "form_submit_button", "link_button", "checkbox",
                  "toggle", "text_input", "text_area", "number_input", "date_input", "time_input", "slider",
                  "file_uploader", "metric", "color_picker", "spinner", "status", "camera_input"]
_SECIMLI = ["selectbox", "radio", "multiselect", "segmented_control", "pills", "select_slider"]


def _metinleri_cevir(args, kwargs):
    if args and isinstance(args[0], str):
        args = (T(args[0]),) + tuple(args[1:])
    for k in _METIN_KW:
        if isinstance(kwargs.get(k), str):
            kwargs[k] = T(kwargs[k])
    return args, kwargs


def _sar_metin(asil):
    @functools.wraps(asil)
    def sarili(self, *args, **kwargs):
        if dil() == "en":
            args, kwargs = _metinleri_cevir(args, kwargs)
            if asil.__name__ == "metric":
                if len(args) > 1 and isinstance(args[1], str):
                    args = (args[0], T(args[1])) + tuple(args[2:])
                if isinstance(kwargs.get("value"), str):
                    kwargs["value"] = T(kwargs["value"])
        return asil(self, *args, **kwargs)
    return sarili


@functools.lru_cache(maxsize=50000)
def _parca(p, tek_kelime=False):
    """Tek parça: birebir, yoksa en uzun sözlük önekini çevir ("Sipariş 621-50" → "Order 621-50",
    "🔴 Gecikti (12)" → "🔴 Overdue (12)"). Firma adı gibi verilere dokunmaz (önek tam kelime olmalı)."""
    if p in SOZLUK:
        return SOZLUK[p]
    en_iyi = None
    for k in (_ONEKLER + _TEK_KELIME if tek_kelime else _ONEKLER):
        if len(k) < len(p) and p.startswith(k) and not p[len(k)].isalnum():
            en_iyi = k
            break
    return SOZLUK[en_iyi] + p[len(en_iyi):] if en_iyi else p


def Tp(m, tek_kelime=False):
    """Veri içerebilecek kısa yazılar (seçenekler, olay başlıkları): " — " / " · " ile bölünür, her parça
    birebir ya da önekiyle çevrilir."""
    if not isinstance(m, str) or not m or dil() != "en":
        return m
    return "".join(_parca(p, tek_kelime) if i % 2 == 0 else p for i, p in enumerate(re.split(r"( — | · )", m)))


def _secenek_yazisi(ff, x):
    s = str(ff(x)) if ff else str(x)
    return Tp(s) if dil() == "en" else s


def _sar_secim(asil):
    @functools.wraps(asil)
    def sarili(self, *args, **kwargs):
        if dil() == "en":
            args, kwargs = _metinleri_cevir(args, kwargs)
            kwargs["format_func"] = functools.partial(_secenek_yazisi, kwargs.get("format_func"))
        return asil(self, *args, **kwargs)
    return sarili


def _sar_tabs(asil):
    @functools.wraps(asil)
    def sarili(self, tabs, *args, **kwargs):
        if dil() == "en":
            tabs = [T(t) for t in tabs]
        return asil(self, tabs, *args, **kwargs)
    return sarili


def _sar_progress(asil):
    @functools.wraps(asil)
    def sarili(self, value, text=None, *args, **kwargs):
        return asil(self, value, T(text) if dil() == "en" else text, *args, **kwargs)
    return sarili


def _sar_write(asil):
    @functools.wraps(asil)
    def sarili(self, *args, **kwargs):
        if dil() == "en":
            args = tuple(T(a) if isinstance(a, str) else a for a in args)
        return asil(self, *args, **kwargs)
    return sarili


def _kategorik(seri):
    """Durum / tür gibi az sayıda sabit değeri olan metin kolonu mu?"""
    if seri.dtype != object:
        return False
    try:
        degerler = seri.dropna().unique()
    except TypeError:
        return False
    return 0 < len(degerler) <= 40 and any(isinstance(v, str) and v in SOZLUK for v in degerler)


def _tablo_hazirla(data, kwargs, editor=False):
    """Başlıkları column_config etiketiyle, kısa sabit hücre değerlerini birebir çevirir. Döner: (veri, geri_harita)"""
    if not isinstance(data, pd.DataFrame):
        return data, {}
    config = dict(kwargs.get("column_config") or {})
    for kol in data.columns:
        if not isinstance(kol, str):
            continue
        mevcut = config.get(kol, "yok")
        if mevcut is None:
            continue                                            # gizli kolon
        if mevcut == "yok":
            config[kol] = {"label": T(kol)}
        elif isinstance(mevcut, str):
            config[kol] = T(mevcut)
        elif isinstance(mevcut, dict):
            yeni = dict(mevcut)
            yeni["label"] = T(yeni.get("label") or kol)
            if isinstance(yeni.get("help"), str):
                yeni["help"] = T(yeni["help"])
            config[kol] = yeni
    kwargs["column_config"] = config
    kapali = kwargs.get("disabled")
    if not editor or kapali is True:
        duzenlenebilir = set()
    elif kapali:
        duzenlenebilir = set(data.columns) - set(kapali)
    else:
        duzenlenebilir = set(data.columns)
    geri, kopya = {}, None
    for kol in data.columns:
        tc = (config.get(kol) or {}).get("type_config") if isinstance(config.get(kol), dict) else None
        if tc and tc.get("type") == "selectbox" and tc.get("options"):
            # Seçim kolonu (düzenlenebilir olsa da): seçenekleri ve değerleri çevir, kaydederken geri çevir
            harita = {v: _tam(v) for v in tc["options"] if isinstance(v, str)}
            yeni = dict(config[kol])
            yeni["type_config"] = dict(tc, options=[harita.get(v, v) for v in tc["options"]])
            config[kol] = yeni
            kopya = data.copy() if kopya is None else kopya
            kopya[kol] = data[kol].map(lambda v, h=harita: h.get(v, v) if isinstance(v, str) else v)
            geri[kol] = {e: t for t, e in harita.items()}
            continue
        if kol in duzenlenebilir:
            continue
        if _kategorik(data[kol]):
            kopya = data.copy() if kopya is None else kopya
            harita = {v: _tam(v) for v in data[kol].dropna().unique() if isinstance(v, str)}
            kopya[kol] = data[kol].map(lambda v, h=harita: h.get(v, v) if isinstance(v, str) else v)
            geri[kol] = {e: t for t, e in harita.items()}
    return (kopya if kopya is not None else data), geri


def _sar_dataframe(asil):
    @functools.wraps(asil)
    def sarili(self, data=None, *args, **kwargs):
        if dil() == "en":
            data, _ = _tablo_hazirla(data, kwargs)
        return asil(self, data, *args, **kwargs)
    return sarili


def _sar_editor(asil):
    @functools.wraps(asil)
    def sarili(self, data, *args, **kwargs):
        if dil() != "en":
            return asil(self, data, *args, **kwargs)
        data, geri = _tablo_hazirla(data, kwargs, editor=True)
        sonuc = asil(self, data, *args, **kwargs)
        if geri and isinstance(sonuc, pd.DataFrame):
            sonuc = sonuc.copy()
            for kol, h in geri.items():
                if kol in sonuc:
                    sonuc[kol] = sonuc[kol].map(lambda v, h=h: h.get(v, v) if isinstance(v, str) else v)
        return sonuc
    return sarili


def _sar_grafik(asil):
    @functools.wraps(asil)
    def sarili(self, data=None, *args, **kwargs):
        if dil() == "en" and isinstance(data, pd.DataFrame):
            data = data.rename(columns=lambda c: T(c) if isinstance(c, str) else c)
            if isinstance(data.index.name, str):
                data.index.name = T(data.index.name)
        return asil(self, data, *args, **kwargs)
    return sarili


def kur():
    """Streamlit fonksiyonlarını bir kez sarmalar (süreç başına)."""
    if getattr(DeltaGenerator, "_panel_ceviri_kurulu", False):
        return
    for ad, sarici in ([(a, _sar_metin) for a in _ILK_ARG_METIN] + [(a, _sar_secim) for a in _SECIMLI] +
                       [("tabs", _sar_tabs), ("progress", _sar_progress), ("write", _sar_write),
                        ("dataframe", _sar_dataframe), ("data_editor", _sar_editor),
                        ("bar_chart", _sar_grafik), ("line_chart", _sar_grafik), ("area_chart", _sar_grafik)]):
        asil = getattr(DeltaGenerator, ad, None)
        if asil is None:
            continue
        setattr(DeltaGenerator, ad, sarici(asil))
        ana = getattr(st, "_main", None)
        if ana is not None and hasattr(st, ad):
            setattr(st, ad, getattr(ana, ad))               # st.button gibi modül kısayollarını da yenile
    DeltaGenerator._panel_ceviri_kurulu = True


def secici(yer=None, kullanici_id=None):
    """Dil seçimi. kullanici_id verilirse tercih kaydedilir."""
    yer = yer or st
    mevcut = dil()
    secim = yer.segmented_control("🌐", list(DILLER), default=mevcut, format_func=DILLER.get, key="_panel_dili_secici",
                                  label_visibility="collapsed")
    if secim and secim != mevcut:
        st.session_state.panel_dili = secim
        if kullanici_id:
            from core.db import Kullanici, oturum
            with oturum() as s:
                k = s.get(Kullanici, kullanici_id)
                if k:
                    k.panel_dili = secim
                    s.commit()
        st.rerun()
