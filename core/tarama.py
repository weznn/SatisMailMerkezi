"""Elle başlatılan, durdurulabilir gelen kutusu taraması.

Sürekli tarama yok: kullanıcı 'Taramayı başlat' der → son 7 günün mailleri bir kez okunur → tarama kendiliğinden biter.
'Durdur' ile okuma süreci anında sonlandırılır (Outlook serbest kalır). Durum uygulama süreci içinde tutulur.
"""
import threading
from datetime import datetime

_DURUM = {}          # kullanici_id → {"durum", "mesaj", "baslangic", "bitis", "proc", "durdur"}
_KILIT = threading.Lock()
GUN = 7


def durum(kullanici_id):
    return dict(_DURUM.get(kullanici_id, {"durum": "bos"}))


def calisiyor_mu(kullanici_id):
    return _DURUM.get(kullanici_id, {}).get("durum") == "calisiyor"


def baslat(kullanici_id, gun=GUN):
    with _KILIT:
        if calisiyor_mu(kullanici_id):
            return False
        _DURUM[kullanici_id] = {"durum": "calisiyor", "mesaj": f"Son {gun} günün mailleri okunuyor...",
                                "baslangic": datetime.now(), "bitis": None, "proc": None, "durdur": False}
    threading.Thread(target=_calis, args=(kullanici_id, gun), daemon=True).start()
    return True


def durdur(kullanici_id):
    d = _DURUM.get(kullanici_id)
    if not d or d["durum"] != "calisiyor":
        return False
    d["durdur"] = True
    p = d.get("proc")
    if p is not None and p.poll() is None:
        try:
            p.kill()
        except Exception:
            pass
    return True


def _calis(kullanici_id, gun):
    from .db import oturum
    from .servis import gelen_kutusunu_tara
    d = _DURUM[kullanici_id]

    def kayit(p):
        d["proc"] = p
        if d["durdur"]:
            p.kill()
    try:
        with oturum() as s:
            n, turler, kara, _ = gelen_kutusunu_tara(s, kullanici_id, gun, kayit=kayit)
        if d["durdur"]:
            d.update(durum="durduruldu", mesaj="Tarama durduruldu.")
        else:
            ozet = ", ".join(f"{k}: {v}" for k, v in turler.items()) or "yeni kayıt yok"
            d.update(durum="bitti", mesaj=f"Tarama tamamlandı: {n} yeni kayıt ({ozet})"
                                          + (f", {kara} adres kara listeye alındı" if kara else "") + ".")
    except Exception as e:
        d.update(durum="durduruldu" if d["durdur"] else "hata",
                 mesaj="Tarama durduruldu." if d["durdur"] else f"Tarama yapılamadı: {e}")
    finally:
        d["proc"], d["bitis"] = None, datetime.now()
