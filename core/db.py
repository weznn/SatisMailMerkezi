"""Veritabanı modelleri. Varsayılan SQLite (veri/satis.db); DB_URL ile PostgreSQL'e geçilebilir.
Tüm zamanlar UTC (saat dilimsiz) saklanır, ekranda Türkiye saatine çevrilir."""
import json
from datetime import datetime, timezone
from functools import lru_cache
from typing import Optional

from sqlalchemy import (Boolean, DateTime, ForeignKey, Integer, String, Text, create_engine, event,
                        func, select)
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, relationship

from .config import DB_URL


def simdi():
    return datetime.now(timezone.utc).replace(tzinfo=None)


class Base(DeclarativeBase):
    pass


class Kullanici(Base):
    __tablename__ = "kullanici"
    id: Mapped[int] = mapped_column(primary_key=True)
    kullanici_adi: Mapped[str] = mapped_column(String(80), unique=True, index=True)
    ad_soyad: Mapped[str] = mapped_column(String(120), default="")
    eposta: Mapped[str] = mapped_column(String(200), default="")
    sifre_ozeti: Mapped[str] = mapped_column(String(300))
    rol: Mapped[str] = mapped_column(String(20), default="satis")          # yonetici | satis
    aktif: Mapped[bool] = mapped_column(Boolean, default=True)
    sifre_degismeli: Mapped[bool] = mapped_column(Boolean, default=False)
    hatali_giris: Mapped[int] = mapped_column(Integer, default=0)
    kilit_bitis: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    son_giris: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    panel_dili: Mapped[str] = mapped_column(String(5), default="tr")       # arayüz dili: tr | en
    saat_dilimi: Mapped[str] = mapped_column(String(40), default="Europe/Istanbul")   # çalışanın bölgesi
    erp_adi: Mapped[str] = mapped_column(String(120), default="")         # ERP raporundaki "Kullanıcı" adı (ör. EROL AYTAR)
    gunluk_ozet: Mapped[bool] = mapped_column(Boolean, default=True)       # her sabah yapılacaklar maili
    son_ozet: Mapped[str] = mapped_column(String(10), default="")          # aynı gün iki kez gitmesin
    olusturma: Mapped[datetime] = mapped_column(DateTime, default=simdi)

    hesap: Mapped["MailHesabi"] = relationship(back_populates="kullanici", uselist=False, cascade="all, delete-orphan")

    @property
    def yonetici(self):
        return self.rol == "yonetici"


class MailHesabi(Base):
    """Her satışçının kendi gönderen hesabı + imzası."""
    __tablename__ = "mail_hesabi"
    id: Mapped[int] = mapped_column(primary_key=True)
    kullanici_id: Mapped[int] = mapped_column(ForeignKey("kullanici.id"), unique=True)
    saglayici: Mapped[str] = mapped_column(String(20), default="graph")   # graph | smtp
    eposta: Mapped[str] = mapped_column(String(200), default="")
    gorunen_ad: Mapped[str] = mapped_column(String(120), default="")
    smtp_host: Mapped[str] = mapped_column(String(200), default="")
    smtp_port: Mapped[int] = mapped_column(Integer, default=587)
    imap_host: Mapped[str] = mapped_column(String(200), default="")
    imap_port: Mapped[int] = mapped_column(Integer, default=993)
    sifre_sifreli: Mapped[str] = mapped_column(Text, default="")
    gunluk_limit: Mapped[int] = mapped_column(Integer, default=300)
    imza_ad: Mapped[str] = mapped_column(String(120), default="")
    imza_unvan: Mapped[str] = mapped_column(String(120), default="")
    imza_unvan_yabanci: Mapped[str] = mapped_column(String(120), default="")
    imza_telefon: Mapped[str] = mapped_column(String(60), default="")
    imza_web: Mapped[str] = mapped_column(String(200), default="gokerplast.com.tr")
    okuma_yontemi: Mapped[str] = mapped_column(String(20), default="")      # "" (gönderimle aynı) | outlook | web
    okuma_hata: Mapped[str] = mapped_column(Text, default="")         # son Outlook okuma hatası
    web_posta_url: Mapped[str] = mapped_column(String(300), default="https://outlook.office.com/mail/")
    gonderim_ok: Mapped[bool] = mapped_column(Boolean, default=False)
    takip_ok: Mapped[bool] = mapped_column(Boolean, default=False)
    test_mesaji: Mapped[str] = mapped_column(Text, default="")
    son_test: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    son_tarama: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)

    kullanici: Mapped[Kullanici] = relationship(back_populates="hesap")


