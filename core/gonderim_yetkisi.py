"""Gönderim yetkisi — aynı veritabanını iki uygulama kullanırken mailleri SADECE BİRİ göndersin.

Eski sürüm (SatisMailMerkezi) ile yeni sürüm (raporlar + Fırsat Radarı) aynı veri/satis.db dosyasını kullanır;
müşteriler, kampanyalar, gönderilenler ve yanıtlar iki uygulamada da aynı anda görünür. Mail gönderimi ise tek
yerden yapılmalıdır, yoksa otomatik takip ve günlük özet mailleri iki kez gidebilir.

Veritabanındaki 'gonderim_yetkisi' ayarı:
    boş     → eski davranış: her uygulama gönderebilir
    "yeni"  → sadece UYGULAMA_SURUMU=yeni ortamıyla çalışan uygulama (yeni sürüm) gönderir

Yeni sürümün arka plan servisi açılışta yetkiyi alır. Geri vermek için: GONDERIMI_ESKI_UYGULAMAYA_VER.bat
"""
import os

from .db import ayar_oku, ayar_yaz

ANAHTAR = "gonderim_yetkisi"


def bu_surum() -> str:
    return (os.environ.get("UYGULAMA_SURUMU") or "eski").strip().lower()


def engel(s) -> str:
    """Bu uygulama mail gönderemiyorsa açıklaması; gönderebiliyorsa boş metin."""
    if os.environ.get("TEST_MODU") == "1":        # test modunda zaten gerçek gönderim yok (.eml yazılır)
        return ""
    yetkili = (ayar_oku(s, ANAHTAR, "") or "").strip().lower()
    if not yetkili or yetkili == bu_surum():
        return ""
    return ("Mail gönderimi yeni sürüme devredildi (Satış Mail Merkezi – yeni sürüm, raporlar + Fırsat Radarı). "
            "Bu uygulama mail göndermez; kuyruktaki mailleri yeni sürümün arka plan servisi gönderir. "
            "Verileriniz iki uygulamada ortaktır.")


def yetkiyi_al(s, surum: str | None = None):
    ayar_yaz(s, ANAHTAR, surum or bu_surum())
    s.commit()


def yetkiyi_birak(s):
    """Herkes gönderebilir (eski davranış)."""
    ayar_yaz(s, ANAHTAR, "")
    s.commit()


if __name__ == "__main__":        # python -m core.gonderim_yetkisi [durum | birak | al]
    import sys

    from .db import oturum
    komut = (sys.argv[1:] or ["durum"])[0]
    with oturum() as _s:
        if komut == "birak":
            yetkiyi_birak(_s)
            print("Mail gönderim yetkisi bırakıldı: artık her uygulama gönderebilir (eski davranış).")
        elif komut == "al":
            yetkiyi_al(_s, "yeni")
            print("Mail gönderim yetkisi yeni sürümde.")
        print("Şu anki ayar:", ayar_oku(_s, ANAHTAR, "") or "(boş — her uygulama gönderebilir)")
