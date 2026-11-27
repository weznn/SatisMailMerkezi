"""Kayıtlı mail şablonları: oluştur / güncelle / sil / listele."""
from sqlalchemy import or_, select

from .db import KayitliSablon, kaydet_islem, simdi


def listele(s, kullanici_id, amac=None, dil=None):
    q = select(KayitliSablon).where(or_(KayitliSablon.sahip_id == kullanici_id, KayitliSablon.ortak == True))  # noqa: E712
    if amac:
        q = q.where(KayitliSablon.amac == amac)
    if dil:
        q = q.where(KayitliSablon.dil == dil)
    return s.scalars(q.order_by(KayitliSablon.ad)).all()


def kaydet(s, kullanici_id, ad, amac, dil, konu, govde, ortak=False, sablon_id=None, yonetici=False):
    """Yeni şablon ya da (sablon_id verilirse) güncelleme. Döner: (şablon, hata)"""
    if not (ad or "").strip():
        return None, "Şablona bir ad verin."
    if not (govde or "").strip():
        return None, "Mesaj metni boş olamaz."
    if sablon_id:
        sb = s.get(KayitliSablon, sablon_id)
        if not sb or (sb.sahip_id != kullanici_id and not yonetici):
            return None, "Bu şablonu sadece oluşturan kişi değiştirebilir."
    else:
        sb = KayitliSablon(sahip_id=kullanici_id)
        s.add(sb)
    sb.ad, sb.amac, sb.dil, sb.konu, sb.govde, sb.ortak = ad.strip(), amac, dil, konu.strip(), govde, bool(ortak)
    sb.guncelleme = simdi()
    kaydet_islem(s, kullanici_id, "sablon_kaydet" if not sablon_id else "sablon_guncelle", ad)
    s.commit()
    return sb, ""


def sil(s, kullanici_id, idler, yonetici=False):
    n = 0
    for sb in s.scalars(select(KayitliSablon).where(KayitliSablon.id.in_(list(idler)))):
        if yonetici or sb.sahip_id == kullanici_id:
            s.delete(sb)
            n += 1
    if n:
        kaydet_islem(s, kullanici_id, "sablon_sil", f"{n} şablon")
        s.commit()
    return n