class Musteri(Base):
    __tablename__ = "musteri"
    id: Mapped[int] = mapped_column(primary_key=True)
    sahip_id: Mapped[int] = mapped_column(ForeignKey("kullanici.id"), index=True)
    eposta: Mapped[Optional[str]] = mapped_column(String(200), unique=True, index=True, nullable=True)
    # ↑ aynı e-posta iki satışçıda olamaz. ERP'den gelen müşterinin e-postası henüz yoksa boş (NULL) kalır.
    firma_ham: Mapped[str] = mapped_column(String(300), default="")
    firma: Mapped[str] = mapped_column(String(200), default="")
    kisi: Mapped[str] = mapped_column(String(160), default="")
    ulke: Mapped[str] = mapped_column(String(80), default="")
    sehir: Mapped[str] = mapped_column(String(80), default="")
    dil: Mapped[str] = mapped_column(String(10), default="tr")
    dil_kaynak: Mapped[str] = mapped_column(String(40), default="")
    web: Mapped[str] = mapped_column(String(300), default="")
    cc: Mapped[str] = mapped_column(Text, default="")                 # ; ile ayrılmış
    son_siparis: Mapped[str] = mapped_column(String(10), default="")  # ISO tarih
    son_urunler: Mapped[str] = mapped_column(Text, default="[]")      # [["GP413", 1000], ...]
    etiket: Mapped[str] = mapped_column(String(200), default="")
    kaynak_sirket: Mapped[str] = mapped_column(String(60), default="")    # GOKERPLAST TURKEY / EUROPE / UK / DRN ...
    cari_kodu: Mapped[str] = mapped_column(String(40), default="", index=True)   # ERP cari hesap kodu
    kategori: Mapped[str] = mapped_column(String(40), default="")         # CARİ HESAP / ADAY CARİ HESAP ...
    ek_epostalar: Mapped[str] = mapped_column(Text, default="")           # firmanın bilinen diğer adresleri (; ile)
    odeme_tipi: Mapped[str] = mapped_column(String(60), default="")
    musteri_tipi: Mapped[str] = mapped_column(String(30), default="")
    durum: Mapped[str] = mapped_column(String(30), default="aktif")   # aktif | yanit_verdi | firsat | cikti | gecersiz
    notlar: Mapped[str] = mapped_column(Text, default="")
    olusturma: Mapped[datetime] = mapped_column(DateTime, default=simdi)
    son_temas: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    telefon: Mapped[str] = mapped_column(String(60), default="")
    adres: Mapped[str] = mapped_column(Text, default="")
    bolge: Mapped[str] = mapped_column(String(160), default="")
    sektor: Mapped[str] = mapped_column(Text, default="")                 # faaliyet / hizmetler (kişiselleştirme)
    kaynak_liste: Mapped[str] = mapped_column(String(200), default="")    # hangi Excel listesinden geldi
    takip_durum: Mapped[str] = mapped_column(String(40), default="")      # Takip tablosundaki durum (boş = otomatik)
    sonraki_aksiyon: Mapped[str] = mapped_column(Text, default="")
    aksiyon_tarihi: Mapped[str] = mapped_column(String(10), default="")   # ISO tarih
    takip_gizli: Mapped[bool] = mapped_column(Boolean, default=False)     # Takip tablosundan kaldırıldı

    sahip: Mapped[Kullanici] = relationship()

    @property
    def urunler(self):
        try:
            return [tuple(x) for x in json.loads(self.son_urunler or "[]")]
        except Exception:
            return []


