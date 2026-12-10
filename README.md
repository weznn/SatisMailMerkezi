# 📨 Satış Mail Merkezi

Satış ekibi için çok kullanıcılı **kampanya gönderimi + otomatik takip + geri dönüş takibi** uygulaması.
v4 tek dosyalık kampanya programının ve geri dönüş takibinin birleşmiş, ekip için yeniden yazılmış hâli.

## Neler var

| | |
|---|---|
| 👤 **Kullanıcılar ve yetki** | Yönetici / Satış rolleri. Satışçı sadece **kendi** müşterisini, kampanyasını, yanıtını görür. Yönetici tüm ekibi ya da tek kişiyi seçip görür. |
| 🔒 **Güvenli giriş** | Şifreler geri döndürülemez özetle saklanır. 5 hatalı denemede 15 dk kilit. İlk girişte şifre değiştirme zorunlu. Sayfa yenilenince oturum düşmez (12 saat). |
| 👥 **Ortak müşteri havuzu** | Excel/CSV'den içe aktarma. Bir e-posta **tek satışçıda** olabilir; iki kişi aynı müşteriye mail atamaz. |
| 🌍 **Çok dilli mail** | 14 hazır dil + diğer tüm diller yapay zekayla. Dil; Excel'deki dil/ülke kolonundan veya e-posta uzantısından bulunur. |
| 📤 **Kampanya** | Hedef seçimi (dil, durum, etiket, "son X günde mail atılmamış"), önizleme, kendine test maili, hemen başlat / zamanla, duraklat, iptal. |
| 🕘 **Akıllı zamanlama** | Alıcının **kendi saat diliminde** mesai saatinde gider (Berlin'e Berlin saatiyle). Hafta sonu gönderilmez (Arap ülkelerinde Cuma-Cumartesi). Günlük limit satışçı başına, CC/BCC dahil. |
| 🔁 **Otomatik takip** | Yanıt gelmezse X gün sonra kısa hatırlatma, aynı yazışma zincirinde ("Re:"). Yanıt, çıkma talebi veya bounce gelince takip kendiliğinden durur. |
| 📬 **Gelen kutusu** | Yanıt / otomatik yanıt / bounce / "listeden çıkar" talebini 13 dilde tanır. Çıkmak isteyen ve kalıcı bounce otomatik kara listeye girer. Yanıtı "Fırsat" işaretleme, not alma. |
| 📊 **Raporlar** | Satışçıya, dile, kampanyaya göre yanıt oranı; takip mailinden sonra gelen yanıtlar; Excel çıktısı. |
| 🛒 **Siparişler** | ERP'den (Logo, Netsis, Mikro…) sipariş/fatura listesi Excel ile aktarılır, mükerrer olmaz. Her müşterinin **alım döngüsü** (siparişler arası ortanca gün) ve **beklenen sonraki sipariş tarihi** hesaplanır; yaklaşan/geciken/uykudaki müşteriler listelenir. |
| 📞 **Görüşmeler** | Telefon, ziyaret, toplantı, WhatsApp, fuar görüşmeleri müşteri kartına işlenir; "sonraki adım" tarihi verilirse hatırlatma açılır. |
| 📅 **Hatırlatmalar** | Elle eklenen işler + otomatik açılanlar: müşteri yanıt verdi, fırsat takibi (3 gün), sipariş zamanı yaklaştı/geçti, görüşme sonrası takip. Ertele / tamamla. Her sabah satışçının kendi kutusuna "bugünkü işleriniz" maili. |
| 🗂️ **Müşteri kartı** | Tek ekranda müşterinin tüm geçmişi: giden mailler, yanıtlar, görüşmeler, siparişler, açık işler, alım döngüsü. |
| 🎯 **Sonuç hunisi** | Kampanya → ulaşan → yanıt → fırsat → sipariş → ciro. Mailden sonraki 60 gün içinde gelen sipariş kampanyaya yazılır. |
| 📥 **ERP verisi** | Yönetim → ERP verisi: "Ürün Sipariş Raporu" (Excel) yüklenir; müşteriler, siparişler, ürün adetleri ve hangi temsilcinin müşterisi olduğu aktarılır. Temsilciler uygulama kullanıcılarıyla eşleştirilir (yoksa kullanıcı açılır). Tekrar yüklemek güvenli. İleride ERP veritabanından doğrudan çekmek için `core/erp.py` hazır. |
| ⏱️ **Gönderim hızı** | Her kampanyada "mailler arası bekleme (sn)" ayarlanır; sonradan da değiştirilebilir. |
| ☑️ **Toplu seçim** | Tablolarda "Tümünü seç / Seçimi kaldır" ve seçilenlere toplu işlem. |
| 🎯 **Müşteri Takibi** | **📨 Mail attıklarım**: her müşterinin sonucu (yanıt verdi / yanıt yok / fırsat / ulaşmadı / çıktı). Takip mailleri bittiği hâlde yanıt yoksa otomatik "📞 telefonla arayın" hatırlatması açılır. Siparişler girildikçe iki liste daha: **🔁 Düzenli alanlar** (son 3 yılda 3+ sipariş, alım aralığına göre "gecikti / yaklaşıyor") ve **😴 1 yıldır almayanlar** (son alım 11 ay – 3 yıl önce). Seç → *Mail hazırla* (kendi dilinde, sorumlunun hesabından), *Görüşüldü*, *Hatırlat*, Excel. Yapılacaklar ve analiz (aylık sipariş, yıllara göre müşteri, ürün karşılaştırması, sorumluya göre) aynı sayfada. |
| 📂 **Veri kaynakları** | Uygulama sadece **eklediğiniz müşteriler ve mail attıklarınız** üzerinden çalışır. İstenirse ERP'den alınan Excel'ler `veri/kaynak/` klasöründen yüklenebilir (Yönetim → Veri kaynakları; otomatik yükleme varsayılan kapalı). Aynı yerden Excel'le gelen veriler tek tuşla kaldırılır (mail atılmış müşteriler korunur). |
| 📥 **Yapay IMAP (IMAP yok)** | Yanıtlar IMAP ile değil, **Outlook gelen kutusu taranarak** okunur: *Hesabım → Yanıt okuma* → **Outlook masaüstü** (varsayılan; gelen kutusu + alt klasörler + önemsiz e-posta) ya da **Outlook web** (bir kez tarayıcıda giriş). Arka plan servisi 15 dakikada bir tarar. Uygulama sadece o kişinin kendi posta kutusunu okur; Outlook'ta açık değilse taramaz (başkasının kutusu okunmaz). Yanıtlar gönderilen adresin **alan adıyla** da eşleşir. |
| 🌐 **Türkçe / English panel** | Giriş ekranında ve sol menüde dil seçimi; tercih kullanıcıya kaydedilir. Sadece arayüz çevrilir — müşteriye giden mailler müşterinin kendi dilinde kalır. |
| 📜 **İşlem kaydı** | Kim ne zaman giriş yaptı, kampanya başlattı, şablon değiştirdi, kara listeye ekledi… |

## Kurulum

### A) Şirketteki bir Windows bilgisayar / sunucu (en kolay)
1. [Python 3.11+](https://www.python.org/downloads/) kurun ("Add to PATH" işaretli olsun).
2. Bu klasörü örn. `C:\SatisMail` içine koyun.
3. `baslat_windows.bat` dosyasına çift tıklayın. İlk seferde kurulum yapar; iki pencere açılır:
   arayüz ve **arka plan servisi** (bu pencere açık kalmalı).
4. Tarayıcı kendiliğinden açılır (`http://localhost:8765`; bu port doluysa sıradaki boş port) → ilk açılışta **yönetici hesabını** oluşturun.
5. Ekip aynı ağdan `http://BILGISAYAR-ADI:8765` ile girer (siyah pencerede yazar).

> Bilgisayar her açıldığında otomatik başlasın istiyorsanız `baslat_windows.bat` dosyasının kısayolunu
> `shell:startup` klasörüne koyun.

### A2) Mac
1. [Python 3.10+](https://www.python.org/downloads/) kurun (Anaconda/Homebrew da olur).
2. Klasörü istediğiniz yere koyun ve `baslat_mac.command` dosyasına çift tıklayın.
   İlk seferde kurulum yapar (birkaç dakika), arka plan servisini başlatır ve tarayıcıyı açar.
   macOS "geliştirici doğrulanamadı" derse dosyaya sağ tık → **Aç**.
3. Pencereyi kapatınca uygulama ve arka plan servisi birlikte kapanır.

> Outlook **masaüstü** ile gönderme/okuma sadece Windows'ta çalışır; Mac'te Microsoft 365 veya Outlook web kullanın.

### B) Linux sunucu / bulut (Docker)
```bash
export APP_ANAHTAR=$(python3 -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())")
docker compose up -d
```
`veri/` klasörü kalıcıdır (veritabanı, ekler, logo). İnternete açacaksanız önüne HTTPS'li bir ters vekil
(Nginx/Caddy) koyun.

### C) Elle
```bash
pip install -r requirements.txt
streamlit run app.py --server.port 8765   # arayüz
python worker.py            # arka plan servisi (ayrı pencerede, sürekli açık)
```

## İlk ayarlar (yönetici)
0. **Şirket adı**: `.streamlit/secrets.toml` içinde `FIRMA_ADI = "Şirketinizin Adı"` (veya aynı adlı ortam değişkeni).
   Başlıkta ve toplu mail şablonlarındaki `{sirket}` alanında kullanılır. Ürün kodlarınız farklı biçimdeyse `URUN_KODU_DESENI` ile ayarlayın.
1. **Yönetim → Ayarlar**
   - **Microsoft 365**: IT'den Azure'da bir uygulama kaydı isteyin → *Mail.Send* ve *Mail.Read* (Application)
     izinleri + admin onayı. Tenant ID, Client ID, Client Secret (**Value**) girilir. Bu tek seferliktir;
     satışçılar sadece kendi e-posta adresini yazar, şifre girmez.
   - **Yapay zeka**: Claude veya Gemini anahtarı (firmaya özel cümle + hazır olmayan dillerin çevirisi).
   - İmza logosu, satışçı başı azami günlük limit.
2. **Yönetim → Kullanıcılar**: satışçıları ekleyin. Ekranda çıkan geçici şifreyi kişiye iletin.
3. **Şablonlar**: Türkçe ve diğer dil şablonlarını kontrol edin (sadece yönetici değiştirebilir).

## Satışçının akışı
1. **Hesabım** → e-posta adresi + imza → *Kaydet ve test et* (🟢 görene kadar).
2. **Müşteriler** → Excel'i içe aktar.
3. **Kampanyalar** → *Yeni kampanya* → hedef + ayarlar → *Taslakları oluştur* → önizle, kendine test gönder → *Başlat*.
4. **Gelen Kutusu** → yanıtları gör, fırsat işaretle. **Pano** her sabah için özet.

## Önemli notlar
- **Arka plan servisi (`worker.py`) çalışmazsa** mailler otomatik gitmez, takip mailleri oluşmaz, gelen kutusu
  otomatik taranmaz. Pano bunu uyarır; o zaman *Kampanyalar → Şimdi gönder* ve *Gelen Kutusu → Tara* ile elle yapılabilir.
- `veri/.anahtar` (veya `APP_ANAHTAR`) kaybolursa kayıtlı mail şifreleri/API anahtarları çözülemez — yeniden girilir.
  **Yönetim → Yedek** ile veritabanını düzenli indirin; `veri/` klasörünü de yedekleyin.
- Streamlit Community Cloud gibi **dosyası kalıcı olmayan** ortamlara kurmayın (veritabanı silinir) — ya da `DB_URL`
  ile harici PostgreSQL kullanın.

## Klasör yapısı
```
app.py            giriş, yetki, menü
worker.py         arka plan servisi (gönderim, otomatik takip, gelen kutusu taraması)
core/             iş mantığı (arayüzden bağımsız)
  db.py           veritabanı modelleri
  servis.py       içe aktarma, taslak, kuyruk, takip, tarama
  crm.py          siparişler, alım döngüsü, görüşmeler, hatırlatmalar, günlük özet, sonuç hunisi
  mailer.py       mail içeriği, MIME, SMTP / Microsoft Graph
  gelen.py        gelen mail sınıflandırma (13 dil)
  dil.py          dil paketleri, dil tespiti, saat dilimleri
  kisi.py         hitap, firma adı, ürün/tarih metni
  ai.py           yapay zeka (cümle + çeviri)
  guvenlik.py     şifre özeti, şifreleme
ui/               sayfalar
```
