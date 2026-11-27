"""Kalıcı silme işlemleri (her tablodan). Bağlı kayıtlar önce temizlenir ki veritabanı bütünlüğü bozulmasın."""
from sqlalchemy import delete, select, update

from .db import (DilSablonu, Gorusme, Hatirlatma, IslemKaydi, Kampanya, KaraListe, Kullanici, MailHesabi, Mesaj,
                 Musteri, Siparis, Yanit, kaydet_islem)


def _yetkili(nesneler, kullanici_id, yonetici):
    return [n.id for n in nesneler if yonetici or n.sahip_id == kullanici_id]


def kampanyalari_sil(s, idler, kullanici_id, yonetici=False):
    izinli = _yetkili(s.scalars(select(Kampanya).where(Kampanya.id.in_(list(idler)))), kullanici_id, yonetici)
    if not izinli:
        return 0
    mesaj_idler = select(Mesaj.id).where(Mesaj.kampanya_id.in_(izinli))
    s.execute(update(Yanit).where(Yanit.mesaj_id.in_(mesaj_idler)).values(mesaj_id=None))
    s.execute(update(Siparis).where(Siparis.kampanya_id.in_(izinli)).values(kampanya_id=None))
    s.execute(delete(Mesaj).where(Mesaj.kampanya_id.in_(izinli)))
    s.execute(delete(Kampanya).where(Kampanya.id.in_(izinli)))
    kaydet_islem(s, kullanici_id, "kampanya_sil", f"{len(izinli)} kampanya")
    s.commit()
    return len(izinli)


def siparisleri_sil(s, idler, kullanici_id, yonetici=False):
    izinli = _yetkili(s.scalars(select(Siparis).where(Siparis.id.in_(list(idler)))), kullanici_id, yonetici)
    if izinli:
        s.execute(delete(Siparis).where(Siparis.id.in_(izinli)))
        kaydet_islem(s, kullanici_id, "siparis_sil", f"{len(izinli)} sipariş")
        s.commit()
    return len(izinli)


def hatirlatmalari_sil(s, idler, kullanici_id, yonetici=False):
    hepsi = s.scalars(select(Hatirlatma).where(Hatirlatma.id.in_(list(idler)))).all()
    izinli = _yetkili(hepsi, kullanici_id, yonetici)
    for h in hepsi:                                  # Takip tablosundaki aksiyonu da temizle
        if h.id in izinli and h.anahtar and h.anahtar.startswith("aksiyon:") and h.musteri_id:
            m = s.get(Musteri, h.musteri_id)
            if m:
                m.aksiyon_tarihi, m.sonraki_aksiyon = "", ""
    if izinli:
        s.execute(delete(Hatirlatma).where(Hatirlatma.id.in_(izinli)))
        kaydet_islem(s, kullanici_id, "hatirlatma_sil", f"{len(izinli)} hatırlatma")
        s.commit()
    return len(izinli)


def takipten_kaldir(s, idler, kullanici_id, yonetici=False):
    """Firma silinmez; sadece Takip tablosundan çıkar (durum/aksiyon temizlenir). Yeni kampanyada geri gelir."""
    izinli = _yetkili(s.scalars(select(Musteri).where(Musteri.id.in_(list(idler)))), kullanici_id, yonetici)
    if not izinli:
        return 0
    s.execute(update(Musteri).where(Musteri.id.in_(izinli)).values(takip_gizli=True, takip_durum="",
                                                                    sonraki_aksiyon="", aksiyon_tarihi=""))
    s.execute(delete(Hatirlatma).where(Hatirlatma.anahtar.in_([f"aksiyon:{i}" for i in izinli])))
    kaydet_islem(s, kullanici_id, "takipten_kaldir", f"{len(izinli)} firma")
    s.commit()
    return len(izinli)


def kullanici_sil(s, silinecek_id, devralan_id, yapan_id):
    """Kullanıcıyı siler; müşterileri, kampanyaları ve tüm kayıtları devralan kullanıcıya geçer."""
    if silinecek_id in (devralan_id, yapan_id):
        raise ValueError("Kendinizi silemezsiniz / devralan aynı kişi olamaz.")
    k = s.get(Kullanici, silinecek_id)
    if not k:
        return False
    for tablo in (Musteri, Kampanya, Mesaj, Yanit, Siparis, Gorusme, Hatirlatma):
        s.execute(update(tablo).where(tablo.sahip_id == silinecek_id).values(sahip_id=devralan_id))
    s.execute(delete(MailHesabi).where(MailHesabi.kullanici_id == silinecek_id))
    s.execute(update(IslemKaydi).where(IslemKaydi.kullanici_id == silinecek_id).values(kullanici_id=None))
    s.execute(update(KaraListe).where(KaraListe.ekleyen_id == silinecek_id).values(ekleyen_id=None))
    s.execute(update(DilSablonu).where(DilSablonu.guncelleyen_id == silinecek_id).values(guncelleyen_id=None))
    ad = k.kullanici_adi
    s.delete(k)
    kaydet_islem(s, yapan_id, "kullanici_sil", f"{ad} → kayıtları {devralan_id}")
    s.commit()
    return True


def islem_kaydini_temizle(s, yapan_id, gun=0):
    """gun=0: hepsi; aksi halde X günden eski kayıtlar."""
    from datetime import timedelta
    from .db import simdi
    q = delete(IslemKaydi)
    if gun:
        q = q.where(IslemKaydi.zaman < simdi() - timedelta(days=gun))
    n = s.execute(q).rowcount
    kaydet_islem(s, yapan_id, "islem_kaydi_temizle", f"{n} kayıt")
    s.commit()
    return n