class Kampanya(Base):
    __tablename__ = "kampanya"
    id: Mapped[int] = mapped_column(primary_key=True)
    sahip_id: Mapped[int] = mapped_column(ForeignKey("kullanici.id"), index=True)
    ad: Mapped[str] = mapped_column(String(200))
    durum: Mapped[str] = mapped_column(String(20), default="taslak")   # taslak | aktif | duraklatildi | tamamlandi | iptal
    ai_cumlesi: Mapped[bool] = mapped_column(Boolean, default=True)
    takip_aktif: Mapped[bool] = mapped_column(Boolean, default=True)
    takip_gun: Mapped[int] = mapped_column(Integer, default=5)
    takip_sayisi: Mapped[int] = mapped_column(Integer, default=2)
    saat_baslangic: Mapped[int] = mapped_column(Integer, default=9)
    saat_bitis: Mapped[int] = mapped_column(Integer, default=17)
    hafta_ici: Mapped[bool] = mapped_column(Boolean, default=True)
    alici_saatine_gore: Mapped[bool] = mapped_column(Boolean, default=True)
    bekleme_saniye: Mapped[int] = mapped_column(Integer, default=0)         # 0 = genel ayar
    amac: Mapped[str] = mapped_column(String(10), default="")               # yeni | geri | gorsel | "" (genel)
    gorseller: Mapped[str] = mapped_column(Text, default="")               # {"yollar": [...], "link": "https://..."}
    okundu_bilgisi: Mapped[bool] = mapped_column(Boolean, default=True)     # okundu bilgisi (read receipt) istensin
    ozel_sablon: Mapped[str] = mapped_column(Text, default="")              # {"en": {"konu","govde"}, "tr": {...}}
    cc: Mapped[str] = mapped_column(Text, default="")
    bcc: Mapped[str] = mapped_column(Text, default="")
    ekler: Mapped[str] = mapped_column(Text, default="{}")             # {"genel": [yol], "de": [yol]}
    baslangic: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    olusturma: Mapped[datetime] = mapped_column(DateTime, default=simdi)

    sahip: Mapped[Kullanici] = relationship()
    mesajlar: Mapped[list["Mesaj"]] = relationship(back_populates="kampanya", cascade="all, delete-orphan")


class Mesaj(Base):
    __tablename__ = "mesaj"
    id: Mapped[int] = mapped_column(primary_key=True)
    kampanya_id: Mapped[int] = mapped_column(ForeignKey("kampanya.id"), index=True)
    musteri_id: Mapped[int] = mapped_column(ForeignKey("musteri.id"), index=True)
    sahip_id: Mapped[int] = mapped_column(ForeignKey("kullanici.id"), index=True)
    adim: Mapped[int] = mapped_column(Integer, default=0)           # 0 = ilk mail, 1.. = otomatik takip
    ref_kodu: Mapped[str] = mapped_column(String(12), default="", index=True)   # görünmez takip kodu (Message-ID içinde)
    okundu: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)  # alıcı okundu bilgisi gönderdiyse
    dil: Mapped[str] = mapped_column(String(10), default="tr")
    alici: Mapped[str] = mapped_column(String(200))
    cc: Mapped[str] = mapped_column(Text, default="")
    bcc: Mapped[str] = mapped_column(Text, default="")
    konu: Mapped[str] = mapped_column(String(500), default="")
    paragraflar: Mapped[str] = mapped_column(Text, default="[]")
    ai_cumlesi: Mapped[str] = mapped_column(Text, default="")
    durum: Mapped[str] = mapped_column(String(20), default="taslak", index=True)
    # taslak | kuyrukta | gonderiliyor | gonderildi | basarisiz | iptal
    planlanan: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True, index=True)
    gonderilme: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True, index=True)
    message_id: Mapped[str] = mapped_column(String(300), default="", index=True)
    ust_message_id: Mapped[str] = mapped_column(String(300), default="")   # takip mailleri ilk maile "yanıt" olarak gider
    hata: Mapped[str] = mapped_column(Text, default="")
    olusturma: Mapped[datetime] = mapped_column(DateTime, default=simdi)

    kampanya: Mapped[Kampanya] = relationship(back_populates="mesajlar")
    musteri: Mapped[Musteri] = relationship()

    @property
    def paragraf_listesi(self):
        try:
            return json.loads(self.paragraflar or "[]")
        except Exception:
            return []


