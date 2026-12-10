"""Ayarlar: önce ortam değişkeni, sonra .streamlit/secrets.toml, sonra varsayılan.
Hem web arayüzü hem arka plan servisi (worker.py) aynı ayarları okur."""
import os
try:
    import tomllib            # Python 3.11+
except ImportError:          # eski Python (ör. Anaconda 3.9/3.10)
    tomllib = None
from functools import lru_cache

PROJE_KLASORU = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


@lru_cache(maxsize=1)
def _secrets():
    yol = os.path.join(PROJE_KLASORU, ".streamlit", "secrets.toml")
    if tomllib is None:
        return {}
    try:
        with open(yol, "rb") as f:
            return tomllib.load(f)
    except Exception:
        return {}


def ayar(anahtar, varsayilan=""):
    return os.environ.get(anahtar) or _secrets().get(anahtar) or varsayilan


VERI_KLASORU = ayar("VERI_KLASORU", os.path.join(PROJE_KLASORU, "veri"))
os.makedirs(VERI_KLASORU, exist_ok=True)
EK_KLASORU = os.path.join(VERI_KLASORU, "ekler")
os.makedirs(EK_KLASORU, exist_ok=True)

DB_URL = ayar("DB_URL", "sqlite:///" + os.path.join(VERI_KLASORU, "satis.db"))
ZAMAN_DILIMI = ayar("ZAMAN_DILIMI", "Europe/Istanbul")
FIRMA_ADI = ayar("FIRMA_ADI", "")          # kendi şirketinizin adı (başlıkta ve şablonlardaki {sirket} alanında)
URUN_KODU_DESENI = ayar("URUN_KODU_DESENI", r"[A-ZÇĞİÖŞÜ]{1,5}[-\s]?\d{2,}[A-Z0-9]*")   # sipariş metnindeki ürün kodu (ör. AB413, XYZ-1200)


# Çalışan bölgeleri (profil): ekranlardaki saatler ve zamanlamalar bu saate göre
BOLGELER = {"Europe/Istanbul": "Türkiye (İstanbul)", "Europe/London": "İngiltere (Londra)",
            "Europe/Berlin": "Almanya (Berlin)", "Europe/Amsterdam": "Hollanda", "Europe/Paris": "Fransa",
            "Asia/Dubai": "BAE (Dubai)", "America/New_York": "ABD (New York)"}
