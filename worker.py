"""Arka plan servisi: tarayıcı kapalıyken de çalışır.
- Her dakika: zamanı gelen mailleri gönderir (alıcının mesai saatine ve günlük limite uyarak)
- Her 10 dakikada: yanıt gelmeyenlere otomatik takip mailini kuyruğa koyar
- Gelen kutusu taraması OTOMATİK YAPILMAZ: sadece kullanıcı 'Taramayı başlat' derse (Outlook'u yormamak için)
- Her 10 dakikada: otomatik hatırlatmaları açar (yanıt geldi, fırsat takibi, sipariş zamanı yaklaştı)
- Her sabah (varsayılan 08:00 sonrası): her satışçıya kendi kutusuna "bugünkü işleriniz" özet maili

Çalıştırma:  python worker.py          (sürekli)
             python worker.py --bir-kez  (bir tur çalışıp çıkar; cron / Görev Zamanlayıcı için)
"""
import argparse
import logging
import os
import signal
import time
from datetime import datetime

from core.db import ayar_oku, ayar_yaz, oturum
from core.crm import gunluk_ozet_gonder, otomatik_hatirlatmalar
from core.kaynak import senkronize_et, tek_seferlik_temizlik
from core.servis import kuyrugu_isle, takipleri_planla
from core import gonderim_yetkisi

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("worker")
DUR = False


def _dur(*_):
    global DUR
    DUR = True
    log.info("Durdurma sinyali alındı, mevcut mail bitince çıkılacak.")


_ENGEL_YAZILDI = False


def tur(sayac):
    global _ENGEL_YAZILDI
    with oturum() as s:
        engel = gonderim_yetkisi.engel(s)
        if engel:                      # gönderim başka uygulamada: bu servis hiçbir şey göndermez / planlamaz
            if not _ENGEL_YAZILDI:
                log.warning("%s Bu servis beklemede.", engel)
                _ENGEL_YAZILDI = True
            return
        _ENGEL_YAZILDI = False
        if sayac % 10 == 0:
            n = takipleri_planla(s)
            if n:
                log.info("Otomatik takip: %s mail kuyruğa eklendi", n)
        r = kuyrugu_isle(s, max_adet=200, durdur=lambda: DUR)
        if r.get("gonderildi") or r.get("basarisiz"):
            log.info("Gönderim: %s", dict(r))
        if sayac % 60 == 0 and ayar_oku(s, "kaynak_otomatik", "0") == "1":
            for m in senkronize_et(s):          # veri/kaynak klasörüne yeni Excel konduysa içeri al
                log.info("Veri kaynağı: %s", m)
        if sayac % 10 == 0:
            n = otomatik_hatirlatmalar(s)
            if n:
                log.info("Otomatik hatırlatma: %s yeni iş açıldı", n)
        n = gunluk_ozet_gonder(s)
        if n:
            log.info("Günlük özet maili: %s kişiye gönderildi", n)
        ayar_yaz(s, "worker_son_calisma", datetime.now().isoformat(timespec="seconds"))
        s.commit()


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--bir-kez", action="store_true")
    a = p.parse_args()
    signal.signal(signal.SIGINT, _dur)
    signal.signal(signal.SIGTERM, _dur)
    if a.bir_kez:
        tur(0)
        return
    log.info("Arka plan servisi başladı (%s sürüm).", gonderim_yetkisi.bu_surum())
    with oturum() as s:
        if gonderim_yetkisi.bu_surum() == "yeni" and os.environ.get("TEST_MODU") != "1":
            gonderim_yetkisi.yetkiyi_al(s, "yeni")
            log.info("Mail gönderim yetkisi bu uygulamada (yeni sürüm).")
        from core.servis import okumayi_kapat_tek_sefer
        okumayi_kapat_tek_sefer(s)
        r = tek_seferlik_temizlik(s)
        if r:
            log.info("Excel'den yüklenen veriler kaldırıldı: %s", dict(r))
    sayac = 0
    while not DUR:
        try:
            tur(sayac)
        except Exception:
            log.exception("Tur hatası")
        sayac += 1
        for _ in range(60):
            if DUR:
                break
            time.sleep(1)


if __name__ == "__main__":
    main()