class Yanit(Base):
    __tablename__ = "yanit"
    id: Mapped[int] = mapped_column(primary_key=True)
    sahip_id: Mapped[int] = mapped_column(ForeignKey("kullanici.id"), index=True)
    musteri_id: Mapped[Optional[int]] = mapped_column(ForeignKey("musteri.id"), nullable=True, index=True)
    mesaj_id: Mapped[Optional[int]] = mapped_column(ForeignKey("mesaj.id"), nullable=True)
    gelen_id: Mapped[str] = mapped_column(String(300), unique=True)
    kimden: Mapped[str] = mapped_column(String(200), default="")
    tur: Mapped[str] = mapped_column(String(30))     # yanit | otomatik_yanit | geri_dondu | cikmak_istiyor
    konu: Mapped[str] = mapped_column(String(500), default="")
    ozet: Mapped[str] = mapped_column(Text, default="")
    eslesme: Mapped[str] = mapped_column(String(40), default="")
    durum: Mapped[str] = mapped_column(String(20), default="yeni")   # yeni | okundu | firsat | kapandi
    notlar: Mapped[str] = mapped_column(Text, default="")
    alinma: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    tarama: Mapped[datetime] = mapped_column(DateTime, default=simdi)

    musteri: Mapped[Optional[Musteri]] = relationship()


class KaraListe(Base):
    __tablename__ = "kara_liste"
    id: Mapped[int] = mapped_column(primary_key=True)
    eposta: Mapped[str] = mapped_column(String(200), unique=True, index=True)
    sebep: Mapped[str] = mapped_column(String(200), default="")
    ekleyen_id: Mapped[Optional[int]] = mapped_column(ForeignKey("kullanici.id"), nullable=True)
    tarih: Mapped[datetime] = mapped_column(DateTime, default=simdi)


class KayitliSablon(Base):
    """Kullanıcının kaydettiği hazır mail metinleri (Toplu mail'de seçilir). ortak=True ise tüm ekip görür."""
    __tablename__ = "kayitli_sablon"
    id: Mapped[int] = mapped_column(primary_key=True)
    sahip_id: Mapped[int] = mapped_column(ForeignKey("kullanici.id"), index=True)
    ad: Mapped[str] = mapped_column(String(150))
    amac: Mapped[str] = mapped_column(String(10), default="yeni")
    dil: Mapped[str] = mapped_column(String(10), default="en")
    konu: Mapped[str] = mapped_column(String(500), default="")
    govde: Mapped[str] = mapped_column(Text, default="")
    ortak: Mapped[bool] = mapped_column(Boolean, default=False)
    olusturma: Mapped[datetime] = mapped_column(DateTime, default=simdi)
    guncelleme: Mapped[datetime] = mapped_column(DateTime, default=simdi)


class DilSablonu(Base):
    """Hazır dil paketlerinin üzerine yazılan alanlar (yönetici düzeltmesi veya yapay zeka çevirisi)."""
    __tablename__ = "dil_sablonu"
    kod: Mapped[str] = mapped_column(String(10), primary_key=True)
    alanlar: Mapped[str] = mapped_column(Text, default="{}")
    kaynak: Mapped[str] = mapped_column(String(20), default="ozel")    # ozel | ai
    guncelleyen_id: Mapped[Optional[int]] = mapped_column(ForeignKey("kullanici.id"), nullable=True)
    guncelleme: Mapped[datetime] = mapped_column(DateTime, default=simdi)


class Ayar(Base):
    __tablename__ = "ayar"
    anahtar: Mapped[str] = mapped_column(String(80), primary_key=True)
    deger: Mapped[str] = mapped_column(Text, default="")


class IslemKaydi(Base):
    __tablename__ = "islem_kaydi"
    id: Mapped[int] = mapped_column(primary_key=True)
    kullanici_id: Mapped[Optional[int]] = mapped_column(ForeignKey("kullanici.id"), nullable=True, index=True)
    islem: Mapped[str] = mapped_column(String(60))
    detay: Mapped[str] = mapped_column(Text, default="")
    zaman: Mapped[datetime] = mapped_column(DateTime, default=simdi, index=True)

    kullanici: Mapped[Optional[Kullanici]] = relationship()


