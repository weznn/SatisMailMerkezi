"""Toplu mail için ek hazır metinler — Türkçe ve İngilizce dışındaki diller.

Varsayılan olarak boştur: Türkçe/İngilizce dışındaki bir dil gerektiğinde metin, yapay zeka anahtarı
tanımlıysa İngilizce şablondan o dile çevrilir; anahtar yoksa İngilizce şablon kullanılır.

Kendi hazır çevirilerinizi eklemek isterseniz yapı şöyledir ("yeni" = yeni müşteri, "geri" = eski müşteriyi geri kazanma):
    EK_SABLONLAR = {"yeni": {"de": {"konu": "...{firma}...", "govde": "..."}}, "geri": {...}}
{firma}, {sirket}, {son_urun}, {son_tarih} alanları dolar; [ ] içindeki cümle bilgi yoksa çıkarılır.
Hitap ve imza otomatik eklenir.
"""

EK_SABLONLAR = {
    "yeni": {},
    "geri": {},
}
