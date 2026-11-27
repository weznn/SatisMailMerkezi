"""Şifre özeti (giriş şifreleri) ve şifreleme (mail şifreleri, API anahtarları).

- Kullanıcı şifreleri geri döndürülemez şekilde saklanır (PBKDF2-SHA256, 240.000 tur, kullanıcıya özel tuz).
- Mail şifresi / Client Secret / API anahtarı gibi bilgiler veritabanında Fernet ile şifreli durur.
  Anahtar APP_ANAHTAR ortam değişkeninden / secrets.toml'dan okunur; yoksa veri/.anahtar dosyası oluşturulur.
  Bu dosya kaybolursa kayıtlı şifreler çözülemez (kullanıcılar mail şifresini yeniden girer).
"""
import base64
import hashlib
import hmac
import os
import secrets as _secrets

from cryptography.fernet import Fernet, InvalidToken

from .config import ayar, VERI_KLASORU

TUR = 240_000


def sifre_ozeti(sifre: str) -> str:
    tuz = _secrets.token_bytes(16)
    ozet = hashlib.pbkdf2_hmac("sha256", sifre.encode(), tuz, TUR)
    return f"pbkdf2${TUR}${base64.b64encode(tuz).decode()}${base64.b64encode(ozet).decode()}"


def sifre_dogru_mu(sifre: str, kayitli: str) -> bool:
    try:
        _, tur, tuz, ozet = kayitli.split("$")
        yeni = hashlib.pbkdf2_hmac("sha256", sifre.encode(), base64.b64decode(tuz), int(tur))
        return hmac.compare_digest(yeni, base64.b64decode(ozet))
    except Exception:
        return False


def sifre_kurali(sifre: str):
    """Döner: hata mesajı veya None"""
    if len(sifre) < 8:
        return "Şifre en az 8 karakter olmalı."
    if sifre.isdigit() or sifre.isalpha():
        return "Şifre hem harf hem rakam içermeli."
    return None


def _anahtar():
    deger = ayar("APP_ANAHTAR")
    if deger:
        return deger.encode()
    yol = os.path.join(VERI_KLASORU, ".anahtar")
    if not os.path.exists(yol):
        with open(yol, "wb") as f:
            f.write(Fernet.generate_key())
        try:
            os.chmod(yol, 0o600)
        except Exception:
            pass
    with open(yol, "rb") as f:
        return f.read().strip()


_FERNET = None


def _f():
    global _FERNET
    if _FERNET is None:
        _FERNET = Fernet(_anahtar())
    return _FERNET


def sifrele(metin: str) -> str:
    return _f().encrypt(metin.encode()).decode() if metin else ""


def coz(metin: str) -> str:
    if not metin:
        return ""
    try:
        return _f().decrypt(metin.encode()).decode()
    except (InvalidToken, ValueError):
        return ""


def imzala(metin: str) -> str:
    """Oturum çerezi için HMAC imzası (anahtar: APP_ANAHTAR / veri/.anahtar)."""
    return hmac.new(_anahtar(), metin.encode(), hashlib.sha256).hexdigest()[:32]