class Siparis(Base):
    """Müşterinin geçmiş/yeni siparişleri (ERP'den Excel ile ya da elle). Yeniden sipariş tahmini buradan yapılır."""
    __tablename__ = "siparis"
    id: Mapped[int] = mapped_column(primary_key=True)
    musteri_id: Mapped[int] = mapped_column(ForeignKey("musteri.id"), index=True)
    sahip_id: Mapped[int] = mapped_column(ForeignKey("kullanici.id"), index=True)
    tarih: Mapped[str] = mapped_column(String(10), index=True)            # ISO tarih
    belge_no: Mapped[str] = mapped_column(String(80), default="")         # aynı sipariş iki kez aktarılmasın
    tutar: Mapped[float] = mapped_column(default=0.0)
    para_birimi: Mapped[str] = mapped_column(String(8), default="TRY")
    urunler: Mapped[str] = mapped_column(Text, default="[]")              # [["GP413", 1000], ...]
    urun_metni: Mapped[str] = mapped_column(Text, default="")             # ham açıklama
    kaynak: Mapped[str] = mapped_column(String(20), default="elle")       # excel | erp | elle
    temsilci: Mapped[str] = mapped_column(String(120), default="")        # ERP'deki satış temsilcisi
    durum: Mapped[str] = mapped_column(String(30), default="")            # SEVK EDİLDİ / ONAYLANDI ...
    sirket: Mapped[str] = mapped_column(String(60), default="")
    teslimat: Mapped[str] = mapped_column(String(80), default="")
    kampanya_id: Mapped[Optional[int]] = mapped_column(ForeignKey("kampanya.id"), nullable=True)   # mailden mi geldi?
    notlar: Mapped[str] = mapped_column(Text, default="")
    olusturma: Mapped[datetime] = mapped_column(DateTime, default=simdi)

    musteri: Mapped[Musteri] = relationship()


class Gorusme(Base):
    """Müşteri görüşmesi / aktivite kaydı (telefon, ziyaret, toplantı, WhatsApp, fuar...)."""
    __tablename__ = "gorusme"
    id: Mapped[int] = mapped_column(primary_key=True)
    musteri_id: Mapped[int] = mapped_column(ForeignKey("musteri.id"), index=True)
    sahip_id: Mapped[int] = mapped_column(ForeignKey("kullanici.id"), index=True)
    tarih: Mapped[datetime] = mapped_column(DateTime, default=simdi, index=True)
    tur: Mapped[str] = mapped_column(String(20), default="telefon")
    konu: Mapped[str] = mapped_column(String(300), default="")
    notlar: Mapped[str] = mapped_column(Text, default="")
    sonuc: Mapped[str] = mapped_column(String(30), default="notr")
    olusturma: Mapped[datetime] = mapped_column(DateTime, default=simdi)

    musteri: Mapped[Musteri] = relationship()


class Hatirlatma(Base):
    """Yapılacak iş. Elle eklenir ya da sistem otomatik açar (yanıt geldi, sipariş zamanı yaklaştı, görüşme takibi...)."""
    __tablename__ = "hatirlatma"
    id: Mapped[int] = mapped_column(primary_key=True)
    sahip_id: Mapped[int] = mapped_column(ForeignKey("kullanici.id"), index=True)
    musteri_id: Mapped[Optional[int]] = mapped_column(ForeignKey("musteri.id"), nullable=True, index=True)
    baslik: Mapped[str] = mapped_column(String(300))
    aciklama: Mapped[str] = mapped_column(Text, default="")
    vade: Mapped[str] = mapped_column(String(10), index=True)            # ISO tarih
    durum: Mapped[str] = mapped_column(String(12), default="acik", index=True)   # acik | tamam | iptal
    oncelik: Mapped[str] = mapped_column(String(10), default="normal")   # yuksek | normal | dusuk
    kaynak: Mapped[str] = mapped_column(String(30), default="elle")
    anahtar: Mapped[Optional[str]] = mapped_column(String(120), unique=True, nullable=True)   # otomatik olanlar tekrar açılmasın
    tamamlanma: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    olusturma: Mapped[datetime] = mapped_column(DateTime, default=simdi)

    musteri: Mapped[Optional[Musteri]] = relationship()


