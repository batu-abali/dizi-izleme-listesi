# Dizi İzleme Listesi / Series Watchlist

🇹🇷 [Türkçe](#türkçe) · 🇬🇧 [English](#english)

---

## Türkçe

Dizi ve filmlerini takip etmek için Windows masaüstü uygulaması. PySide6 ile yazıldı, tek dosyadan çalışır.

### Özellikler
- Ayarlar'dan seçilebilen 25 tema (Cyberpunk, Noir, Kozmos, Synthwave, Kâğıt Defter ve daha fazlası); her tema renkle birlikte düğmeleri, köşe şekillerini ve arka planı da değiştirir
- Dizi ve film afişlerini otomatik bulur (TVmaze, AniList, IMDb, iTunes)
- Bölüm ilerlemesi, "+" ile sonraki bölüme geçme
- Anında arama (Ctrl+F) ve çeşitli sıralama seçenekleri (alfabetik, yıl, puan, ilerleme vb.)
- Panodan içe aktarma: "Dizi Adı 2.Sezon 1.Bölüm" biçimindeki listeni yapıştır
- Ayarlanabilir otomatik güncelleme aralığı ve F5 ile hepsini yenileme
- Kendi temanı oluşturabilirsin

### Kurulum
1. [Python 3.10+](https://www.python.org/downloads/) kur (kurulumda "Add Python to PATH" kutusunu işaretle)
2. Komut satırında: `pip install PySide6`
3. `Dizi_Izleme_Listesi.pyw` dosyasına çift tıkla

### Veriler
Listen ve ayarların kendi bilgisayarında `%APPDATA%\DiziIzlemeListesi` klasöründe tutulur. Hiçbir veri dışarı gönderilmez; uygulama yalnızca afiş ve bölüm bilgisi için aşağıdaki servislere istek atar.


### Notlar
Dizi ve film bilgileri TVmaze, AniList, IMDb ve iTunes'tan alınır. Netflix ve diğer markalar sahiplerine aittir; bu proje onlarla bağlantılı değildir.

### Lisans
MIT

---

## English

A Windows desktop app to track the series and films you watch. Built with PySide6, runs from a single file.

### Features
- 25 selectable themes (Cyberpunk, Noir, Cosmos, Synthwave, Paper Notebook and more); each theme changes colors, buttons, corner shapes and background
- Finds series and film posters automatically (TVmaze, AniList, IMDb, iTunes)
- Episode progress tracking, "+" jumps to the next episode
- Instant search (Ctrl+F) and several sort options (alphabetical, year, rating, progress, etc.)
- Import from clipboard: paste your list in the "Show Name S2 E1" style
- Configurable auto-update interval and F5 to refresh everything
- Create your own custom theme

### Installation
1. Install [Python 3.10+](https://www.python.org/downloads/) (tick "Add Python to PATH" during setup)
2. In a terminal: `pip install PySide6`
3. Double-click `Dizi_Izleme_Listesi.pyw`

### Data
Your list and settings are stored locally in `%APPDATA%\DiziIzlemeListesi`. Nothing is sent anywhere; the app only queries the services below for posters and episode info.

### Notes
Show and film data comes from TVmaze, AniList, IMDb and iTunes. Netflix and other brands belong to their owners; this project is not affiliated with them.

### License
MIT