def _eposta_null_yap(m):
    """Eski veritabanında musteri.eposta NOT NULL ise tabloyu (veri korunarak) yeniden kurar."""
    from sqlalchemy import inspect, text
    ins = inspect(m)
    if not ins.has_table("musteri"):
        return
    kolon = next((k for k in ins.get_columns("musteri") if k["name"] == "eposta"), None)
    if not kolon or kolon.get("nullable", True):
        return
    if m.dialect.name != "sqlite":
        with m.begin() as c:
            c.execute(text("ALTER TABLE musteri ALTER COLUMN eposta DROP NOT NULL"))
        return
    mevcut = [k["name"] for k in ins.get_columns("musteri")]
    with m.connect() as c:
        c.exec_driver_sql("PRAGMA foreign_keys=OFF")
        c.exec_driver_sql("PRAGMA legacy_alter_table=ON")      # diğer tabloların musteri referansları değişmesin
        c.exec_driver_sql("BEGIN")
        c.exec_driver_sql("ALTER TABLE musteri RENAME TO musteri_eski")
        for idx in ins.get_indexes("musteri"):
            c.exec_driver_sql(f'DROP INDEX IF EXISTS "{idx["name"]}"')
        Musteri.__table__.create(c)
        kolonlar = ", ".join(k for k in mevcut if k in Musteri.__table__.c)
        c.exec_driver_sql(f"INSERT INTO musteri ({kolonlar}) SELECT {kolonlar} FROM musteri_eski")
        c.exec_driver_sql("DROP TABLE musteri_eski")
        c.exec_driver_sql("COMMIT")
        c.exec_driver_sql("PRAGMA legacy_alter_table=OFF")
        c.exec_driver_sql("PRAGMA foreign_keys=ON")


def _eksik_kolonlari_ekle(m):
    """Eski sürümle oluşturulmuş veritabanına yeni kolonları ekler (veri kaybı olmadan)."""
    from sqlalchemy import inspect, text
    ins = inspect(m)
    with m.begin() as c:
        for tablo in Base.metadata.sorted_tables:
            if not ins.has_table(tablo.name):
                continue
            mevcut = {k["name"] for k in ins.get_columns(tablo.name)}
            for kolon in tablo.columns:
                if kolon.name in mevcut:
                    continue
                tip = kolon.type.compile(m.dialect)
                varsayilan = ""
                if kolon.default is not None and not callable(kolon.default.arg):
                    v = kolon.default.arg
                    varsayilan = f" DEFAULT {int(v) if isinstance(v, bool) else repr(v) if isinstance(v, str) else v}"
                c.execute(text(f'ALTER TABLE {tablo.name} ADD COLUMN {kolon.name} {tip}{varsayilan}'))


@lru_cache(maxsize=1)
def motor():
    sqlite = DB_URL.startswith("sqlite")
    m = create_engine(DB_URL, connect_args={"check_same_thread": False, "timeout": 30} if sqlite else {},
                      pool_pre_ping=True)
    if sqlite:
        @event.listens_for(m, "connect")
        def _pragma(conn, _):
            c = conn.cursor()
            c.execute("PRAGMA journal_mode=WAL")      # arayüz ve arka plan servisi aynı anda yazabilsin
            c.execute("PRAGMA busy_timeout=30000")
            c.execute("PRAGMA foreign_keys=ON")
            c.close()
    Base.metadata.create_all(m)
    _eksik_kolonlari_ekle(m)
    _eposta_null_yap(m)
    return m


def oturum() -> Session:
    return Session(motor(), expire_on_commit=False)


# ---- Küçük yardımcılar
def ayar_oku(s: Session, anahtar, varsayilan=""):
    a = s.get(Ayar, anahtar)
    return a.deger if a and a.deger != "" else varsayilan


def ayar_yaz(s: Session, anahtar, deger):
    a = s.get(Ayar, anahtar)
    if a:
        a.deger = str(deger)
    else:
        s.add(Ayar(anahtar=anahtar, deger=str(deger)))


def kaydet_islem(s: Session, kullanici_id, islem, detay=""):
    s.add(IslemKaydi(kullanici_id=kullanici_id, islem=islem, detay=str(detay)[:2000]))


def kara_listede_mi(s: Session, eposta):
    return s.scalar(select(func.count()).select_from(KaraListe).where(KaraListe.eposta == eposta.lower().strip())) > 0


def kara_listeye_ekle(s: Session, eposta, sebep, ekleyen_id=None):
    eposta = eposta.lower().strip()
    if not eposta or kara_listede_mi(s, eposta):
        return False
    s.add(KaraListe(eposta=eposta, sebep=sebep, ekleyen_id=ekleyen_id))
    s.flush()
    return True
