# -*- coding: utf-8 -*-
"""Dizi İzleme Listesi

Temalı arayüz: Ayarlar düğmesinden 25 temadan biri seçilir (Cyberpunk, VHS, Noir, Netflix, Kâğıt Defter, Çizgi Film, Kozmos, Synthwave, 8-bit Arcade, 50'ler Diner, Gotik, Steampunk, Okyanus, Gece Ormanı, Kış, Matrix, Kuzey Işıkları, Vahşi Batı, Game Boy, Mavi Baskı, Windows 95, Windows Vista, Solarpunk, Dizel Çelik, Gün Batımı).
Her tema yalnızca rengi değil; köşe şekillerini, düğmeleri, başlığı, yazı tipini ve arka planı da değiştirir.
- Kartlar bir kez oluşturulur; arama/filtre/taşıma sadece göster-gizle + yeniden dizilimdir (donma yok).
- Afişler arka planda küçük resme çevrilip önbelleğe alınır; arayüz thread'i görsel işlemez.
- Kaydetme gecikmeli ve hafiftir; kapanışta zorunlu (fsync'li) kayıt yapılır.
- Bölüm ilerlemesi bölüm sayısına göre segmentli dolum çizgisiyle gösterilir (TVmaze'den çekilir).
- Filmler için dikey (2:3) afiş; IMDb + iTunes + AniList ile Interstellar gibi her film bulunur.
- Ayarlar > LİSTE SIRALAMASI: alfabetik, yıl, puan, ekleme sırası, ilerleme vb.
- Veri formatı eskisiyle aynıdır (%APPDATA%\\DiziIzlemeListesi\\liste.json).
"""
import sys
import os
import re
import json
import time
import hashlib
import shutil
import functools
import math
import random
import contextlib
import datetime
import difflib
import subprocess
import threading
import traceback
import urllib.error
import urllib.request
import urllib.parse


def _pyside_hazir_mi():
    try:
        import PySide6  # noqa: F401
        return True
    except ImportError:
        pass
    try:
        bayrak = 0x08000000 if os.name == "nt" else 0
        subprocess.check_call(
            [sys.executable, "-m", "pip", "install", "PySide6"],
            creationflags=bayrak, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        import PySide6  # noqa: F401
        return True
    except Exception:
        return False


if not _pyside_hazir_mi():
    try:
        import ctypes
        ctypes.windll.user32.MessageBoxW(
            0, "PySide6 kurulamadı.\nKomut satırında şunu çalıştır:\npip install PySide6",
            "Dizi İzleme Listesi", 0x10)
    except Exception:
        pass
    sys.exit(1)

from PySide6.QtCore import (
    Qt, QTimer, QLocale, QCollator, QObject, Signal, QRunnable, QThreadPool,
    QRectF, QPointF, QByteArray, QVariantAnimation, QEasingCurve, QRect, QSize
)
from PySide6.QtGui import (
    QPainter, QColor, QRadialGradient, QLinearGradient, QPen, QBrush, QPixmap, QImage, QFontMetrics, QFontMetricsF,
    QIcon, QFont, QGuiApplication, QPainterPath, QShortcut, QKeySequence
)
from PySide6.QtWidgets import (
    QApplication, QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QScrollArea, QFrame, QSizePolicy, QLineEdit, QMessageBox, QDialog,
    QFormLayout, QSpinBox, QDialogButtonBox, QGridLayout, QComboBox, QFontComboBox, QSlider, QColorDialog,
    QMenu, QListWidget, QListWidgetItem, QAbstractItemView
)

UYGULAMA_ADI = "Dizi İzleme Listesi"
VERI_KLASORU = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), "DiziIzlemeListesi")
VERI_DOSYASI = os.path.join(VERI_KLASORU, "liste.json")
YEDEK_DOSYASI = VERI_DOSYASI + ".bak"
AFIS_KLASORU = os.path.join(VERI_KLASORU, "afisler")
ESKI_KEEP_AYARI = os.path.join(VERI_KLASORU, "ayar.json")
PENCERE_AYARI = os.path.join(VERI_KLASORU, "pencere.json")
TEMA_AYARI = os.path.join(VERI_KLASORU, "tema.json")
OZEL_TEMALAR = os.path.join(VERI_KLASORU, "ozel_temalar.json")
HATA_LOGU = os.path.join(VERI_KLASORU, "hata.log")
GUNCELLEME_AYARI = os.path.join(VERI_KLASORU, "guncelleme.json")

KAPANIYOR = threading.Event()
KUCUK_GENISLIK, KUCUK_YUKSEKLIK = 480, 270
AFIS_MIN, AFIS_MAX, AFIS_ORAN = 204, 280, 0.44   # yatay kartta afiş genişliği: kart genişliğine göre büyür (yükseklik 16:9)
KART_DIS_BOSLUK = 22                              # kartın sol+sağ iç kenar boşlukları
KART_ARA = 12                                     # afiş ile bilgi sütunu arası
FILM_AFIS_MIN, FILM_AFIS_MAX, FILM_AFIS_ORAN = 150, 190, 0.27   # filmlerde dikey (2:3) afiş
PORTRE_G, PORTRE_Y = 320, 480
META_SURUM = 3                                    # 3: film afişi dikey, yıl/puan bilgisi eklendi


def beklenmeyen_hatayi_yaz(tip, deger, iz):
    """.pyw ile konsol gizliyken oluşan beklenmeyen hataları kaydeder."""
    try:
        os.makedirs(VERI_KLASORU, exist_ok=True)
        with open(HATA_LOGU, "a", encoding="utf-8") as f:
            f.write("\n" + "=" * 72 + "\n")
            f.write(time.strftime("%Y-%m-%d %H:%M:%S") + "\n")
            f.writelines(traceback.format_exception(tip, deger, iz))
    except Exception:
        pass
    try:
        QMessageBox.critical(
            None, "Dizi İzleme Listesi - Hata",
            "Beklenmeyen bir hata oluştu. Ayrıntılar şu dosyaya kaydedildi:\n\n" + HATA_LOGU)
    except Exception:
        pass


sys.excepthook = beklenmeyen_hatayi_yaz

SATIR_DESENI = re.compile(
    r"^\s*(?P<ad>.+?)\s+(?P<s>\d+)\s*\.?\s*Sezon\s+(?P<b>\d+)\s*\.?\s*B[öo]l[üu]m\s*$",
    re.IGNORECASE,
)
# Film satırı:  "Kimetsu no Yaiba Mugen Train Film"  veya  "... Film (İzlendi)"
FILM_DESENI = re.compile(
    r"^\s*(?P<ad>.+?)\s+Film(?:\s*\(?\s*(?P<iz>[İIiı]zlendi)\s*\)?)?\s*$",
    re.IGNORECASE,
)


# --------------------------------------------------------------------- veri

def metni_ayristir(metin):
    sonuc, tanimsiz = [], 0
    for satir in metin.splitlines():
        if not satir.strip():
            continue
        m = SATIR_DESENI.match(satir)
        if m:
            sonuc.append({"ad": m["ad"].strip(), "s": int(m["s"]), "b": int(m["b"]), "bekle": False})
            continue
        f = FILM_DESENI.match(satir)
        if f:
            sonuc.append({"ad": f["ad"].strip(), "s": 1, "b": 1, "bekle": False,
                          "film": True, "izlendi": bool(f["iz"])})
        else:
            tanimsiz += 1
    return sonuc, tanimsiz


def veri_yukle():
    try:
        with open(VERI_DOSYASI, "r", encoding="utf-8") as f:
            ham = json.load(f)
    except Exception:
        return [], False
    gizli = False
    if isinstance(ham, dict):
        gizli = bool(ham.get("bekleyenleri_gizle", False))
        ham = ham.get("liste", [])
    liste = []
    for d in ham if isinstance(ham, list) else []:
        try:
            ad = str(d["ad"]).strip()
            if not ad:
                continue
            kayit = {"ad": ad, "s": max(1, int(d["s"])), "b": max(1, int(d["b"])),
                     "bekle": bool(d.get("bekle", False))}
            if d.get("film"):
                kayit.update({"s": 1, "b": 1, "bekle": False, "film": True,
                              "izlendi": bool(d.get("izlendi", False))})
            liste.append(kayit)
        except Exception:
            continue
    return liste, gizli


def veri_kaydet(liste, gizli, kesin=False):
    """Atomik kayıt. fsync yalnızca kapanışta (kesin=True) yapılır; yedek 10 dakikada bir alınır."""
    gecici = VERI_DOSYASI + ".tmp"
    try:
        os.makedirs(VERI_KLASORU, exist_ok=True)
        with open(gecici, "w", encoding="utf-8") as f:
            json.dump({"liste": liste, "bekleyenleri_gizle": gizli}, f, ensure_ascii=False, indent=2)
            if kesin:
                f.flush()
                os.fsync(f.fileno())
        if os.path.exists(VERI_DOSYASI):
            try:
                if (not os.path.exists(YEDEK_DOSYASI)
                        or time.time() - os.path.getmtime(YEDEK_DOSYASI) > 600):
                    shutil.copy2(VERI_DOSYASI, YEDEK_DOSYASI)
            except Exception:
                pass
        os.replace(gecici, VERI_DOSYASI)
        return True
    except Exception:
        try:
            if os.path.exists(gecici):
                os.remove(gecici)
        except Exception:
            pass
        return False


def eski_keep_ayarini_temizle():
    try:
        if os.path.exists(ESKI_KEEP_AYARI):
            with open(ESKI_KEEP_AYARI, "r", encoding="utf-8") as f:
                icerik = json.load(f)
            if isinstance(icerik, dict) and "master_token" in icerik:
                os.remove(ESKI_KEEP_AYARI)
    except Exception:
        pass


def satir_metni(d):
    if d.get("film"):
        return f"{d['ad']} Film" + (" (İzlendi)" if d.get("izlendi") else "")
    return f"{d['ad']} {d['s']}.Sezon {d['b']}.Bölüm"


# ------------------------------------------------------- güncelleme ayarları ve yardımcılar
ARALIKLAR = (("HER AÇILIŞTA", 0), ("1 GÜN", 1), ("3 GÜN", 3), ("7 GÜN", 7), ("14 GÜN", 14),
             ("30 GÜN", 30), ("KAPALI  (yalnızca yeni eklenenler alınır)", -1))
GUNC = {"aralik": 14, "bekleyen": 3, "sonraki": True, "siralama": "uzunluk"}
SIRALAMALAR = (
    ("uzunluk", "Ad uzunluğu  (kısadan uzuna)  ·  varsayılan"),
    ("az", "Alfabetik  (A → Z)"),
    ("za", "Alfabetik  (Z → A)"),
    ("yil_yeni", "Yayın yılı  (yeniden eskiye)"),
    ("yil_eski", "Yayın yılı  (eskiden yeniye)"),
    ("puan", "Puan  (yüksekten düşüğe)"),
    ("ekleme_yeni", "Eklenme sırası  (son eklenen önce)"),
    ("ekleme_eski", "Eklenme sırası  (ilk eklenen önce)"),
    ("ilerleme", "İlerleme  (en çok izlenen önce)"),
    ("sonraki", "Sonraki bölüm tarihi  (yakın olan önce)"),
)
SIRA_ANAHTARLARI = {a for a, _ in SIRALAMALAR}
META_GEREKTIREN = {"yil_yeni", "yil_eski", "puan", "sonraki"}
AYLAR = ("OCA", "ŞUB", "MAR", "NİS", "MAY", "HAZ", "TEM", "AĞU", "EYL", "EKİ", "KAS", "ARA")
FORMAT_ADI = {"TV": "TV", "TV_SHORT": "KISA", "MOVIE": "FİLM", "OVA": "OVA", "ONA": "ONA",
              "SPECIAL": "ÖZEL", "MUSIC": "MÜZİK"}


def guncelleme_ayari_yukle():
    try:
        with open(GUNCELLEME_AYARI, "r", encoding="utf-8") as f:
            ham = json.load(f)
        gecerli = {a[1] for a in ARALIKLAR}
        for k in ("aralik", "bekleyen"):
            v = ham.get(k)
            if isinstance(v, int) and not isinstance(v, bool) and v in gecerli:
                GUNC[k] = v
        if isinstance(ham.get("sonraki"), bool):
            GUNC["sonraki"] = ham["sonraki"]
        if ham.get("siralama") in SIRA_ANAHTARLARI:
            GUNC["siralama"] = ham["siralama"]
    except Exception:
        pass


def guncelleme_ayari_kaydet():
    try:
        os.makedirs(VERI_KLASORU, exist_ok=True)
        with open(GUNCELLEME_AYARI, "w", encoding="utf-8") as f:
            json.dump(GUNC, f)
    except Exception:
        pass


def tarih_coz(metin):
    try:
        return datetime.date.fromisoformat(str(metin)[:10])
    except Exception:
        return None


def tarih_kisa(t):
    s = f"{t.day} {AYLAR[t.month - 1]}"
    return s if t.year == datetime.date.today().year else f"{s} {t.year}"


def _norm(s):
    s = str(s).casefold().replace("\u0307", "")
    return re.sub(r"[\W_]+", " ", s).strip()


def benzerlik(a, b):
    """İki ad arasındaki benzerlik (0..1). Biri ötekini içeriyorsa yüksek sayılır."""
    a, b = _norm(a), _norm(b)
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    if a in b or b in a:
        return max(0.85, difflib.SequenceMatcher(None, a, b).ratio())
    return difflib.SequenceMatcher(None, a, b).ratio()


def http_json(url, sinir=1_000_000, zaman=7, govde=None):
    ham = json.dumps(govde).encode("utf-8") if govde is not None else None
    for deneme in range(2):
        if KAPANIYOR.is_set():
            raise RuntimeError("kapanıyor")
        try:
            basliklar = {"User-Agent": "DiziIzlemeListesi/2.0"}
            if ham is not None:
                basliklar.update({"Content-Type": "application/json", "Accept": "application/json"})
            req = urllib.request.Request(url, data=ham, headers=basliklar)
            with urllib.request.urlopen(req, timeout=zaman) as y:
                veri = y.read(sinir + 1)
            if len(veri) > sinir:
                raise ValueError("yanıt çok büyük")
            return json.loads(veri.decode("utf-8"))
        except urllib.error.HTTPError as e:
            if e.code == 429 and deneme == 0:
                time.sleep(4)
                continue
            raise
    raise RuntimeError("istek başarısız")


ANILIST_URL = "https://graphql.anilist.co"
_AL_ALAN = ("id title{romaji english native} synonyms format status episodes duration seasonYear "
            "startDate{year month day} averageScore coverImage{extraLarge large medium} "
            "nextAiringEpisode{episode airingAt}")
_AL_ARA = "query($q:String){Page(perPage:8){media(search:$q,type:ANIME,sort:SEARCH_MATCH){%s}}}" % _AL_ALAN
_AL_ARA_FILM = ("query($q:String){Page(perPage:8){media(search:$q,type:ANIME,format:MOVIE,"
                "sort:SEARCH_MATCH){%s}}}" % _AL_ALAN)
_AL_ID = "query($id:Int){Media(id:$id,type:ANIME){%s}}" % _AL_ALAN


def _anilist_aday(m):
    t = m.get("title") or {}
    basliklar = [x for x in (t.get("romaji"), t.get("english"), t.get("native")) if x]
    basliklar += [s for s in (m.get("synonyms") or []) if s]
    sd = m.get("startDate") or {}
    kapak = m.get("coverImage") or {}
    return {"kaynak": "anilist", "id": int(m["id"]),
            "ad": t.get("english") or t.get("romaji") or t.get("native") or "?",
            "basliklar": basliklar, "yil": m.get("seasonYear") or sd.get("year"),
            "format": m.get("format"), "kucuk": kapak.get("medium") or kapak.get("large"),
            "kapak": kapak.get("extraLarge") or kapak.get("large"), "ham": m}


def anilist_ara(q, film=False, genis=False):
    """AniList'te arar. film=True ise önce film kayıtlarına bakar (genis=True ise ikisini birleştirir)."""
    sonuc, gorulen = [], set()
    sorgular = [_AL_ARA_FILM, _AL_ARA] if film else [_AL_ARA]
    for i, sorgu in enumerate(sorgular):
        if i == 1 and sonuc and not genis:
            break
        yanit = http_json(ANILIST_URL, 2_000_000, 9, {"query": sorgu, "variables": {"q": q}})
        medya = (((yanit or {}).get("data") or {}).get("Page") or {}).get("media") or []
        for m in medya:
            if isinstance(m, dict) and m.get("id") and m["id"] not in gorulen:
                gorulen.add(m["id"])
                sonuc.append(_anilist_aday(m))
    return sonuc


def anilist_id(kimlik):
    yanit = http_json(ANILIST_URL, 2_000_000, 9, {"query": _AL_ID, "variables": {"id": int(kimlik)}})
    m = ((yanit or {}).get("data") or {}).get("Media")
    return _anilist_aday(m) if isinstance(m, dict) and m.get("id") else None


def aday_benzerligi(ad, aday):
    return max([benzerlik(ad, b) for b in aday["basliklar"]] or [0.0])


def tvmaze_adaylari(q):
    veri = http_json("https://api.tvmaze.com/search/shows?" + urllib.parse.urlencode({"q": q}), 1_000_000, 7)
    sonuc = []
    for o in veri if isinstance(veri, list) else []:
        s = (o or {}).get("show") or {}
        if not s.get("id"):
            continue
        yil = str(s.get("premiered") or "")[:4]
        sonuc.append({"kaynak": "tvmaze", "id": int(s["id"]), "ad": s.get("name") or "?",
                      "yil": yil or None, "format": "TV",
                      "kucuk": (s.get("image") or {}).get("medium")})
    return sonuc[:8]


def _imdb_boyut(url, genislik):
    """IMDb görsel adresini istenen genişlikte (daha hafif) sürüme çevirir."""
    if not url:
        return None
    yeni = re.sub(r"\._V1_.*\.(jpg|jpeg|png)$", r"._V1_UX%d_.\1" % int(genislik), url, flags=re.IGNORECASE)
    return yeni or url


def imdb_filmleri(q):
    """IMDb öneri servisinden (anahtarsız) film arar: Interstellar gibi her film bulunur."""
    temiz = re.sub(r"[^\w\s]", " ", str(q), flags=re.UNICODE)
    temiz = re.sub(r"\s+", " ", temiz).strip().lower()
    if not temiz:
        return []
    c = temiz[0] if (temiz[0].isascii() and temiz[0].isalnum()) else "x"
    veri = None
    for yazim in (urllib.parse.quote(temiz), urllib.parse.quote(temiz.replace(" ", "_"))):
        try:
            veri = http_json(f"https://v2.sg.media-imdb.com/suggestion/{c}/{yazim}.json", 1_000_000, 7)
        except Exception:
            veri = None
        if isinstance(veri, dict) and veri.get("d"):
            break
    sonuc = []
    for o in (veri or {}).get("d") or []:
        try:
            kimlik, baslik = str(o.get("id") or ""), o.get("l")
            if not kimlik.startswith("tt") or not baslik or o.get("qid") not in ("movie", "tvMovie", "video"):
                continue
            resim = (o.get("i") or {}).get("imageUrl")
            yil = o.get("y")
            sonuc.append({"kaynak": "imdb", "id": kimlik, "ad": baslik, "basliklar": [baslik],
                          "yil": int(yil) if yil else None, "format": "MOVIE",
                          "kucuk": _imdb_boyut(resim, 200), "kapak": _imdb_boyut(resim, 500),
                          "kapak_yedek": resim})
        except Exception:
            continue
    return sonuc[:8]


def itunes_filmleri(q):
    """Apple iTunes arama servisinden (anahtarsız) film arar; süre ve çıkış tarihi de verir."""
    url = "https://itunes.apple.com/search?" + urllib.parse.urlencode(
        {"term": q, "media": "movie", "entity": "movie", "limit": 8, "country": "US"})
    veri = http_json(url, 1_500_000, 8)
    sonuc = []
    for o in (veri or {}).get("results") or []:
        try:
            if o.get("kind") not in (None, "feature-movie") or not o.get("trackName"):
                continue
            sanat = o.get("artworkUrl100") or ""
            tarih = str(o.get("releaseDate") or "")[:10]
            sure = int(o["trackTimeMillis"] // 60000) if o.get("trackTimeMillis") else None
            sonuc.append({"kaynak": "itunes", "id": str(o.get("trackId")), "ad": o["trackName"],
                          "basliklar": [o["trackName"]], "yil": int(tarih[:4]) if tarih[:4].isdigit() else None,
                          "format": "MOVIE", "sure": sure, "cikis": tarih if len(tarih) == 10 else None,
                          "kucuk": sanat or None,
                          "kapak": sanat.replace("100x100bb", "600x900bb") if sanat else None,
                          "kapak_yedek": sanat or None})
        except Exception:
            continue
    return sonuc[:8]


def film_adaylari(q):
    """AniList + IMDb + iTunes sonuçlarını tek listede toplar (aynı film tekrarlanmaz)."""
    tum = []
    for fonksiyon in (lambda: anilist_ara(q, True, True), lambda: imdb_filmleri(q), lambda: itunes_filmleri(q)):
        try:
            tum += fonksiyon()
        except Exception:
            pass
    gorulen, sonuc = set(), []
    for a in tum:
        anahtar = (_norm(a["ad"]), str(a.get("yil") or ""))
        if a["kaynak"] == "itunes" and anahtar in gorulen:
            continue                         # IMDb'de zaten var; süre bilgisi otomatik tamamlanır
        gorulen.add(anahtar)
        sonuc.append(a)
    return sonuc


def _hash(ad):
    return hashlib.sha256(ad.casefold().encode("utf-8")).hexdigest()[:24]


def afis_yolu(ad):
    """Eski sürümün tam boyutlu afişi (yalnızca küçük resim üretmek için okunur)."""
    return os.path.join(AFIS_KLASORU, _hash(ad) + ".jpg")


def kucuk_yolu(ad):
    return os.path.join(AFIS_KLASORU, _hash(ad) + "_k.jpg")


def portre_yolu(ad):
    """Film afişinin dikey (2:3) kopyası."""
    return os.path.join(AFIS_KLASORU, _hash(ad) + "_p.jpg")


def portre_kirp(img):
    """Dikey afişi 2:3 olarak sığdırır; bulanık dolgu yok, afiş olduğu gibi görünür."""
    s = img.scaled(PORTRE_G, PORTRE_Y, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
    x = max(0, (s.width() - PORTRE_G) // 2)
    y = max(0, int((s.height() - PORTRE_Y) * 0.2))
    return s.copy(x, y, PORTRE_G, PORTRE_Y)


def meta_yolu(ad):
    return os.path.join(AFIS_KLASORU, _hash(ad) + ".json")


def kapak_kirp(img):
    """Yatay görseli 16:9 kapağa kırpar; dikey afişi KIRPMADAN, bulanık zemin üstüne ortalayarak sığdırır."""
    if img.height() > img.width() * 1.15:
        zemin = img.scaled(KUCUK_GENISLIK, KUCUK_YUKSEKLIK, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
        zx = max(0, (zemin.width() - KUCUK_GENISLIK) // 2)
        zy = max(0, (zemin.height() - KUCUK_YUKSEKLIK) // 2)
        zemin = zemin.copy(zx, zy, KUCUK_GENISLIK, KUCUK_YUKSEKLIK)
        zemin = (zemin.scaled(24, 14, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
                 .scaled(KUCUK_GENISLIK, KUCUK_YUKSEKLIK, Qt.IgnoreAspectRatio, Qt.SmoothTransformation))
        cikti = QImage(KUCUK_GENISLIK, KUCUK_YUKSEKLIK, QImage.Format_RGB32)
        ps = QPainter(cikti)
        ps.setRenderHint(QPainter.SmoothPixmapTransform)
        ps.drawImage(0, 0, zemin)
        ps.fillRect(0, 0, KUCUK_GENISLIK, KUCUK_YUKSEKLIK, QColor(0, 0, 0, 110))
        on = img.scaled(KUCUK_GENISLIK, KUCUK_YUKSEKLIK, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        ps.drawImage((KUCUK_GENISLIK - on.width()) // 2, (KUCUK_YUKSEKLIK - on.height()) // 2, on)
        ps.end()
        return cikti
    s = img.scaled(KUCUK_GENISLIK, KUCUK_YUKSEKLIK, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
    x = max(0, (s.width() - KUCUK_GENISLIK) // 2)
    y = max(0, int((s.height() - KUCUK_YUKSEKLIK) * 0.25))
    return s.copy(x, y, KUCUK_GENISLIK, KUCUK_YUKSEKLIK)


# ------------------------------------------------------------ arka plan işçileri

class IsciSinyali(QObject):
    # ad, QImage | None, meta dict | None
    bitti = Signal(str, object, object)


class YerelYukleyici(QRunnable):
    """Diskteki küçük resmi ve bilgiyi UI'yi kilitlemeden okur (eski büyük afişten küçük resim üretir)."""

    def __init__(self, ad, sinyal, film=False):
        super().__init__()
        self.ad, self.sinyal, self.film = ad, sinyal, bool(film)

    def run(self):
        meta, img = None, None
        try:
            if os.path.exists(meta_yolu(self.ad)):
                with open(meta_yolu(self.ad), "r", encoding="utf-8") as f:
                    m = json.load(f)
                if isinstance(m, dict):
                    meta = m
        except Exception:
            meta = None
        try:
            kyol = kucuk_yolu(self.ad)
            if self.film:
                # Filmler dikey afiş kullanır; eski yatay (bulanık dolgulu) kopya yeniden indirilene dek gösterilmez.
                if os.path.exists(portre_yolu(self.ad)):
                    img = QImage(portre_yolu(self.ad))
            elif os.path.exists(kyol):
                img = QImage(kyol)
            elif os.path.exists(afis_yolu(self.ad)):
                buyuk = QImage(afis_yolu(self.ad))
                if not buyuk.isNull():
                    img = kapak_kirp(buyuk)
                    img.save(kyol, "JPG", 88)
            if img is not None and img.isNull():
                img = None
        except Exception:
            img = None
        if not KAPANIYOR.is_set():
            self.sinyal.bitti.emit(self.ad, img, meta)


class AgIsci(QRunnable):
    """TVmaze (dizi) ve AniList (film / yedek kaynak) üzerinden afiş, bölüm sayısı ve yayın bilgisini çeker."""
    ARA = 0.6

    def __init__(self, ad, afis_gerekli, sinyal, film=False, pin=None):
        super().__init__()
        self.ad, self.afis_gerekli, self.sinyal = ad, afis_gerekli, sinyal
        self.film = bool(film)
        self.pin = pin if isinstance(pin, dict) and pin.get("id") else None

    def _al(self, url, sinir, zaman):
        for deneme in range(2):
            if KAPANIYOR.is_set():
                raise RuntimeError("kapanıyor")
            try:
                req = urllib.request.Request(url, headers={"User-Agent": "DiziIzlemeListesi/2.0"})
                with urllib.request.urlopen(req, timeout=zaman) as y:
                    return y.read(sinir + 1)
            except urllib.error.HTTPError as e:
                if e.code == 429 and deneme == 0:
                    time.sleep(4)
                    continue
                raise
        raise RuntimeError("istek başarısız")

    def _json(self, url, sinir, zaman):
        veri = self._al(url, sinir, zaman)
        if len(veri) > sinir:
            raise ValueError("yanıt çok büyük")
        return json.loads(veri.decode("utf-8"))

    def run(self):
        meta = {"seasons": {}, "source": "TVmaze", "fetched_at": int(time.time()),
                "lookup_ok": False, "episodes_ok": False}
        if self.pin:
            meta["pin"] = {"kaynak": self.pin.get("kaynak"), "id": self.pin.get("id")}
        img = None
        try:
            img = self._film_akisi(meta) if self.film else self._dizi_akisi(meta)
        except Exception:
            pass
        time.sleep(self.ARA)
        if not KAPANIYOR.is_set():
            self.sinyal.bitti.emit(self.ad, img, meta)

    # ------------------------------------------------------------------ AniList
    def _anilist_yedek(self, esik):
        """TVmaze'de bulunamayan ya da kötü eşleşen dizi için AniList'ten yeterince benzer bir kayıt arar."""
        try:
            adaylar = anilist_ara(self.ad, False)
        except Exception:
            return None
        en_iyi, puan = None, 0.0
        for a in adaylar:
            if a.get("format") == "MOVIE":
                continue
            p = aday_benzerligi(self.ad, a)
            if p > puan:
                en_iyi, puan = a, p
        return en_iyi if puan >= esik else None

    def _film_akisi(self, meta):
        pin, aday = self.pin, None
        if pin and pin.get("kaynak") == "anilist":
            aday = anilist_id(pin["id"])
        elif pin and pin.get("kaynak") in ("imdb", "itunes"):
            aday = self._pinli_film(pin)
        elif not pin:
            aday = self._en_iyi_film()
        if aday is None:
            return None
        if aday["kaynak"] == "anilist":
            return self._anilist_uygula(meta, aday, True)
        return self._dis_film_uygula(meta, aday)

    def _pinli_film(self, pin):
        try:
            if pin["kaynak"] == "imdb":
                for a in imdb_filmleri(str(pin["id"])):
                    if a["id"] == str(pin["id"]):
                        return a
            else:
                for a in itunes_filmleri(self.ad):
                    if a["id"] == str(pin["id"]):
                        return a
        except Exception:
            pass
        return None

    def _en_iyi_film(self):
        """AniList, IMDb ve iTunes adaylarından ada en çok benzeyeni seçer (eşitlikte AniList kalır)."""
        en_iyi, puan = None, 0.0
        for kaynak in (lambda: anilist_ara(self.ad, True), lambda: imdb_filmleri(self.ad),
                       lambda: itunes_filmleri(self.ad)):
            try:
                adaylar = kaynak()
            except Exception:
                continue
            for a in adaylar:
                p = aday_benzerligi(self.ad, a)
                if p > puan:
                    en_iyi, puan = a, p
        return en_iyi

    def _itunes_tamamla(self, aday):
        """IMDb adayının süre ve çıkış tarihini iTunes'tan tamamlar (aynı ad + yakın yıl)."""
        try:
            for a in itunes_filmleri(aday["ad"]):
                if benzerlik(aday["ad"], a["ad"]) < 0.9:
                    continue
                if aday.get("yil") and a.get("yil") and abs(int(aday["yil"]) - int(a["yil"])) > 1:
                    continue
                return a
        except Exception:
            pass
        return None

    def _dis_film_uygula(self, meta, aday):
        ek = self._itunes_tamamla(aday) if aday["kaynak"] == "imdb" else None
        bilgi = {"yil": aday.get("yil") or (ek or {}).get("yil"),
                 "sure": aday.get("sure") or (ek or {}).get("sure")}
        cikis = aday.get("cikis") or (ek or {}).get("cikis")
        if cikis:
            bilgi["cikis"] = cikis
        meta.update({"source": "IMDb" if aday["kaynak"] == "imdb" else "iTunes", "lookup_ok": True,
                     "episodes_ok": True, "kapak_v2": True, "surum": META_SURUM,
                     "fetched_at": int(time.time()), "film": bilgi, "yil": bilgi.get("yil")})
        if not self.afis_gerekli:
            return None
        adresler = [aday.get("kapak"), aday.get("kapak_yedek"), (ek or {}).get("kapak"), (ek or {}).get("kucuk")]
        return self._gorsel(adresler[0], [u for u in adresler[1:] if u])

    def _anilist_uygula(self, meta, aday, film):
        if not aday:
            return None
        m = aday["ham"]
        meta.update({"source": "AniList", "lookup_ok": True, "episodes_ok": True, "kapak_v2": True,
                     "surum": META_SURUM, "fetched_at": int(time.time()), "anilist_id": aday["id"]})
        if aday.get("yil"):
            meta["yil"] = aday["yil"]
        if isinstance(m.get("averageScore"), (int, float)) and m["averageScore"] > 0:
            meta["puan"] = round(m["averageScore"] / 10, 1)
        if film:
            sd = m.get("startDate") or {}
            bilgi = {"yil": aday.get("yil"), "sure": m.get("duration"), "durum": m.get("status")}
            if sd.get("year") and sd.get("month") and sd.get("day"):
                bilgi["cikis"] = "%04d-%02d-%02d" % (int(sd["year"]), int(sd["month"]), int(sd["day"]))
            meta["film"] = bilgi
        else:
            sonraki = m.get("nextAiringEpisode")
            if isinstance(sonraki, dict) and sonraki.get("airingAt") and sonraki.get("episode"):
                t = datetime.datetime.fromtimestamp(int(sonraki["airingAt"])).date()
                meta["sonraki"] = {"s": 0, "b": int(sonraki["episode"]), "t": t.isoformat()}
        if self.afis_gerekli and aday.get("kapak"):
            return self._gorsel(aday["kapak"])
        return None

    def _gorsel(self, url, yedekler=()):
        """Görseli indirir; film ise dikey afiş (_p.jpg), dizi ise 16:9 kapak (_k.jpg) olarak diske yazar."""
        for adres in [url] + list(yedekler):
            if not adres:
                continue
            try:
                time.sleep(self.ARA)
                veri = self._al(adres, 6 * 1024 * 1024, 10)
                if len(veri) > 6 * 1024 * 1024:
                    continue
                img = QImage()
                if not img.loadFromData(veri):
                    continue
                os.makedirs(AFIS_KLASORU, exist_ok=True)
                if self.film:
                    kucuk = portre_kirp(img)
                    kucuk.save(portre_yolu(self.ad), "JPG", 90)
                else:
                    kucuk = kapak_kirp(img)
                    kucuk.save(kucuk_yolu(self.ad), "JPG", 88)
                return kucuk
            except Exception:
                continue
        return None

    # ------------------------------------------------------------------ TVmaze
    def _dizi_akisi(self, meta):
        pin = self.pin
        if pin and pin.get("kaynak") == "anilist":
            return self._anilist_uygula(meta, anilist_id(pin["id"]), False)
        sonuc = None
        try:
            if pin and pin.get("kaynak") == "tvmaze":
                sonuc = self._json(f"https://api.tvmaze.com/shows/{int(pin['id'])}", 1_000_000, 7)
            elif not pin:
                sonuc = self._json("https://api.tvmaze.com/singlesearch/shows?"
                                   + urllib.parse.urlencode({"q": self.ad}), 1_000_000, 7)
        except Exception:
            sonuc = None
        if not pin:
            alt = None
            if not isinstance(sonuc, dict):
                alt = self._anilist_yedek(0.5)          # TVmaze'de yok: AniList'e bak
            elif benzerlik(self.ad, sonuc.get("name") or "") < 0.4:
                alt = self._anilist_yedek(0.8)          # TVmaze'in eşleşmesi zayıf, AniList açıkça daha iyi
            if alt is not None:
                return self._anilist_uygula(meta, alt, False)
        if not isinstance(sonuc, dict):
            return None
        img = None
        meta["lookup_ok"] = True
        meta["fetched_at"] = int(time.time())
        meta["surum"] = META_SURUM
        yil_metni = str(sonuc.get("premiered") or "")[:4]
        if yil_metni.isdigit():
            meta["yil"] = int(yil_metni)
        puan = (sonuc.get("rating") or {}).get("average")
        if isinstance(puan, (int, float)) and puan > 0:
            meta["puan"] = round(float(puan), 1)
        show_id = sonuc.get("id")
        if self.afis_gerekli and show_id:
            img = self._kapak_bul(sonuc, show_id)
        meta["kapak_v2"] = True
        if show_id:
            try:
                time.sleep(self.ARA)
                bolumler = self._json(
                    f"https://api.tvmaze.com/shows/{int(show_id)}/episodes?specials=0", 8_000_000, 9)
                sayilar, yayinlanan, sonraki = {}, 0, None
                bugun = datetime.date.today().isoformat()
                if isinstance(bolumler, list):
                    for b in bolumler:
                        sn, no, tarih = b.get("season"), b.get("number"), str(b.get("airdate") or "")
                        if not (isinstance(sn, int) and sn > 0):
                            continue
                        sayilar[sn] = sayilar.get(sn, 0) + 1
                        if tarih and tarih <= bugun:
                            yayinlanan = max(yayinlanan, sn)
                        elif tarih and isinstance(no, int):
                            anahtar = (tarih, sn, no)
                            if sonraki is None or anahtar < (sonraki["t"], sonraki["s"], sonraki["b"]):
                                sonraki = {"s": sn, "b": no, "t": tarih}
                meta["seasons"] = {str(k): v for k, v in sayilar.items()}
                meta["aired_sezon"] = yayinlanan
                if sonraki:
                    meta["sonraki"] = sonraki
                meta["episodes_ok"] = True
                meta["fetched_at"] = int(time.time())
            except Exception:
                pass
        return img

    def _kapak_bul(self, sonuc, show_id):
        """Önce yatay 'background' görselini, yoksa afişi dener; küçük resme çevirip diske yazar."""
        url = None
        try:
            time.sleep(self.ARA)
            gorseller = self._json(f"https://api.tvmaze.com/shows/{int(show_id)}/images", 1_000_000, 7)
            adaylar = [g for g in gorseller if isinstance(g, dict) and g.get("type") == "background"]
            adaylar.sort(key=lambda g: not g.get("main"))
            for g in adaylar:
                u = (g.get("resolutions") or {}).get("original", {}).get("url")
                if u:
                    url = u
                    break
        except Exception:
            url = None
        if not url:
            resim = sonuc.get("image") or {}
            url = resim.get("medium") or resim.get("original")
        if not url:
            return None
        try:
            time.sleep(self.ARA)
            veri = self._al(url, 6 * 1024 * 1024, 10)
            if len(veri) > 6 * 1024 * 1024:
                return None
            img = QImage()
            if not img.loadFromData(veri):
                return None
            kucuk = kapak_kirp(img)
            os.makedirs(AFIS_KLASORU, exist_ok=True)
            kucuk.save(kucuk_yolu(self.ad), "JPG", 88)
            return kucuk
        except Exception:
            return None



# ----------------------------------------------------------------------- tema
# Her tema yalnızca renk değil, bir "görünüm dili"dir: köşe şekli, panel süsü, düğme biçimi,
# başlık stili, yazı tipi ve arka plan deseni birlikte değişir. Hepsi aşağıdaki jetonlarla tanımlanır.
# Yeni tema eklemek için _tema(...) çağrısına yeni bir satır eklemek yeterlidir.

TEMA_TABAN = dict(
    acik=False, sekil="yuvarlak", kose=1.0, dsekil=None, dekor="cam", dugme="cam", baslik="duz",
    zemin_stili="duz", font=("Segoe UI", "Arial"), font_baslik=None,
    dugme_aralik=0.8, baslik_aralik=1.0, baslik_px=36, qrad=10, sol_serit=False, qss_girdi="",
    zemin=(10, 12, 18), panel=(18, 22, 32), glow=(), vin=120, vin_renk=(0, 0, 0), gradyan=None,
    p1=(120, 180, 255), p2=(120, 220, 220), tehlike=(255, 80, 100), bekle=(255, 140, 200),
    on_p1=(10, 10, 10), metin=(220, 228, 236), soluk=(150, 160, 175), cok_soluk=(110, 120, 136),
    baslik_metin=(240, 244, 250), deger=None, yazi_ghost=(210, 220, 230),
    poster_palet=((120, 180, 255), (120, 220, 220), (255, 140, 200), (255, 200, 100), (170, 140, 255)),
    poster_karart=(4, 8, 14, 70), poster_ton=((120, 180, 255, 22), (255, 140, 200, 26)),
    poster_tarama=False, poster_gri=False, motif=None,
    poster_tarama_a=36, poster_alt=170, cubuk_kenar=None, p1_yazi=None, yazi_olcek=1.0,
    dolu=((90, 160, 240), (150, 210, 255)), tam=((60, 190, 190), (110, 230, 230)),
    iz=((255, 255, 255), 22), cubuk_rad=3, cubuk_h=8,
    ust_cizgi=None, ust_h=2, marka="oynat", ikon_yuvarlak=True,
    eyebrow="KİŞİSEL KOLEKSİYON", marka_alt="LİSTESİ", durum_on="", ozel=False,
)


class Tema:
    def __init__(self, anahtar, ad, grup, aciklama, **kw):
        self.__dict__.update(TEMA_TABAN)
        self.__dict__.update(kw)
        self.anahtar, self.ad, self.grup, self.aciklama = anahtar, ad, grup, aciklama
        if self.dsekil is None:
            self.dsekil = self.sekil
        if self.deger is None:
            self.deger = self.p1
        if self.ust_cizgi is None:
            self.ust_cizgi = ((0, self.p1, 170), (.55, self.p2, 120), (1, self.p2, 0))


TEMALAR = {}


def _tema(anahtar, ad, grup, aciklama, **kw):
    TEMALAR[anahtar] = Tema(anahtar, ad, grup, aciklama, **kw)


OZEL_GRUP = "BENİM TEMALARIM"
TEMA_GRUBU = "TEMALAR"
GRUPLAR = (TEMA_GRUBU, OZEL_GRUP)

# Yazı boyutları tüm temalarda aynıdır: yazi_olcegi() her temanın yazı tipini Cyberpunk'ın
# (Bahnschrift SemiCondensed) ölçüsüne göre otomatik küçültür/büyütür.

_tema("cyberpunk", "Cyberpunk", TEMA_GRUBU, "Neon sarı + camgöbeği, gece şehri silueti, kesik köşeler, renkli afişler",
      sekil="kesik", dekor="cyber", dugme="tint", baslik="glitch", zemin_stili="cyber", marka="neon",
      font=("Bahnschrift SemiCondensed", "Bahnschrift", "Segoe UI"), qrad=0, sol_serit=True, ikon_yuvarlak=False,
      zemin=(8, 10, 17), panel=(11, 14, 22), p1=(252, 238, 9), p2=(0, 240, 255), tehlike=(255, 42, 85),
      bekle=(255, 72, 178), on_p1=(14, 14, 10), metin=(207, 227, 232), soluk=(127, 152, 163),
      cok_soluk=(94, 143, 154), baslik_metin=(240, 243, 234), deger=(244, 232, 58), yazi_ghost=(188, 232, 238),
      glow=((.04, .06, .70, (0, 200, 220), 50), (.98, .10, .55, (255, 42, 85), 42),
            (.70, 1.02, .65, (150, 60, 240), 52), (.02, .98, .40, (252, 238, 9), 20)), vin=140,
      poster_palet=((0, 240, 255), (255, 42, 85), (252, 238, 9), (255, 72, 178), (130, 100, 255)),
      poster_karart=(4, 8, 14, 10), poster_ton=((0, 240, 255, 8), (255, 42, 85, 12)), poster_tarama=True,
      poster_tarama_a=14, poster_alt=96,
      dolu=((236, 222, 10), (255, 196, 0)), tam=((0, 190, 210), (0, 240, 255)), iz=((0, 240, 255), 24), cubuk_rad=1.5,
      ust_cizgi=((0, (252, 238, 9), 200), (.12, (252, 238, 9), 200), (.13, (0, 240, 255), 130),
                 (.6, (0, 240, 255), 0), (1, (255, 42, 85), 140)),
      eyebrow="//  KİŞİSEL KOLEKSİYON  //  SERIES TRACKER", marka_alt="// LİSTESİ", durum_on="//  ")

_tema("noir", "Noir", TEMA_GRUBU, "Siyah-beyaz film estetiği, jaluzi ışığı, ince çerçeveler, renkli afişler",
      sekil="keskin", dekor="ince", dugme="ince", baslik="ince", zemin_stili="noir", marka="noir",
      font=("Bahnschrift Light", "Segoe UI Light", "Segoe UI"), qrad=0, ikon_yuvarlak=False, dugme_aralik=1.6,
      baslik_aralik=5.0, zemin=(8, 8, 9), panel=(16, 16, 18), p1=(240, 240, 240), p2=(168, 168, 174),
      tehlike=(206, 90, 90), bekle=(150, 150, 156), on_p1=(10, 10, 10), metin=(214, 214, 218), soluk=(140, 140, 146),
      cok_soluk=(98, 98, 104), baslik_metin=(245, 245, 245), deger=(255, 255, 255), yazi_ghost=(214, 214, 218),
      glow=((.5, .0, .9, (255, 255, 255), 14),), vin=190,
      poster_palet=((200, 200, 204), (150, 150, 156), (240, 240, 240)), poster_karart=(0, 0, 0, 14),
      poster_ton=((255, 255, 255, 0), (0, 0, 0, 22)), poster_gri=False, poster_alt=110,
      dolu=((190, 190, 196), (250, 250, 250)), tam=((150, 150, 156), (225, 225, 230)), iz=((255, 255, 255), 18),
      cubuk_rad=0, cubuk_h=4, ust_cizgi=(), eyebrow="K İ Ş İ S E L   K O L E K S İ Y O N", marka_alt="LİSTESİ")

_tema("netflix", "Netflix Kırmızısı", TEMA_GRUBU, "Siyah zemin, kırmızı oynat düğmeleri, film şeridi ve ışık huzmesi",
      sekil="yuvarlak", kose=0.45, dekor="film", dugme="dolgu", baslik="duz", zemin_stili="film", marka="film",
      font=("Segoe UI", "Helvetica Neue", "Arial"), qrad=4, dugme_aralik=0.4,
      zemin=(10, 10, 10), panel=(22, 22, 22), p1=(229, 9, 20), p2=(224, 224, 224), tehlike=(255, 112, 60),
      bekle=(181, 181, 181), on_p1=(255, 255, 255), metin=(229, 229, 229), soluk=(160, 160, 160),
      cok_soluk=(118, 118, 118), baslik_metin=(255, 255, 255), deger=(255, 255, 255), yazi_ghost=(235, 235, 235),
      glow=((.5, -.1, .8, (229, 9, 20), 44), (.0, 1.0, .6, (229, 9, 20), 26), (1.0, 1.0, .6, (120, 0, 10), 40)), vin=170,
      poster_palet=((229, 9, 20), (180, 180, 180), (120, 20, 24)), poster_alt=120,
      dolu=((190, 6, 16), (255, 60, 60)), tam=((70, 211, 105), (120, 235, 150)), iz=((255, 255, 255), 24),
      cubuk_rad=2, cubuk_h=6, ust_cizgi=((0, (229, 9, 20), 230), (.5, (229, 9, 20), 120), (1, (229, 9, 20), 0)),
      eyebrow="KİŞİSEL KOLEKSİYON", marka_alt="LİSTESİ")

_tema("defter", "Kâğıt Defter", TEMA_GRUBU, "Çizgili defter sayfası, spiral, mürekkep mavisi, bantlı kâğıtlar",
      acik=True, sekil="kagit", kose=1.0, dsekil="yuvarlak", dekor="kagit", dugme="dolgu", baslik="karala",
      zemin_stili="defter", marka="defter", font=("Segoe Print", "Ink Free", "Comic Sans MS"), qrad=6, dugme_aralik=0.2,
      baslik_aralik=0, zemin=(247, 241, 224), panel=(255, 252, 242), p1=(34, 62, 148),
      p2=(200, 56, 48), tehlike=(200, 56, 48), bekle=(110, 84, 160), on_p1=(255, 255, 255), metin=(40, 44, 64),
      soluk=(96, 100, 120), cok_soluk=(130, 134, 150), baslik_metin=(24, 30, 64), deger=(30, 60, 150),
      yazi_ghost=(34, 50, 100), glow=((.9, .0, .8, (255, 240, 200), 70),), vin=36, vin_renk=(150, 120, 70),
      poster_palet=((34, 62, 148), (200, 56, 48), (60, 140, 90), (220, 160, 40)), poster_karart=(255, 250, 235, 0),
      poster_ton=((34, 62, 148, 0), (200, 56, 48, 0)), poster_alt=90,
      dolu=((34, 62, 148), (90, 120, 210)),
      tam=((60, 140, 90), (120, 196, 150)), iz=((34, 62, 148), 28), cubuk_rad=2, cubuk_h=7, ust_cizgi=(),
      eyebrow="Kişisel koleksiyon  ✎", marka_alt="✎ listesi")

_tema("cizgi", "Çizgi Film", TEMA_GRUBU, "Kalın siyah çizgiler, canlı renkler, bulutlar, güneş, sert gölgeler",
      acik=True, sekil="yuvarlak", kose=1.25, dsekil="kapsul", dekor="cizgi", dugme="cizgi", baslik="cizgi",
      zemin_stili="cizgi", marka="cizgi", font=("Comic Sans MS", "Segoe Print", "Trebuchet MS"),
      font_baslik=("Cooper Black", "Showcard Gothic", "Berlin Sans FB Demi", "Comic Sans MS"),
      qrad=10, dugme_aralik=0.5, baslik_aralik=1.5, ikon_yuvarlak=True,
      zemin=(120, 196, 255), gradyan=((0, (64, 168, 255)), (.60, (150, 216, 255)), (1, (255, 236, 168))),
      panel=(255, 255, 255), p1=(255, 201, 31), p2=(255, 64, 129), tehlike=(238, 50, 50), bekle=(140, 82, 255),
      on_p1=(40, 28, 0), metin=(40, 38, 80), soluk=(52, 54, 110), cok_soluk=(70, 72, 130),
      baslik_metin=(28, 26, 58), deger=(214, 40, 100), yazi_ghost=(28, 26, 58), p1_yazi=(196, 86, 0),
      glow=((.92, .02, .55, (255, 244, 170), 90),), vin=26, vin_renk=(50, 90, 170),
      poster_palet=((255, 201, 31), (255, 64, 129), (0, 170, 255), (80, 210, 120), (140, 82, 255)),
      poster_karart=(255, 255, 255, 0), poster_ton=((255, 255, 255, 0), (255, 255, 255, 0)), poster_alt=50,
      dolu=((255, 140, 0), (255, 208, 40)), tam=((50, 190, 110), (120, 240, 160)), iz=((28, 26, 58), 28),
      cubuk_rad=5, cubuk_h=10, cubuk_kenar=(28, 26, 58),
      qss_girdi="border: 3px solid #1C1A3A; background: rgba(255,255,255,245);",
      ust_cizgi=((0, (255, 64, 129), 255), (.34, (255, 201, 31), 255), (.67, (80, 210, 120), 255), (1, (0, 170, 255), 255)),
      ust_h=6, eyebrow="★  KİŞİSEL KOLEKSİYON  ★", marka_alt="★ listesi", durum_on="★  ")

_tema("kozmos", "Kozmos", TEMA_GRUBU, "Yıldızlı derin uzay, bulutsular, halkalı gezegen, yörünge çerçeveleri",
      sekil="yuvarlak", kose=1.2, dsekil="kapsul", dekor="yorunge", dugme="cam", baslik="neon", zemin_stili="kozmos",
      marka="gezegen", font=("Segoe UI", "Bahnschrift"), qrad=10, baslik_aralik=3.0,
      zemin=(4, 4, 14), panel=(10, 10, 30), p1=(255, 196, 92), p2=(130, 150, 255), tehlike=(255, 100, 120),
      bekle=(200, 140, 255), on_p1=(30, 16, 0), metin=(214, 220, 250), soluk=(140, 150, 200), cok_soluk=(100, 110, 160),
      baslik_metin=(240, 242, 255), deger=(255, 214, 130), yazi_ghost=(210, 218, 250),
      glow=((.15, .1, .8, (90, 60, 220), 56), (.9, .85, .7, (220, 70, 140), 44), (.5, .5, .9, (40, 40, 120), 30)),
      vin=160, poster_palet=((255, 196, 92), (130, 150, 255), (200, 140, 255), (255, 100, 120)),
      poster_karart=(4, 4, 20, 20), poster_ton=((130, 150, 255, 14), (200, 140, 255, 16)), poster_alt=120,
      dolu=((255, 170, 60), (255, 224, 140)),
      tam=((130, 150, 255), (190, 200, 255)), iz=((130, 150, 255), 30), cubuk_rad=4,
      eyebrow="KİŞİSEL KOLEKSİYON  ·  YÖRÜNGE", marka_alt="✦ LİSTESİ")


# ------------------------------------------------------------------ SİNEMA & EKRAN (yeni)

_tema("vhs", "VHS Kaset", TEMA_GRUBU, "90'lar video kaseti: tarama çizgileri, kayan tracking bantları, renk kayması, PLAY göstergesi",
      sekil="keskin", dekor="ince", dugme="ince", baslik="glitch", zemin_stili="vhs", marka="film",
      font=("Consolas", "Lucida Console", "Courier New"), qrad=0, ikon_yuvarlak=False, dugme_aralik=1.0,
      zemin=(8, 10, 38), panel=(14, 17, 56), p1=(92, 226, 255), p2=(255, 66, 156), tehlike=(255, 84, 84),
      bekle=(170, 150, 255), on_p1=(4, 10, 30), metin=(226, 232, 255), soluk=(150, 160, 214),
      cok_soluk=(108, 118, 176), baslik_metin=(246, 248, 255), deger=(150, 238, 255), yazi_ghost=(214, 224, 255),
      glow=((.1, .0, .8, (60, 90, 255), 52), (.95, .95, .7, (255, 66, 156), 34)), vin=150,
      poster_palet=((92, 226, 255), (255, 66, 156), (255, 236, 90), (150, 130, 255)),
      poster_karart=(4, 6, 30, 24), poster_ton=((92, 226, 255, 10), (255, 66, 156, 14)), poster_tarama=True,
      poster_tarama_a=22, poster_alt=110,
      dolu=((60, 190, 235), (150, 240, 255)), tam=((255, 66, 156), (255, 150, 200)), iz=((92, 226, 255), 24),
      cubuk_rad=0, cubuk_h=7,
      ust_cizgi=((0, (92, 226, 255), 200), (.5, (255, 66, 156), 150), (1, (255, 236, 90), 0)),
      eyebrow="▶ PLAY   SP   KİŞİSEL KOLEKSİYON", marka_alt="▶ LİSTESİ", durum_on="▶ ")


# ------------------------------------------------------------------ RETRO & EĞLENCE

_tema("synthwave", "Synthwave 80'ler", TEMA_GRUBU, "Dilimli gün batımı güneşi, perspektifli ızgara, mor-pembe-turkuaz neon",
      sekil="yuvarlak", kose=.8, dsekil="kapsul", dekor="yumusak", dugme="tint", baslik="retro", zemin_stili="vapor",
      marka="neon", font=("Bahnschrift SemiCondensed", "Bahnschrift", "Segoe UI"), qrad=8, baslik_aralik=2.0,
      zemin=(22, 8, 48), panel=(36, 14, 70), p1=(255, 64, 176), p2=(0, 229, 255), tehlike=(255, 96, 96),
      bekle=(176, 124, 255), on_p1=(34, 0, 26), metin=(238, 222, 255), soluk=(176, 154, 216),
      cok_soluk=(134, 112, 180), baslik_metin=(255, 242, 255), deger=(255, 150, 222), yazi_ghost=(230, 214, 255),
      glow=((.85, .0, .9, (255, 64, 176), 54), (.05, .95, .8, (0, 229, 255), 36), (.5, .3, .7, (120, 40, 220), 34)),
      vin=150,
      poster_palet=((255, 64, 176), (0, 229, 255), (255, 170, 60), (170, 120, 255), (255, 236, 120)),
      poster_karart=(22, 6, 46, 34), poster_ton=((255, 64, 176, 18), (0, 229, 255, 14)), poster_alt=110,
      dolu=((236, 40, 160), (255, 170, 80)), tam=((0, 200, 230), (130, 246, 255)), iz=((255, 64, 176), 28),
      cubuk_rad=3, cubuk_h=8,
      ust_cizgi=((0, (255, 64, 176), 220), (.5, (176, 124, 255), 160), (1, (0, 229, 255), 200)),
      eyebrow="◆  KİŞİSEL KOLEKSİYON  ◆  1986", marka_alt="LİSTESİ", durum_on="◆  ")

_tema("arcade", "8-bit Arcade", TEMA_GRUBU, "Piksel köşeler, piksel başlık, yıldızlı oyun salonu, PRESS START havası",
      sekil="piksel", dekor="piksel", dugme="piksel", baslik="piksel", zemin_stili="piksel", marka="oynat",
      font=("Consolas", "Lucida Console", "Courier New"), qrad=0, ikon_yuvarlak=False, dugme_aralik=1.2,
      zemin=(10, 8, 30), panel=(20, 16, 56), p1=(255, 221, 0), p2=(0, 255, 190), tehlike=(255, 70, 70),
      bekle=(150, 130, 255), on_p1=(24, 16, 0), metin=(232, 236, 255), soluk=(160, 166, 214),
      cok_soluk=(118, 122, 176), baslik_metin=(255, 255, 255), deger=(255, 232, 80), yazi_ghost=(222, 228, 255),
      glow=((.1, .1, .8, (70, 50, 220), 44), (.9, .9, .7, (255, 60, 120), 30)), vin=150,
      poster_palet=((255, 221, 0), (0, 255, 190), (255, 70, 120), (110, 140, 255), (255, 140, 40)),
      poster_karart=(8, 6, 28, 30), poster_ton=((255, 221, 0, 10), (0, 255, 190, 10)), poster_alt=110,
      dolu=((255, 190, 0), (255, 240, 100)), tam=((0, 220, 160), (120, 255, 214)), iz=((255, 221, 0), 26),
      cubuk_rad=0, cubuk_h=8, ust_cizgi=((0, (255, 221, 0), 230), (.5, (0, 255, 190), 160), (1, (255, 70, 120), 0)),
      eyebrow="1UP  ★  KİŞİSEL KOLEKSİYON  ★  HI-SCORE", marka_alt="PRESS START", durum_on="► ")

_tema("diner", "50'ler Diner", TEMA_GRUBU, "Nane yeşili, kırmızı ve krem; atom çağı yıldızları, kapsül düğmeler, krom neşesi",
      acik=True, sekil="yuvarlak", kose=1.2, dsekil="kapsul", dekor="atom", dugme="atom", baslik="retro", zemin_stili="atom",
      marka="oynat", font=("Trebuchet MS", "Segoe UI", "Arial"),
      font_baslik=("Cooper Black", "Bauhaus 93", "Berlin Sans FB Demi", "Trebuchet MS"),
      qrad=10, dugme_aralik=.6, baslik_aralik=1.5,
      zemin=(206, 238, 224), panel=(255, 252, 244), p1=(222, 40, 62), p2=(0, 150, 150), tehlike=(200, 30, 40),
      bekle=(120, 100, 170), on_p1=(255, 255, 255), metin=(36, 44, 56), soluk=(84, 96, 112),
      cok_soluk=(120, 132, 146), baslik_metin=(18, 62, 72), deger=(204, 30, 50), yazi_ghost=(26, 50, 60),
      glow=((.92, .02, .55, (255, 255, 255), 90),), vin=28, vin_renk=(60, 150, 124),
      poster_palet=((222, 40, 62), (0, 150, 150), (250, 190, 40), (246, 140, 160), (70, 120, 200)),
      poster_karart=(255, 255, 255, 0), poster_ton=((255, 255, 255, 0), (255, 255, 255, 0)), poster_alt=60,
      dolu=((222, 40, 62), (255, 120, 130)), tam=((0, 160, 150), (90, 222, 206)), iz=((18, 62, 72), 28),
      cubuk_rad=5, cubuk_h=9,
      ust_cizgi=((0, (222, 40, 62), 255), (.34, (255, 255, 255), 255), (.67, (0, 160, 150), 255), (1, (250, 190, 40), 255)),
      ust_h=5, eyebrow="★  KİŞİSEL KOLEKSİYON  ★", marka_alt="★ listesi", durum_on="★  ")


# ------------------------------------------------------------------ ZARİF & DRAMATİK

_tema("gotik", "Gotik", TEMA_GRUBU, "Koyu bordo ve antik altın, sivri kemerli çerçeveler, vitray gülpencere, mum ışığı",
      sekil="gotik", dekor="gotik", dugme="ince", baslik="kan", zemin_stili="gotik", marka="oynat",
      font=("Palatino Linotype", "Georgia", "Times New Roman"), qrad=0, ikon_yuvarlak=False, dugme_aralik=1.2,
      baslik_aralik=2.0,
      zemin=(14, 6, 10), panel=(28, 11, 18), p1=(200, 158, 84), p2=(168, 30, 52), tehlike=(224, 64, 64),
      bekle=(158, 114, 158), on_p1=(26, 12, 0), metin=(236, 218, 208), soluk=(180, 152, 148),
      cok_soluk=(134, 108, 108), baslik_metin=(244, 224, 192), deger=(226, 180, 104), yazi_ghost=(228, 210, 200),
      glow=((.9, .0, .8, (190, 40, 60), 44), (.1, 1.0, .7, (110, 20, 40), 44), (.5, .5, .5, (220, 150, 60), 10)),
      vin=185,
      poster_palet=((168, 30, 52), (200, 158, 84), (150, 100, 150), (230, 120, 110)),
      poster_karart=(14, 4, 8, 50), poster_ton=((168, 30, 52, 20), (200, 158, 84, 12)), poster_alt=120,
      dolu=((150, 26, 46), (222, 76, 96)), tam=((190, 146, 70), (244, 208, 134)), iz=((200, 158, 84), 26),
      cubuk_rad=0, cubuk_h=6,
      ust_cizgi=((0, (168, 30, 52), 230), (.5, (200, 158, 84), 150), (1, (168, 30, 52), 0)),
      eyebrow="†  KİŞİSEL KOLEKSİYON  †", marka_alt="LİSTESİ")

_tema("steampunk", "Steampunk", TEMA_GRUBU, "Bakır ve pirinç, perçinli paneller, dönen dişli çarklar, buhar çağı",
      sekil="pah", dekor="percin", dugme="percin", baslik="levha", zemin_stili="steam", marka="dis",
      font=("Georgia", "Palatino Linotype", "Segoe UI"),
      font_baslik=("Rockwell", "Georgia", "Palatino Linotype"), qrad=2, ikon_yuvarlak=False, dugme_aralik=1.0,
      zemin=(28, 18, 10), panel=(46, 29, 16), p1=(208, 142, 62), p2=(122, 172, 152), tehlike=(214, 72, 52),
      bekle=(176, 134, 94), on_p1=(32, 16, 0), metin=(238, 220, 188), soluk=(188, 162, 122),
      cok_soluk=(142, 120, 86), baslik_metin=(248, 224, 172), deger=(242, 190, 102), yazi_ghost=(232, 214, 184),
      glow=((.9, .1, .8, (220, 140, 50), 40), (.1, 1.0, .7, (150, 80, 20), 36)), vin=170,
      poster_palet=((208, 142, 62), (122, 172, 152), (176, 100, 60), (232, 200, 130)),
      poster_karart=(24, 12, 4, 46), poster_ton=((208, 142, 62, 18), (122, 172, 152, 10)), poster_alt=120,
      dolu=((176, 106, 40), (242, 192, 102)), tam=((92, 152, 132), (152, 216, 192)), iz=((208, 142, 62), 28),
      cubuk_rad=2, cubuk_h=8, ust_cizgi=((0, (208, 142, 62), 220), (.5, (122, 172, 152), 130), (1, (208, 142, 62), 0)),
      eyebrow="⚙  KİŞİSEL KOLEKSİYON  ⚙", marka_alt="LİSTESİ")


# ------------------------------------------------------------------ DOĞA & ATMOSFER

_tema("okyanus", "Okyanus Derinliği", TEMA_GRUBU, "Lacivert su altı, yükselen baloncuklar, dalgalı akıntı çizgileri, biyolüminesans turkuaz",
      sekil="yuvarlak", kose=1.2, dsekil="kapsul", dekor="yumusak", dugme="cam", baslik="neon", zemin_stili="dalga",
      marka="oynat", font=("Segoe UI", "Bahnschrift"), qrad=10, baslik_aralik=2.0,
      zemin=(2, 14, 28), panel=(7, 29, 52), p1=(0, 222, 200), p2=(86, 154, 255), tehlike=(255, 112, 112),
      bekle=(154, 172, 255), on_p1=(0, 26, 26), metin=(212, 238, 246), soluk=(132, 172, 192),
      cok_soluk=(98, 136, 158), baslik_metin=(234, 250, 255), deger=(112, 242, 226), yazi_ghost=(210, 236, 246),
      glow=((.1, .1, .8, (0, 170, 200), 50), (.9, .9, .8, (0, 80, 170), 52), (.5, .6, .6, (0, 230, 190), 20)), vin=150,
      poster_palet=((0, 222, 200), (86, 154, 255), (170, 130, 255), (255, 140, 150)),
      poster_karart=(0, 10, 24, 36), poster_ton=((0, 222, 200, 14), (86, 154, 255, 16)), poster_alt=120,
      dolu=((0, 172, 192), (112, 242, 232)), tam=((60, 132, 255), (142, 192, 255)), iz=((0, 222, 200), 26),
      cubuk_rad=4, cubuk_h=8,
      ust_cizgi=((0, (0, 222, 200), 200), (.55, (86, 154, 255), 130), (1, (86, 154, 255), 0)),
      eyebrow="KİŞİSEL KOLEKSİYON  ·  DERİNLİK", marka_alt="LİSTESİ")

_tema("orman", "Gece Ormanı", TEMA_GRUBU, "Derin yeşil gece, ağaçların arasından ışık huzmeleri, süzülen ateş böcekleri",
      sekil="yaprak", kose=1.0, dsekil="kapsul", dekor="yumusak", dugme="cam", baslik="golge", zemin_stili="orman",
      motif="yaprak", marka="oynat", font=("Segoe UI", "Bahnschrift"), qrad=10, baslik_aralik=1.5,
      zemin=(6, 16, 12), panel=(12, 31, 23), p1=(192, 236, 112), p2=(92, 202, 152), tehlike=(255, 122, 92),
      bekle=(206, 172, 112), on_p1=(10, 26, 6), metin=(216, 238, 216), soluk=(142, 172, 148),
      cok_soluk=(104, 136, 112), baslik_metin=(238, 250, 228), deger=(208, 242, 132), yazi_ghost=(214, 236, 214),
      glow=((.2, .0, .8, (40, 140, 80), 46), (.9, .9, .7, (20, 90, 60), 44), (.7, .4, .4, (220, 255, 120), 14)),
      vin=165,
      poster_palet=((192, 236, 112), (92, 202, 152), (236, 200, 110), (150, 190, 255)),
      poster_karart=(2, 12, 8, 44), poster_ton=((92, 202, 152, 14), (192, 236, 112, 10)), poster_alt=120,
      dolu=((92, 172, 60), (202, 242, 112)), tam=((50, 172, 132), (122, 232, 192)), iz=((192, 236, 112), 26),
      cubuk_rad=4, cubuk_h=8,
      ust_cizgi=((0, (192, 236, 112), 190), (.5, (92, 202, 152), 120), (1, (92, 202, 152), 0)),
      eyebrow="KİŞİSEL KOLEKSİYON  ·  PATİKA", marka_alt="LİSTESİ")

_tema("kis", "Kış / Buz", TEMA_GRUBU, "Açık buz mavisi, kristal üçgen yüzeyler, kar beyazı paneller, serin ve ferah",
      acik=True, sekil="yuvarlak", kose=1.0, dsekil="kapsul", dekor="cam", dugme="dolgu", baslik="ince", zemin_stili="buzul",
      marka="oynat", font=("Segoe UI", "Bahnschrift"), qrad=8, dugme_aralik=.6, baslik_aralik=2.0,
      zemin=(214, 232, 246), gradyan=((0, (164, 206, 238)), (.6, (214, 232, 246)), (1, (242, 249, 255))),
      panel=(250, 253, 255), p1=(30, 110, 190), p2=(90, 170, 222), tehlike=(200, 50, 70), bekle=(112, 122, 184),
      on_p1=(255, 255, 255), metin=(24, 44, 72), soluk=(78, 100, 130), cok_soluk=(116, 136, 162),
      baslik_metin=(16, 48, 92), deger=(20, 100, 182), yazi_ghost=(24, 52, 90),
      glow=((.9, .0, .8, (255, 255, 255), 90),), vin=26, vin_renk=(120, 160, 204),
      poster_palet=((30, 110, 190), (90, 170, 222), (120, 130, 200), (60, 170, 190)),
      poster_karart=(255, 255, 255, 0), poster_ton=((255, 255, 255, 0), (255, 255, 255, 0)), poster_alt=70,
      dolu=((30, 110, 190), (112, 182, 238)), tam=((60, 170, 190), (132, 226, 236)), iz=((30, 110, 190), 26),
      cubuk_rad=4, cubuk_h=7,
      ust_cizgi=((0, (30, 110, 190), 220), (.5, (90, 170, 222), 130), (1, (90, 170, 222), 0)),
      eyebrow="❄  KİŞİSEL KOLEKSİYON", marka_alt="LİSTESİ")


# ------------------------------------------------------------------ ikinci tema dalgası

_tema("matrix", "Matrix", TEMA_GRUBU, "Siyah zemin, akan yeşil kod yağmuru, terminal başlık, köşeli parantezli düğmeler",
      sekil="keskin", dekor="matrix", dugme="parantez", baslik="terminal", zemin_stili="matrix", marka="terminal",
      font=("Consolas", "Lucida Console", "Courier New"), qrad=0, ikon_yuvarlak=False, dugme_aralik=1.0,
      zemin=(0, 6, 2), panel=(2, 16, 6), p1=(0, 255, 65), p2=(130, 255, 160), tehlike=(255, 70, 70),
      bekle=(80, 190, 110), on_p1=(0, 18, 4), metin=(160, 255, 184), soluk=(70, 190, 100),
      cok_soluk=(40, 140, 70), baslik_metin=(190, 255, 205), deger=(120, 255, 150), yazi_ghost=(160, 255, 184),
      glow=((.5, .0, .9, (0, 200, 60), 30), (.5, 1.1, .8, (0, 120, 40), 30)), vin=170,
      poster_palet=((0, 255, 65), (130, 255, 160), (0, 170, 60)), poster_karart=(0, 14, 2, 90),
      poster_ton=((0, 255, 65, 42), (0, 255, 65, 36)), poster_tarama=True, poster_gri=True, poster_alt=120,
      dolu=((0, 190, 50), (110, 255, 140)), tam=((120, 255, 160), (210, 255, 224)), iz=((0, 255, 65), 24),
      cubuk_rad=0, ust_cizgi=(), qss_girdi="border: 1px solid rgba(0,255,65,140);",
      eyebrow="WAKE UP...  KİŞİSEL KOLEKSİYON", marka_alt="> LİSTESİ", durum_on="> ")

_tema("aurora", "Kuzey Işıkları", TEMA_GRUBU, "Yıldızlı kutup gecesi, yeşil-mor dalgalanan aurora perdeleri, buzlu cam paneller",
      sekil="yuvarlak", kose=1.2, dsekil="kapsul", dekor="cam", dugme="cam", baslik="gradyan", zemin_stili="aurora",
      marka="oynat", font=("Segoe UI", "Bahnschrift"), qrad=10, baslik_aralik=2.0,
      zemin=(4, 10, 24), panel=(10, 24, 46), p1=(100, 242, 178), p2=(168, 126, 255), tehlike=(255, 108, 128),
      bekle=(140, 170, 255), on_p1=(0, 26, 16), metin=(214, 238, 240), soluk=(136, 172, 186),
      cok_soluk=(98, 134, 154), baslik_metin=(236, 252, 250), deger=(130, 246, 196), yazi_ghost=(212, 236, 240),
      glow=((.2, .0, .8, (40, 200, 140), 40), (.85, .1, .8, (130, 80, 230), 44), (.5, 1.0, .6, (20, 60, 140), 40)),
      vin=150,
      poster_palet=((100, 242, 178), (168, 126, 255), (90, 200, 255), (255, 140, 190)),
      poster_karart=(2, 8, 22, 34), poster_ton=((100, 242, 178, 14), (168, 126, 255, 16)), poster_alt=120,
      dolu=((50, 200, 140), (150, 250, 210)), tam=((140, 100, 240), (200, 170, 255)), iz=((100, 242, 178), 26),
      cubuk_rad=4, cubuk_h=8,
      ust_cizgi=((0, (100, 242, 178), 200), (.5, (168, 126, 255), 150), (1, (168, 126, 255), 0)),
      eyebrow="KİŞİSEL KOLEKSİYON  ·  KUTUP GECESİ", marka_alt="LİSTESİ")

_tema("western", "Vahşi Batı", TEMA_GRUBU, "Çöl gün batımı, kaya siluetleri, kaktüs, ahşap tabela paneller, perçinli düğmeler",
      sekil="pah", dekor="tahta", dugme="percin", baslik="levha", zemin_stili="western", marka="oynat",
      font=("Rockwell", "Georgia", "Segoe UI"), font_baslik=("Rockwell Extra Bold", "Rockwell", "Georgia"),
      qrad=3, ikon_yuvarlak=False, dugme_aralik=1.0,
      zemin=(52, 28, 16), panel=(78, 46, 26), p1=(240, 172, 74), p2=(214, 92, 40), tehlike=(226, 70, 50),
      bekle=(190, 150, 100), on_p1=(36, 18, 0), metin=(246, 228, 196), soluk=(206, 176, 136),
      cok_soluk=(158, 130, 96), baslik_metin=(252, 232, 190), deger=(250, 196, 100), yazi_ghost=(240, 222, 190),
      glow=((.75, .65, .9, (240, 130, 40), 40), (.1, 1.0, .7, (120, 50, 20), 36)), vin=160,
      poster_palet=((240, 172, 74), (214, 92, 40), (160, 110, 70), (236, 206, 150)),
      poster_karart=(40, 18, 6, 50), poster_ton=((240, 150, 60, 20), (214, 92, 40, 14)), poster_alt=120,
      dolu=((200, 100, 36), (250, 190, 90)), tam=((120, 160, 90), (180, 214, 140)), iz=((240, 172, 74), 28),
      cubuk_rad=2, cubuk_h=8, ust_cizgi=((0, (240, 172, 74), 220), (.5, (214, 92, 40), 140), (1, (214, 92, 40), 0)),
      eyebrow="★  ARANIYOR: KİŞİSEL KOLEKSİYON  ★", marka_alt="LİSTESİ")

_tema("gameboy", "Game Boy", TEMA_GRUBU, "Yeşilimsi LCD ekran, dört tonluk renk paleti, piksel ızgara, kartuş nostaljisi",
      acik=True, sekil="piksel", dekor="piksel", dugme="piksel", baslik="piksel", zemin_stili="gameboy", marka="oynat",
      font=("Consolas", "Lucida Console", "Courier New"), qrad=0, ikon_yuvarlak=False, dugme_aralik=1.0,
      zemin=(139, 172, 15), panel=(155, 188, 15), p1=(15, 56, 15), p2=(48, 98, 48), tehlike=(110, 40, 20),
      bekle=(60, 100, 40), on_p1=(155, 188, 15), metin=(15, 56, 15), soluk=(40, 84, 30),
      cok_soluk=(60, 106, 40), baslik_metin=(15, 56, 15), deger=(15, 56, 15), yazi_ghost=(15, 56, 15),
      glow=(), vin=40, vin_renk=(48, 98, 48),
      poster_palet=((15, 56, 15), (48, 98, 48), (100, 140, 30)), poster_karart=(155, 188, 15, 30),
      poster_ton=((139, 172, 15, 60), (48, 98, 48, 40)), poster_gri=True, poster_alt=90,
      dolu=((15, 56, 15), (48, 98, 48)), tam=((48, 98, 48), (100, 140, 30)), iz=((15, 56, 15), 36),
      cubuk_rad=0, cubuk_h=8, ust_cizgi=((0, (15, 56, 15), 255), (1, (15, 56, 15), 255)), ust_h=3,
      qss_girdi="border: 2px solid #0F380F; background: rgba(155,188,15,255);",
      eyebrow="KİŞİSEL KOLEKSİYON  ·  LCD", marka_alt="LİSTESİ")

_tema("blueprint", "Mavi Baskı", TEMA_GRUBU, "Mühendislik çizimi: mavi kâğıt, beyaz teknik çizgiler, ölçü halkaları, kartuş tablosu",
      sekil="keskin", dekor="teknik", dugme="ince", baslik="ince", zemin_stili="blueprint", marka="oynat",
      font=("Bahnschrift", "Consolas", "Segoe UI"), qrad=0, ikon_yuvarlak=False, dugme_aralik=1.6, baslik_aralik=4.0,
      zemin=(14, 56, 120), panel=(12, 46, 100), p1=(228, 240, 255), p2=(132, 192, 255), tehlike=(255, 140, 120),
      bekle=(160, 200, 255), on_p1=(10, 40, 90), metin=(214, 232, 255), soluk=(150, 188, 236),
      cok_soluk=(110, 152, 210), baslik_metin=(244, 250, 255), deger=(255, 255, 255), yazi_ghost=(214, 232, 255),
      glow=((.5, .0, .9, (80, 150, 255), 30),), vin=120,
      poster_palet=((228, 240, 255), (132, 192, 255), (180, 210, 255)), poster_karart=(8, 36, 90, 60),
      poster_ton=((132, 192, 255, 40), (14, 56, 120, 40)), poster_gri=True, poster_alt=110,
      dolu=((170, 208, 255), (240, 248, 255)), tam=((100, 170, 255), (180, 220, 255)), iz=((228, 240, 255), 26),
      cubuk_rad=0, cubuk_h=5, ust_cizgi=(),
      eyebrow="PROJE NO. 001  ·  KİŞİSEL KOLEKSİYON", marka_alt="LİSTESİ")

_tema("win95", "Windows 95", TEMA_GRUBU, "Gri kabartmalı pencereler ve düğmeler, lacivert vurgu, 90'ların masaüstü havası",
      acik=True, sekil="keskin", dekor="bevel", dugme="bevel", baslik="duz", zemin_stili="duz", marka="oynat",
      font=("Tahoma", "MS Sans Serif", "Segoe UI"), qrad=0, ikon_yuvarlak=False, dugme_aralik=.2, baslik_aralik=0,
      zemin=(192, 192, 192), panel=(212, 208, 200), p1=(0, 0, 128), p2=(0, 128, 128), tehlike=(170, 0, 20),
      bekle=(90, 90, 130), on_p1=(255, 255, 255), metin=(10, 10, 20), soluk=(70, 70, 76),
      cok_soluk=(110, 110, 116), baslik_metin=(0, 0, 100), deger=(0, 0, 128), yazi_ghost=(20, 20, 40),
      glow=(), vin=0,
      poster_palet=((0, 0, 128), (0, 128, 128), (128, 0, 0), (128, 128, 0)), poster_karart=(255, 255, 255, 0),
      poster_ton=((255, 255, 255, 0), (255, 255, 255, 0)), poster_alt=70,
      dolu=((0, 0, 128), (16, 132, 208)), tam=((0, 128, 128), (60, 190, 190)), iz=((0, 0, 0), 40),
      cubuk_rad=0, cubuk_h=12, cubuk_kenar=(64, 64, 64),
      ust_cizgi=((0, (0, 0, 128), 255), (1, (16, 132, 208), 255)), ust_h=6,
      qss_girdi="border: 2px solid #808080; background: #FFFFFF;",
      eyebrow="C:\\KOLEKSİYON\\DİZİLER", marka_alt="Listesi", durum_on="")

_tema("vista", "Windows Vista", TEMA_GRUBU, "Aero Glass + Aurora: kömür siyahı dumanlı cam paneller, yeşil-camgöbeği ışık şeritleri, parlak cam düğmeler",
      sekil="yuvarlak", kose=.5, dsekil="yuvarlak", dekor="aero", dugme="aero", baslik="golge", zemin_stili="vista",
      marka="oynat", font=("Segoe UI", "Arial"), qrad=6, dugme_aralik=.3, baslik_aralik=.4,
      zemin=(3, 12, 20), gradyan=((0, (2, 8, 16)), (.45, (4, 28, 40)), (.8, (8, 58, 58)), (1, (14, 84, 66))),
      panel=(16, 26, 34), p1=(70, 188, 240), p2=(110, 232, 160), tehlike=(236, 64, 56), bekle=(176, 204, 214),
      on_p1=(2, 22, 38), metin=(244, 250, 252), soluk=(208, 224, 232), cok_soluk=(170, 192, 204),
      baslik_metin=(255, 255, 255), deger=(150, 224, 255), yazi_ghost=(238, 246, 250),
      glow=((.30, .62, .85, (70, 230, 150), 50), (.92, .02, .65, (60, 160, 240), 40)), vin=70, vin_renk=(0, 6, 12),
      poster_palet=((70, 188, 240), (110, 232, 160), (240, 110, 90), (200, 214, 224), (150, 170, 255)),
      dolu=((36, 160, 64), (150, 240, 150)), tam=((30, 150, 214), (140, 224, 252)), iz=((255, 255, 255), 28),
      cubuk_rad=3, cubuk_h=9,
      ust_cizgi=((0, (255, 255, 255), 200), (.5, (130, 230, 180), 140), (1, (130, 230, 180), 0)),
      eyebrow="KİŞİSEL KOLEKSİYON", marka_alt="LİSTESİ")

_tema("solarpunk", "Solarpunk", TEMA_GRUBU, "Aydınlık yeşil-altın tonlar, güneş huzmeleri, sarmaşık çizgisi, doğayla uyumlu gelecek",
      acik=True, sekil="yaprak", kose=1.0, dsekil="kapsul", dekor="yumusak", dugme="dolgu", baslik="duz",
      zemin_stili="solar", motif="yaprak", marka="oynat", font=("Segoe UI", "Bahnschrift"), qrad=10, dugme_aralik=.6,
      zemin=(226, 242, 210), gradyan=((0, (198, 232, 198)), (.6, (232, 246, 212)), (1, (255, 246, 200))),
      panel=(252, 255, 246), p1=(40, 138, 74), p2=(242, 190, 60), tehlike=(206, 70, 50), bekle=(110, 130, 170),
      on_p1=(255, 255, 255), metin=(24, 56, 38), soluk=(76, 108, 88), cok_soluk=(114, 142, 122),
      baslik_metin=(18, 70, 40), deger=(30, 130, 66), yazi_ghost=(26, 62, 42), p1_yazi=(30, 120, 62),
      glow=((.92, .0, .8, (255, 244, 170), 90),), vin=26, vin_renk=(120, 170, 120),
      poster_palet=((40, 138, 74), (242, 190, 60), (60, 170, 170), (230, 120, 90), (130, 180, 70)),
      poster_karart=(255, 255, 255, 0), poster_ton=((255, 255, 255, 0), (255, 255, 255, 0)), poster_alt=60,
      dolu=((40, 138, 74), (130, 206, 120)), tam=((230, 170, 40), (250, 216, 110)), iz=((40, 138, 74), 28),
      cubuk_rad=4, cubuk_h=8,
      ust_cizgi=((0, (40, 138, 74), 230), (.5, (242, 190, 60), 200), (1, (242, 190, 60), 0)),
      eyebrow="KİŞİSEL KOLEKSİYON  ·  GELECEK", marka_alt="LİSTESİ")

_tema("dizel", "Dizel Çelik", TEMA_GRUBU, "Perçinli çelik plakalar, sarı-siyah tehlike şeritleri, endüstriyel sertlik",
      sekil="keskin", dekor="levha", dugme="levha", baslik="levha", zemin_stili="diesel", marka="dis",
      font=("Bahnschrift SemiCondensed", "Bahnschrift", "Segoe UI"), qrad=0, ikon_yuvarlak=False, dugme_aralik=1.2,
      zemin=(26, 28, 30), panel=(42, 45, 48), p1=(240, 192, 30), p2=(176, 182, 186), tehlike=(232, 80, 50),
      bekle=(150, 156, 160), on_p1=(20, 18, 4), metin=(224, 228, 230), soluk=(160, 166, 170),
      cok_soluk=(118, 124, 128), baslik_metin=(244, 246, 246), deger=(250, 208, 70), yazi_ghost=(220, 224, 226),
      glow=((.5, .0, .9, (255, 255, 255), 10),), vin=170,
      poster_palet=((240, 192, 30), (176, 182, 186), (150, 100, 60), (200, 70, 50)),
      poster_karart=(10, 12, 14, 50), poster_ton=((240, 192, 30, 10), (0, 0, 0, 24)), poster_gri=False, poster_alt=120,
      dolu=((214, 166, 20), (250, 216, 80)), tam=((120, 170, 150), (180, 220, 200)), iz=((176, 182, 186), 28),
      cubuk_rad=0, cubuk_h=8, ust_cizgi=(),
      eyebrow="DİKKAT  ·  KİŞİSEL KOLEKSİYON", marka_alt="LİSTESİ")

_tema("gunbatimi", "Gün Batımı", TEMA_GRUBU, "Dağların ardında dilimli dev güneş, sıcak turuncu-pembe gökyüzü, yumuşak cam paneller",
      sekil="yuvarlak", kose=1.1, dsekil="kapsul", dekor="yumusak", dugme="cam", baslik="gradyan", zemin_stili="gunes",
      marka="oynat", font=("Segoe UI", "Bahnschrift"), qrad=10, baslik_aralik=1.5,
      zemin=(40, 14, 46), panel=(58, 22, 62), p1=(255, 196, 80), p2=(244, 76, 116), tehlike=(255, 96, 90),
      bekle=(200, 150, 255), on_p1=(48, 20, 0), metin=(252, 232, 232), soluk=(206, 164, 186),
      cok_soluk=(160, 118, 144), baslik_metin=(255, 244, 232), deger=(255, 210, 120), yazi_ghost=(250, 228, 232),
      glow=((.75, .55, .9, (255, 120, 80), 50), (.1, .0, .7, (150, 50, 160), 40)), vin=150,
      poster_palet=((255, 196, 80), (244, 76, 116), (190, 110, 230), (255, 140, 90)),
      poster_karart=(40, 10, 40, 34), poster_ton=((255, 140, 80, 16), (244, 76, 116, 16)), poster_alt=110,
      dolu=((250, 150, 50), (255, 214, 110)), tam=((244, 76, 116), (255, 150, 176)), iz=((255, 196, 80), 26),
      cubuk_rad=4, cubuk_h=8,
      ust_cizgi=((0, (255, 196, 80), 220), (.5, (244, 76, 116), 150), (1, (244, 76, 116), 0)),
      eyebrow="KİŞİSEL KOLEKSİYON  ·  ALTIN SAAT", marka_alt="LİSTESİ")


def _afis_dogal(t):
    """Afişler kendi renginde görünür: gri çevirme, karartma, renk tonu ve tarama çizgisi yok."""
    t.poster_gri = False
    t.poster_karart = (0, 0, 0, 0)
    t.poster_ton = ((0, 0, 0, 0), (0, 0, 0, 0))
    t.poster_tarama = False
    t.poster_alt = min(t.poster_alt, 56)


for _t in TEMALAR.values():
    _afis_dogal(_t)

VARSAYILAN_TEMA = "cyberpunk"
T = TEMALAR[VARSAYILAN_TEMA]


def tema_uygula(anahtar):
    global T
    T = TEMALAR.get(anahtar) or TEMALAR[VARSAYILAN_TEMA]
    return T


@contextlib.contextmanager
def gecici_tema(t):
    """Önizleme çizimleri için temayı geçici olarak değiştirir (yalnızca arayüz thread'inde)."""
    global T
    eski = T
    T = t
    try:
        yield
    finally:
        T = eski


def tema_ayarini_yukle():
    try:
        with open(TEMA_AYARI, "r", encoding="utf-8") as f:
            ak = json.load(f).get("tema", VARSAYILAN_TEMA)
            return "vista" if ak == "win7" else ak
    except Exception:
        return VARSAYILAN_TEMA


def tema_ayarini_kaydet(anahtar):
    try:
        os.makedirs(VERI_KLASORU, exist_ok=True)
        with open(TEMA_AYARI, "w", encoding="utf-8") as f:
            json.dump({"tema": anahtar}, f)
    except Exception:
        pass


# ----------------------------------------------------------------- renk yardımcıları

def C(rgb, a=255):
    return QColor(int(rgb[0]), int(rgb[1]), int(rgb[2]), int(a))


def karistir(a, b, f):
    return tuple(int(round(a[i] + (b[i] - a[i]) * f)) for i in range(3))


def hx(rgb):
    return "#%02X%02X%02X" % (int(rgb[0]), int(rgb[1]), int(rgb[2]))


def rgba(rgb, a):
    return "rgba(%d,%d,%d,%d)" % (int(rgb[0]), int(rgb[1]), int(rgb[2]), int(a))


def alfa(renk, a):
    c = QColor(*renk) if isinstance(renk, (tuple, list)) else QColor(renk)
    c.setAlpha(int(a))
    return c


def vurgu_yazi(rgb):
    """Vurgu renginden, temanın açık/koyu olmasına göre okunaklı metin tonu üretir."""
    if T.acik:
        return karistir(rgb, (0, 0, 0), .35)
    return karistir(rgb, (255, 255, 255), .45)


# ------------------------------------------------------------------ QSS (stil sayfası)

SABLON = r"""
QWidget { color: @MET@; font-family: @AILE@; font-size: 10pt; }
QLabel { background: transparent; }
QLabel#brandName { color: @P1T@; font-size: 17px; font-weight: 700; }
QLabel#brandSub { color: @P2D@; font-size: 10px; font-weight: 700; }
QLabel#sideCaption { color: @COK@; font-size: 10px; font-weight: 700; padding: 8px 4px 3px; }

QPushButton#navButton { background: transparent; border: none; min-height: 40px; text-align: left; }
QLabel#navText { color: @SOL@; font-size: 9pt; font-weight: 700; }
QLabel#navCount { color: @COK@; font-size: 10pt; font-weight: 700; }
QLabel#navText[uz="true"] { color: @BASLIK@; }
QLabel#navText[sec="true"] { color: @P1T@; }
QLabel#navCount[sec="true"] { color: @P2@; }

QLabel#eyebrow { color: @P2D@; font-size: 11px; font-weight: 700; }
QLabel#pageSubtitle { color: @SOL@; font-size: 10pt; }
QLabel#counter {
    color: @P2L@; background: @P2A10@; border: 1px solid @P2A80@;
    @SOL3@ border-radius: @RAD@; padding: 7px 13px; font-size: 11px; font-weight: 700;
}
QLineEdit {
    color: @BASLIK@; background: @P2A10@; border: 1px solid @P2A70@;
    @SOL3@ border-radius: @RAD@; padding: 10px 14px; min-height: 22px; font-size: 10pt;
    selection-background-color: @P2A90@;
    @GIRDI@
}
QLineEdit:focus { border: 1px solid @P2A210@; @SOL3@ background: @P2A18@; }

QLabel#cardMeta { color: @P2T@; font-size: 11px; font-weight: 700; }
QLabel#cardMeta[bekle="true"] { color: @BEKLE@; }
QLabel#seriesTitle { color: @BASLIK@; font-size: 17px; font-weight: 700; }
QLabel#positionValue { color: @DEGER@; font-size: 13px; font-weight: 700; }
QLabel#progressCaption { color: @SOL@; font-size: 11px; font-weight: 700; }
QLabel#progressCaption[tam="true"] { color: @P2T@; }
QLabel#quickValue { color: @BASLIK@; min-width: 24px; font-size: 13px; font-weight: 800; }
QLabel#controlCaption { color: @COK@; font-size: 11px; font-weight: 800; }

QLabel#sectionTitle { color: @BASLIK@; font-size: 16px; font-weight: 700; @SOL4@ padding-left: 8px; }
QLabel#sectionCount { color: @COK@; font-size: 11px; font-weight: 800; }
QFrame#sectionLine { background: @P2A45@; border: none; max-height: 1px; min-height: 1px; }
QPushButton#hideButton { color: @COK@; background: transparent; border: none; font-size: 11px; font-weight: 700; padding: 5px 8px; }
QPushButton#hideButton:hover { color: @P1T@; }
QLabel#emptyLabel { color: @COK@; font-size: 10pt; padding: 20px; }
QLabel#footerStatus { color: @COK@; font-size: 11px; }

QScrollArea { background: transparent; border: none; }
QWidget#listContainer { background: transparent; }
QScrollBar:vertical { background: @P2A10@; width: 8px; margin: 3px 1px 3px 3px; border-radius: @SRAD@; }
QScrollBar::handle:vertical { background: @P1A110@; border-radius: @SRAD@; min-height: 35px; }
QScrollBar::handle:vertical:hover { background: @P1A200@; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: transparent; }

QMessageBox, QDialog { background: @DZEMIN@; color: @MET@; border: 1px solid @P2A90@; }
QDialog QLabel, QMessageBox QLabel { color: @MET@; }
QSpinBox {
    color: @BASLIK@; background: @P2A10@; border: 1px solid @P2A70@;
    @SOL3@ border-radius: @RAD@; padding: 7px 9px; min-height: 25px;
    @GIRDI@
}
QSpinBox:focus { border: 1px solid @P2A210@; @SOL3@ }
QDialogButtonBox QPushButton, QMessageBox QPushButton {
    color: @P2L@; background: @P2A14@; border: 1px solid @P2A110@;
    border-radius: @RAD@; min-width: 96px; min-height: 32px; font-weight: 700;
}
QDialogButtonBox QPushButton:hover, QMessageBox QPushButton:hover { background: @P2A44@; border-color: @P2@; }
QDialogButtonBox QPushButton:default, QMessageBox QPushButton:default {
    color: @ONP1@; background: @P1@; border: 1px solid @P1@;
}
QDialogButtonBox QPushButton:default:hover, QMessageBox QPushButton:default:hover { background: @P1H@; }
QComboBox, QFontComboBox {
    color: @BASLIK@; background: @P2A10@; border: 1px solid @P2A70@;
    border-radius: @RAD@; padding: 5px 10px; min-height: 22px;
}
QComboBox:hover, QFontComboBox:hover { border-color: @P2A210@; }
QComboBox QAbstractItemView {
    color: @MET@; background: @DZEMIN@; border: 1px solid @P2A90@;
    selection-background-color: @P1A110@; selection-color: @BASLIK@; outline: 0;
}
QSlider::groove:horizontal { height: 4px; background: @P2A45@; border-radius: 2px; }
QSlider::sub-page:horizontal { background: @P1@; border-radius: 2px; }
QSlider::handle:horizontal { background: @P1@; width: 16px; margin: -6px 0; border-radius: 8px; }
QToolTip { color: @BASLIK@; background: @DZEMIN@; border: 1px solid @P1A160@; padding: 6px 8px; }
"""


def stil_uret():
    t = T
    acik = t.acik
    p1, p2 = t.p1, t.p2
    d = {
        "AILE": ", ".join("'%s'" % f for f in t.font),
        "MET": hx(t.metin), "SOL": hx(t.soluk), "COK": hx(t.cok_soluk), "BASLIK": hx(t.baslik_metin),
        "DEGER": hx(t.deger), "P1": hx(p1), "P2": hx(p2), "BEKLE": hx(t.bekle), "ONP1": hx(t.on_p1),
        "P1T": hx(t.p1_yazi or (karistir(p1, (0, 0, 0), .15) if acik else p1)),
        "P2T": hx(karistir(p2, (0, 0, 0), .15) if acik else karistir(p2, (255, 255, 255), .15)),
        "P2D": hx(karistir(p2, (0, 0, 0), .2) if acik else karistir(p2, t.zemin, .15)),
        "P2L": hx(vurgu_yazi(p2)),
        "P1H": hx(karistir(p1, (255, 255, 255), .3)),
        "DZEMIN": hx(karistir(t.zemin, t.panel, .55) if not acik else karistir(t.zemin, (255, 255, 255), .5)),
        "RAD": "%dpx" % t.qrad, "SRAD": "%dpx" % min(4, t.qrad),
        "SOL3": ("border-left: 3px solid %s;" % hx(p1)) if t.sol_serit else "",
        "SOL4": ("border-left: 4px solid %s;" % hx(p1)) if t.sol_serit else "",
        "GIRDI": t.qss_girdi,
    }
    for ad, rgb in (("P1", p1), ("P2", p2)):
        for a in (10, 14, 18, 44, 45, 70, 80, 90, 110, 160, 200, 210):
            d["%sA%d" % (ad, a)] = rgba(rgb, a)
    s = SABLON
    for k in sorted(d, key=len, reverse=True):
        s = s.replace("@" + k + "@", d[k])
    k = yazi_olcegi(t)
    if abs(k - 1.0) > .004:
        def _fs(m):
            v = float(m.group(1)) * k
            return "font-size: %s%s" % ((str(max(1, int(round(v)))) if m.group(2) == "px" else "%.1f" % v), m.group(2))
        s = re.sub(r"font-size:\s*([\d.]+)(px|pt)", _fs, s)
    return s


# ----------------------------------------------------------------- görsel araçlar

_OLCEK_ONBELLEK = {}
_OLCEK_REF = ("Bahnschrift SemiCondensed", "Bahnschrift", "Segoe UI")
_OLCEK_ORNEK = "DİZİ İZLEME LİSTESİ SEZON 02 BÖLÜM 05 Kaldığın yeri kaydet 0123456789"


def _ornek_olcu(aileler):
    f = QFont()
    f.setFamilies(list(aileler))
    f.setPixelSize(40)
    f.setWeight(QFont.DemiBold)
    m = QFontMetricsF(f)
    return m.horizontalAdvance(_OLCEK_ORNEK), m.height()


def yazi_olcegi(t):
    """Her temanın yazı boyutunu Cyberpunk'ınkine eşitler (genişlik ve satır yüksekliği ölçülür)."""
    anahtar = (tuple(t.font), float(t.yazi_olcek))
    v = _OLCEK_ONBELLEK.get(anahtar)
    if v is None:
        try:
            rw, rh = _ornek_olcu(_OLCEK_REF)
            w, h = _ornek_olcu(t.font)
            oto = min(rw / w, rh / h) if w > 0 and h > 0 else 1.0
            oto = max(.66, min(1.12, oto))
        except Exception:
            oto = 1.0
        v = round(oto * float(t.yazi_olcek), 3)
        _OLCEK_ONBELLEK[anahtar] = v
    return v


def fontu(pt=10.0, kalin=QFont.DemiBold, aralik=0.0, px=None, baslik=False):
    f = QFont()
    f.setFamilies(list((T.font_baslik if baslik and T.font_baslik else T.font)))
    k = yazi_olcegi(T)
    if px:
        f.setPixelSize(max(1, int(round(float(px) * k))))
    else:
        f.setPointSizeF(float(pt) * k)
    f.setWeight(kalin)
    if aralik:
        f.setLetterSpacing(QFont.AbsoluteSpacing, aralik)
    return f


# --- şekil motoru: köşe dili temaya göre değişir -----------------------------------

def _kose_noktalari(tur, x, y, kx, ky, k, ters):
    """(x,y) köşe noktası, (kx,ky) içe doğru yön. Köşenin iki ucu A=(x,y+ky*k) ve B=(x+kx*k,y)."""
    A = (x, y + ky * k)
    B = (x + kx * k, y)
    if tur == "kesik":
        pts = [A, B]
    elif tur == "oyuk":                      # içbükey (oyma) köşe
        pts = [(x + kx * k * math.sin(i * math.pi / 20), y + ky * k * math.cos(i * math.pi / 20)) for i in range(11)]
    elif tur == "yuvarlak":                  # dışbükey yuvarlak köşe
        cx, cy = x + kx * k, y + ky * k
        pts = [(cx - kx * k * math.cos(i * math.pi / 20), cy - ky * k * math.sin(i * math.pi / 20)) for i in range(11)]
    elif tur.startswith("basamak"):          # merdiven köşe (deco: 2 basamak, piksel: 1)
        n = int(tur[-1])
        s = k / n
        px, py = x, y + ky * k
        pts = [(px, py)]
        for _ in range(n):
            px += kx * s
            pts.append((px, py))
            py -= ky * s
            pts.append((px, py))
    else:
        pts = [(x, y)]
    if ters:
        pts.reverse()
    return pts


_TUR = {"kesik": "kesik", "oyuk": "oyuk", "yuvarlak": "yuvarlak", "deco": "basamak2", "piksel": "basamak1",
        "pah": "kesik", "yaprak": "yuvarlak"}


def sekil_yolu(r, k, koseler=("tr", "bl"), sekil=None):
    """Temanın köşe diline göre kapalı yol üretir."""
    sekil = sekil or T.sekil
    r = QRectF(r)
    k = max(0.0, min(k * T.kose, min(r.width(), r.height()) / 2.2))
    yol = QPainterPath()
    if sekil == "kapsul":
        yol.addRoundedRect(r, r.height() / 2, r.height() / 2)
        return yol
    if sekil == "keskin" or k < 1:
        yol.addRect(r)
        return yol
    l, t, rr, b = r.left(), r.top(), r.right(), r.bottom()
    if sekil == "gotik":                     # sivri kemer: üst kenar ortada tepe yapar
        pk = min(k * .6, r.height() * .2)
        pts = [(l, b), (l, t + k + pk), (l + k, t + pk), (r.center().x(), t), (rr - k, t + pk), (rr, t + k + pk), (rr, b)]
        yol.moveTo(QPointF(*pts[0]))
        for q in pts[1:]:
            yol.lineTo(QPointF(*q))
        yol.closeSubpath()
        return yol
    if sekil == "kesik":
        tur = ("kesik",) * 4
        aktif = koseler
        ks = (k,) * 4
    elif sekil == "kagit":                   # katlanmış köşe: yalnızca sağ üst kesik
        tur = ("kesik",) * 4
        aktif = ("tr",)
        ks = (k,) * 4
    elif sekil == "yaprak":
        tur = ("yuvarlak",) * 4
        aktif = ("tl", "tr", "br", "bl")
        ks = (k, k * .3, k, k * .3)
    else:
        tur = (_TUR.get(sekil, "yuvarlak"),) * 4
        aktif = ("tl", "tr", "br", "bl")
        ks = (k * .7,) * 4 if sekil == "pah" else (k,) * 4
    pts = []
    for i, (ad, x, y, kx, ky, ters) in enumerate((("tl", l, t, 1, 1, False), ("tr", rr, t, -1, 1, True),
                                                  ("br", rr, b, -1, -1, False), ("bl", l, b, 1, -1, True))):
        pts += _kose_noktalari(tur[i] if ad in aktif else "duz", x, y, kx, ky, ks[i], ters)
    yol.moveTo(QPointF(*pts[0]))
    for q in pts[1:]:
        yol.lineTo(QPointF(*q))
    yol.closeSubpath()
    return yol


def dugme_yolu(r, kes):
    t = T
    if t.dsekil == "kesik":
        return sekil_yolu(r, kes, ("tl", "br"), "kesik")
    return sekil_yolu(r, kes, ("tl", "br"), t.dsekil)


def disli_yol(cx, cy, ro, ri, n, donus=0.0, delik=0.0):
    """Dişli çark (steampunk). delik>0 ise ortasında delik açılır."""
    yol = QPainterPath()
    per = 2 * math.pi / n
    pts = []
    for i in range(n):
        a = donus + i * per
        for f, rad in ((-.22, ri), (-.12, ro), (.12, ro), (.22, ri)):
            pts.append((cx + rad * math.cos(a + f * per * 1.9), cy + rad * math.sin(a + f * per * 1.9)))
    yol.moveTo(QPointF(*pts[0]))
    for q in pts[1:]:
        yol.lineTo(QPointF(*q))
    yol.closeSubpath()
    if delik > 0:
        yol.addEllipse(QPointF(cx, cy), delik, delik)
    yol.setFillRule(Qt.OddEvenFill)
    return yol


def percin_ciz(p, x, y, r, renk):
    """Küçük metal perçin: koyu kenar + açık vurgu."""
    p.setPen(QPen(C(karistir(renk, (0, 0, 0), .6), 200), 1))
    p.setBrush(C(renk))
    p.drawEllipse(QPointF(x, y), r, r)
    p.setPen(Qt.NoPen)
    p.setBrush(C(karistir(renk, (255, 255, 255), .6), 200))
    p.drawEllipse(QPointF(x - r * .3, y - r * .3), r * .38, r * .38)


def yildiz_yolu(cx, cy, r1, r2, n, donus=-math.pi / 2):
    """n köşeli yıldız (n=4: parıltı, n=5: şerif yıldızı)."""
    yol = QPainterPath()
    for i in range(n * 2):
        rad = r1 if i % 2 == 0 else r2
        a = donus + i * math.pi / n
        q = QPointF(cx + rad * math.cos(a), cy + rad * math.sin(a))
        if i == 0:
            yol.moveTo(q)
        else:
            yol.lineTo(q)
    yol.closeSubpath()
    return yol


# ------------------------------------------------------------ kullanıcı temaları (oluştur / düzenle / sil)

SEKILLER = (("Kesik köşe", "kesik"), ("Yuvarlak", "yuvarlak"), ("Keskin (dik köşe)", "keskin"), ("Yaprak", "yaprak"),
            ("Art Deco merdiven", "deco"), ("Piksel blok", "piksel"), ("Oyma (içbükey)", "oyuk"), ("Pah (kırpık)", "pah"),
            ("Sivri kemer", "gotik"), ("Katlanmış kâğıt", "kagit"))
DUGME_SEKILLERI = (("Panel şekliyle aynı", ""), ("Kapsül (hap)", "kapsul")) + SEKILLER
DEKORLAR = (("Siber çerçeve", "cyber"), ("Buzlu cam", "cam"), ("Yumuşak parıltı", "yumusak"), ("İnce çizgi", "ince"),
            ("Köşeli parantez", "parantez"), ("Perçinli pirinç", "percin"), ("Art Deco çift çizgi", "deco"),
            ("Win95 kabartma", "bevel"), ("Piksel çerçeve", "piksel"), ("Çelik levha", "levha"), ("Film", "film"),
            ("Gotik", "gotik"), ("Ahşap tabela", "tahta"), ("Atom çağı", "atom"), ("Kâğıt", "kagit"),
            ("Matrix", "matrix"), ("Teknik çizim", "teknik"), ("Mühür", "mohr"), ("Yörünge", "yorunge"), ("Aero cam", "aero"), ("Çizgi film", "cizgi"))
DUGMELER = (("Neon tonlu", "tint"), ("Cam", "cam"), ("Düz dolgu", "dolgu"), ("İnce çizgi", "ince"),
            ("Köşeli parantez", "parantez"), ("Perçinli", "percin"), ("Kabartma (Win95)", "bevel"), ("Piksel", "piksel"),
            ("Çelik levha", "levha"), ("Art Deco", "deco"), ("Atom kapsül", "atom"), ("Aero cam", "aero"), ("Çizgi film", "cizgi"))
BASLIKLAR = (("Glitch", "glitch"), ("Düz", "duz"), ("İnce", "ince"), ("Gradyan", "gradyan"), ("Neon parıltı", "neon"),
             ("Gölgeli", "golge"), ("Art Deco", "deco"), ("3D", "3d"), ("Piksel", "piksel"), ("Levha şeritli", "levha"),
             ("Terminal", "terminal"), ("Kanlı", "kan"), ("Yıldızlı", "yildiz"), ("Retro", "retro"), ("El yazısı", "karala"), ("Çizgi film", "cizgi"))
ZEMINLER = (("Düz renk", "duz"), ("Izgara (siber)", "cyber"), ("Kuzey ışıkları", "aurora"), ("Dalgalar", "dalga"),
            ("Gün batımı", "gunes"), ("Orman", "orman"), ("Sakura yaprakları", "sakura"), ("Film greni", "noir"),
            ("Terminal tarama", "terminal"), ("VHS kaset", "vhs"), ("Windows Vista Aurora", "vista"), ("Sinema ışığı", "film"), ("Art Deco ışınlar", "deco"),
            ("Buz kristalleri", "buzul"), ("Dişliler", "steam"), ("Çelik plaka", "diesel"), ("Solarpunk", "solar"),
            ("Vaporwave ufuk", "vapor"), ("Piksel yıldız", "piksel"), ("Vitray", "gotik"), ("Çöl", "western"),
            ("Atom yörüngeleri", "atom"), ("Defter çizgileri", "defter"), ("Kod yağmuru", "matrix"),
            ("Mavi baskı", "blueprint"), ("LCD ızgara", "gameboy"), ("Uzay", "kozmos"), ("Dalga deseni", "ukiyo"), ("Çizgi film gökyüzü", "cizgi"))
MOTIFLER = (("Yok", ""), ("Çiçek", "cicek"), ("Yaprak", "yaprak"))
MARKALAR = (("Blok + oynat", "oynat"), ("Dişli çark", "dis"), ("Neon blok", "neon"), ("Terminal ekranı", "terminal"),
            ("Film makarası", "noir"), ("Film karesi", "film"), ("Defter", "defter"), ("Gezegen", "gezegen"),
            ("Çizgi film", "cizgi"))
IKON_UCLARI = (("Yuvarlak uçlu çizgiler", "1"), ("Köşeli uçlu çizgiler", "0"))
RENK_ALANLARI = (("p1", "Ana vurgu"), ("p2", "İkincil vurgu"), ("zemin", "Arka plan"), ("panel", "Panel / kart"),
                 ("metin", "Yazı rengi"), ("tehlike", "Silme / uyarı"), ("bekle", "Bekleyen dizi"))


def _parlaklik(c):
    return .299 * c[0] + .587 * c[1] + .114 * c[2]


def tema_spec(t):
    """Bir temanın düzenlenebilir özetini (renkler + şekil seçimleri) çıkarır."""
    if t.ozel and getattr(t, "spec", None):
        return json.loads(json.dumps(t.spec))
    return dict(
        ad="Yeni Tema", sablon=t.anahtar, p1=list(t.p1), p2=list(t.p2), zemin=list(t.zemin), panel=list(t.panel),
        metin=list(t.metin), tehlike=list(t.tehlike), bekle=list(t.bekle), sekil=t.sekil,
        dsekil=(t.dsekil if t.dsekil != t.sekil else ""), kose=float(t.kose), dekor=t.dekor, dugme=t.dugme,
        baslik=t.baslik, zemin_stili=t.zemin_stili, font=t.font[0], marka=t.marka,
        ikon_yuvarlak="1" if t.ikon_yuvarlak else "0", motif=t.motif or "")


def ozel_tema_olustur(spec, anahtar="onizleme"):
    """Seçimlerden tam bir Tema üretir; diğer tüm tonlar (soluk yazı, düğme gradyanları, parıltılar) otomatik türetilir."""
    sab = TEMALAR.get(spec.get("sablon")) or TEMALAR[VARSAYILAN_TEMA]
    kw = {k: v for k, v in sab.__dict__.items() if k not in ("anahtar", "ad", "grup", "aciklama", "spec")}
    c = {k: tuple(int(x) for x in spec[k]) for k, _ in RENK_ALANLARI}
    p1, p2, zemin, panel, metin = c["p1"], c["p2"], c["zemin"], c["panel"], c["metin"]
    acik = _parlaklik(zemin) > 150
    beyaz, siyah = (255, 255, 255), (0, 0, 0)
    sekil = spec.get("sekil", "yuvarlak")
    keskin = sekil in ("kesik", "keskin", "deco", "piksel", "gotik", "pah")
    dekor = spec.get("dekor", "cam")
    fam = spec.get("font") or "Segoe UI"
    kw.update(
        ozel=True, acik=acik, sekil=sekil, dsekil=(spec.get("dsekil") or None), kose=float(spec.get("kose", 1.0)),
        dekor=dekor, dugme=spec.get("dugme", "cam"), baslik=spec.get("baslik", "duz"),
        zemin_stili=spec.get("zemin_stili", "duz"), font=(fam, "Segoe UI", "Arial"), font_baslik=None,
        marka=spec.get("marka", "oynat"), ikon_yuvarlak=(spec.get("ikon_yuvarlak", "1") == "1"),
        motif=(spec.get("motif") or None), qrad=0 if keskin else 10, sol_serit=(sekil == "kesik"), qss_girdi="",
        gradyan=None, zemin=zemin, panel=panel, p1=p1, p2=p2, tehlike=c["tehlike"], bekle=c["bekle"], metin=metin,
        soluk=karistir(metin, zemin, .38), cok_soluk=karistir(metin, zemin, .6),
        baslik_metin=karistir(metin, siyah if acik else beyaz, .4),
        deger=karistir(p1, siyah if acik else beyaz, .15 if acik else .2), yazi_ghost=metin,
        on_p1=(10, 10, 14) if _parlaklik(p1) > 140 else (255, 255, 255),
        glow=((.08, .05, .75, p2, 70 if acik else 46), (.95, .9, .65, p1, 60 if acik else 38)),
        vin=50 if acik else 140, vin_renk=karistir(zemin, siyah, .35) if acik else (0, 0, 0),
        poster_palet=(p1, p2, c["bekle"], c["tehlike"], karistir(p1, p2, .5)),
        poster_karart=(255, 255, 255, 0) if acik else (4, 8, 14, 70),
        poster_ton=(p2 + (24,), p1 + (28,)), poster_tarama=dekor in ("cyber", "parantez", "matrix"), poster_gri=False,
        dolu=(karistir(p1, siyah, .2), karistir(p1, beyaz, .3)), tam=(karistir(p2, siyah, .1), karistir(p2, beyaz, .35)),
        iz=(p2, 30), cubuk_rad=0 if keskin else 3, cubuk_h=8, ust_cizgi=None, ust_h=2,
        dugme_aralik=.8, baslik_aralik=1.5, baslik_px=36,
        eyebrow="KİŞİSEL KOLEKSİYON", marka_alt="LİSTESİ", durum_on="")
    t = Tema(anahtar, spec.get("ad") or "Özel Tema", OZEL_GRUP, "Kendi oluşturduğun tema", **kw)
    _afis_dogal(t)
    t.spec = spec
    return t


def ozel_temalari_yukle():
    try:
        with open(OZEL_TEMALAR, "r", encoding="utf-8") as f:
            ham = json.load(f)
    except Exception:
        return
    for k, spec in (ham.items() if isinstance(ham, dict) else []):
        try:
            if isinstance(spec, dict):
                if spec.get("sablon") == "win7":
                    spec["sablon"] = "vista"
                if spec.get("zemin_stili") == "win7":
                    spec["zemin_stili"] = "vista"
            TEMALAR[k] = ozel_tema_olustur(spec, k)
        except Exception:
            continue


def _ozel_yaz():
    try:
        os.makedirs(VERI_KLASORU, exist_ok=True)
        with open(OZEL_TEMALAR, "w", encoding="utf-8") as f:
            json.dump({k: t.spec for k, t in TEMALAR.items() if t.ozel}, f, ensure_ascii=False, indent=1)
    except Exception:
        pass


def ozel_tema_kaydet(spec, anahtar=None):
    anahtar = anahtar or "ozel_%x" % int(time.time() * 1000)
    TEMALAR[anahtar] = ozel_tema_olustur(spec, anahtar)
    _ozel_yaz()
    return anahtar


def ozel_tema_sil(anahtar):
    t = TEMALAR.get(anahtar)
    if t is not None and t.ozel:
        del TEMALAR[anahtar]
        _ozel_yaz()


def ikon_ciz(p, ad, r, renk, kalinlik=2.2):
    """Vektör ikonlar (24x24 ızgarada, keskin uçlu çizgiler). Yazı tipine bağlı değildir."""
    p.save()
    p.setRenderHint(QPainter.Antialiasing)
    p.translate(r.x(), r.y())
    p.scale(r.width() / 24.0, r.height() / 24.0)
    yv = T.ikon_yuvarlak
    p.setPen(QPen(renk, kalinlik, Qt.SolidLine, Qt.RoundCap if yv else Qt.SquareCap,
                  Qt.RoundJoin if yv else Qt.MiterJoin))
    p.setBrush(Qt.NoBrush)

    def L(a, b, c, d):
        p.drawLine(QPointF(a, b), QPointF(c, d))

    def poli(*nk, kapali=False):
        y = QPainterPath(QPointF(*nk[0]))
        for q in nk[1:]:
            y.lineTo(QPointF(*q))
        if kapali:
            y.closeSubpath()
        p.drawPath(y)

    if ad == "tum":
        for x, y in ((3, 3), (14, 3), (3, 14), (14, 14)):
            p.drawRect(QRectF(x, y, 7, 7))
    elif ad == "izle":
        poli((7, 4), (19, 12), (7, 20), kapali=True)
    elif ad == "bekle":
        L(6, 3, 18, 3)
        L(6, 21, 18, 21)
        poli((7, 3), (7, 7), (12, 12), (7, 17), (7, 21))
        poli((17, 3), (17, 7), (12, 12), (17, 17), (17, 21))
    elif ad == "film":
        p.drawRect(QRectF(4, 5, 16, 14))
        L(8, 5, 8, 19)
        L(16, 5, 16, 19)
        L(4, 10, 8, 10)
        L(4, 14, 8, 14)
        L(16, 10, 20, 10)
        L(16, 14, 20, 14)
    elif ad in ("ekle", "arti"):
        L(12, 4, 12, 20)
        L(4, 12, 20, 12)
    elif ad == "eksi":
        L(4, 12, 20, 12)
    elif ad == "sil":
        L(6, 6, 18, 18)
        L(18, 6, 6, 18)
    elif ad == "tasi":
        L(6, 18, 18, 6)
        poli((8, 6), (18, 6), (18, 16))
    elif ad == "iceri":
        L(12, 3, 12, 14)
        poli((7, 9), (12, 14), (17, 9))
        poli((4, 15), (4, 21), (20, 21), (20, 15))
    elif ad == "kopya":
        p.drawRect(QRectF(8, 8, 13, 13))
        poli((4, 16), (4, 4), (16, 4), (16, 8))
    elif ad == "geri":
        poli((9, 5), (4, 10), (9, 15))
        yol = QPainterPath(QPointF(4, 10))
        yol.lineTo(15, 10)
        yol.arcTo(QRectF(9, 10, 12, 11), 90, -180)
        yol.lineTo(10, 21)
        p.drawPath(yol)
    elif ad == "ara":
        p.drawEllipse(QPointF(10.5, 10.5), 6.5, 6.5)
        L(15.5, 15.5, 21, 21)
    elif ad == "ayar":
        p.drawEllipse(QPointF(12, 12), 3.2, 3.2)
        p.drawEllipse(QPointF(12, 12), 6.6, 6.6)
        for i in range(8):
            a = math.radians(i * 45)
            L(12 + 6.6 * math.cos(a), 12 + 6.6 * math.sin(a), 12 + 9.6 * math.cos(a), 12 + 9.6 * math.sin(a))
    p.restore()


def ikon_pixmap(ad, renk, boyut=18):
    dpr = 2
    px = QPixmap(boyut * dpr, boyut * dpr)
    px.setDevicePixelRatio(dpr)
    px.fill(Qt.transparent)
    p = QPainter(px)
    ikon_ciz(p, ad, QRectF(0, 0, boyut, boyut), renk)
    p.end()
    return px


def _marka_ucgen(ana, dx=0.0):
    tri = QPainterPath(QPointF(ana.x() + ana.width() * (.39 + dx), ana.y() + ana.height() * .27))
    tri.lineTo(QPointF(ana.x() + ana.width() * (.74 + dx), ana.y() + ana.height() * .50))
    tri.lineTo(QPointF(ana.x() + ana.width() * (.39 + dx), ana.y() + ana.height() * .73))
    tri.closeSubpath()
    return tri


def _marka_neon(p, ana, r):
    t = T
    d = r.width() * .055
    kes = ana.width() * .27
    govde = ana.adjusted(0, 0, -d, -d)
    lw = max(1.0, r.width() * .028)
    p.setBrush(Qt.NoBrush)
    p.setPen(QPen(C(t.p2, 235), lw))
    p.drawPath(sekil_yolu(govde.translated(d, d), kes, ("tl", "br"), "kesik"))
    yol = sekil_yolu(govde, kes, ("tl", "br"), "kesik")
    p.fillPath(yol, C(t.p1))
    p.save()
    p.setClipPath(yol)
    p.fillRect(QRectF(govde.left(), govde.top() + govde.height() * .70, govde.width(), govde.height() * .05), C(t.p2, 215))
    p.fillRect(QRectF(govde.left(), govde.top() + govde.height() * .80, govde.width() * .6, govde.height() * .03), C(t.tehlike, 210))
    p.restore()
    tri = _marka_ucgen(govde)
    g = d * .8
    p.fillPath(tri.translated(-g, 0), C(t.tehlike, 170))
    p.fillPath(tri.translated(g, 0), C(t.p2, 170))
    p.fillPath(tri, C(t.on_p1))


def _marka_terminal(p, ana, r):
    t = T
    lw = max(1.2, r.width() * .045)
    yol = QPainterPath()
    yol.addRect(ana)
    p.fillPath(yol, C(t.zemin))
    p.save()
    p.setClipPath(yol)
    p.setPen(QPen(C((0, 0, 0), 110), max(1.0, r.width() * .012)))
    y, adim = ana.top() + 1, max(2.0, r.width() * .05)
    while y < ana.bottom():
        p.drawLine(QPointF(ana.left(), y), QPointF(ana.right(), y))
        y += adim
    p.restore()
    p.setBrush(Qt.NoBrush)
    p.setPen(QPen(C(t.p1), lw, Qt.SolidLine, Qt.SquareCap, Qt.MiterJoin))
    p.drawRect(ana.adjusted(lw / 2, lw / 2, -lw / 2, -lw / 2))
    ch = QPainterPath(QPointF(ana.x() + ana.width() * .24, ana.y() + ana.height() * .30))
    ch.lineTo(QPointF(ana.x() + ana.width() * .46, ana.y() + ana.height() * .50))
    ch.lineTo(QPointF(ana.x() + ana.width() * .24, ana.y() + ana.height() * .70))
    p.setPen(QPen(C(t.p1), lw * 1.3, Qt.SolidLine, Qt.SquareCap, Qt.MiterJoin))
    p.drawPath(ch)
    p.drawLine(QPointF(ana.x() + ana.width() * .54, ana.y() + ana.height() * .71),
               QPointF(ana.x() + ana.width() * .76, ana.y() + ana.height() * .71))


def _marka_noir(p, ana, r):
    t = T
    lw = max(1.0, r.width() * .028)
    c = ana.center()
    R = ana.width() * .5 - lw
    p.setPen(QPen(C(t.p2), lw))
    p.setBrush(C((12, 12, 14)))
    p.drawEllipse(c, R, R)
    p.setPen(Qt.NoPen)
    p.setBrush(C(t.p1))
    p.drawEllipse(c, R * .90, R * .90)
    p.setBrush(C((12, 12, 14)))
    for i in range(5):
        a = -math.pi / 2 + i * 2 * math.pi / 5
        p.drawEllipse(QPointF(c.x() + R * .56 * math.cos(a), c.y() + R * .56 * math.sin(a)), R * .17, R * .17)
    p.drawEllipse(c, R * .20, R * .20)
    p.setBrush(C(t.p1))
    p.drawEllipse(c, R * .07, R * .07)


def _marka_film(p, ana, r):
    t = T
    yol = QPainterPath()
    rad = ana.width() * .22
    yol.addRoundedRect(ana, rad, rad)
    g = QLinearGradient(ana.topLeft(), ana.bottomRight())
    g.setColorAt(0, C(karistir(t.p1, (255, 255, 255), .12)))
    g.setColorAt(1, C(karistir(t.p1, (0, 0, 0), .38)))
    p.fillPath(yol, g)
    p.save()
    p.setClipPath(yol)
    p.setPen(Qt.NoPen)
    p.setBrush(C((0, 0, 0), 80))
    n = 5
    hh = ana.height() * .085
    bosluk = (ana.height() - n * hh) / (n + 1)
    gw = ana.width() * .07
    for i in range(n):
        y = ana.top() + bosluk + i * (hh + bosluk)
        for x in (ana.left() + ana.width() * .07, ana.right() - ana.width() * .07 - gw):
            p.drawRoundedRect(QRectF(x, y, gw, hh), 1.2, 1.2)
    p.restore()
    tri = _marka_ucgen(ana)
    p.fillPath(tri.translated(ana.width() * .012, ana.height() * .02), C((0, 0, 0), 90))
    p.fillPath(tri, C((255, 255, 255)))


def _marka_defter(p, ana, r):
    t = T
    lw = max(1.0, r.width() * .028)
    sayfa = sekil_yolu(ana.adjusted(ana.width() * .13, 0, 0, 0), ana.width() * .20, ("tr",), "kagit")
    p.fillPath(sayfa, C((255, 252, 242)))
    p.setBrush(Qt.NoBrush)
    p.setPen(QPen(C(t.p1), lw, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    p.drawPath(sayfa)
    p.setPen(QPen(C((110, 150, 214), 210), lw * .6))
    for i in range(3):
        y = ana.top() + ana.height() * (.46 + .15 * i)
        p.drawLine(QPointF(ana.left() + ana.width() * .32, y), QPointF(ana.right() - ana.width() * .12, y))
    p.setPen(QPen(C(t.p1), lw * 1.1, Qt.SolidLine, Qt.RoundCap))
    for i in range(4):
        y = ana.top() + ana.height() * (.17 + .21 * i)
        p.drawLine(QPointF(ana.left() + ana.width() * .03, y), QPointF(ana.left() + ana.width() * .23, y))
    tik = QPainterPath(QPointF(ana.x() + ana.width() * .36, ana.y() + ana.height() * .27))
    tik.lineTo(QPointF(ana.x() + ana.width() * .46, ana.y() + ana.height() * .36))
    tik.lineTo(QPointF(ana.x() + ana.width() * .66, ana.y() + ana.height() * .14))
    p.setPen(QPen(C(t.p2), lw * 1.7, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    p.drawPath(tik)


def _marka_gezegen(p, ana, r):
    t = T
    yol = QPainterPath()
    rad = ana.width() * .26
    yol.addRoundedRect(ana, rad, rad)
    g = QLinearGradient(ana.topLeft(), ana.bottomRight())
    g.setColorAt(0, C((34, 24, 84)))
    g.setColorAt(1, C((4, 4, 20)))
    p.fillPath(yol, g)
    p.save()
    p.setClipPath(yol)
    rnd = random.Random(4)
    p.setPen(Qt.NoPen)
    for _ in range(10):
        p.setBrush(C((255, 255, 255), rnd.randint(110, 230)))
        s = r.width() * rnd.choice((.010, .015, .021))
        p.drawEllipse(QPointF(ana.left() + ana.width() * rnd.uniform(.08, .92),
                              ana.top() + ana.height() * rnd.uniform(.08, .92)), s, s)
    R = ana.width() * .26
    p.translate(ana.center())
    p.rotate(-22)
    p.setBrush(Qt.NoBrush)
    p.setPen(QPen(C(t.p2, 150), r.width() * .05))
    p.drawEllipse(QPointF(0, 0), R * 1.75, R * .5)
    gp = QRadialGradient(-R * .3, -R * .3, R * 1.4)
    gp.setColorAt(0, C(karistir(t.p1, (255, 255, 255), .4)))
    gp.setColorAt(1, C(karistir(t.p1, (0, 0, 0), .55)))
    p.setPen(Qt.NoPen)
    p.setBrush(gp)
    p.drawEllipse(QPointF(0, 0), R, R)
    p.setBrush(Qt.NoBrush)
    p.setPen(QPen(C(t.p2, 235), r.width() * .05))
    p.drawArc(QRectF(-R * 1.75, -R * .5, R * 3.5, R * 1.0), 180 * 16, 180 * 16)
    p.restore()
    p.setBrush(Qt.NoBrush)
    p.setPen(QPen(C(t.p2, 170), max(1.0, r.width() * .02)))
    p.drawPath(yol)


def _marka_cizgi(p, ana, r):
    t = T
    ink = C(t.baslik_metin)
    lw = max(1.5, r.width() * .055)
    d = r.width() * .07
    rad = ana.width() * .28
    govde = ana.adjusted(lw * .4, lw * .4, -d - lw * .4, -d - lw * .4)
    gol = QPainterPath()
    gol.addRoundedRect(govde.translated(d, d), rad, rad)
    p.fillPath(gol, ink)
    yol = QPainterPath()
    yol.addRoundedRect(govde, rad, rad)
    p.fillPath(yol, C(t.p1))
    p.setBrush(Qt.NoBrush)
    p.setPen(QPen(C((255, 255, 255), 200), lw * .7, Qt.SolidLine, Qt.RoundCap))
    p.drawArc(QRectF(govde.left() + govde.width() * .10, govde.top() + govde.height() * .10,
                     govde.width() * .30, govde.height() * .30), 100 * 16, 80 * 16)
    p.setPen(QPen(ink, lw, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    p.drawPath(yol)
    tri = _marka_ucgen(govde)
    p.setBrush(C((255, 255, 255)))
    p.setPen(QPen(ink, lw * .9, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    p.drawPath(tri)
    p.setBrush(C(t.p2))
    p.setPen(QPen(ink, lw * .6, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    p.drawPath(yildiz_yolu(govde.right() - govde.width() * .13, govde.top() + govde.height() * .15,
                           govde.width() * .15, govde.width() * .05, 4))


_MARKA_CIZ = {"neon": _marka_neon, "terminal": _marka_terminal, "noir": _marka_noir, "film": _marka_film,
              "defter": _marka_defter, "gezegen": _marka_gezegen, "cizgi": _marka_cizgi}


def marka_ciz(p, r):
    """Uygulama simgesi: temanın köşe diliyle blok + 'oynat'; steampunk'ta dişli çark."""
    t = T
    p.setRenderHint(QPainter.Antialiasing)
    d = r.width() * 0.06
    ana = QRectF(r.x() + d * .5, r.y() + d * .5, r.width() - d * 2, r.height() - d * 2)
    kes = ana.width() * .27
    p.setBrush(Qt.NoBrush)
    tri = QPainterPath(QPointF(ana.x() + ana.width() * .39, ana.y() + ana.height() * .27))
    tri.lineTo(ana.x() + ana.width() * .75, ana.y() + ana.height() * .50)
    tri.lineTo(ana.x() + ana.width() * .39, ana.y() + ana.height() * .73)
    tri.closeSubpath()
    if t.marka in _MARKA_CIZ:
        _MARKA_CIZ[t.marka](p, ana, r)
        return
    if t.marka == "dis":
        cx, cy = ana.center().x(), ana.center().y()
        ro = ana.width() * .5
        g = QLinearGradient(ana.topLeft(), ana.bottomRight())
        g.setColorAt(0, C(karistir(t.p1, (255, 255, 255), .35)))
        g.setColorAt(1, C(karistir(t.p1, (0, 0, 0), .3)))
        p.setPen(QPen(C(karistir(t.p1, (0, 0, 0), .65)), max(1.0, r.width() * .02)))
        p.setBrush(g)
        p.drawPath(disli_yol(cx, cy, ro, ro * .8, 10, .1))
        p.setBrush(C(karistir(t.panel, (0, 0, 0), .35)))
        p.setPen(QPen(C(t.p2), max(1.0, r.width() * .022)))
        p.drawEllipse(QPointF(cx, cy), ro * .6, ro * .6)
        p.setPen(Qt.NoPen)
        p.fillPath(tri, C(karistir(t.p1, (255, 255, 255), .25)))
        return
    p.setPen(QPen(alfa(t.p2, 215), max(1.0, r.width() * 0.028)))
    p.drawPath(sekil_yolu(ana.translated(d, d), kes, ("tl", "br")))
    p.setPen(Qt.NoPen)
    p.fillPath(sekil_yolu(ana, kes, ("tl", "br")), C(t.p1))
    p.fillPath(tri, C(t.on_p1))


def simge_olustur():
    px = QPixmap(256, 256)
    px.fill(Qt.transparent)
    p = QPainter(px)
    marka_ciz(p, QRectF(0, 0, 256, 256))
    p.end()
    return QIcon(px)


def baslik_boya(hwnd):
    """Windows başlık çubuğunu temaya uydurur (Win11'de renkli; Win10'da en azından koyu/açık)."""
    try:
        import ctypes
        from ctypes import wintypes
        t = T
        dwm = ctypes.windll.dwmapi
        h = wintypes.HWND(hwnd)

        def bgr(c):
            return (int(c[2]) << 16) | (int(c[1]) << 8) | int(c[0])

        def ayarla(ozellik, deger):
            v = ctypes.c_int(deger)
            return dwm.DwmSetWindowAttribute(h, ozellik, ctypes.byref(v), 4)
        bg = karistir(t.zemin, (0, 0, 0), .35) if not t.acik else karistir(t.zemin, (255, 255, 255), .3)
        yazi = t.p1 if not t.acik else t.baslik_metin
        ayarla(20, 0 if t.acik else 1)                  # koyu/açık mod
        ayarla(35, bgr(bg))                             # başlık zemini
        ayarla(36, bgr(yazi))                           # başlık yazısı
        ayarla(34, bgr(karistir(t.p2, t.zemin, .45)))   # pencere çerçevesi
    except Exception:
        pass


def motif_ciz(p, cx, cy, s, tip, renk, a=170):
    p.save()
    p.translate(cx, cy)
    p.setPen(Qt.NoPen)
    if tip == "cicek":
        for i in range(5):
            p.save()
            p.rotate(i * 72)
            p.setBrush(C(renk, a))
            p.drawEllipse(QPointF(0, -s * .5), s * .3, s * .48)
            p.restore()
        p.setBrush(C((255, 230, 120), min(255, a + 50)))
        p.drawEllipse(QPointF(0, 0), s * .17, s * .17)
    elif tip == "yaprak":
        p.rotate(-35)
        p.setBrush(C(renk, a))
        p.drawEllipse(QPointF(0, 0), s * .36, s * .8)
        p.setPen(QPen(C(karistir(renk, (0, 0, 0), .45), a), 1))
        p.drawLine(QPointF(0, -s * .8), QPointF(0, s * .9))
    p.restore()


def panel_boya(p, rect, kes, taban, vurgu, hover):
    """Panel: dolgu + temanın 'dekor' diline göre çerçeve, süs ve vurgular."""
    t = T
    p.setRenderHint(QPainter.Antialiasing)
    p.setBrush(Qt.NoBrush)
    r = QRectF(rect).adjusted(.5, .5, -.5, -.5)
    dek = t.dekor
    beyaz, siyah = (255, 255, 255), (0, 0, 0)
    if dek == "piksel":
        r = r.adjusted(0, 0, -4, -4)
        p.fillPath(sekil_yolu(r.translated(4, 4), kes), QColor(0, 0, 0, 150))
    elif dek == "kagit":
        r = r.adjusted(0, 0, -3, -3)
        p.fillPath(sekil_yolu(r.translated(2, 3), kes), QColor(60, 40, 10, 46))
    elif dek == "cizgi":
        r = r.adjusted(0, 0, -5, -5)
        p.fillPath(sekil_yolu(r.translated(5, 5), kes), alfa(vurgu, 255) if hover else C(t.baslik_metin))
    yol = sekil_yolu(r, kes, ("tr", "bl"))
    zem = t.panel
    if dek == "aero":
        g = QLinearGradient(r.topLeft(), r.bottomLeft())
        g.setColorAt(0, C(karistir(zem, beyaz, .26), 132))
        g.setColorAt(1, C(zem, 176))
        p.fillPath(yol, g)
    elif dek in ("percin", "levha", "tahta"):
        g = QLinearGradient(r.topLeft(), r.bottomLeft())
        g.setColorAt(0, C(karistir(zem, beyaz, .09), taban))
        g.setColorAt(1, C(karistir(zem, siyah, .15), taban))
        p.fillPath(yol, g)
    else:
        p.fillPath(yol, C(zem, taban))

    if dek == "cyber":
        g = QLinearGradient(r.topLeft(), r.bottomRight())
        g.setColorAt(0, C(t.p2, 30 if hover else 14))
        g.setColorAt(1, C(t.bekle, 22 if hover else 10))
        p.fillPath(yol, g)
        p.setPen(QPen(alfa(t.p2, 150 if hover else 56), 1))
        p.drawPath(yol)
        kose = QPainterPath()
        kose.moveTo(r.right() - kes - 10, r.top() + .5)
        kose.lineTo(r.right() - .5 - kes + 1, r.top() + .5)
        kose.lineTo(r.right() - .5, r.top() + kes - 1)
        p.setPen(QPen(alfa(t.p2, 240), 2))
        p.drawPath(kose)
        kose2 = QPainterPath()
        kose2.moveTo(r.left() + .5, r.bottom() - kes + 1)
        kose2.lineTo(r.left() + kes - 1, r.bottom() - .5)
        kose2.lineTo(r.left() + kes + 12, r.bottom() - .5)
        p.setPen(QPen(alfa(t.p2, 240), 2))
        p.drawPath(kose2)
        p.setPen(QPen(alfa(vurgu, 255), 2))
        p.drawLine(QPointF(r.left() + 12, r.top() + 1), QPointF(r.left() + 40, r.top() + 1))
        p.setPen(Qt.NoPen)
        p.setBrush(alfa(t.p2, 220 if hover else 120))
        for i in range(3):
            p.drawRect(QRectF(r.right() - kes - 22 - i * 7, r.top() + 3.5, 3, 3))
        p.fillRect(QRectF(r.right() - 46, r.bottom() - 2.4, 30, 1.6), alfa(vurgu, 200 if hover else 110))
        if hover:
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(alfa(t.p1, 34), 4))
            p.drawPath(yol)
    elif dek == "cam":
        g = QLinearGradient(r.topLeft(), r.bottomRight())
        g.setColorAt(0, alfa(vurgu, 34 if hover else 20))
        g.setColorAt(.6, alfa(vurgu, 5))
        g.setColorAt(1, alfa(vurgu, 0))
        p.fillPath(yol, g)
        yl = QLinearGradient(0, r.top(), 0, r.top() + r.height() * .5)
        yl.setColorAt(0, QColor(255, 255, 255, 130 if t.acik else 24))
        yl.setColorAt(1, QColor(255, 255, 255, 0))
        p.fillPath(yol, yl)
        if hover:
            p.setPen(QPen(alfa(vurgu, 45), 3))
            p.drawPath(yol)
        p.setPen(QPen(alfa(vurgu, 170 if hover else 70), 1))
        p.drawPath(yol)
    elif dek == "aero":
        p.save()
        p.setClipPath(yol)
        yans = QPainterPath(QPointF(r.left(), r.top()))
        yans.lineTo(QPointF(r.right(), r.top()))
        yans.lineTo(QPointF(r.right(), r.top() + r.height() * .16))
        yans.lineTo(QPointF(r.left(), r.top() + r.height() * .50))
        yans.closeSubpath()
        yg = QLinearGradient(r.topLeft(), QPointF(r.left(), r.top() + r.height() * .5))
        yg.setColorAt(0, QColor(255, 255, 255, 84 if hover else 66))
        yg.setColorAt(1, QColor(255, 255, 255, 12))
        p.fillPath(yans, yg)
        dip = QRadialGradient(r.center().x(), r.bottom() + 4, max(r.width() * .6, 40))
        dip.setColorAt(0, alfa(vurgu, 62 if hover else 34))
        dip.setColorAt(1, alfa(vurgu, 0))
        p.fillPath(yol, dip)
        p.restore()
        if hover:
            p.setPen(QPen(alfa(vurgu, 70), 3))
            p.drawPath(yol)
        p.setPen(QPen(QColor(0, 18, 52, 215), 1))
        p.drawPath(yol)
        p.setPen(QPen(QColor(255, 255, 255, 150 if hover else 112), 1))
        p.drawPath(sekil_yolu(r.adjusted(1, 1, -1, -1), max(2, kes - 1), ("tr", "bl")))
    elif dek == "yumusak":
        g = QRadialGradient(r.left() + r.width() * .2, r.top(), max(r.width(), r.height()) * .9)
        g.setColorAt(0, alfa(vurgu, 38 if hover else 24))
        g.setColorAt(1, alfa(vurgu, 0))
        p.fillPath(yol, g)
        p.setPen(QPen(alfa(vurgu, 140 if hover else 56), 1.2))
        p.drawPath(yol)
    elif dek == "ince":
        sp = QRadialGradient(r.center().x(), r.top(), max(r.width(), r.height()) * .8)
        sp.setColorAt(0, QColor(255, 255, 255, 20 if hover else 10))
        sp.setColorAt(1, QColor(255, 255, 255, 0))
        p.fillPath(yol, sp)
        p.setPen(QPen(QColor(255, 255, 255, 130 if hover else 50), 1))
        p.drawPath(yol)
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor(255, 255, 255, 50 if hover else 18), 1))
        p.drawRect(r.adjusted(5, 5, -5, -5))
        p.setPen(QPen(QColor(255, 255, 255, 235 if hover else 170), 1.5, Qt.SolidLine, Qt.FlatCap))
        for x, y, sx, sy in ((r.left() + .5, r.top() + .5, 1, 1), (r.right() - .5, r.top() + .5, -1, 1),
                             (r.left() + .5, r.bottom() - .5, 1, -1), (r.right() - .5, r.bottom() - .5, -1, -1)):
            p.drawLine(QPointF(x, y), QPointF(x + sx * 16, y))
            p.drawLine(QPointF(x, y), QPointF(x, y + sy * 16))
    elif dek == "parantez":
        p.save()
        p.setClipPath(yol)
        if hover:
            p.fillPath(yol, alfa(t.p1, 14))
        p.setPen(QPen(QColor(0, 0, 0, 70), 1))
        y = r.top() + 1.0
        while y < r.bottom():
            p.drawLine(QPointF(r.left(), y), QPointF(r.right(), y))
            y += 3.0
        p.restore()
        p.setPen(QPen(alfa(t.p1, 110 if hover else 40), 1))
        p.drawPath(yol)
        p.setPen(QPen(alfa(t.p1, 240), 2, Qt.SolidLine, Qt.SquareCap))
        for x, y, sx, sy in ((r.left() + 1, r.top() + 1, 1, 1), (r.right() - 1, r.top() + 1, -1, 1),
                             (r.left() + 1, r.bottom() - 1, 1, -1), (r.right() - 1, r.bottom() - 1, -1, -1)):
            p.drawLine(QPointF(x, y), QPointF(x + sx * 14, y))
            p.drawLine(QPointF(x, y), QPointF(x, y + sy * 14))
        p.fillRect(QRectF(r.right() - 26, r.bottom() - 8, 8, 3), alfa(t.p1, 255 if hover else 150))
    elif dek == "percin":
        p.setPen(QPen(C(karistir(t.p1, siyah, 0 if hover else .12)), 2.2))
        p.drawPath(yol)
        p.setPen(QPen(alfa(vurgu, 150), 1))
        p.drawPath(sekil_yolu(r.adjusted(5, 5, -5, -5), max(2, kes - 5)))
        off = (kes * t.kose + 4) / 1.4142 + 2
        for x, y in ((r.left() + off, r.top() + off), (r.right() - off, r.top() + off),
                     (r.right() - off, r.bottom() - off), (r.left() + off, r.bottom() - off)):
            percin_ciz(p, x, y, 2.6, t.p1)
    elif dek == "deco":
        p.setPen(QPen(C(t.p1, 240 if hover else 200), 1.4))
        p.drawPath(yol)
        p.setPen(QPen(C(t.p1, 100), 1))
        p.drawPath(sekil_yolu(r.adjusted(4, 4, -4, -4), max(2, kes - 4)))
        cx, cy = r.center().x(), r.top() + 5
        el = QPainterPath(QPointF(cx, cy - 4))
        el.lineTo(cx + 4.5, cy)
        el.lineTo(cx, cy + 4)
        el.lineTo(cx - 4.5, cy)
        el.closeSubpath()
        p.fillPath(el, C(t.p1) if not hover else alfa(vurgu, 255))
    elif dek == "bevel":
        p.setPen(QPen(QColor(0, 0, 0, 230), 1))
        p.drawRect(r)
        ic = r.adjusted(1, 1, -1, -1)
        p.setPen(QPen(QColor(255, 255, 255, 200 if hover else 150), 1))
        p.drawLine(ic.topLeft(), ic.topRight())
        p.drawLine(ic.topLeft(), ic.bottomLeft())
        p.setPen(QPen(C(karistir(zem, siyah, .65), 240), 1))
        p.drawLine(ic.bottomLeft(), ic.bottomRight())
        p.drawLine(ic.topRight(), ic.bottomRight())
        p.setPen(QPen(alfa(vurgu, 110 if hover else 55), 1))
        p.drawRect(r.adjusted(2, 2, -2, -2))
    elif dek == "piksel":
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(alfa(vurgu, 255 if hover else 205), 2))
        p.drawPath(yol)
        p.fillRect(QRectF(r.left() + 6, r.top() + 1, 8, 2), C(t.p1))
    elif dek == "levha":
        p.setPen(QPen(QColor(0, 0, 0, 200), 2))
        p.drawPath(yol)
        p.setPen(QPen(QColor(255, 255, 255, 60 if hover else 26), 1))
        p.drawPath(sekil_yolu(r.adjusted(2.5, 2.5, -2.5, -2.5), kes))
        if hover:
            p.setPen(QPen(C(t.p1, 230), 2))
            p.drawPath(yol)
        p.fillRect(QRectF(r.left() + 16, r.top() + 2, 28, 2), alfa(vurgu, 230))
        for x, y in ((r.left() + 9, r.top() + 9), (r.right() - 9, r.top() + 9),
                     (r.right() - 9, r.bottom() - 9), (r.left() + 9, r.bottom() - 9)):
            percin_ciz(p, x, y, 2.2, karistir(t.p2, siyah, .2))
    elif dek == "film":
        yl = QLinearGradient(0, r.top(), 0, r.top() + r.height() * .5)
        yl.setColorAt(0, QColor(255, 255, 255, 16 if hover else 8))
        yl.setColorAt(1, QColor(255, 255, 255, 0))
        p.fillPath(yol, yl)
        p.setBrush(Qt.NoBrush)
        if hover:
            p.setPen(QPen(alfa(t.p1, 60), 4))
            p.drawPath(yol)
        p.setPen(QPen(QColor(255, 255, 255, 95 if hover else 26), 1))
        p.drawPath(yol)
        p.save()
        p.setClipPath(yol)
        p.fillRect(QRectF(r.left(), r.bottom() - (3.5 if hover else 2), r.width(), 4), alfa(t.p1, 255 if hover else 95))
        p.fillRect(QRectF(r.left() + 14, r.top(), 24, 3), alfa(t.p1, 255))
        p.restore()
    elif dek == "gotik":
        g = QLinearGradient(0, r.bottom(), 0, r.top() + r.height() * .5)
        g.setColorAt(0, C(t.p1, 30 if hover else 18))
        g.setColorAt(1, C(t.p1, 0))
        p.fillPath(yol, g)
        if hover:
            p.setPen(QPen(C(t.p1, 55), 4))
            p.drawPath(yol)
        p.setPen(QPen(C(t.p1, 255 if hover else 205), 1.6))
        p.drawPath(yol)
        p.setPen(QPen(C(t.p2, 90), 1))
        p.drawPath(sekil_yolu(r.adjusted(4, 6, -4, -4), max(2, kes - 4)))
        p.setPen(Qt.NoPen)
        p.setBrush(C(t.p1))
        p.drawEllipse(QPointF(r.center().x(), r.top() + 7), 2.3, 2.3)
        p.setBrush(Qt.NoBrush)
    elif dek == "tahta":
        p.setClipPath(yol)
        y = r.top() + 22
        while y < r.bottom():
            p.setPen(QPen(QColor(0, 0, 0, 80), 1))
            p.drawLine(QPointF(r.left(), y), QPointF(r.right(), y))
            p.setPen(QPen(QColor(255, 220, 160, 16), 1))
            p.drawLine(QPointF(r.left(), y + 1), QPointF(r.right(), y + 1))
            y += 22
        p.setClipping(False)
        p.setPen(QPen(QColor(30, 14, 6, 235), 2.4))
        p.drawPath(yol)
        p.setPen(QPen(C(t.p1, 170 if hover else 90), 1))
        p.drawPath(sekil_yolu(r.adjusted(4, 4, -4, -4), max(2, kes - 4)))
        for x, y in ((r.left() + 9, r.top() + 9), (r.right() - 9, r.top() + 9),
                     (r.right() - 9, r.bottom() - 9), (r.left() + 9, r.bottom() - 9)):
            percin_ciz(p, x, y, 2.2, karistir(t.p1, siyah, .55))
    elif dek == "atom":
        if hover:
            p.setPen(QPen(C(t.p2, 40), 4))
            p.drawPath(yol)
        p.setPen(QPen(C(t.p2, 255 if hover else 190), 2))
        p.drawPath(yol)
        p.setPen(QPen(C(t.baslik_metin, 110), 1, Qt.DotLine))
        p.drawPath(sekil_yolu(r.adjusted(5, 5, -5, -5), max(2, kes - 5)))
        p.fillPath(yildiz_yolu(r.center().x(), r.top() + 5.5, 5.5, 2.1, 4), C(t.p1))
    elif dek == "kagit":
        kk = max(0.0, min(kes * t.kose, min(r.width(), r.height()) / 2.2))
        p.setPen(QPen(C((120, 104, 80), 170 if hover else 95), 1))
        p.drawPath(yol)
        kat = QPainterPath(QPointF(r.right() - kk, r.top()))
        kat.lineTo(QPointF(r.right() - kk, r.top() + kk))
        kat.lineTo(QPointF(r.right(), r.top() + kk))
        kat.closeSubpath()
        p.fillPath(kat, C((226, 212, 176)))
        p.setPen(QPen(C((120, 104, 80), 130), 1))
        p.drawPath(kat)
        p.save()
        p.translate(r.center().x(), r.top() + 3)
        p.rotate(-2.5)
        p.setBrush(C((250, 214, 102), 215 if hover else 178))
        p.setPen(QPen(C((190, 150, 60), 120), 1))
        p.drawRect(QRectF(-26, -4, 52, 12))
        p.setPen(QPen(C((255, 255, 255), 90), 1))
        p.drawLine(QPointF(-22, -1), QPointF(18, -1))
        p.restore()
        if hover:
            p.setPen(QPen(alfa(vurgu, 220), 2, Qt.SolidLine, Qt.RoundCap))
            p.drawLine(QPointF(r.left() + 16, r.bottom() - 3), QPointF(r.right() - 16, r.bottom() - 3))
    elif dek == "matrix":
        g = QLinearGradient(0, r.top(), 0, r.top() + r.height() * .6)
        g.setColorAt(0, C(t.p1, 18 if hover else 10))
        g.setColorAt(1, C(t.p1, 0))
        p.fillPath(yol, g)
        if hover:
            p.setPen(QPen(C(t.p1, 40), 4))
            p.drawPath(yol)
        p.setPen(QPen(C(t.p1, 190 if hover else 90), 1))
        p.drawPath(yol)
        for x, y in ((r.left(), r.top()), (r.right() - 3, r.top()), (r.right() - 3, r.bottom() - 3), (r.left(), r.bottom() - 3)):
            p.fillRect(QRectF(x, y, 3, 3), C(t.p1, 240))
    elif dek == "teknik":
        p.setPen(QPen(C(t.p1, 210 if hover else 130), 1, Qt.DashLine))
        p.drawPath(yol)
        p.setPen(QPen(C(t.p1, 235), 1))
        for x, y, sx, sy in ((r.left(), r.top(), 1, 1), (r.right(), r.top(), -1, 1),
                             (r.right(), r.bottom(), -1, -1), (r.left(), r.bottom(), 1, -1)):
            p.drawLine(QPointF(x - sx * 4, y), QPointF(x + sx * 9, y))
            p.drawLine(QPointF(x, y - sy * 4), QPointF(x, y + sy * 9))
        p.setPen(QPen(C(t.p1, 150), 1))
        cx, cy = r.center().x(), r.center().y()
        p.drawLine(QPointF(cx, r.top()), QPointF(cx, r.top() + 4))
        p.drawLine(QPointF(cx, r.bottom()), QPointF(cx, r.bottom() - 4))
        p.drawLine(QPointF(r.left(), cy), QPointF(r.left() + 4, cy))
        p.drawLine(QPointF(r.right(), cy), QPointF(r.right() - 4, cy))
    elif dek == "mohr":
        p.setPen(QPen(C(t.p2, 210 if hover else 90), 1))
        p.drawPath(yol)
        p.setPen(QPen(C(t.p2, 40), 1))
        p.drawPath(sekil_yolu(r.adjusted(3, 3, -3, -3), kes))
        p.fillRect(QRectF(r.right() - 15, r.top() + 2, 9, 9), C(t.p1, 240))
        p.fillRect(QRectF(r.right() - 12, r.top() + 5, 3, 3), C(t.on_p1, 200))
    elif dek == "yorunge":
        g = QRadialGradient(r.center(), max(r.width(), r.height()) * .7)
        g.setColorAt(0, C(t.p2, 22 if hover else 8))
        g.setColorAt(1, C(t.p2, 0))
        p.fillPath(yol, g)
        p.setBrush(Qt.NoBrush)
        if hover:
            p.setPen(QPen(alfa(t.p2, 40), 4))
            p.drawPath(yol)
        p.setPen(QPen(alfa(t.p2, 210 if hover else 90), 1.2))
        p.drawPath(yol)
        p.save()
        p.setClipPath(yol)
        cx, cy = r.right() - 10, r.top() + 10
        for rr, a in ((16, 36), (26, 22), (36, 12)):
            p.setPen(QPen(alfa(vurgu, a * (2 if hover else 1)), 1))
            p.drawEllipse(QPointF(cx, cy), rr, rr)
        p.setPen(Qt.NoPen)
        p.setBrush(C(t.p1, 220))
        p.drawEllipse(QPointF(cx - 16 * .72, cy + 16 * .72), 2.3, 2.3)
        p.restore()
        p.fillPath(yildiz_yolu(r.left() + 14, r.bottom() - 11, 4.5, 1.3, 4), C((255, 255, 255), 200 if hover else 120))
        p.setPen(Qt.NoPen)
        p.setBrush(alfa(vurgu, 255))
        p.drawEllipse(QPointF(r.left() + 13, r.top() + 11), 2.5, 2.5)
    elif dek == "cizgi":
        ink = C(t.baslik_metin)
        p.fillPath(yol, C(zem))
        p.save()
        p.setClipPath(yol)
        p.fillRect(QRectF(r.left(), r.top(), r.width(), 6), alfa(vurgu, 255))
        p.setPen(Qt.NoPen)
        p.setBrush(alfa(vurgu, 62 if hover else 40))
        for iy in range(9):
            for ix in range(13):
                rr = 3.1 - math.hypot(ix, iy) * .22
                if rr > .5:
                    p.drawEllipse(QPointF(r.right() - 7 - ix * 8 - (iy % 2) * 4, r.bottom() - 7 - iy * 8), rr, rr)
        p.setPen(QPen(ink, 2.4, Qt.SolidLine, Qt.FlatCap))
        p.drawLine(QPointF(r.left(), r.top() + 6), QPointF(r.right(), r.top() + 6))
        p.restore()
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(ink, 3, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.drawPath(yol)


class CamKatman(QFrame):
    """Panel (kart ve kenar çubuğu zemini). Köşe dili ve süsler temadan gelir."""

    def __init__(self, kes=14, taban=215, hover_etkisi=False, vurgu=None):
        super().__init__()
        self._kes, self._taban = kes, taban
        self._vurgu = vurgu if vurgu is not None else C(T.p2)
        self._hover_etkisi, self._hover = hover_etkisi, False

    def paintEvent(self, _):
        p = QPainter(self)
        panel_boya(p, self.rect(), self._kes, self._taban, self._vurgu, self._hover)
        p.end()

    def enterEvent(self, e):
        if self._hover_etkisi:
            self._hover = True
            self.update()
        super().enterEvent(e)

    def leaveEvent(self, e):
        if self._hover:
            self._hover = False
            self.update()
        super().leaveEvent(e)


# ------------------------------------------------------------------------ düğmeler

def _rol_rgb(stil):
    t = T
    if stil in ("birincil", "uyari"):
        return t.p1
    if stil == "tehlike":
        return t.tehlike
    return t.p2


def _yazi_rgb(stil, uz):
    t = T
    taban = t.yazi_ghost if stil == "hayalet" else vurgu_yazi(_rol_rgb(stil))
    if uz:
        taban = karistir(taban, (0, 0, 0) if t.acik else (255, 255, 255), .5)
    return taban


def dugme_ciz(p, w, h, stil, metin, ikon, ikon_px, kalinlik, font, kes, bas, uz):
    """Düğmenin tüm görünümü (hem gerçek düğmeler hem tema önizlemeleri bunu kullanır)."""
    t = T
    p.setRenderHint(QPainter.Antialiasing)
    p.setBrush(Qt.NoBrush)
    st = t.dugme
    rgb = _rol_rgb(stil)
    dolu_d = (stil == "birincil")
    beyaz, siyah = (255, 255, 255), (0, 0, 0)
    W, H, ox, oy = float(w), float(h), 0.0, 0.0
    r = QRectF(.5, .5, W - 1, H - 1)
    yazi = _yazi_rgb(stil, uz)
    kay = 1 if (bas and st not in ("piksel", "cizgi")) else 0

    if st == "tint":
        yol = dugme_yolu(r, kes)
        if dolu_d:
            p.fillPath(yol, C(karistir(t.p1, siyah, .13) if bas else karistir(t.p1, beyaz, .4) if uz else t.p1))
            yazi = t.on_p1
        else:
            p.fillPath(yol, C(rgb, 78 if bas else 46 if uz else 14))
            p.setPen(QPen(C(rgb, 255 if (bas or uz) else 100), 1))
            p.drawPath(yol)
    elif st == "cam":
        yol = dugme_yolu(r, kes)
        g = QLinearGradient(0, 0, 0, H)
        if dolu_d:
            g.setColorAt(0, C(karistir(t.p1, beyaz, .45 if uz else .28)))
            g.setColorAt(1, C(karistir(t.p1, siyah, .3 if bas else .12)))
            p.fillPath(yol, g)
            p.setPen(QPen(C(karistir(t.p1, siyah, .25), 160), 1))
            p.drawPath(yol)
            yazi = t.on_p1
        else:
            a0, a1 = (110, 60) if bas else (72, 38) if uz else (38, 12)
            g.setColorAt(0, C(rgb, a0))
            g.setColorAt(1, C(rgb, a1))
            p.fillPath(yol, g)
            p.setPen(QPen(C(rgb, 220 if (bas or uz) else 110), 1))
            p.drawPath(yol)
        x0 = min(H / 2, 10.0)
        p.setPen(QPen(QColor(255, 255, 255, 140 if t.acik else 70), 1))
        p.drawLine(QPointF(x0, 1.5), QPointF(W - x0, 1.5))
    elif st == "aero":
        yol = dugme_yolu(r, kes)
        ic = dugme_yolu(r.adjusted(1, 1, -1, -1), max(1.0, kes - 1))
        g = QLinearGradient(0, 0, 0, H)
        if dolu_d:
            g.setColorAt(0, C(karistir(t.p1, beyaz, .62 if uz else .5)))
            g.setColorAt(.5, C(karistir(t.p1, beyaz, .12)))
            g.setColorAt(.52, C(karistir(t.p1, siyah, .12 if bas else .02)))
            g.setColorAt(1, C(karistir(t.p1, beyaz, .28 if uz else .1)))
            p.fillPath(yol, g)
            yazi = t.on_p1
        else:
            a0, a1 = (120, 70) if bas else (150, 96) if uz else (96, 40)
            g.setColorAt(0, C(karistir(rgb, siyah, .30), a0))
            g.setColorAt(.5, C(karistir(rgb, siyah, .50), int(a0 * .8)))
            g.setColorAt(.52, C(karistir(rgb, siyah, .72), a1))
            g.setColorAt(1, C(karistir(rgb, siyah, .52), a1))
            p.fillPath(yol, g)
        p.save()
        p.setClipPath(yol)
        gl = QLinearGradient(0, 0, 0, H * .5)
        gl.setColorAt(0, QColor(255, 255, 255, 120 if dolu_d else 78))
        gl.setColorAt(1, QColor(255, 255, 255, 18))
        p.fillRect(QRectF(0, 0, W, H * .5), gl)
        if uz or dolu_d:
            dp = QRadialGradient(W / 2.0, H, W * .5)
            dp.setColorAt(0, C(karistir(rgb, beyaz, .5), 120 if uz else 70))
            dp.setColorAt(1, C(rgb, 0))
            p.fillRect(QRectF(0, H * .5, W, H * .5), dp)
        p.restore()
        p.setPen(QPen(QColor(0, 18, 52, 220), 1))
        p.drawPath(yol)
        p.setPen(QPen(QColor(255, 255, 255, 170 if uz else 120), 1))
        p.drawPath(ic)
    elif st == "dolgu":
        yol = dugme_yolu(r, kes)
        if dolu_d:
            p.fillPath(yol, C(karistir(t.p1, siyah, .2) if bas else karistir(t.p1, beyaz, .2) if uz else t.p1))
            yazi = t.on_p1
        elif stil in ("tehlike", "uyari"):
            p.fillPath(yol, C(rgb, 130 if bas else 90 if uz else 50))
        else:
            n = siyah if t.acik else beyaz
            p.fillPath(yol, C(n, 80 if bas else 54 if uz else 28))
    elif st == "ince":
        yol = dugme_yolu(r, kes)
        if dolu_d:
            p.fillPath(yol, C(karistir(t.p1, siyah, .2) if bas else karistir(t.p1, beyaz, .6) if uz else t.p1))
            yazi = t.on_p1
        else:
            if uz or bas:
                p.fillPath(yol, C(rgb, 70 if bas else 36))
            p.setPen(QPen(C(rgb, 240 if (uz or bas) else 100), 1))
            p.drawPath(yol)
    elif st == "parantez":
        yol = dugme_yolu(r, kes)
        if dolu_d:
            p.fillPath(yol, C(karistir(t.p1, siyah, .2) if bas else karistir(t.p1, beyaz, .3) if uz else t.p1))
            yazi = t.on_p1
        else:
            if uz or bas:
                p.fillPath(yol, C(rgb, 70 if bas else 36))
            p.setPen(QPen(C(rgb, 255 if (uz or bas) else 150), 1.6, Qt.SolidLine, Qt.FlatCap))
            for x, sx in ((3.0, 1), (W - 3.0, -1)):
                p.drawLine(QPointF(x, 3), QPointF(x, H - 3))
                p.drawLine(QPointF(x, 3), QPointF(x + sx * 5, 3))
                p.drawLine(QPointF(x, H - 3), QPointF(x + sx * 5, H - 3))
    elif st == "percin":
        yol = dugme_yolu(r, kes)
        if dolu_d:
            g = QLinearGradient(0, 0, 0, H)
            ust = karistir(t.p1, beyaz, 0 if bas else .35)
            alt = karistir(t.p1, siyah, 0 if bas else .25)
            g.setColorAt(0, C(ust))
            g.setColorAt(.5, C(t.p1))
            g.setColorAt(1, C(alt))
            p.fillPath(yol, g)
            p.setPen(QPen(C(karistir(t.p1, siyah, .55)), 1.6))
            p.drawPath(yol)
            if not bas:
                p.setPen(QPen(QColor(255, 255, 255, 100), 1))
                p.drawLine(QPointF(min(H / 2, 9.0), 2.5), QPointF(W - min(H / 2, 9.0), 2.5))
            yazi = t.on_p1
            riv = karistir(t.p1, siyah, .35)
        else:
            g = QLinearGradient(0, 0, 0, H)
            g.setColorAt(0, C(karistir(t.panel, beyaz, .10 + (.08 if uz else 0)), 240))
            g.setColorAt(1, C(karistir(t.panel, siyah, .2), 240))
            p.fillPath(yol, g)
            p.setPen(QPen(C(rgb, 255 if (uz or bas) else 170), 1.6))
            p.drawPath(yol)
            riv = rgb
        if W >= 90:
            for x in (7.0, W - 7.0):
                percin_ciz(p, x, H / 2, 2.0, riv)
    elif st == "bevel":
        zem = t.p1 if dolu_d else (192, 192, 200)
        zem = karistir(zem, siyah, .12) if bas else karistir(zem, beyaz, .15) if uz else zem
        p.fillRect(QRectF(0, 0, W, H), C(zem))
        yuk, gol = (255, 255, 255), (96, 90, 120)
        a, b = (gol, yuk) if bas else (yuk, gol)
        p.setPen(QPen(QColor(0, 0, 0), 1))
        p.drawRect(r)
        p.setPen(QPen(C(a), 1))
        p.drawLine(QPointF(1.5, 1.5), QPointF(W - 1.5, 1.5))
        p.drawLine(QPointF(1.5, 1.5), QPointF(1.5, H - 1.5))
        p.setPen(QPen(C(b), 1))
        p.drawLine(QPointF(1.5, H - 1.5), QPointF(W - 1.5, H - 1.5))
        p.drawLine(QPointF(W - 1.5, 1.5), QPointF(W - 1.5, H - 1.5))
        yazi = t.on_p1 if dolu_d else {"tehlike": (150, 0, 20), "uyari": (96, 60, 0)}.get(stil, (10, 10, 50))
    elif st == "piksel":
        W, H = W - 4.0, H - 4.0
        ox = oy = 2.0 if bas else 0.0
        r = QRectF(.5 + ox, .5 + oy, W - 1, H - 1)
        if not bas:
            p.fillPath(dugme_yolu(r.translated(3, 3), kes), QColor(0, 0, 0, 160))
        yol = dugme_yolu(r, kes)
        if dolu_d:
            p.fillPath(yol, C(karistir(t.p1, beyaz, .3) if uz else t.p1))
            p.setPen(QPen(QColor(0, 0, 0), 2))
            p.drawPath(yol)
            yazi = t.on_p1
        else:
            p.fillPath(yol, C(karistir(t.panel, siyah, .25)))
            if uz or bas:
                p.fillPath(yol, C(rgb, 60))
            p.setPen(QPen(C(rgb), 2))
            p.drawPath(yol)
    elif st == "levha":
        yol = dugme_yolu(r, kes)
        g = QLinearGradient(0, 0, 0, H)
        kenar = QColor(0, 0, 0, 215)
        if dolu_d:
            g.setColorAt(0, C(karistir(t.p1, beyaz, 0 if bas else .25)))
            g.setColorAt(1, C(karistir(t.p1, siyah, .05 if bas else .22)))
            yazi, riv = t.on_p1, (70, 56, 10)
        elif stil == "tehlike":
            g.setColorAt(0, C(karistir(t.tehlike, beyaz, .15)))
            g.setColorAt(1, C(karistir(t.tehlike, siyah, .3)))
            yazi, riv = (255, 238, 232), (70, 14, 8)
        else:
            g.setColorAt(0, C(karistir(t.panel, beyaz, .22 + (.1 if uz else 0))))
            g.setColorAt(1, C(karistir(t.panel, siyah, .1)))
            riv = karistir(t.p2, siyah, .2)
            if stil == "uyari":
                kenar = C(t.p1)
        p.fillPath(yol, g)
        p.setPen(QPen(kenar, 1.6))
        p.drawPath(yol)
        p.setPen(QPen(QColor(255, 255, 255, 40), 1))
        p.drawLine(QPointF(kes, 2.5), QPointF(W - kes, 2.5))
        if W >= 90:
            for x in (7.0, W - 7.0):
                percin_ciz(p, x, H / 2, 1.9, riv)
    elif st == "atom":
        yol = dugme_yolu(r, kes)
        if dolu_d:
            g = QLinearGradient(0, 0, 0, H)
            g.setColorAt(0, C(karistir(t.p1, beyaz, .4 if uz else .22)))
            g.setColorAt(1, C(karistir(t.p1, siyah, .28 if bas else .08)))
            p.fillPath(yol, g)
            p.setPen(QPen(C(t.baslik_metin, 235), 2))
            p.drawPath(yol)
            yazi = t.on_p1
        else:
            p.fillPath(yol, C(karistir(t.panel, siyah, .15)))
            if uz or bas:
                p.fillPath(yol, C(rgb, 70 if bas else 40))
            p.setPen(QPen(C(rgb, 255 if (uz or bas) else 200), 2))
            p.drawPath(yol)
    elif st == "deco":
        yol = dugme_yolu(r, kes)
        ic = dugme_yolu(r.adjusted(3, 3, -3, -3), max(1, kes - 3))
        if dolu_d:
            g = QLinearGradient(0, 0, 0, H)
            g.setColorAt(0, C(karistir(t.p1, beyaz, .4 if uz else .25)))
            g.setColorAt(1, C(karistir(t.p1, siyah, .3 if bas else .12)))
            p.fillPath(yol, g)
            p.setPen(QPen(C(karistir(t.p1, siyah, .5), 180), 1))
            p.drawPath(ic)
            yazi = t.on_p1
        else:
            if uz or bas:
                p.fillPath(yol, C(rgb, 60 if bas else 34))
            p.setPen(QPen(C(rgb, 255 if (uz or bas) else 170), 1.2))
            p.drawPath(yol)
            p.setPen(QPen(C(rgb, 90), 1))
            p.drawPath(ic)

    elif st == "cizgi":
        ink = C(t.baslik_metin)
        W, H = W - 4.0, H - 4.0
        ox = oy = 3.0 if bas else 0.0
        r = QRectF(1.3 + ox, 1.3 + oy, W - 2.6, H - 2.6)
        if not bas:
            p.fillPath(dugme_yolu(r.translated(3, 3), kes), ink)
        yol = dugme_yolu(r, kes)
        if dolu_d:
            ic, yazi = karistir(t.p1, (255, 255, 255), .4 if uz else 0.0), t.on_p1
        elif stil == "tehlike":
            ic, yazi = karistir(t.tehlike, (255, 255, 255), .22 if uz else 0.0), (255, 255, 255)
        elif stil == "uyari":
            ic, yazi = karistir(t.p1, (255, 255, 255), .55 if uz else .30), t.baslik_metin
        else:
            ic, yazi = karistir(t.panel, t.p2, .30 if uz else 0.0), t.baslik_metin
        p.fillPath(yol, C(ic))
        p.save()
        p.setClipPath(yol)
        p.fillRect(QRectF(r.left(), r.top() + r.height() * .58, r.width(), r.height()), QColor(0, 0, 0, 20))
        p.restore()
        p.setPen(QPen(QColor(255, 255, 255, 210), 2, Qt.SolidLine, Qt.RoundCap))
        x0 = min(H / 2.0, 10.0) + 2
        p.drawLine(QPointF(r.left() + x0, r.top() + 4), QPointF(r.left() + x0 + min(14.0, r.width() * .25), r.top() + 4))
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(ink, 2.4, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.drawPath(yol)

    ikon_c = C(yazi)
    ip = float(ikon_px)
    p.save()
    p.translate(ox, oy)
    if ikon and metin:
        ikon_ciz(p, ikon, QRectF(14, (H - ip) / 2 + kay, ip, ip), ikon_c, kalinlik)
        p.setFont(font)
        p.setPen(ikon_c)
        p.drawText(QRectF(14 + ip + 10, kay, W - ip - 30, H), Qt.AlignVCenter | Qt.AlignLeft, metin)
    elif ikon:
        ikon_ciz(p, ikon, QRectF((W - ip) / 2, (H - ip) / 2 + kay, ip, ip), ikon_c, kalinlik)
    elif metin:
        p.setFont(font)
        p.setPen(ikon_c)
        p.drawText(QRectF(0, kay, W, H), Qt.AlignCenter, metin)
    p.restore()


class CyberDugme(QPushButton):
    """Kendi çizen düğme: şekli, dolgusu ve süsü temadan gelir (kesik, kapsül, perçinli, bevel...)."""

    def __init__(self, metin="", ikon=None, stil="hayalet", kes=7, boyut=None,
                 yukseklik=None, ikon_px=16, kalinlik=2.2, yazi_px=12):
        super().__init__(metin)
        self._ikon_adi, self._stil, self._kes = ikon, stil, kes
        self._ikon_px, self._kalinlik = ikon_px, kalinlik
        self._font = fontu(px=yazi_px, kalin=QFont.Bold, aralik=T.dugme_aralik)
        if boyut:
            self.setFixedSize(*boyut)
        if yukseklik:
            self.setFixedHeight(yukseklik)
        self.setCursor(Qt.PointingHandCursor)
        self.setAttribute(Qt.WA_Hover, True)

    def enterEvent(self, e):
        self.update()
        super().enterEvent(e)

    def leaveEvent(self, e):
        self.update()
        super().leaveEvent(e)

    def paintEvent(self, _):
        p = QPainter(self)
        stil = "birincil" if (self._stil == "tasi" and self.property("oneri")) else self._stil
        dugme_ciz(p, self.width(), self.height(), stil, self.text(), self._ikon_adi, self._ikon_px,
                  self._kalinlik, self._font, self._kes, self.isDown(), self.underMouse())
        p.end()


class MarkaSimgesi(QWidget):
    def paintEvent(self, _):
        p = QPainter(self)
        marka_ciz(p, QRectF(self.rect()))
        p.end()


class SayfaBasligi(QWidget):
    """Sayfa başlığı: stili temadan gelir (glitch, neon, gölge, deco, 3D, piksel, terminal...)."""

    def __init__(self, metin):
        super().__init__()
        t = T
        self._metin = metin
        self._goster = ("> " + metin + "_") if t.baslik == "terminal" else metin
        self._font = fontu(px=t.baslik_px, kalin=QFont.Light if t.baslik == "ince" else QFont.Bold,
                           aralik=t.baslik_aralik, baslik=True)
        m = QFontMetrics(self._font)
        self._h = m.height() + 10
        self.setFixedHeight(self._h)
        self.setMinimumWidth(m.horizontalAdvance(self._goster) + 14 + (70 if t.baslik == "yildiz" else 44 if t.baslik == "cizgi" else 0))
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)

    def paintEvent(self, _):
        t = T
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.TextAntialiasing)
        p.setFont(self._font)
        m = QFontMetrics(self._font)
        taban = 2 + m.ascent()
        tw = m.horizontalAdvance(self._goster)
        txt, h, s = self._goster, self._h, t.baslik
        bm = C(t.baslik_metin)
        pt = QPointF(3, taban)
        if s == "glitch":
            for dx, renk in ((-1.6, C(t.tehlike, 110)), (1.6, C(t.p2, 110)), (0.0, bm)):
                p.setPen(renk)
                p.drawText(QPointF(3 + dx, taban), txt)
            p.fillRect(QRectF(3, h - 5, 46, 3), C(t.p1))
        elif s in ("duz", "terminal"):
            p.setPen(bm)
            p.drawText(pt, txt)
            if s == "duz":
                p.setPen(Qt.NoPen)
                p.setBrush(C(t.p1))
                p.drawRoundedRect(QRectF(3, h - 5, 46, 3), 1.5, 1.5)
        elif s == "ince":
            p.setPen(bm)
            p.drawText(pt, txt)
            p.setPen(QPen(QColor(255, 255, 255, 80), 1))
            p.drawLine(QPointF(3, h - 4), QPointF(3 + tw, h - 4))
            p.setPen(QPen(C(t.p1), 2))
            p.drawLine(QPointF(3, h - 4), QPointF(33, h - 4))
        elif s == "gradyan":
            yol = QPainterPath()
            yol.addText(pt, self._font, txt)
            g = QLinearGradient(3, 0, 3 + tw, 0)
            g.setColorAt(0, C(t.p1))
            g.setColorAt(1, C(t.p2))
            p.setPen(Qt.NoPen)
            p.setBrush(QBrush(g))
            p.drawPath(yol)
            p.fillRect(QRectF(3, h - 5, 46, 3), QBrush(g))
        elif s == "neon":
            yol = QPainterPath()
            yol.addText(pt, self._font, txt)
            p.setBrush(Qt.NoBrush)
            for wd, a in ((10, 16), (6, 30), (3, 60)):
                p.setPen(QPen(C(t.p1, a), wd, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
                p.drawPath(yol)
            p.setPen(Qt.NoPen)
            p.setBrush(C(karistir(t.p1, (255, 255, 255), .8)))
            p.drawPath(yol)
        elif s == "golge":
            p.setPen(QColor(0, 0, 0, 170))
            p.drawText(QPointF(5, taban + 2), txt)
            p.setPen(C(t.deger))
            p.drawText(pt, txt)
            y = h - 4
            p.setPen(QPen(C(t.p1, 230), 1.6))
            p.drawLine(QPointF(3, y), QPointF(3 + tw, y))
            p.setPen(QPen(C(t.p2, 170), 1))
            p.drawLine(QPointF(3, y + 2.5), QPointF(3 + tw, y + 2.5))
            percin_ciz(p, 3, y + 1, 2.4, t.p1)
            percin_ciz(p, 3 + tw, y + 1, 2.4, t.p1)
        elif s == "deco":
            p.setPen(bm)
            p.drawText(pt, txt)
            cy = h * .5
            x0 = 3 + tw + 18
            el = QPainterPath(QPointF(x0, cy - 5))
            el.lineTo(x0 + 5, cy)
            el.lineTo(x0, cy + 5)
            el.lineTo(x0 - 5, cy)
            el.closeSubpath()
            p.fillPath(el, C(t.p1))
            p.setPen(QPen(C(t.p1, 200), 1))
            p.drawLine(QPointF(x0 + 10, cy - 2.5), QPointF(self.width() - 6, cy - 2.5))
            p.drawLine(QPointF(x0 + 10, cy + 2.5), QPointF(self.width() - 6, cy + 2.5))
            p.drawLine(QPointF(3, h - 4), QPointF(3 + tw, h - 4))
        elif s == "3d":
            for d in (4, 3, 2, 1):
                p.setPen(C(karistir(t.p2, t.p1, 1 - d / 4.0)))
                p.drawText(QPointF(3 + d, taban + d), txt)
            p.setPen(bm)
            p.drawText(pt, txt)
        elif s == "piksel":
            for d in (3, 2, 1):
                p.setPen(C(karistir(t.tehlike, (0, 0, 0), .35)))
                p.drawText(QPointF(3 + d, taban + d), txt)
            p.setPen(C(t.p1))
            p.drawText(pt, txt)
            for i in range(6):
                p.fillRect(QRectF(3 + i * 10, h - 5, 8, 4), C(t.p2 if i % 2 == 0 else t.p1))
        elif s == "kan":
            p.setPen(C(t.p1, 175))
            p.drawText(QPointF(5, taban + 2), txt)
            p.setPen(bm)
            p.drawText(pt, txt)
            y = h - 4
            p.setPen(QPen(C(t.p1, 220), 1.4))
            p.drawLine(QPointF(3, y), QPointF(3 + tw, y))
            cx = 3 + tw / 2
            sivri = QPainterPath(QPointF(cx - 7, y))
            sivri.lineTo(cx, y - 7)
            sivri.lineTo(cx + 7, y)
            sivri.closeSubpath()
            p.fillPath(sivri, C(t.p1))
        elif s == "yildiz":
            p.setPen(QColor(0, 0, 0, 170))
            p.drawText(QPointF(5, taban + 2), txt)
            p.setPen(bm)
            p.drawText(pt, txt)
            for i in range(3):
                p.fillPath(yildiz_yolu(3 + tw + 20 + i * 22, h * .45, 8, 3.4, 5), C(t.p1))
            y = h - 4
            p.setPen(QPen(C(t.p1, 230), 1.6))
            p.drawLine(QPointF(3, y), QPointF(3 + tw, y))
            p.setPen(QPen(C(t.p2, 170), 1))
            p.drawLine(QPointF(3, y + 2.5), QPointF(3 + tw, y + 2.5))
        elif s == "retro":
            for d, c in ((4, t.p1), (2, t.p2)):
                p.setPen(C(c))
                p.drawText(QPointF(3 + d, taban + d), txt)
            p.setPen(bm)
            p.drawText(pt, txt)
        elif s == "karala":
            p.setPen(bm)
            p.drawText(pt, txt)
            yol = QPainterPath(QPointF(3, h - 4))
            x = 3.0
            while x < 3 + tw:
                x += 5
                yol.lineTo(QPointF(x, h - 4 + 2.4 * math.sin(x * .55)))
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(C(t.p2, 230), 2.2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            p.drawPath(yol)
        elif s == "cizgi":
            yol = QPainterPath()
            yol.addText(pt, self._font, txt)
            p.setPen(QPen(C(t.p2), 7, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            p.setBrush(C(t.p2))
            p.drawPath(yol.translated(3.5, 3.5))
            p.setPen(QPen(bm, 7, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            p.setBrush(bm)
            p.drawPath(yol)
            p.setPen(Qt.NoPen)
            p.setBrush(C(t.p1))
            p.drawPath(yol)
            p.setPen(QPen(bm, 2.2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            p.setBrush(C(t.p2))
            p.drawPath(yildiz_yolu(pt.x() + tw + 24, pt.y() - self._font.pixelSize() * .55, 11, 4, 4))
        elif s == "levha":
            p.setPen(bm)
            p.drawText(pt, txt)
            bar = QRectF(3, h - 8, 72, 6)
            p.setClipRect(bar)
            p.fillRect(bar, C(t.p1))
            p.setPen(QPen(QColor(20, 20, 16), 4))
            x = bar.left() - 8
            while x < bar.right() + 8:
                p.drawLine(QPointF(x, bar.bottom() + 2), QPointF(x + 8, bar.top() - 2))
                x += 12
            p.setClipping(False)
        p.end()


class PosterLabel(QWidget):
    """Kapağı kendisi çizer (setPixmap yok): boyut dayatmaz, UI'yi yeniden ölçeklemeyle yormaz."""

    def __init__(self, ad, dikey=False):
        super().__init__()
        self._px = None
        self._dikey = bool(dikey)
        h = int(hashlib.sha256(ad.casefold().encode("utf-8")).hexdigest()[:6], 16)
        pal = T.poster_palet
        self._rgb = pal[h % len(pal)]
        self._renk = C(self._rgb)
        harfler = re.findall(r"[A-Za-zÇĞİÖŞÜçğıöşü0-9]+", ad)[:2]
        self._harf = "".join(x[0] for x in harfler).upper() or "✦"
        self._rozet = ("", self._renk)
        self._alt = ""
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setFixedHeight(self._yuk(FILM_AFIS_MIN if self._dikey else 260))

    @staticmethod
    def _yukseklik(w):
        return max(60, int(round(w * 9 / 16)))          # afiş her zaman tam 16:9 (kırpma yok)

    def _yuk(self, w):
        return max(60, int(round(w * 3 / 2))) if self._dikey else self._yukseklik(w)

    def sizeHint(self):
        return QSize(260, self.height())

    def rozet_ayarla(self, metin, renk):
        self._rozet = (metin, renk)
        self.update()

    def alt_ayarla(self, metin):
        self._alt = metin or ""
        self.update()

    def _koseleri_diz(self):
        gx = self.width() - 6
        for d in getattr(self, "_koseler", ()):
            gx -= d.width()
            d.move(gx, 6)
            gx -= 4

    def resizeEvent(self, e):
        super().resizeEvent(e)
        h = self._yuk(self.width())
        if h != self.height():
            self.setFixedHeight(h)
        self._koseleri_diz()

    def koselere_ekle(self, *dugmeler):
        """Düğmeleri afişin sağ üst köşesine yerleştirir (kartta yer açar)."""
        self._koseler = list(dugmeler)
        for d in dugmeler:
            d.setParent(self)
            d.show()
        self._koseleri_diz()

    def pixmap_ayarla(self, px):
        if px is not None and T.poster_gri and not px.isNull():
            img = px.toImage().convertToFormat(QImage.Format_Grayscale8).convertToFormat(QImage.Format_ARGB32)
            px = QPixmap.fromImage(img)
        self._px = px
        self.update()

    def paintEvent(self, _):
        t = T
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        r = QRectF(self.rect())
        rr = r.adjusted(.5, .5, -.5, -.5)
        yol = sekil_yolu(rr, 13, ("tr",))
        p.setClipPath(yol)
        if self._px is not None and not self._px.isNull():
            pw, ph = self._px.width(), self._px.height()
            oran = max(r.width() / pw, r.height() / ph)
            sw, sh = r.width() / oran, r.height() / oran
            p.drawPixmap(r, self._px, QRectF((pw - sw) / 2, (ph - sh) * 0.25, sw, sh))
            p.fillRect(r, QColor(*t.poster_karart))            # gözü yormasın: görseli biraz kıs
            ton = QLinearGradient(r.topLeft(), r.bottomRight())
            ton.setColorAt(0, QColor(*t.poster_ton[0]))
            ton.setColorAt(1, QColor(*t.poster_ton[1]))
            p.fillRect(r, ton)
        else:
            c = self._rgb
            g = QLinearGradient(r.topLeft(), r.bottomRight())
            g.setColorAt(0, C(karistir(t.zemin if not t.acik else t.panel, c, .2)))
            g.setColorAt(1, C(karistir(t.zemin, (0, 0, 0), .0 if t.acik else .15)))
            p.fillRect(r, g)
            p.setPen(QPen(alfa(c, 26), 1))
            x = -r.height()
            while x < r.width():
                p.drawLine(QPointF(x, r.bottom()), QPointF(x + r.height(), r.top()))
                x += 11
            p.setPen(C(karistir(c, (0, 0, 0), .25) if t.acik else c, 215))
            p.setFont(fontu(px=max(20, int(r.height() * .42)), kalin=QFont.Bold, baslik=True))
            p.drawText(r, Qt.AlignCenter, self._harf)
        alt = QLinearGradient(0, r.top() + r.height() * .45, 0, r.bottom())
        alt.setColorAt(0, C(t.zemin, 0))
        alt.setColorAt(1, C(t.zemin, min(t.poster_alt, 110) if t.acik else t.poster_alt))
        p.fillRect(r, alt)
        if t.poster_tarama:
            p.setPen(QPen(QColor(0, 0, 0, t.poster_tarama_a), 1))            # ince tarama çizgileri
            y = r.top() + 1
            while y < r.bottom():
                p.drawLine(QPointF(r.left(), y), QPointF(r.right(), y))
                y += 3
        p.setClipping(False)
        metin, rozet_renk = self._rozet
        if metin:
            rf = fontu(px=10, kalin=QFont.Bold, aralik=.6)
            p.setFont(rf)
            fm = QFontMetricsF(rf)
            rw, rh = fm.horizontalAdvance(metin) + 14, 18.0
            rk = QRectF(r.left() + 6, r.top() + 6, min(rw, r.width() - 12), rh)
            p.setPen(Qt.NoPen)
            p.setBrush(C(t.panel, 232))
            p.drawRoundedRect(rk, 5, 5)
            p.setPen(rozet_renk)
            p.drawText(rk, Qt.AlignCenter, metin)
        if self._alt:                                    # sol alt köşe: sonraki bölüm / çıkış tarihi
            af = fontu(px=10, kalin=QFont.Bold, aralik=.4)
            p.setFont(af)
            fm2 = QFontMetricsF(af)
            aw = min(fm2.horizontalAdvance(self._alt) + 14, r.width() - 12)
            ak = QRectF(r.left() + 6, r.bottom() - 24, aw, 18.0)
            p.setPen(Qt.NoPen)
            p.setBrush(C(t.panel, 232))
            p.drawRoundedRect(ak, 5, 5)
            p.setPen(C(t.p2))
            p.drawText(ak, Qt.AlignCenter, self._alt)
        koseler = [d for d in getattr(self, "_koseler", ()) if d.isVisible()]
        if koseler:                                      # köşe düğmelerinin arkasına tema panel zemini
            x0 = min(d.x() for d in koseler) - 4
            x1 = max(d.x() + d.width() for d in koseler) + 4
            y0 = min(d.y() for d in koseler) - 3
            y1 = max(d.y() + d.height() for d in koseler) + 3
            p.setPen(Qt.NoPen)
            p.setBrush(C(t.panel, 232))
            p.drawRoundedRect(QRectF(x0, y0, x1 - x0, y1 - y0), 7, 7)
        p.setBrush(Qt.NoBrush)
        dek = t.dekor
        if dek == "cyber":
            p.setPen(QPen(alfa(self._renk, 90), 1))
            p.drawPath(yol)
            p.setPen(QPen(alfa(self._renk, 235), 2, Qt.SolidLine, Qt.FlatCap))
            p.drawLine(QPointF(r.right() - 13, r.top() + 1), QPointF(r.right() - 1, r.top() + 13))
        elif dek == "percin":
            p.setPen(QPen(C(t.p1, 230), 2))
            p.drawPath(yol)
            for x, y in ((rr.left() + 8, rr.top() + 8), (rr.right() - 8, rr.top() + 8),
                         (rr.right() - 8, rr.bottom() - 8), (rr.left() + 8, rr.bottom() - 8)):
                percin_ciz(p, x, y, 2.2, t.p1)
        elif dek == "deco":
            p.setPen(QPen(C(t.p1, 220), 1.4))
            p.drawPath(yol)
            p.setPen(QPen(C(t.p1, 110), 1))
            p.drawPath(sekil_yolu(rr.adjusted(3, 3, -3, -3), 10))
        elif dek == "piksel":
            p.setPen(QPen(C(self._rgb), 2))
            p.drawPath(yol)
        elif dek == "levha":
            p.setPen(QPen(QColor(0, 0, 0, 210), 2))
            p.drawPath(yol)
            for x, y in ((rr.left() + 9, rr.top() + 9), (rr.right() - 9, rr.top() + 9)):
                percin_ciz(p, x, y, 2.0, karistir(t.p2, (0, 0, 0), .2))
        elif dek == "bevel":
            p.setPen(QPen(QColor(255, 255, 255, 190), 1))
            p.drawLine(rr.topLeft(), rr.topRight())
            p.drawLine(rr.topLeft(), rr.bottomLeft())
            p.setPen(QPen(QColor(0, 0, 0, 220), 1))
            p.drawLine(rr.bottomLeft(), rr.bottomRight())
            p.drawLine(rr.topRight(), rr.bottomRight())
        elif dek == "cizgi":
            p.setPen(QPen(C(t.baslik_metin), 3, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            p.drawPath(yol)
        elif dek == "ince":
            p.setPen(QPen(QColor(255, 255, 255, 70), 1))
            p.drawPath(yol)
        else:
            p.setPen(QPen(alfa(self._renk, 110), 1))
            p.drawPath(yol)
        if t.motif:
            motif_ciz(p, r.right() - 20, r.top() + 20, 11, t.motif, t.p1, 190)
        p.end()


class DolumCubugu(QWidget):
    """Bölüm ilerlemesi: 'N bölüm var, X. bölümdeyiz' için segmentli, animasyonlu dolum çizgisi."""

    def __init__(self):
        super().__init__()
        self.setFixedHeight(12)
        self._deger = 0.0
        self._toplam = 0
        self._ilk_gosterim = True
        self._hedef = 0.0
        self._anim = QVariantAnimation(self)
        self._anim.setDuration(520)
        self._anim.setEasingCurve(QEasingCurve.OutCubic)
        self._anim.valueChanged.connect(self._anim_adimi)

    def _anim_adimi(self, v):
        self._deger = float(v)
        self.update()

    def ayarla(self, mevcut, toplam, animasyon=True):
        self._toplam = toplam
        self._hedef = min(1.0, mevcut / toplam) if toplam > 0 else 0.0
        if animasyon and self.isVisible() and not self._ilk_gosterim:
            self._anim.stop()
            self._anim.setStartValue(self._deger)
            self._anim.setEndValue(self._hedef)
            self._anim.start()
        elif self.isVisible() and self._ilk_gosterim and toplam > 0:
            self._baslangic_animasyonu()
        else:
            self._deger = self._hedef
            self.update()

    def _baslangic_animasyonu(self):
        self._ilk_gosterim = False
        self._anim.stop()
        self._anim.setStartValue(0.0)
        self._anim.setEndValue(self._hedef)
        self._anim.start()

    def showEvent(self, e):
        super().showEvent(e)
        if self._ilk_gosterim and self._toplam > 0:
            self._baslangic_animasyonu()

    def paintEvent(self, _):
        t = T
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = float(self.width()), float(self.height())
        bh = float(t.cubuk_h)
        y = (h - bh) / 2
        toplam = self._toplam
        p.setPen(Qt.NoPen)
        if toplam <= 0:
            p.setBrush(C(t.iz[0], 16))
            p.drawRoundedRect(QRectF(0, y, w, bh), min(t.cubuk_rad, bh / 2), min(t.cubuk_rad, bh / 2))
            p.end()
            return
        iz, dolu = QPainterPath(), QPainterPath()
        if toplam <= 30:
            bosluk = 3.0 if toplam <= 20 else 2.0
            sw = max(2.0, (w - bosluk * (toplam - 1)) / toplam)
            rad = min(float(t.cubuk_rad), sw / 2)
            yuk = self._deger * toplam
            for i in range(toplam):
                x = i * (sw + bosluk)
                iz.addRoundedRect(QRectF(x, y, sw, bh), rad, rad)
                f = max(0.0, min(1.0, yuk - i))
                if f > 0.001:
                    dw = max(1.0, sw * f)
                    dolu.addRoundedRect(QRectF(x, y, dw, bh), min(rad, dw / 2), min(rad, dw / 2))
        else:
            rad = min(float(t.cubuk_rad), bh / 2)
            iz.addRoundedRect(QRectF(0, y, w, bh), rad, rad)
            dw = w * self._deger
            if dw > 0.5:
                dolu.addRoundedRect(QRectF(0, y, dw, bh), min(rad, dw / 2), min(rad, dw / 2))
        p.fillPath(iz, C(t.iz[0], t.iz[1]))
        c0, c1 = t.tam if self._hedef >= 1.0 else t.dolu
        g = QLinearGradient(0, 0, w, 0)
        g.setColorAt(0, C(c0))
        g.setColorAt(1, C(c1))
        p.fillPath(dolu, g)
        p.setClipPath(dolu)
        p.fillRect(QRectF(0, y, w, 3.0), QColor(255, 255, 255, 46))
        if t.cubuk_kenar:
            p.setClipping(False)
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(C(t.cubuk_kenar), 1.6))
            p.drawPath(iz)
        p.end()


class NavDugme(QPushButton):
    """Kenar çubuğu menü öğesi: vektör ikon + yazı + sayaç; seçiliyken vurgu rengi."""

    def __init__(self, simge, metin):
        super().__init__()
        self.setObjectName("navButton")
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setAttribute(Qt.WA_Hover, True)
        self.setMinimumHeight(40)
        self._simge = simge
        duzen = QHBoxLayout(self)
        duzen.setContentsMargins(46, 0, 14, 0)
        self.yazi = QLabel(metin)
        self.yazi.setObjectName("navText")
        self.sayi = QLabel("00")
        self.sayi.setObjectName("navCount")
        for e in (self.yazi, self.sayi):
            e.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        duzen.addWidget(self.yazi, 1)
        duzen.addWidget(self.sayi, 0)

        self.toggled.connect(lambda _=False: self._renk_guncelle())
        self._renk_guncelle()

    def _renk_guncelle(self):
        for e in (self.yazi, self.sayi):
            e.setProperty("sec", self.isChecked())
            e.setProperty("uz", self.underMouse())
            e.style().unpolish(e)
            e.style().polish(e)

    def sayi_ayarla(self, n):
        self.sayi.setText(f"{n:02d}")

    def enterEvent(self, e):
        self._renk_guncelle()
        self.update()
        super().enterEvent(e)

    def leaveEvent(self, e):
        self._renk_guncelle()
        self.update()
        super().leaveEvent(e)

    def paintEvent(self, _):
        t = T
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = float(self.width()), float(self.height())
        r = QRectF(.5, .5, w - 1, h - 1)
        sec, uz = self.isChecked(), self.underMouse()
        if sec or uz:
            yol = dugme_yolu(r, 9)
            if sec:
                g = QLinearGradient(0, 0, w, 0)
                g.setColorAt(0, alfa(t.p1, 64 if t.acik else 40))
                g.setColorAt(1, alfa(t.p1, 4))
                p.fillPath(yol, g)
                p.setPen(QPen(alfa(t.p1, 95), 1))
                p.drawPath(yol)
                p.setPen(Qt.NoPen)
                p.setBrush(C(t.p1))
                if t.qrad > 3:
                    p.drawRoundedRect(QRectF(0, 9, 3, h - 18), 1.5, 1.5)
                else:
                    p.drawRect(QRectF(0, 9, 3, h - 18))
            else:
                p.fillPath(yol, alfa(t.p2, 16))
                p.setPen(QPen(alfa(t.p2, 70), 1))
                p.drawPath(yol)
        renk = C(t.p1_yazi or t.p1) if sec else (C(t.baslik_metin) if uz else C(t.soluk))
        ikon_ciz(p, self._simge, QRectF(16, (h - 18) / 2, 18, 18), renk)
        p.end()


# --------------------------------------------------------------------- kart

class ElideEtiket(QLabel):
    """Genişliğe sığmayan metni '…' ile kısaltır (tam metin ipucunda); kartın genişliğini zorlamaz."""

    def __init__(self, metin=""):
        super().__init__()
        self._tam = ""
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.setMinimumWidth(0)
        self.setText(metin)

    def setText(self, metin):
        self._tam = metin
        self._kisalt()

    def _kisalt(self):
        fm = self.fontMetrics()
        gorunen = fm.elidedText(self._tam, Qt.ElideRight, max(10, self.width())) if self.width() > 10 else self._tam
        QLabel.setText(self, gorunen)
        if gorunen != self._tam:
            self.setToolTip(self._tam)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._kisalt()

    def showEvent(self, e):
        super().showEvent(e)
        self._kisalt()


class DiziKarti(CamKatman):
    """Bir dizinin kartı. Bir kez oluşturulur; filtre/arama sırasında yeniden kurulmaz."""

    def __init__(self, pencere, d):
        super().__init__(kes=16, taban=228, hover_etkisi=True)
        self.pencere, self.d = pencere, d
        self.film = bool(d.get("film"))
        self.ad_anahtar = d["ad"].casefold()
        self.setObjectName("seriesCard")
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        ana = QHBoxLayout(self)                    # yatay kart: solda afiş, sağda bilgiler
        ana.setContentsMargins(10, 10, 12, 10)
        ana.setSpacing(KART_ARA)

        self.poster = PosterLabel(d["ad"], dikey=self.film)
        ilk_g = FILM_AFIS_MIN if self.film else AFIS_MIN
        self.poster.setFixedSize(ilk_g, self.poster._yuk(ilk_g))
        self.poster.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        ana.addWidget(self.poster, 0, Qt.AlignVCenter)

        sag = QVBoxLayout()
        sag.setSpacing(4)
        sag.setContentsMargins(0, 0, 0, 0)
        ana.addLayout(sag, 1)
        ana.setAlignment(sag, Qt.AlignVCenter)
        self.sag = sag

        self.meta = ElideEtiket()                # yalnızca "yeni sezon bekleniyor" kartlarında görünür
        self.meta.setObjectName("cardMeta")
        sag.addWidget(self.meta)

        ust = QHBoxLayout()
        ust.setSpacing(4)
        ust.setContentsMargins(0, 0, 0, 0)
        ad = ElideEtiket(d["ad"])
        ad.setObjectName("seriesTitle")
        ad.setTextInteractionFlags(Qt.TextSelectableByMouse)
        ad.setToolTip(d["ad"])
        ad.setContextMenuPolicy(Qt.NoContextMenu)      # sağ tık kartın menüsünü açsın
        ust.addWidget(ad, 1)
        self.tasi = CyberDugme(ikon="tasi", stil="tasi", kes=6, boyut=(32, 28), ikon_px=14, kalinlik=2.6)
        self.sil = CyberDugme(ikon="sil", stil="tehlike", kes=6, boyut=(32, 28), ikon_px=13, kalinlik=2.6)
        self.sil.setToolTip("Filmi sil" if self.film else "Diziyi sil")
        ust.addWidget(self.tasi)
        ust.addWidget(self.sil)
        self.tasi.clicked.connect(lambda: pencere.tasi(self.d))
        self.sil.clicked.connect(lambda: pencere.sil(self.d))
        sag.addLayout(ust)
        if self.film:
            self.tasi.hide()                      # filmler "sezon bekleyen" listesine taşınmaz

        self.konum = QLabel()
        self.konum.setObjectName("positionValue")
        sag.addWidget(self.konum)

        self.aciklama = ElideEtiket()
        self.aciklama.setObjectName("progressCaption")
        self.cubuk = DolumCubugu()
        sag.addWidget(self.aciklama)
        sag.addWidget(self.cubuk)

        kontrol = QHBoxLayout()
        kontrol.setContentsMargins(0, 3, 0, 0)
        kontrol.setSpacing(4)
        self.deger_etiketleri = {}
        if self.film:
            self.izlendi_btn = CyberDugme("İZLENDİ İŞARETLE", stil="hayalet", kes=5, yukseklik=26, yazi_px=11)
            self.izlendi_btn.setMinimumWidth(150)
            self.izlendi_btn.clicked.connect(lambda: pencere.film_izlendi(self))
            kontrol.addWidget(self.izlendi_btn)
        else:
            kontrol.addLayout(self._mini_kontrol("S", "s", "Sezon"))
            kontrol.addSpacing(6)
            kontrol.addLayout(self._mini_kontrol("B", "b", "Bölüm"))
        kontrol.addStretch(1)
        sag.addLayout(kontrol)

        self.durum_ayarla(d.get("bekle", False))
        self.ilerleme_guncelle(animasyon=False)

    def en_az_genislik(self):
        """Kartın taşmadan sığabileceği en dar genişlik (afiş en küçük hâlindeyken)."""
        return (FILM_AFIS_MIN if self.film else AFIS_MIN) + KART_ARA + self.sag.minimumSize().width() + KART_DIS_BOSLUK

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if self.film:
            w = max(FILM_AFIS_MIN, min(FILM_AFIS_MAX, int(self.width() * FILM_AFIS_ORAN)))
        else:
            w = max(AFIS_MIN, min(AFIS_MAX, int(self.width() * AFIS_ORAN)))
        if w != self.poster.width():
            self.poster.setFixedSize(w, self.poster._yuk(w))

    def contextMenuEvent(self, e):
        self.pencere.kart_menusu(self, e.globalPos())
        e.accept()

    def _mini_kontrol(self, kisa, alan, uzun):
        grup = QHBoxLayout()
        grup.setSpacing(3)
        etiket = QLabel(kisa)
        etiket.setObjectName("controlCaption")
        etiket.setToolTip(uzun)
        deger = QLabel(f"{self.d[alan]:02d}")
        deger.setObjectName("quickValue")
        deger.setAlignment(Qt.AlignCenter)
        self.deger_etiketleri[alan] = deger
        eksi = CyberDugme(ikon="eksi", stil="adim", kes=5, boyut=(26, 24), ikon_px=11, kalinlik=3.0)
        arti = CyberDugme(ikon="arti", stil="adim", kes=5, boyut=(26, 24), ikon_px=11, kalinlik=3.0)
        for dugme, ipucu in ((eksi, f"{uzun} azalt"), (arti, f"{uzun} artır")):
            dugme.setCursor(Qt.PointingHandCursor)
            dugme.setToolTip(ipucu)
        eksi.clicked.connect(lambda: self.pencere.degistir(self, alan, -1))
        arti.clicked.connect(lambda: self.pencere.degistir(self, alan, 1))
        grup.addWidget(etiket)
        grup.addWidget(eksi)
        grup.addWidget(deger)
        grup.addWidget(arti)
        return grup

    def _ozellik(self, widget, ad, deger):
        if widget.property(ad) != deger:
            widget.setProperty(ad, deger)
            widget.style().unpolish(widget)
            widget.style().polish(widget)
            widget.update()

    def durum_ayarla(self, bekliyor):
        if self.film:
            bekliyor = False
        self.meta.setText("YENİ SEZON BEKLENİYOR" if bekliyor else "İZLEMEYE DEVAM")
        self._ozellik(self.meta, "bekle", bool(bekliyor))
        self.meta.setVisible(bool(bekliyor))     # izleyenlerde bölüm başlığı zaten söylüyor
        self.bekliyor = bool(bekliyor)
        self._vurgu = C(T.bekle) if bekliyor else C(T.p2)
        self.update()
        self._tasi_ipucu()

    def _tasi_ipucu(self, tam=False, yeni=False):
        if yeni:
            self.tasi.setToolTip("Yeni sezon yayında — izlemeye devam listesine al")
        elif self.bekliyor:
            self.tasi.setToolTip("İzlemeye devam listesine al")
        elif tam:
            self.tasi.setToolTip("Sezon tamamlandı — yeni sezon bekleyenlere almak ister misin?")
        else:
            self.tasi.setToolTip("Yeni sezon bekleyenlere al")

    def degerleri_yaz(self):
        for alan, etiket in self.deger_etiketleri.items():
            etiket.setText(f"{self.d[alan]:02d}")

    def ilerleme_guncelle(self, animasyon=True):
        d = self.d
        meta = self.pencere.metadata_cache.get(self.ad_anahtar)
        meta = meta if isinstance(meta, dict) else {}
        if self.film:
            self._film_guncelle(meta, animasyon)
            return
        self.konum.setText(f"SEZON {d['s']:02d}   ·   BÖLÜM {d['b']:02d}")
        toplam = self.pencere.sezon_bolum_toplami(d["ad"], d["s"])
        if toplam:
            tam = d["b"] >= toplam
            self.aciklama.setText(f"{min(d['b'], toplam):02d} / {toplam:02d} BÖLÜM"
                                  + ("   ·   SEZON TAMAM" if tam else ""))
            self.cubuk.ayarla(d["b"], toplam, animasyon)
        else:
            tam = False
            if meta.get("source") == "AniList":
                self.aciklama.setText(f"{d['b']:02d}. BÖLÜM")
            else:
                self.aciklama.setText(f"{d['b']:02d}. BÖLÜM   ·   SEZON BİLGİSİ BEKLENİYOR")
            self.cubuk.ayarla(0, 0, False)
        self._ozellik(self.aciklama, "tam", bool(tam))
        yeni = bool(self.bekliyor and (meta.get("aired_sezon") or 0) > d["s"])
        oneri = bool(tam and not self.bekliyor) or yeni
        self._ozellik(self.tasi, "oneri", oneri)
        self._tasi_ipucu(bool(tam and not self.bekliyor), yeni)
        self._rozetler(meta, yeni)

    def _sonraki_metni(self, meta):
        """Posterin sol altındaki küçük bilgi: sonraki bölüm (dizi) ya da çıkış tarihi (film)."""
        if not GUNC.get("sonraki", True):
            return "", ""
        bugun = datetime.date.today()
        if self.film:
            bilgi = meta.get("film") if isinstance(meta.get("film"), dict) else {}
            t = tarih_coz(bilgi.get("cikis"))
            if t is not None and t >= bugun:
                return f"ÇIKIŞ  ·  {tarih_kisa(t)}", f"Çıkış tarihi: {t.strftime('%d.%m.%Y')}"
            return "", ""
        s = meta.get("sonraki")
        if isinstance(s, dict):
            t = tarih_coz(s.get("t"))
            if t is not None and t >= bugun:
                b, sz = int(s.get("b") or 0), int(s.get("s") or 0)
                kod = f"S{sz:02d} B{b:02d}" if sz else f"B{b:02d}"
                return f"SONRAKİ  {kod}  ·  {tarih_kisa(t)}", f"Sonraki bölüm: {kod} — {t.strftime('%d.%m.%Y')}"
        return "", ""

    def _rozetler(self, meta, yeni):
        if yeni:
            self.poster.rozet_ayarla("★  YENİ SEZON YAYINDA", C((255, 205, 80)))
        else:
            self.poster.rozet_ayarla("", C(T.p2))
        alt, ipucu = self._sonraki_metni(meta)
        self.poster.alt_ayarla(alt)
        self.poster.setToolTip(ipucu)

    def _film_guncelle(self, meta, animasyon):
        d = self.d
        izlendi = bool(d.get("izlendi"))
        bilgi = meta.get("film") if isinstance(meta.get("film"), dict) else {}
        parcalar = ["FİLM"]
        if bilgi.get("yil"):
            parcalar.append(str(bilgi["yil"]))
        try:
            if bilgi.get("sure"):
                parcalar.append(f"{int(bilgi['sure'])} DK")
        except (TypeError, ValueError):
            pass
        self.konum.setText("   ·   ".join(parcalar))
        self.aciklama.setText("İZLENDİ" if izlendi else "HENÜZ İZLENMEDİ")
        self.cubuk.ayarla(1 if izlendi else 0, 1, animasyon)
        self._ozellik(self.aciklama, "tam", izlendi)
        self.izlendi_btn.setText("İZLENMEDİ YAP" if izlendi else "İZLENDİ İŞARETLE")
        self.izlendi_btn._stil = "birincil" if izlendi else "hayalet"
        self.izlendi_btn.update()
        self.poster.rozet_ayarla("FİLM", C(T.p2))
        alt, ipucu = self._sonraki_metni(meta)
        self.poster.alt_ayarla(alt)
        self.poster.setToolTip(ipucu)



# ------------------------------------------------------------ arka plan (tema başına desen)

def zemin_taban(w, h):
    """Düşük çözünürlüklü yumuşak katman: zemin rengi, gradyan, ışıltılar, vinyet."""
    t = T
    lw, lh = max(2, w // 3), max(2, h // 3)
    px = QPixmap(lw, lh)
    px.fill(C(t.zemin))
    p = QPainter(px)
    p.setRenderHint(QPainter.Antialiasing)
    if t.gradyan:
        g = QLinearGradient(0, 0, 0, lh)
        for pos, rgb in t.gradyan:
            g.setColorAt(pos, C(rgb))
        p.fillRect(px.rect(), g)
    for cx, cy, rad, rgb, a in t.glow:
        glow = QRadialGradient(lw * cx, lh * cy, max(lw, lh) * rad)
        glow.setColorAt(0, C(rgb, a))
        glow.setColorAt(.55, C(rgb, a * .3))
        glow.setColorAt(1, C(rgb, 0))
        p.fillRect(px.rect(), glow)
    if t.vin:
        vin = QRadialGradient(lw * .5, lh * .5, max(lw, lh) * .78)
        vin.setColorAt(0, C(t.vin_renk, 0))
        vin.setColorAt(1, C(t.vin_renk, t.vin))
        p.fillRect(px.rect(), vin)
    p.end()
    return px


def _ov_cyber(p, w, h):
    t = T
    c = t.p2
    rnd = random.Random(23)
    # ufuk parıltısı
    g = QLinearGradient(0, h * .55, 0, h)
    g.setColorAt(0, C(t.bekle, 0))
    g.setColorAt(1, C(t.bekle, 40))
    p.fillRect(QRectF(0, h * .55, w, h * .45), g)
    # gece şehri silueti
    x = -10.0
    p.setPen(Qt.NoPen)
    while x < w:
        bw, bh = rnd.uniform(26, 72), rnd.uniform(h * .05, h * .24)
        top = h - bh
        p.fillRect(QRectF(x, top, bw, bh), C((5, 7, 13), 238))
        p.fillRect(QRectF(x, top, bw, 1.5), C(rnd.choice((t.p2, t.bekle, t.p1)), 130))
        wx = x + 5
        while wx < x + bw - 6:
            wy = top + 7
            while wy < h - 6:
                if rnd.random() < .15:
                    p.fillRect(QRectF(wx, wy, 3, 4), C(rnd.choice((t.p1, t.p2, t.bekle)), rnd.randint(70, 170)))
                wy += 9
            wx += 8
        if rnd.random() < .3:
            p.setPen(QPen(C((120, 130, 150), 150), 1))
            p.drawLine(QPointF(x + bw * .5, top), QPointF(x + bw * .5, top - 14))
            p.setPen(Qt.NoPen)
            p.setBrush(C(t.tehlike, 230))
            p.drawEllipse(QPointF(x + bw * .5, top - 15), 1.8, 1.8)
        x += bw + rnd.uniform(0, 5)
    # ızgara
    gr = QPixmap(64, 64)
    gr.fill(Qt.transparent)
    q = QPainter(gr)
    q.fillRect(0, 0, 64, 1, C(c, 15))
    q.fillRect(0, 0, 1, 64, C(c, 15))
    q.fillRect(0, 32, 64, 1, C(c, 6))
    q.fillRect(32, 0, 1, 64, C(c, 6))
    q.fillRect(30, 32, 5, 1, C(c, 44))
    q.fillRect(32, 30, 1, 5, C(c, 44))
    q.end()
    p.drawTiledPixmap(QRect(0, 0, w, h), gr)
    # yağmur
    p.setPen(QPen(C(c, 16), 1))
    for _ in range(120):
        x0, y0 = rnd.uniform(0, w), rnd.uniform(0, h)
        p.drawLine(QPointF(x0, y0), QPointF(x0 - 4, y0 + 15))
    # tarama çizgileri
    s = QPixmap(1, 4)
    s.fill(Qt.transparent)
    q = QPainter(s)
    q.fillRect(0, 3, 1, 1, QColor(0, 0, 0, 40))
    q.end()
    p.drawTiledPixmap(QRect(0, 0, w, h), s)


def _ov_aurora(p, w, h):
    t = T
    rnd = random.Random(7)
    renkler = (t.p1, t.p2, (90, 200, 255))
    for i in range(7):
        x0 = w * (.04 + .14 * i) + rnd.uniform(-20, 20)
        amp, ph, gen = rnd.uniform(18, 46), rnd.uniform(0, 6.28), w * rnd.uniform(.07, .12)
        rc = renkler[i % 3]
        sol = [(x0 + amp * math.sin(j / 24.0 * 5 + ph), h * j / 24.0) for j in range(25)]
        yol = QPainterPath(QPointF(*sol[0]))
        for q in sol[1:]:
            yol.lineTo(QPointF(*q))
        for x, y in reversed(sol):
            yol.lineTo(QPointF(x + gen, y))
        yol.closeSubpath()
        g = QLinearGradient(0, 0, 0, h * .85)
        g.setColorAt(0, C(rc, 0))
        g.setColorAt(.25, C(rc, 40))
        g.setColorAt(.6, C(rc, 14))
        g.setColorAt(1, C(rc, 0))
        p.fillPath(yol, g)
    p.setPen(Qt.NoPen)
    for _ in range(40):
        p.setBrush(C((255, 255, 255), rnd.randint(40, 140)))
        p.drawEllipse(QPointF(rnd.uniform(0, w), rnd.uniform(0, h * .5)), 1.1, 1.1)


def _ov_dalga(p, w, h):
    t = T
    rnd = random.Random(3)
    p.setBrush(Qt.NoBrush)
    for k in range(7):
        y0, amp, fr, ph = h * (.50 + .075 * k), 7 + 2.5 * k, .020 - .0012 * k, rnd.uniform(0, 6.28)
        yol = QPainterPath(QPointF(0, y0))
        x = 0
        while x <= w + 8:
            x += 8
            yol.lineTo(QPointF(x, y0 + amp * math.sin(x * fr + ph)))
        p.setPen(QPen(C(t.p2 if k % 2 else t.p1, 16 + k * 3), 1.4))
        p.drawPath(yol)
    p.setPen(QPen(C(t.p1, 36), 1))
    for _ in range(14):
        r = rnd.uniform(3, 10)
        p.drawEllipse(QPointF(rnd.uniform(0, w), rnd.uniform(h * .2, h)), r, r)


def _ov_gunes(p, w, h):
    t = T
    rnd = random.Random(11)
    cx, cy, r = w * .74, h * .60, min(w, h) * .26
    g = QLinearGradient(0, cy - r, 0, cy + r)
    g.setColorAt(0, C(t.p1, 175))
    g.setColorAt(1, C(t.p2, 175))
    p.setPen(Qt.NoPen)
    p.setBrush(g)
    p.drawEllipse(QPointF(cx, cy), r, r)
    p.setCompositionMode(QPainter.CompositionMode_Clear)
    y, hh = cy + r * .08, 2.0
    while y < cy + r:
        p.fillRect(QRectF(cx - r - 2, y, 2 * r + 4, hh), Qt.black)
        y += hh + 5.0
        hh += 1.1
    p.setCompositionMode(QPainter.CompositionMode_SourceOver)
    for k in range(2):
        n = 14
        pts = [(0, h)]
        for i in range(n + 1):
            pts.append((w * i / n, h * (.86 - .07 * k) - rnd.uniform(0, h * (.13 - .04 * k)) * (.4 + .6 * abs(math.sin(i * 1.3 + k)))))
        pts.append((w, h))
        yol = QPainterPath(QPointF(*pts[0]))
        for q in pts[1:]:
            yol.lineTo(QPointF(*q))
        yol.closeSubpath()
        p.fillPath(yol, C(karistir(t.zemin, (0, 0, 0), .35 + .25 * k), 170 + 50 * k))


def _ov_orman(p, w, h):
    rnd = random.Random(5)
    for i in range(5):
        x, gen = w * (.05 + .2 * i) + rnd.uniform(-30, 30), w * .04
        yol = QPainterPath(QPointF(x, 0))
        yol.lineTo(x + gen, 0)
        yol.lineTo(x + gen + h * .55, h)
        yol.lineTo(x + h * .55, h)
        yol.closeSubpath()
        g = QLinearGradient(x, 0, x + h * .55, h)
        g.setColorAt(0, C((220, 255, 190), 22))
        g.setColorAt(1, C((220, 255, 190), 0))
        p.fillPath(yol, g)
    p.setPen(Qt.NoPen)
    for _ in range(22):
        x, y, r = rnd.uniform(0, w), rnd.uniform(h * .2, h), rnd.uniform(8, 18)
        gg = QRadialGradient(x, y, r)
        gg.setColorAt(0, C((220, 255, 120), 110))
        gg.setColorAt(1, C((220, 255, 120), 0))
        p.setBrush(gg)
        p.drawEllipse(QPointF(x, y), r, r)


def _ov_sakura(p, w, h):
    t = T
    rnd = random.Random(21)
    p.setPen(Qt.NoPen)
    for _ in range(46):
        s = rnd.uniform(5, 12)
        p.save()
        p.translate(rnd.uniform(0, w), rnd.uniform(0, h))
        p.rotate(rnd.uniform(0, 360))
        p.setBrush(C(t.p1 if rnd.random() < .7 else (255, 255, 255), rnd.uniform(26, 70)))
        p.drawEllipse(QPointF(0, 0), s, s * .55)
        p.restore()


_NOIR_DOKU = []


def _ov_noir(p, w, h):
    if not _NOIR_DOKU:
        img = QImage(96, 96, QImage.Format_ARGB32)
        img.fill(0)
        rnd = random.Random(1)
        for y in range(96):
            for x in range(96):
                a = rnd.choice((0, 0, 0, 6, 12, 18))
                if a:
                    img.setPixelColor(x, y, QColor(255, 255, 255, a))
        _NOIR_DOKU.append(QPixmap.fromImage(img))
    # jaluzi ışığı
    g = QLinearGradient(0, 0, w * .9, h * .9)
    g.setColorAt(0, C((255, 255, 255), 19))
    g.setColorAt(.55, C((255, 255, 255), 5))
    g.setColorAt(1, C((255, 255, 255), 0))
    tan = .62
    x = -h * tan
    p.setPen(Qt.NoPen)
    p.setBrush(QBrush(g))
    while x < w:
        bant = QPainterPath(QPointF(x, 0))
        bant.lineTo(QPointF(x + 34, 0))
        bant.lineTo(QPointF(x + 34 + h * tan, h))
        bant.lineTo(QPointF(x + h * tan, h))
        bant.closeSubpath()
        p.drawPath(bant)
        x += 78
    rg = QRadialGradient(w * .5, -h * .1, h * .9)
    rg.setColorAt(0, C((255, 255, 255), 16))
    rg.setColorAt(1, C((255, 255, 255), 0))
    p.fillRect(QRectF(0, 0, w, h), rg)
    p.drawTiledPixmap(QRect(0, 0, w, h), _NOIR_DOKU[0])
    p.setBrush(Qt.NoBrush)
    p.setPen(QPen(C((255, 255, 255), 24), 1))
    p.drawRect(QRectF(6, 6, w - 12, h - 12))


def _ov_terminal(p, w, h):
    t = T
    rnd = random.Random(9)
    s = QPixmap(1, 3)
    s.fill(Qt.transparent)
    q = QPainter(s)
    q.fillRect(0, 2, 1, 1, QColor(0, 0, 0, 80))
    q.end()
    p.drawTiledPixmap(QRect(0, 0, w, h), s)
    g = QLinearGradient(0, h * .30, 0, h * .46)
    g.setColorAt(0, C(t.p1, 0))
    g.setColorAt(.5, C(t.p1, 14))
    g.setColorAt(1, C(t.p1, 0))
    p.fillRect(QRectF(0, h * .30, w, h * .16), g)
    g2 = QLinearGradient(0, h * .74, 0, h * .80)
    g2.setColorAt(0, C(t.p1, 0))
    g2.setColorAt(.5, C(t.p1, 8))
    g2.setColorAt(1, C(t.p1, 0))
    p.fillRect(QRectF(0, h * .74, w, h * .06), g2)
    p.setPen(Qt.NoPen)
    for _ in range(260):
        p.setBrush(C(t.p1, rnd.randint(6, 26)))
        p.drawRect(QRectF(rnd.uniform(0, w), rnd.uniform(0, h), 2, 1))
    p.setBrush(Qt.NoBrush)
    p.setPen(QPen(C(t.p1, 20), 7))
    p.drawRoundedRect(QRectF(7, 7, w - 14, h - 14), 16, 16)
    p.setPen(QPen(C(t.p1, 70), 1.2))
    p.drawRoundedRect(QRectF(4, 4, w - 8, h - 8), 18, 18)
    p.setFont(fontu(px=11, kalin=QFont.Normal))
    p.setPen(C(t.p1, 44))
    satirlar = ("BIOS v2.04 ........ OK", "MOUNT /KOLEKSIYON ... OK", "SERIES.DAT ........ LOADED", "C:\\> _")
    for i, sat in enumerate(satirlar):
        p.drawText(QPointF(w - 236, h - 14 - (len(satirlar) - 1 - i) * 14), sat)


def _ov_vhs(p, w, h):
    t = T
    rnd = random.Random(14)
    s = QPixmap(1, 4)
    s.fill(Qt.transparent)
    q = QPainter(s)
    q.fillRect(0, 2, 1, 1, QColor(0, 0, 0, 70))
    q.end()
    p.drawTiledPixmap(QRect(0, 0, w, h), s)
    p.setPen(Qt.NoPen)
    for y0, bh, al in ((h * .22, 10, 16), (h * .58, 22, 12), (h * .83, 6, 20)):
        g = QLinearGradient(0, y0, 0, y0 + bh)
        g.setColorAt(0, C((255, 255, 255), 0))
        g.setColorAt(.5, C((255, 255, 255), al))
        g.setColorAt(1, C((255, 255, 255), 0))
        p.fillRect(QRectF(0, y0, w, bh), g)
    for _ in range(34):
        p.setBrush(C(rnd.choice((t.p1, t.p2, (255, 255, 255))), rnd.randint(14, 44)))
        p.drawRect(QRectF(rnd.uniform(0, w * .9), rnd.uniform(h * .92, h), rnd.uniform(30, 160), 1.5))
    for _ in range(220):
        p.setBrush(C((255, 255, 255), rnd.randint(6, 24)))
        p.drawRect(QRectF(rnd.uniform(0, w), rnd.uniform(0, h), 2, 1))
    p.setBrush(Qt.NoBrush)
    p.setPen(QPen(C(t.p2, 22), 6))
    p.drawRect(QRectF(3, 3, w - 6, h - 6))
    p.setPen(QPen(C(t.p1, 22), 3))
    p.drawRect(QRectF(6, 6, w - 12, h - 12))
    p.setFont(fontu(px=13, kalin=QFont.Bold))
    p.setPen(C((255, 255, 255), 78))
    p.drawText(QPointF(w - 150, h - 34), "▶ PLAY")
    p.setFont(fontu(px=11, kalin=QFont.Normal))
    p.setPen(C((255, 255, 255), 52))
    p.drawText(QPointF(w - 150, h - 16), "SP   0:42:17")


def _ov_vista(p, w, h):
    """Vista 'Aurora' duvar kağıdı: karanlık zeminde süzülen yeşil-camgöbeği ışık şeritleri."""
    rnd = random.Random(11)
    p.setPen(Qt.NoPen)
    # merkezdeki sıcak yeşil ışıma
    cx, cy = w * .34, h * .62
    g = QRadialGradient(cx, cy, w * .55)
    g.setColorAt(0, C((120, 255, 190), 58))
    g.setColorAt(.45, C((40, 190, 140), 24))
    g.setColorAt(1, C((20, 120, 110), 0))
    p.setBrush(g)
    p.drawEllipse(QPointF(cx, cy), w * .55, h * .9)
    # süzülen ışık şeritleri
    renkler = (((90, 255, 190), (60, 190, 255)), ((150, 255, 170), (50, 200, 210)), ((70, 220, 255), (120, 255, 200)),
               ((190, 255, 200), (70, 210, 190)), ((80, 200, 255), (110, 255, 180)))
    for k, (c1, c2) in enumerate(renkler):
        y0 = h * (.95 - .17 * k)
        e = h * (.50 + .05 * k)
        ust = QPainterPath(QPointF(-30, y0))
        ust.cubicTo(QPointF(w * .22, y0 - e), QPointF(w * .56, y0 + e * .55), QPointF(w + 30, y0 - e * .85))
        alt = QPainterPath(QPointF(w + 30, y0 - e * .85 + 30 + k * 9))
        alt.cubicTo(QPointF(w * .56, y0 + e * .55 + 46), QPointF(w * .22, y0 - e + 40), QPointF(-30, y0 + 26 + k * 7))
        ust.connectPath(alt)
        ust.closeSubpath()
        gg = QLinearGradient(0, 0, w, 0)
        gg.setColorAt(0, C(c2, 0))
        gg.setColorAt(.35, C(c1, 38 - k * 3))
        gg.setColorAt(.7, C(c2, 26))
        gg.setColorAt(1, C(c1, 0))
        p.fillPath(ust, gg)
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(C((210, 255, 235), 54 - k * 8), 1.4))
        kenar = QPainterPath(QPointF(-30, y0))
        kenar.cubicTo(QPointF(w * .22, y0 - e), QPointF(w * .56, y0 + e * .55), QPointF(w + 30, y0 - e * .85))
        p.drawPath(kenar)
        p.setPen(Qt.NoPen)
    # yumuşak ışık noktaları (bokeh)
    for _ in range(18):
        x, y, r = rnd.uniform(0, w), rnd.uniform(h * .05, h), rnd.uniform(6, 22)
        gg = QRadialGradient(x, y, r)
        gg.setColorAt(0, C((170, 255, 220), 34))
        gg.setColorAt(1, C((170, 255, 220), 0))
        p.setBrush(gg)
        p.drawEllipse(QPointF(x, y), r, r)
    # Aero cam yansıması: sol üstten çapraz parlak şerit
    yan = QPainterPath(QPointF(0, 0))
    yan.lineTo(QPointF(w * .52, 0))
    yan.lineTo(QPointF(0, h * .66))
    yan.closeSubpath()
    g2 = QLinearGradient(0, 0, w * .32, h * .32)
    g2.setColorAt(0, C((255, 255, 255), 26))
    g2.setColorAt(1, C((255, 255, 255), 0))
    p.fillPath(yan, g2)


def _ov_film(p, w, h):
    t = T
    cone = QPainterPath(QPointF(w * .5 - 18, 0))
    cone.lineTo(w * .5 + 18, 0)
    cone.lineTo(w * .95, h)
    cone.lineTo(w * .05, h)
    cone.closeSubpath()
    g = QLinearGradient(0, 0, 0, h)
    g.setColorAt(0, C(karistir((255, 255, 255), t.p1, .25), 22))
    g.setColorAt(1, C((255, 255, 255), 0))
    p.fillPath(cone, g)
    rb = QPainterPath(QPointF(w * .55, 0))
    rb.cubicTo(w * .45, h * .3, w * .62, h * .6, w * .50, h)
    rb.lineTo(w * .60, h)
    rb.cubicTo(w * .72, h * .6, w * .54, h * .3, w * .66, 0)
    rb.closeSubpath()
    g2 = QLinearGradient(0, 0, 0, h)
    g2.setColorAt(0, C(t.p1, 0))
    g2.setColorAt(.5, C(t.p1, 24))
    g2.setColorAt(1, C(t.p1, 0))
    p.fillPath(rb, g2)
    for x0 in (0, w - 16):
        p.fillRect(QRectF(x0, 0, 16, h), C((0, 0, 0), 120))
    p.setPen(Qt.NoPen)
    p.setBrush(C((255, 255, 255), 34))
    for y in range(6, h - 8, 22):
        p.drawRoundedRect(QRectF(4.5, y, 7, 11), 2, 2)
        p.drawRoundedRect(QRectF(w - 11.5, y, 7, 11), 2, 2)
    p.setPen(QPen(C((255, 255, 255), 14), 1))
    for y in range(0, h, 66):
        p.drawLine(QPointF(0, y), QPointF(16, y))
        p.drawLine(QPointF(w - 16, y), QPointF(w, y))


def _ov_deco(p, w, h):
    t = T
    cx, cy = w * .5, h * 1.04
    p.setPen(QPen(C(t.p1, 18), 1.2))
    for i in range(-18, 19):
        a = math.radians(-90 + i * 4.6)
        p.drawLine(QPointF(cx, cy), QPointF(cx + math.cos(a) * w * 1.2, cy + math.sin(a) * w * 1.2))
    p.setBrush(Qt.NoBrush)
    p.setPen(QPen(C(t.p1, 28), 1.2))
    for k in range(1, 5):
        p.drawEllipse(QPointF(cx, cy), h * .18 * k, h * .18 * k)


def _ov_buzul(p, w, h):
    rnd = random.Random(9)
    cols, rows = 9, 6
    pts = [[(w * i / cols + (rnd.uniform(-.4, .4) * w / cols if 0 < i < cols else 0),
             h * j / rows + (rnd.uniform(-.4, .4) * h / rows if 0 < j < rows else 0))
            for i in range(cols + 1)] for j in range(rows + 1)]
    p.setPen(Qt.NoPen)
    for j in range(rows):
        for i in range(cols):
            a, b, c, d = pts[j][i], pts[j][i + 1], pts[j + 1][i + 1], pts[j + 1][i]
            for tri in ((a, b, c), (a, c, d)):
                col = C((255, 255, 255), rnd.randint(10, 70)) if rnd.random() < .5 else C((70, 130, 200), rnd.randint(4, 22))
                yol = QPainterPath(QPointF(*tri[0]))
                yol.lineTo(QPointF(*tri[1]))
                yol.lineTo(QPointF(*tri[2]))
                yol.closeSubpath()
                p.fillPath(yol, col)


def _ov_steam(p, w, h):
    t = T
    for cx, cy, ro, n, rot, k in ((w * .90, h * .82, h * .46, 18, .2, 1), (w * .64, h * 1.06, h * .28, 12, .5, .9),
                                  (w * .05, h * .08, h * .32, 14, .1, .9), (w * .34, -h * .06, h * .20, 10, .3, .8)):
        p.setPen(QPen(C(t.p1, 52 * k), 2))
        p.setBrush(C(t.p1, 14 * k))
        p.drawPath(disli_yol(cx, cy, ro, ro * .86, n, rot, ro * .2))
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(C(t.p1, 34 * k), 1.5))
        p.drawEllipse(QPointF(cx, cy), ro * .58, ro * .58)
    p.setPen(Qt.NoPen)
    p.setBrush(C(t.p1, 80))
    for x in range(20, w, 40):
        p.drawEllipse(QPointF(x, 4), 1.6, 1.6)
        p.drawEllipse(QPointF(x, h - 4), 1.6, 1.6)
    for y in range(20, h, 40):
        p.drawEllipse(QPointF(4, y), 1.6, 1.6)
        p.drawEllipse(QPointF(w - 4, y), 1.6, 1.6)


def _ov_diesel(p, w, h):
    t = T
    cols, rows = 4, 3
    for i in range(1, cols):
        x = w * i / cols
        p.fillRect(QRectF(x - 1, 0, 2, h), QColor(0, 0, 0, 110))
        p.fillRect(QRectF(x + 1, 0, 1, h), QColor(255, 255, 255, 12))
    for j in range(1, rows):
        y = h * j / rows
        p.fillRect(QRectF(0, y - 1, w, 2), QColor(0, 0, 0, 110))
        p.fillRect(QRectF(0, y + 1, w, 1), QColor(255, 255, 255, 12))
    for i in range(1, cols):
        for j in range(1, rows):
            percin_ciz(p, w * i / cols, h * j / rows, 3, karistir(t.p2, (0, 0, 0), .3))
    for yb in (0, h - 7):
        bar = QRectF(0, yb, w, 7)
        p.setClipRect(bar)
        p.fillRect(bar, C(t.p1, 215))
        p.setPen(QPen(QColor(10, 10, 8, 235), 5))
        x = -10
        while x < w + 10:
            p.drawLine(QPointF(x, yb + 9), QPointF(x + 9, yb - 2))
            x += 20
        p.setClipping(False)


def _ov_solar(p, w, h):
    t = T
    p.setPen(Qt.NoPen)
    for i in range(12):
        a = math.radians(98 + i * 6.4)
        b = math.radians(98 + i * 6.4 + 2.6)
        yol = QPainterPath(QPointF(w * 1.02, -h * .04))
        yol.lineTo(QPointF(w * 1.02 + math.cos(a) * w * 1.5, -h * .04 + math.sin(a) * w * 1.5))
        yol.lineTo(QPointF(w * 1.02 + math.cos(b) * w * 1.5, -h * .04 + math.sin(b) * w * 1.5))
        yol.closeSubpath()
        p.fillPath(yol, C(t.p2, 16))
    yol = QPainterPath(QPointF(0, h - 26))
    x = 0
    while x < w + 10:
        x += 8
        yol.lineTo(QPointF(x, h - 26 + 10 * math.sin(x / 70.0)))
    p.setBrush(Qt.NoBrush)
    p.setPen(QPen(C(t.p1, 90), 2))
    p.drawPath(yol)
    for n, x in enumerate(range(30, w, 64)):
        y = h - 26 + 10 * math.sin(x / 70.0)
        motif_ciz(p, x, y + (-9 if n % 2 else 9), 7, "yaprak", t.p1, 120)


def _ov_vapor(p, w, h):
    t = T
    hor, cx, r = h * .66, w * .5, min(w, h) * .19
    g = QLinearGradient(0, hor - r, 0, hor)
    g.setColorAt(0, C((255, 251, 150), 175))
    g.setColorAt(1, C(t.p1, 175))
    p.setPen(Qt.NoPen)
    p.setBrush(g)
    p.setClipRect(QRectF(0, 0, w, hor))
    p.drawEllipse(QPointF(cx, hor), r, r)
    p.setCompositionMode(QPainter.CompositionMode_Clear)
    for k in range(6):
        p.fillRect(QRectF(cx - r, hor - r * .62 + k * r * .1, 2 * r, 1.4 + k * .55), Qt.black)
    p.setCompositionMode(QPainter.CompositionMode_SourceOver)
    p.setClipping(False)
    fl = QLinearGradient(0, hor, 0, h)
    fl.setColorAt(0, C((30, 8, 70), 0))
    fl.setColorAt(1, C((20, 4, 50), 190))
    p.fillRect(QRectF(0, hor, w, h - hor), fl)
    p.setPen(QPen(C(t.p2, 90), 1))
    for k in range(1, 14):
        y = hor + (h - hor) * (k / 13.0) ** 2.0
        p.drawLine(QPointF(0, y), QPointF(w, y))
    for i in range(-24, 25):
        p.drawLine(QPointF(cx + i * w * .012, hor), QPointF(cx + i * w * .13, h))
    p.setPen(QPen(C(t.p1, 160), 1.5))
    p.drawLine(QPointF(0, hor), QPointF(w, hor))


def _ov_piksel(p, w, h):
    t = T
    s = 16
    for yy in range(0, h, s):
        for xx in range(0, w, s):
            if ((xx // s) + (yy // s)) % 2 == 0:
                p.fillRect(xx, yy, s, s, QColor(255, 255, 255, 5))
    rnd = random.Random(2)
    for _ in range(45):
        sz = rnd.choice((2, 4))
        p.fillRect(rnd.randrange(0, w, 4), rnd.randrange(0, h, 4), sz, sz,
                   C(rnd.choice((t.p1, t.p2, (255, 255, 255))), rnd.randint(70, 170)))


def _ov_gotik(p, w, h):
    t = T
    cx, cy, R = w * .84, h * .24, min(w, h) * .20
    p.setBrush(Qt.NoBrush)
    p.setPen(QPen(C(t.p1, 40), 1.6))
    for rr in (R, R * .72, R * .36):
        p.drawEllipse(QPointF(cx, cy), rr, rr)
    for i in range(12):
        a = i * math.pi / 6
        p.drawLine(QPointF(cx + R * .36 * math.cos(a), cy + R * .36 * math.sin(a)),
                   QPointF(cx + R * math.cos(a), cy + R * math.sin(a)))
        p.setPen(QPen(C(t.p2, 30), 1.2))
        p.drawEllipse(QPointF(cx + R * .54 * math.cos(a + .26), cy + R * .54 * math.sin(a + .26)), R * .15, R * .15)
        p.setPen(QPen(C(t.p1, 40), 1.6))
    for i in range(6):
        ax, aw, ah = w * (.06 + .18 * i), w * .07, h * .36
        for k, al in ((1.0, 34), (.68, 22)):
            ww, hh = aw * k, ah * k
            yol = QPainterPath(QPointF(ax - ww, h))
            yol.lineTo(ax - ww, h - hh * .55)
            yol.cubicTo(QPointF(ax - ww, h - hh * .85), QPointF(ax - ww * .3, h - hh * .92), QPointF(ax, h - hh))
            yol.cubicTo(QPointF(ax + ww * .3, h - hh * .92), QPointF(ax + ww, h - hh * .85), QPointF(ax + ww, h - hh * .55))
            yol.lineTo(ax + ww, h)
            p.setPen(QPen(C(t.p1, al), 2))
            p.drawPath(yol)


def _ov_western(p, w, h):
    t = T
    rnd = random.Random(31)
    cx, cy, r = w * .72, h * .64, min(w, h) * .21
    g = QLinearGradient(0, cy - r, 0, cy + r)
    g.setColorAt(0, C((255, 226, 140), 190))
    g.setColorAt(1, C(t.p2, 190))
    p.setPen(Qt.NoPen)
    p.setBrush(g)
    p.drawEllipse(QPointF(cx, cy), r, r)
    for k, (col, a, taban) in enumerate(((karistir(t.zemin, t.p2, .25), 210, h * .86), (karistir(t.zemin, (0, 0, 0), .3), 240, h * 1.0))):
        x = -w * .05
        while x < w:
            bw, hh = rnd.uniform(.10, .20) * w, rnd.uniform(.07, .17 - .03 * k) * h
            yol = QPainterPath(QPointF(x, taban))
            yol.lineTo(x + bw * .06, taban - hh)
            yol.lineTo(x + bw * .94, taban - hh)
            yol.lineTo(x + bw, taban)
            yol.closeSubpath()
            p.fillPath(yol, C(col, a))
            x += bw * rnd.uniform(.7, 1.05)
    kx, ky = w * .09, h
    p.setBrush(C(karistir(t.zemin, (0, 0, 0), .5), 235))
    p.drawRoundedRect(QRectF(kx, ky - 90, 9, 90), 4, 4)
    p.drawRoundedRect(QRectF(kx - 16, ky - 56, 16, 6), 3, 3)
    p.drawRoundedRect(QRectF(kx - 16, ky - 72, 6, 22), 3, 3)
    p.drawRoundedRect(QRectF(kx + 9, ky - 46, 16, 6), 3, 3)
    p.drawRoundedRect(QRectF(kx + 19, ky - 66, 6, 26), 3, 3)


def _ov_atom(p, w, h):
    t = T
    rnd = random.Random(41)
    cx, cy = w * .80, h * .46
    p.setBrush(Qt.NoBrush)
    for ang in (0, 60, 120):
        p.save()
        p.translate(cx, cy)
        p.rotate(ang)
        p.setPen(QPen(C(t.p2, 36), 1.8))
        p.drawEllipse(QPointF(0, 0), h * .40, h * .15)
        p.setPen(Qt.NoPen)
        p.setBrush(C(t.p1, 100))
        a0 = rnd.uniform(0, 6.28)
        p.drawEllipse(QPointF(h * .40 * math.cos(a0), h * .15 * math.sin(a0)), 5, 5)
        p.setBrush(Qt.NoBrush)
        p.restore()
    p.setPen(Qt.NoPen)
    p.setBrush(C(t.p1, 80))
    p.drawEllipse(QPointF(cx, cy), 12, 12)
    for _ in range(34):
        x, y, s = rnd.uniform(0, w), rnd.uniform(0, h), rnd.uniform(5, 11)
        p.fillPath(yildiz_yolu(x, y, s, s * .36, 4), C(t.baslik_metin, rnd.randint(40, 120)))
    for _ in range(14):
        p.setBrush(C(rnd.choice((t.p1, t.p2, t.bekle)), 40))
        r = rnd.uniform(3, 8)
        p.drawEllipse(QPointF(rnd.uniform(0, w), rnd.uniform(0, h)), r, r)


def _ov_defter(p, w, h):
    t = T
    rnd = random.Random(51)
    p.setPen(QPen(C((110, 150, 214), 72), 1))
    y = 64
    while y < h:
        p.drawLine(QPointF(0, y), QPointF(w, y))
        y += 30
    p.setPen(QPen(C((220, 80, 80), 120), 1.4))
    p.drawLine(QPointF(255, 0), QPointF(255, h))
    p.drawLine(QPointF(259, 0), QPointF(259, h))
    p.setPen(QPen(C((130, 100, 60), 10), 1))
    for _ in range(260):
        x, y = rnd.uniform(0, w), rnd.uniform(0, h)
        p.drawLine(QPointF(x, y), QPointF(x + rnd.uniform(-6, 6), y + rnd.uniform(-3, 3)))
    # spiral delikleri
    y = 40.0
    p.setPen(Qt.NoPen)
    while y < h:
        p.setBrush(C((90, 70, 40), 80))
        p.drawEllipse(QPointF(7, y), 3.6, 3.6)
        p.setBrush(C((255, 255, 255), 110))
        p.drawEllipse(QPointF(6.2, y - .8), 1.3, 1.3)
        y += 34
    # karalamalar
    p.setBrush(Qt.NoBrush)
    p.setPen(QPen(C((34, 62, 148), 78), 1.8, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    p.drawPath(yildiz_yolu(w * .93, h * .13, 13, 5.5, 5))
    sp = QPainterPath(QPointF(w * .90, h * .62))
    for i in range(1, 74):
        a, rr = i * .38, i * .32
        sp.lineTo(QPointF(w * .90 + rr * math.cos(a), h * .62 + rr * math.sin(a)))
    p.drawPath(sp)
    p.setPen(QPen(C((200, 56, 48), 80), 1.8, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    ok = QPainterPath(QPointF(w * .86, h * .30))
    ok.cubicTo(w * .89, h * .24, w * .93, h * .26, w * .95, h * .33)
    p.drawPath(ok)
    p.drawLine(QPointF(w * .95, h * .33), QPointF(w * .95 - 9, h * .33 - 2))
    p.drawLine(QPointF(w * .95, h * .33), QPointF(w * .95 - 3, h * .33 - 9))
    motif_ciz(p, w * .95, h * .46, 9, "cicek", (200, 56, 48), 70)
    # kahve lekesi
    p.setBrush(Qt.NoBrush)
    p.setPen(QPen(C((120, 80, 40), 44), 5))
    p.drawEllipse(QPointF(w * .86, h * .84), 34, 34)
    p.setPen(QPen(C((120, 80, 40), 22), 3))
    p.drawEllipse(QPointF(w * .86 + 3, h * .84 + 2), 30, 31)


def _ov_matrix(p, w, h):
    t = T
    rnd = random.Random(61)
    f = QFont("Consolas")
    f.setPixelSize(15)
    p.setFont(f)
    glif = "01ABCDEFXYZ+*<>=ｱｲｳｴｵｶｷｸｹｺｻｼｽ"
    for c in range(0, w // 16 + 1):
        if rnd.random() < .3:
            continue
        x = c * 16 + 2
        bas, uz = rnd.uniform(0, h * 1.1), rnd.randint(6, 22)
        for j in range(uz):
            y = bas - j * 17
            if y < 0 or y > h:
                continue
            a = 150 if j == 0 else int(110 * (1 - j / uz)) + 10
            p.setPen(C((210, 255, 220) if j == 0 else t.p1, a))
            p.drawText(QPointF(x, y), rnd.choice(glif))


def _ov_blueprint(p, w, h):
    t = T
    p.setPen(QPen(C(t.p1, 14), 1))
    for x in range(0, w, 16):
        p.drawLine(QPointF(x, 0), QPointF(x, h))
    for y in range(0, h, 16):
        p.drawLine(QPointF(0, y), QPointF(w, y))
    p.setPen(QPen(C(t.p1, 34), 1))
    for x in range(0, w, 80):
        p.drawLine(QPointF(x, 0), QPointF(x, h))
    for y in range(0, h, 80):
        p.drawLine(QPointF(0, y), QPointF(w, y))
    cx, cy = w * .78, h * .32
    p.setBrush(Qt.NoBrush)
    p.setPen(QPen(C(t.p1, 44), 1, Qt.DashLine))
    for r in (110, 72, 34):
        p.drawEllipse(QPointF(cx, cy), r, r)
    p.setPen(QPen(C(t.p1, 36), 1, Qt.DashDotLine))
    p.drawLine(QPointF(cx - 130, cy), QPointF(cx + 130, cy))
    p.drawLine(QPointF(cx, cy - 130), QPointF(cx, cy + 130))
    p.setPen(QPen(C(t.p1, 60), 1))
    bx, by, bw, bh = w - 250, h - 74, 232, 56
    p.drawRect(QRectF(bx, by, bw, bh))
    p.drawLine(QPointF(bx, by + 28), QPointF(bx + bw, by + 28))
    p.drawLine(QPointF(bx + 150, by), QPointF(bx + 150, by + bh))
    f = QFont("Consolas")
    f.setPixelSize(10)
    p.setFont(f)
    p.setPen(C(t.p1, 100))
    p.drawText(QPointF(bx + 8, by + 18), "DİZİ İZLEME LİSTESİ")
    p.drawText(QPointF(bx + 8, by + 46), "ÖLÇEK 1:1   BAŞKA")
    p.drawText(QPointF(bx + 160, by + 46), "REV. 02")
    p.setPen(QPen(C(t.p1, 70), 1))
    p.drawLine(QPointF(30, h - 22), QPointF(w * .3, h - 22))
    for x in (30, w * .3):
        p.drawLine(QPointF(x, h - 28), QPointF(x, h - 16))


def _ov_gameboy(p, w, h):
    kar = QPixmap(3, 3)
    kar.fill(Qt.transparent)
    q = QPainter(kar)
    q.fillRect(2, 0, 1, 3, QColor(6, 30, 6, 40))
    q.fillRect(0, 2, 3, 1, QColor(6, 30, 6, 40))
    q.end()
    p.drawTiledPixmap(QRect(0, 0, w, h), kar)
    for y in range(0, h, 12):
        p.fillRect(0, y, w, 1, QColor(220, 240, 140, 6))


def _ov_kozmos(p, w, h):
    t = T
    rnd = random.Random(71)
    for cx, cy, rr, rgb, a in ((.22, .30, .38, (120, 70, 230), 40), (.78, .20, .30, (230, 70, 150), 30),
                               (.55, .85, .40, (60, 120, 255), 32)):
        g = QRadialGradient(w * cx, h * cy, max(w, h) * rr)
        g.setColorAt(0, C(rgb, a))
        g.setColorAt(.5, C(rgb, a * .4))
        g.setColorAt(1, C(rgb, 0))
        p.fillRect(QRectF(0, 0, w, h), g)
    p.setPen(Qt.NoPen)
    for _ in range(190):
        s = rnd.choice((1, 1, 1.5, 2))
        p.setBrush(C(rnd.choice(((255, 255, 255), (200, 210, 255), (255, 230, 200))), rnd.randint(50, 200)))
        p.drawEllipse(QPointF(rnd.uniform(0, w), rnd.uniform(0, h)), s, s)
    for _ in range(8):
        x, y, s = rnd.uniform(0, w), rnd.uniform(0, h), rnd.uniform(5, 9)
        p.fillPath(yildiz_yolu(x, y, s, s * .22, 4), C((255, 255, 255), 150))
    pts = [(w * .30, h * .10), (w * .36, h * .17), (w * .44, h * .12), (w * .50, h * .21), (w * .42, h * .27)]
    p.setPen(QPen(C((190, 200, 255), 56), 1))
    for a, b in zip(pts, pts[1:]):
        p.drawLine(QPointF(*a), QPointF(*b))
    p.setPen(Qt.NoPen)
    p.setBrush(C((255, 255, 255), 235))
    for x, y in pts:
        p.drawEllipse(QPointF(x, y), 2.3, 2.3)
    cx, cy, R = w * .86, h * .80, h * .17
    g = QRadialGradient(cx - R * .3, cy - R * .3, R * 1.4)
    g.setColorAt(0, C(karistir(t.p2, (255, 255, 255), .35), 235))
    g.setColorAt(1, C(karistir(t.p2, (0, 0, 0), .7), 235))
    p.save()
    p.translate(cx, cy)
    p.rotate(-22)
    p.setBrush(Qt.NoBrush)
    p.setPen(QPen(C(t.p1, 90), 7))
    p.drawEllipse(QPointF(0, 0), R * 1.7, R * .45)
    p.setPen(Qt.NoPen)
    p.setBrush(g)
    p.drawEllipse(QPointF(0, 0), R, R)
    p.setBrush(Qt.NoBrush)
    p.setPen(QPen(C(t.p1, 130), 5))
    p.drawArc(QRectF(-R * 1.7, -R * .45, R * 3.4, R * .9), 180 * 16, 180 * 16)
    p.restore()
    p.setPen(Qt.NoPen)
    p.setBrush(C((220, 200, 190), 190))
    p.drawEllipse(QPointF(w * .12, h * .22), 11, 11)
    p.setBrush(C((190, 170, 165), 120))
    p.drawEllipse(QPointF(w * .12 + 3, h * .22 - 2), 3, 3)
    for x0, y0, x1, y1 in ((w * .55, h * .08, w * .70, h * .16), (w * .20, h * .55, w * .29, h * .60)):
        sh = QLinearGradient(x0, y0, x1, y1)
        sh.setColorAt(0, C((255, 255, 255), 0))
        sh.setColorAt(1, C((255, 255, 255), 200))
        p.setPen(QPen(QBrush(sh), 2))
        p.drawLine(QPointF(x0, y0), QPointF(x1, y1))


def _ov_ukiyo(p, w, h):
    t = T
    p.setPen(Qt.NoPen)
    p.setBrush(C(t.p1, 150))
    p.drawEllipse(QPointF(w * .20, h * .30), min(w, h) * .12, min(w, h) * .12)
    p.setBrush(C(t.p2, 14))
    for y, ww in ((h * .22, w * .30), (h * .30, w * .42), (h * .38, w * .26)):
        p.drawRoundedRect(QRectF(w * .50, y, ww, 9), 4.5, 4.5)
    R = 34.0
    zem = karistir(t.zemin, t.p2, .06)
    p.setBrush(C(zem, 255))
    row, y = 0, h * .74
    while y < h + R:
        x = -R + (R if row % 2 else 0)
        while x < w + R:
            for k, rr in enumerate((R, R * .75, R * .5, R * .25)):
                p.setBrush(C(zem if k % 2 == 0 else karistir(zem, t.p2, .08)))
                p.setPen(QPen(C(t.p2, 60), 1))
                p.drawEllipse(QPointF(x, y), rr, rr)
            x += R * 2
        y += R * .5
        row += 1

def _ov_cizgi(p, w, h):
    t = T
    ink = C(t.baslik_metin)
    rnd = random.Random(12)
    kal = QPen(ink, 3, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
    # güneş ışınları
    sx, sy = w * .63, h * .085
    p.setPen(Qt.NoPen)
    L = max(w, h) * 1.2
    for i in range(14):
        a0 = i * (2 * math.pi / 14)
        a1 = a0 + math.pi / 14
        ray = QPainterPath(QPointF(sx, sy))
        ray.lineTo(QPointF(sx + L * math.cos(a0), sy + L * math.sin(a0)))
        ray.lineTo(QPointF(sx + L * math.cos(a1), sy + L * math.sin(a1)))
        ray.closeSubpath()
        p.fillPath(ray, C((255, 255, 255), 28))
    # güneş
    p.setBrush(C((255, 214, 64)))
    p.setPen(kal)
    p.drawEllipse(QPointF(sx, sy), 31, 31)
    p.setBrush(ink)
    p.drawEllipse(QPointF(sx - 10, sy - 7), 2.8, 3.8)
    p.drawEllipse(QPointF(sx + 10, sy - 7), 2.8, 3.8)
    p.setBrush(Qt.NoBrush)
    p.drawArc(QRectF(sx - 14, sy - 5, 28, 20), 205 * 16, 130 * 16)
    p.setBrush(C((255, 120, 150), 150))
    p.setPen(Qt.NoPen)
    p.drawEllipse(QPointF(sx - 18, sy + 3), 4.2, 3)
    p.drawEllipse(QPointF(sx + 18, sy + 3), 4.2, 3)

    def bulut(cx, cy, s):
        yol = QPainterPath()
        for dx, dy, rr in ((-1.0, .2, .62), (-.35, -.25, .8), (.4, -.1, .7), (1.0, .25, .55)):
            yol.addEllipse(QPointF(cx + dx * s, cy + dy * s), rr * s, rr * s)
        taban = QPainterPath()
        taban.addRoundedRect(QRectF(cx - 1.5 * s, cy + .2 * s, 3.0 * s, .62 * s), .31 * s, .31 * s)
        return yol.united(taban)

    p.setBrush(C((255, 255, 255)))
    p.setPen(kal)
    for bx, by, bs in ((.51, .07, 20), (.74, .40, 28), (.30, .52, 24), (.93, .55, 18), (.10, .80, 20)):
        p.drawPath(bulut(w * bx, h * by, bs))
    # tepeler
    for col, yy, amp, ph in (((76, 196, 116), .90, 34, 0.0), ((50, 168, 96), .955, 28, 2.1)):
        yol = QPainterPath(QPointF(-10, h + 10))
        x = -10.0
        while x <= w + 10:
            yol.lineTo(QPointF(x, h * yy + amp * math.sin(x / (w * .11) + ph)))
            x += 10
        yol.lineTo(QPointF(w + 10, h + 10))
        yol.closeSubpath()
        p.setBrush(C(col))
        p.setPen(kal)
        p.drawPath(yol)
    # Ben-Day noktaları
    p.setPen(Qt.NoPen)
    p.setBrush(C((255, 255, 255), 72))
    for ox, oy, sx_, sy_ in ((10, 10, 1, 1), (w - 10, h * .62, -1, 1)):
        for iy in range(14):
            for ix in range(22):
                rr = 4.4 - math.hypot(ix, iy) * .2
                if rr > .6:
                    p.drawEllipse(QPointF(ox + sx_ * (ix * 11 + (iy % 2) * 5.5), oy + sy_ * iy * 11), rr, rr)
    # patlama yıldızları
    p.setBrush(C((255, 214, 64)))
    p.setPen(QPen(ink, 1.8, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    for _ in range(6):
        x, y, s = rnd.uniform(w * .30, w * .98), rnd.uniform(h * .20, h * .85), rnd.uniform(6, 10)
        p.drawPath(yildiz_yolu(x, y, s, s * .38, 4))


_KATMAN = {"cyber": _ov_cyber, "aurora": _ov_aurora, "dalga": _ov_dalga, "gunes": _ov_gunes, "orman": _ov_orman,
           "sakura": _ov_sakura, "noir": _ov_noir, "terminal": _ov_terminal, "vhs": _ov_vhs, "vista": _ov_vista, "film": _ov_film, "deco": _ov_deco,
           "buzul": _ov_buzul, "steam": _ov_steam, "diesel": _ov_diesel, "solar": _ov_solar, "vapor": _ov_vapor,
           "piksel": _ov_piksel, "gotik": _ov_gotik, "western": _ov_western, "atom": _ov_atom, "defter": _ov_defter,
           "matrix": _ov_matrix, "blueprint": _ov_blueprint, "gameboy": _ov_gameboy, "kozmos": _ov_kozmos,
           "ukiyo": _ov_ukiyo, "cizgi": _ov_cizgi}


def zemin_ust(w, h):
    """Tam çözünürlüklü desen katmanı (ızgara, dişli, güneş, yıldız...)."""
    f = _KATMAN.get(T.zemin_stili)
    if f is None:
        return QPixmap()
    px = QPixmap(w, h)
    px.fill(Qt.transparent)
    p = QPainter(px)
    p.setRenderHint(QPainter.Antialiasing)
    f(p, w, h)
    p.end()
    return px


# ---------------------------------------------------------------- ayarlar / tema seçici

class TemaKutusu(QWidget):
    """Bir temanın canlı önizleme kartı: gerçek panel, düğme ve renk paleti o temanın diliyle çizilir."""
    secildi = Signal(str)
    duzenle = Signal(str)
    sil = Signal(str)

    def __init__(self, tema, secili):
        super().__init__()
        self.tema, self.secili = tema, secili
        self.setFixedSize(196, 140)
        self.setCursor(Qt.PointingHandCursor)
        self.setAttribute(Qt.WA_Hover, True)
        self.setToolTip(tema.aciklama)
        self.eylem_goster = True

    def _eylemler(self):
        """Kullanıcı temalarında sağ alttaki düzenle / sil daireleri."""
        if not self.tema.ozel or not self.eylem_goster:
            return None, None
        return QPointF(self.width() - 50, self.height() - 22), QPointF(self.width() - 24, self.height() - 22)

    def enterEvent(self, e):
        self.update()
        super().enterEvent(e)

    def leaveEvent(self, e):
        self.update()
        super().leaveEvent(e)

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton and self.rect().contains(e.position().toPoint()):
            pos = e.position()
            d, s = self._eylemler()
            if d is not None and (pos - d).manhattanLength() < 17:
                self.duzenle.emit(self.tema.anahtar)
            elif s is not None and (pos - s).manhattanLength() < 17:
                self.sil.emit(self.tema.anahtar)
            else:
                self.secildi.emit(self.tema.anahtar)
        super().mouseReleaseEvent(e)

    def paintEvent(self, _):
        t, uz = self.tema, self.underMouse()
        gecerli = T
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.TextAntialiasing)
        r = QRectF(self.rect()).adjusted(2, 2, -2, -2)
        kart = QPainterPath()
        kart.addRoundedRect(r, 10, 10)
        d, s = self._eylemler()
        with gecici_tema(t):
            p.setClipPath(kart)
            if t.gradyan:
                g = QLinearGradient(0, r.top(), 0, r.bottom())
                for pos, rgb in t.gradyan:
                    g.setColorAt(pos, C(rgb))
                p.fillRect(r, g)
            else:
                p.fillRect(r, C(t.zemin))
            for cx, cy, rad, rgb, a in t.glow[:2]:
                gl = QRadialGradient(r.left() + r.width() * cx, r.top() + r.height() * cy, max(r.width(), r.height()) * rad)
                gl.setColorAt(0, C(rgb, min(255, a * 1.7)))
                gl.setColorAt(1, C(rgb, 0))
                p.fillRect(r, gl)
            pr = QRectF(r.left() + 12, r.top() + 12, 98, 58)
            panel_boya(p, pr, 12, 235, C(t.p2), uz)
            p.setPen(Qt.NoPen)
            p.setBrush(C(t.baslik_metin, 235))
            p.drawRoundedRect(QRectF(pr.left() + 12, pr.top() + 13, 44, 5), 2, 2)
            p.setBrush(C(t.soluk, 200))
            p.drawRoundedRect(QRectF(pr.left() + 12, pr.top() + 24, 62, 3), 1.5, 1.5)
            p.setBrush(C(t.iz[0], t.iz[1] + 20))
            p.drawRoundedRect(QRectF(pr.left() + 12, pr.top() + 36, 70, 6), min(t.cubuk_rad, 3), min(t.cubuk_rad, 3))
            p.setBrush(C(t.dolu[1]))
            p.drawRoundedRect(QRectF(pr.left() + 12, pr.top() + 36, 44, 6), min(t.cubuk_rad, 3), min(t.cubuk_rad, 3))
            f = fontu(px=10, kalin=QFont.Bold, aralik=t.dugme_aralik)
            for yy, stil, metin in ((r.top() + 12, "birincil", "EKLE"), (r.top() + 42, "hayalet", "AYAR")):
                p.save()
                p.translate(r.left() + 118, yy)
                dugme_ciz(p, 68, 24, stil, metin, None, 0, 2, f, 6, False, False)
                p.restore()
            for i, c in enumerate((t.p1, t.p2, t.tehlike, t.bekle)):
                p.setPen(QPen(QColor(255, 255, 255, 70), 1))
                p.setBrush(C(c))
                p.drawEllipse(QPointF(r.left() + 18 + i * 17, r.top() + 84), 5.5, 5.5)
            p.setPen(C(t.baslik_metin))
            p.setFont(fontu(px=13, kalin=QFont.Bold, baslik=True))
            p.drawText(QPointF(r.left() + 12, r.bottom() - 26), QFontMetrics(p.font()).elidedText(
                t.ad, Qt.ElideRight, int(r.width() - (70 if d is not None else 24))))
            f2 = fontu(px=9, kalin=QFont.Normal)
            p.setFont(f2)
            p.setPen(C(t.soluk))
            p.drawText(QPointF(r.left() + 12, r.bottom() - 10),
                       QFontMetrics(f2).elidedText(t.aciklama, Qt.ElideRight, int(r.width() - (70 if d is not None else 24))))
            if d is not None:
                for merkez, ad in ((d, "duzenle"), (s, "sil")):
                    p.setPen(Qt.NoPen)
                    p.setBrush(C(t.baslik_metin, 60))
                    p.drawEllipse(merkez, 11, 11)
                    p.setPen(QPen(C(t.baslik_metin), 2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
                    if ad == "sil":
                        p.drawLine(QPointF(merkez.x() - 4, merkez.y() - 4), QPointF(merkez.x() + 4, merkez.y() + 4))
                        p.drawLine(QPointF(merkez.x() - 4, merkez.y() + 4), QPointF(merkez.x() + 4, merkez.y() - 4))
                    else:
                        p.drawLine(QPointF(merkez.x() - 4, merkez.y() + 4), QPointF(merkez.x() + 3, merkez.y() - 3))
                        p.drawLine(QPointF(merkez.x() - 5, merkez.y() + 5), QPointF(merkez.x() - 3, merkez.y() + 5))
        p.setClipping(False)
        p.setBrush(Qt.NoBrush)
        if self.secili:
            p.setPen(QPen(C(gecerli.p1), 2.5))
            p.drawPath(kart)
            rozet = QPointF(r.right() - 14, r.top() + 14)
            p.setPen(Qt.NoPen)
            p.setBrush(C(gecerli.p1))
            p.drawEllipse(rozet, 9, 9)
            p.setPen(QPen(C(gecerli.on_p1), 2.2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            tik = QPainterPath(QPointF(rozet.x() - 4, rozet.y()))
            tik.lineTo(rozet.x() - 1, rozet.y() + 3.2)
            tik.lineTo(rozet.x() + 4.5, rozet.y() - 3.2)
            p.drawPath(tik)
        else:
            p.setPen(QPen(C(gecerli.metin, 130 if uz else 40), 1.5))
            p.drawPath(kart)
        p.end()


class YeniTemaKutusu(QWidget):
    """"+ Yeni tema" kartı."""
    secildi = Signal()

    def __init__(self):
        super().__init__()
        self.setFixedSize(196, 140)
        self.setCursor(Qt.PointingHandCursor)
        self.setAttribute(Qt.WA_Hover, True)
        self.setToolTip("Renkleri ve şekilleri seçerek kendi temanı oluştur")

    def enterEvent(self, e):
        self.update()
        super().enterEvent(e)

    def leaveEvent(self, e):
        self.update()
        super().leaveEvent(e)

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton and self.rect().contains(e.position().toPoint()):
            self.secildi.emit()
        super().mouseReleaseEvent(e)

    def paintEvent(self, _):
        t, uz = T, self.underMouse()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.TextAntialiasing)
        r = QRectF(self.rect()).adjusted(2, 2, -2, -2)
        p.setBrush(C(t.p1, 22 if uz else 8))
        p.setPen(QPen(C(t.p1, 230 if uz else 130), 1.6, Qt.DashLine))
        p.drawRoundedRect(r, 10, 10)
        merkez = QPointF(r.center().x(), r.center().y() - 12)
        p.setPen(Qt.NoPen)
        p.setBrush(C(t.p1, 255 if uz else 200))
        p.drawEllipse(merkez, 20, 20)
        p.setPen(QPen(C(t.on_p1), 3, Qt.SolidLine, Qt.RoundCap))
        p.drawLine(QPointF(merkez.x() - 8, merkez.y()), QPointF(merkez.x() + 8, merkez.y()))
        p.drawLine(QPointF(merkez.x(), merkez.y() - 8), QPointF(merkez.x(), merkez.y() + 8))
        p.setPen(C(t.baslik_metin))
        p.setFont(fontu(px=13, kalin=QFont.Bold, baslik=True))
        p.drawText(QRectF(r.left(), r.bottom() - 52, r.width(), 22), Qt.AlignCenter, "Yeni tema oluştur")
        p.setFont(fontu(px=9, kalin=QFont.Normal))
        p.setPen(C(t.soluk))
        p.drawText(QRectF(r.left(), r.bottom() - 30, r.width(), 18), Qt.AlignCenter, "renk ve şekilleri kendin seç")
        p.end()


class RenkDugmesi(CyberDugme):
    """Renk seçici düğme: solda önizleme kutusu, tıklayınca renk penceresi açılır."""
    degisti = Signal()

    def __init__(self, etiket, renk):
        super().__init__(etiket, stil="hayalet", yukseklik=38, yazi_px=11, kes=6)
        self.renk = tuple(int(x) for x in renk)
        self.clicked.connect(self._sec)

    def renk_ayarla(self, renk):
        self.renk = tuple(int(x) for x in renk)
        self.update()

    def _sec(self):
        c = QColorDialog.getColor(QColor(*self.renk), self.window(), self.text() + " rengi")
        if c.isValid():
            self.renk = (c.red(), c.green(), c.blue())
            self.update()
            self.degisti.emit()

    def paintEvent(self, e):
        super().paintEvent(e)
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(QColor(255, 255, 255, 170) if not T.acik else QColor(0, 0, 0, 170), 1))
        p.setBrush(C(self.renk))
        p.drawRoundedRect(QRectF(10, (self.height() - 20) / 2, 30, 20), 4, 4)
        p.end()


class TemaEditoru(QDialog):
    """Kendi temanı oluştur / düzenle: renkler, şekiller, simge ve yazı tipi seçimleri, canlı önizleme."""

    def __init__(self, ust, anahtar=None):
        super().__init__(ust)
        self.anahtar = anahtar
        self.setWindowTitle("Temayı düzenle" if anahtar else "Yeni tema oluştur")
        self.setModal(True)
        self.resize(960, 700)
        mevcut = TEMALAR.get(anahtar) if anahtar else None
        self.spec = tema_spec(mevcut) if mevcut else tema_spec(T)
        if not mevcut:
            self.spec["ad"] = "Yeni Tema"
        self.renkler, self.secimler = {}, {}
        self._kilit = True

        ana = QHBoxLayout(self)
        ana.setContentsMargins(18, 16, 18, 14)
        ana.setSpacing(16)
        kay = QScrollArea()
        kay.setWidgetResizable(True)
        kay.setFrameShape(QFrame.NoFrame)
        kay.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        kay.viewport().setAutoFillBackground(False)
        kap = QWidget()
        kap.setObjectName("listContainer")
        form = QVBoxLayout(kap)
        form.setContentsMargins(0, 0, 10, 8)
        form.setSpacing(6)

        def baslik(metin):
            e = QLabel(metin)
            e.setObjectName("sideCaption")
            form.addWidget(e)

        def satir(etiket, w):
            h = QHBoxLayout()
            h.setSpacing(10)
            l = QLabel(etiket)
            l.setMinimumWidth(150)
            h.addWidget(l)
            h.addWidget(w, 1)
            form.addLayout(h)

        baslik("GENEL")
        self.ad = QLineEdit(self.spec.get("ad", ""))
        self.ad.setPlaceholderText("Temanın adı")
        self.ad.textChanged.connect(self._guncelle)
        satir("Tema adı", self.ad)
        self.sablon = QComboBox()
        for k, tm in TEMALAR.items():
            self.sablon.addItem(tm.ad, k)
        self.sablon.setToolTip("Seçtiğin temanın renklerini ve şekillerini başlangıç olarak yükler")
        self.sablon.activated.connect(self._sablon_yukle)
        satir("Şablondan başla", self.sablon)

        baslik("RENKLER")
        izgara = QGridLayout()
        izgara.setHorizontalSpacing(10)
        izgara.setVerticalSpacing(8)
        for i, (k, etiket) in enumerate(RENK_ALANLARI):
            d = RenkDugmesi(etiket, self.spec[k])
            d.degisti.connect(self._guncelle)
            self.renkler[k] = d
            izgara.addWidget(d, i // 2, i % 2)
        form.addLayout(izgara)

        def combo(anahtar_, secenekler):
            c = QComboBox()
            for ad, deger in secenekler:
                c.addItem(ad, deger)
            c.currentIndexChanged.connect(self._guncelle)
            self.secimler[anahtar_] = c
            return c

        baslik("ŞEKİLLER")
        satir("Panel / kart köşeleri", combo("sekil", SEKILLER))
        satir("Düğme köşeleri", combo("dsekil", DUGME_SEKILLERI))
        self.kose = QSlider(Qt.Horizontal)
        self.kose.setRange(30, 200)
        self.kose.valueChanged.connect(self._guncelle)
        satir("Köşe büyüklüğü", self.kose)
        satir("Panel süsü / çerçeve", combo("dekor", DEKORLAR))
        satir("Düğme stili", combo("dugme", DUGMELER))
        satir("Başlık stili", combo("baslik", BASLIKLAR))
        satir("Arka plan deseni", combo("zemin_stili", ZEMINLER))
        satir("Poster süsü", combo("motif", MOTIFLER))

        baslik("SİMGE & YAZI")
        satir("Uygulama simgesi", combo("marka", MARKALAR))
        satir("Simge çizgileri", combo("ikon_yuvarlak", IKON_UCLARI))
        self.font = QFontComboBox()
        self.font.currentFontChanged.connect(self._guncelle)
        satir("Yazı tipi", self.font)
        form.addStretch(1)
        kay.setWidget(kap)
        ana.addWidget(kay, 1)

        sag = QVBoxLayout()
        sag.setSpacing(10)
        sag.addWidget(QLabel("CANLI ÖNİZLEME"), 0, Qt.AlignHCenter)
        self.onizleme = TemaKutusu(ozel_tema_olustur(self.spec), False)
        self.onizleme.setCursor(Qt.ArrowCursor)
        self.onizleme.eylem_goster = False
        sag.addWidget(self.onizleme, 0, Qt.AlignHCenter)
        not_ = QLabel("Kalan tonlar (soluk yazı, düğme gradyanları, parıltılar) seçtiğin renklerden otomatik türetilir.")
        not_.setWordWrap(True)
        not_.setMaximumWidth(210)
        sag.addWidget(not_)
        sag.addStretch(1)
        dugmeler = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        dugmeler.button(QDialogButtonBox.Save).setText("Kaydet ve uygula")
        dugmeler.button(QDialogButtonBox.Cancel).setText("Vazgeç")
        dugmeler.accepted.connect(self._kaydet)
        dugmeler.rejected.connect(self.reject)
        sag.addWidget(dugmeler)
        ana.addLayout(sag)
        self._spec_yaz(self.spec)
        self._kilit = False
        self._guncelle()

    def _spec_yaz(self, spec):
        self._kilit = True
        i = self.sablon.findData(spec.get("sablon"))
        self.sablon.setCurrentIndex(max(0, i))
        for k, d in self.renkler.items():
            d.renk_ayarla(spec[k])
        for k, c in self.secimler.items():
            i = c.findData(spec.get(k, ""))
            c.setCurrentIndex(max(0, i))
        self.kose.setValue(int(round(float(spec.get("kose", 1.0)) * 100)))
        self.font.setCurrentFont(QFont(spec.get("font") or "Segoe UI"))
        self._kilit = False

    def _spec_oku(self):
        spec = dict(self.spec)
        spec["ad"] = self.ad.text().strip() or "Adsız Tema"
        spec["sablon"] = self.spec.get("sablon") or VARSAYILAN_TEMA
        for k, d in self.renkler.items():
            spec[k] = list(d.renk)
        for k, c in self.secimler.items():
            spec[k] = c.currentData()
        spec["kose"] = self.kose.value() / 100.0
        spec["font"] = self.font.currentFont().family()
        return spec

    def _sablon_yukle(self, _=0):
        k = self.sablon.currentData()
        tm = TEMALAR.get(k)
        if tm is None:
            return
        yeni = tema_spec(tm)
        yeni["ad"] = self.ad.text().strip() or "Yeni Tema"
        self.spec = yeni
        self._spec_yaz(yeni)
        self._guncelle()

    def _guncelle(self, *_):
        if self._kilit:
            return
        try:
            self.onizleme.tema = ozel_tema_olustur(self._spec_oku())
            self.onizleme.update()
        except Exception:
            pass

    def _kaydet(self):
        spec = self._spec_oku()
        anahtar = ozel_tema_kaydet(spec, self.anahtar)
        self.parent().pencere.tema_degistir(anahtar, zorla=True)
        self.accept()


class AyarlarPenceresi(QDialog):
    def __init__(self, pencere):
        super().__init__(pencere)
        self.pencere = pencere
        self.setWindowTitle("Ayarlar")
        self.setModal(True)
        self.resize(900, 780)
        ana = QVBoxLayout(self)
        ana.setContentsMargins(20, 18, 20, 16)
        ana.setSpacing(10)
        veri_baslik = QLabel("AYARLAR  ·  VERİ GÜNCELLEME")
        veri_baslik.setObjectName("sectionTitle")
        ana.addWidget(veri_baslik)
        veri_alt = QLabel("Afiş, bölüm sayısı ve yayın tarihleri TVmaze, AniList, IMDb ve iTunes'tan alınır. "
                          "Seçtiğin süre dolunca bilgiler kendiliğinden yenilenir; istersen aşağıdan hemen de güncelleyebilirsin.")
        veri_alt.setObjectName("pageSubtitle")
        veri_alt.setWordWrap(True)
        ana.addWidget(veri_alt)
        izgara = QGridLayout()
        izgara.setHorizontalSpacing(14)
        izgara.setVerticalSpacing(8)
        self.k_aralik = self._aralik_kutusu(GUNC["aralik"])
        self.k_bekleyen = self._aralik_kutusu(GUNC["bekleyen"])
        self.k_sonraki = QComboBox()
        self.k_sonraki.setMinimumWidth(300)
        self.k_sonraki.addItem("GÖSTER", True)
        self.k_sonraki.addItem("GİZLE", False)
        self.k_sonraki.setCurrentIndex(0 if GUNC["sonraki"] else 1)
        for sira, (yazi, kutu) in enumerate((("Diziler ve filmler: yenileme sıklığı", self.k_aralik),
                                              ("Yeni sezon bekleyenler: yenileme sıklığı", self.k_bekleyen),
                                              ("Kartta sonraki bölüm / çıkış tarihi", self.k_sonraki))):
            izgara.addWidget(QLabel(yazi), sira, 0)
            izgara.addWidget(kutu, sira, 1)
            kutu.currentIndexChanged.connect(self._ayar_degisti)
        izgara.setColumnStretch(2, 1)
        ana.addLayout(izgara)
        dugme_satiri = QHBoxLayout()
        dugme_satiri.setSpacing(10)
        self.b_hepsi = CyberDugme("ŞİMDİ GÜNCELLE  ·  HEPSİ", ikon="iceri", stil="birincil", yukseklik=38, ikon_px=16)
        self.b_hepsi.setMinimumWidth(290)
        self.b_hepsi.clicked.connect(lambda: self._toplu(False))
        self.b_bekleyen = CyberDugme("SADECE SEZON BEKLEYENLER", ikon="iceri", yukseklik=38, ikon_px=16)
        self.b_bekleyen.setMinimumWidth(320)
        self.b_bekleyen.clicked.connect(lambda: self._toplu(True))
        self.g_etiket = QLabel("")
        self.g_etiket.setObjectName("pageSubtitle")
        dugme_satiri.addWidget(self.b_hepsi)
        dugme_satiri.addWidget(self.b_bekleyen)
        dugme_satiri.addWidget(self.g_etiket, 1)
        ana.addLayout(dugme_satiri)
        ana.addSpacing(8)
        sira_baslik = QLabel("LİSTE SIRALAMASI")
        sira_baslik.setObjectName("sectionTitle")
        ana.addWidget(sira_baslik)
        sira_alt = QLabel("Kartların her bölümdeki (izleyenler, bekleyenler, filmler) dizilişini seçer. "
                          "Yıl ve puan sıralamaları için bilgiler internetten alınır; bilgisi olmayan kayıtlar en sona gider. "
                          "Filmlerde izlenmemişler her zaman önce gelir.")
        sira_alt.setObjectName("pageSubtitle")
        sira_alt.setWordWrap(True)
        ana.addWidget(sira_alt)
        sira_satiri = QHBoxLayout()
        sira_satiri.setSpacing(14)
        sira_satiri.addWidget(QLabel("Sıralama ölçütü"))
        self.k_siralama = QComboBox()
        self.k_siralama.setMinimumWidth(380)
        for anahtar, ad in SIRALAMALAR:
            self.k_siralama.addItem(ad, anahtar)
        self.k_siralama.setCurrentIndex(max(0, self.k_siralama.findData(GUNC.get("siralama", "uzunluk"))))
        self.k_siralama.currentIndexChanged.connect(self._siralama_degisti)
        sira_satiri.addWidget(self.k_siralama)
        sira_satiri.addStretch(1)
        ana.addLayout(sira_satiri)
        ana.addSpacing(8)
        self._zm = QTimer(self)
        self._zm.timeout.connect(self._durum_yenile)
        self._zm.start(500)
        baslik = QLabel("GÖRÜNÜM TEMASI")
        baslik.setObjectName("sectionTitle")
        ana.addWidget(baslik)
        alt = QLabel("Bir tema seç: renkler, köşe şekilleri, düğmeler ve arka plan birlikte değişir. "
                     "Seçimin anında uygulanır ve bir sonraki açılışta da hatırlanır. "
                     "Kendi temanı “Yeni tema oluştur” ile yapabilir, kartındaki kalem ve ✕ ile düzenleyip silebilirsin.")
        alt.setObjectName("pageSubtitle")
        alt.setWordWrap(True)
        ana.addWidget(alt)
        self.kay = QScrollArea()
        self.kay.setWidgetResizable(True)
        self.kay.setFrameShape(QFrame.NoFrame)
        self.kay.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.kay.viewport().setAutoFillBackground(False)
        ana.addWidget(self.kay, 1)
        dugmeler = QDialogButtonBox(QDialogButtonBox.Close)
        dugmeler.button(QDialogButtonBox.Close).setText("Kapat")
        dugmeler.rejected.connect(self.reject)
        ana.addWidget(dugmeler)
        self._kutulari_kur()
        self._durum_yenile()

    def _aralik_kutusu(self, deger):
        k = QComboBox()
        k.setMinimumWidth(300)
        for ad, g in ARALIKLAR:
            k.addItem(ad, g)
        k.setCurrentIndex(max(0, k.findData(deger)))
        return k

    def _ayar_degisti(self, *_):
        GUNC["aralik"] = self.k_aralik.currentData()
        GUNC["bekleyen"] = self.k_bekleyen.currentData()
        GUNC["sonraki"] = bool(self.k_sonraki.currentData())
        guncelleme_ayari_kaydet()
        self.pencere.guncelleme_ayari_degisti()

    def _siralama_degisti(self, *_):
        GUNC["siralama"] = self.k_siralama.currentData()
        guncelleme_ayari_kaydet()
        self.pencere.siralama_degisti()

    def _toplu(self, sadece_bekleyen):
        self.pencere.guncelle_hepsi(sadece_bekleyen)
        self._durum_yenile()

    def _durum_yenile(self):
        self.g_etiket.setText(self.pencere.guncelleme_durumu())
        calisiyor = self.pencere.guncelleme_suruyor()
        self.b_hepsi.setEnabled(not calisiyor)
        self.b_bekleyen.setEnabled(not calisiyor)

    def _kutulari_kur(self):
        konum = self.kay.verticalScrollBar().value()
        kap = QWidget()
        kap.setObjectName("listContainer")
        duzen = QVBoxLayout(kap)
        duzen.setContentsMargins(2, 4, 8, 8)
        duzen.setSpacing(8)
        self.kutular = []
        for grup in GRUPLAR:
            temalar = [t for t in TEMALAR.values() if t.grup == grup]
            if not temalar and grup != OZEL_GRUP:
                continue
            if grup != TEMA_GRUBU:
                etiket = QLabel(grup)
                etiket.setObjectName("sideCaption")
                duzen.addWidget(etiket)
            izgara = QGridLayout()
            izgara.setHorizontalSpacing(12)
            izgara.setVerticalSpacing(12)
            ogeler = []
            for t in temalar:
                kutu = TemaKutusu(t, t.anahtar == T.anahtar)
                kutu.secildi.connect(self.sec)
                kutu.duzenle.connect(self.duzenle)
                kutu.sil.connect(self.sil)
                self.kutular.append(kutu)
                ogeler.append(kutu)
            if grup == OZEL_GRUP:
                yeni = YeniTemaKutusu()
                yeni.secildi.connect(lambda: self.duzenle(None))
                ogeler.append(yeni)
            for i, w in enumerate(ogeler):
                izgara.addWidget(w, i // 4, i % 4)
            izgara.setColumnStretch(4, 1)
            duzen.addLayout(izgara)
            duzen.addSpacing(6)
        duzen.addStretch(1)
        eski = self.kay.takeWidget()
        if eski is not None:
            eski.deleteLater()
        self.kay.setWidget(kap)
        QTimer.singleShot(0, lambda: self.kay.verticalScrollBar().setValue(konum))

    def sec(self, anahtar):
        self.pencere.tema_degistir(anahtar)
        self.setStyleSheet(self.pencere.styleSheet())
        for kutu in self.kutular:
            kutu.secili = (kutu.tema.anahtar == T.anahtar)
            kutu.update()
        self.update()

    def duzenle(self, anahtar):
        TemaEditoru(self, anahtar).exec()
        self.setStyleSheet(self.pencere.styleSheet())
        self._kutulari_kur()

    def sil(self, anahtar):
        t = TEMALAR.get(anahtar)
        if t is None or not t.ozel:
            return
        kutu = QMessageBox(self)
        kutu.setWindowTitle("Temayı sil")
        kutu.setText("“%s” teması silinsin mi?" % t.ad)
        kutu.setInformativeText("Bu işlem geri alınamaz.")
        sil_d = kutu.addButton("Sil", QMessageBox.AcceptRole)
        kutu.addButton("Vazgeç", QMessageBox.RejectRole)
        kutu.exec()
        if kutu.clickedButton() is not sil_d:
            return
        if T.anahtar == anahtar:
            self.pencere.tema_degistir(VARSAYILAN_TEMA)
            self.setStyleSheet(self.pencere.styleSheet())
        ozel_tema_sil(anahtar)
        self._kutulari_kur()


# --------------------------------------------------------------------- pencere

class AdaySinyali(QObject):
    bulundu = Signal(int, object)          # jeton, aday listesi
    resim = Signal(int, int, object)       # jeton, sıra, küçük QImage


class AdayAramaIsci(QRunnable):
    """Eşleşme seçicisi için TVmaze + AniList aramasını ve küçük kapakları arka planda yapar."""

    def __init__(self, q, film, sinyal, iptal, jeton):
        super().__init__()
        self.q, self.film, self.sinyal, self.iptal, self.jeton = q, film, sinyal, iptal, jeton

    def _bitti(self):
        return self.iptal.is_set() or KAPANIYOR.is_set()

    def run(self):
        adaylar = []
        if not self.film:
            try:
                adaylar += tvmaze_adaylari(self.q)
            except Exception:
                pass
        if self.film:
            adaylar += film_adaylari(self.q)
        else:
            try:
                adaylar += anilist_ara(self.q, False, genis=True)
            except Exception:
                pass
        adaylar = [{k: v for k, v in a.items() if k != "ham"} for a in adaylar]
        if self._bitti():
            return
        try:
            self.sinyal.bulundu.emit(self.jeton, adaylar)
        except RuntimeError:
            return
        for i, a in enumerate(adaylar):
            if self._bitti():
                return
            url = a.get("kucuk")
            if not url:
                continue
            try:
                req = urllib.request.Request(url, headers={"User-Agent": "DiziIzlemeListesi/2.0"})
                with urllib.request.urlopen(req, timeout=8) as y:
                    veri = y.read(1_500_000)
                img = QImage()
                if img.loadFromData(veri):
                    img = img.scaled(56, 78, Qt.KeepAspectRatio, Qt.SmoothTransformation)
                    self.sinyal.resim.emit(self.jeton, i, img)
            except RuntimeError:
                return
            except Exception:
                continue


class EslesmeSecici(QDialog):
    """Bir kartın doğru dizi/film kaydını elle seçtirir; seçim kaydedilir ve güncellemeler hep ondan yapılır."""

    def __init__(self, pencere, d):
        super().__init__(pencere)
        self.d, self.film = d, bool(d.get("film"))
        self.secim, self.adaylar, self._jeton = None, [], 0
        self.iptal = threading.Event()
        self.sinyal = AdaySinyali(self)
        self.sinyal.bulundu.connect(self._bulundu)
        self.sinyal.resim.connect(self._resim)
        self.setWindowTitle("Eşleşmeyi seç")
        self.setModal(True)
        self.resize(640, 580)
        self.setStyleSheet(pencere.styleSheet())
        ana = QVBoxLayout(self)
        ana.setContentsMargins(20, 18, 20, 16)
        ana.setSpacing(10)
        baslik = QLabel("EŞLEŞMEYİ SEÇ")
        baslik.setObjectName("sectionTitle")
        ana.addWidget(baslik)
        bilgi = QLabel(f"‘{d['ad']}’ için doğru kaydı seç. Seçim hatırlanır; sonraki güncellemeler "
                       "hep bu kayıttan yapılır. “Otomatiğe dön” ile ada göre aramaya geri dönersin.")
        bilgi.setObjectName("pageSubtitle")
        bilgi.setWordWrap(True)
        ana.addWidget(bilgi)
        satir = QHBoxLayout()
        self.arama = QLineEdit(d["ad"])
        self.arama.returnPressed.connect(self._ara)
        satir.addWidget(self.arama, 1)
        ara_btn = CyberDugme("ARA", ikon="ara", yukseklik=36, ikon_px=15)
        ara_btn.setFixedWidth(96)
        ara_btn.clicked.connect(self._ara)
        satir.addWidget(ara_btn)
        ana.addLayout(satir)
        self.liste = QListWidget()
        self.liste.setIconSize(QSize(56, 78))
        self.liste.setSpacing(2)
        self.liste.setSelectionMode(QAbstractItemView.SingleSelection)
        self.liste.setStyleSheet(
            f"QListWidget {{ background: {hx(T.panel)}; color: {hx(T.metin)}; border: 1px solid {hx(T.cok_soluk)}; }}"
            f"QListWidget::item {{ padding: 4px; }}"
            f"QListWidget::item:selected {{ background: {hx(T.p1)}; color: {hx(T.on_p1)}; }}")
        self.liste.itemDoubleClicked.connect(self._sec)
        ana.addWidget(self.liste, 1)
        self.durum = QLabel("")
        self.durum.setObjectName("pageSubtitle")
        ana.addWidget(self.durum)
        dugmeler = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        dugmeler.button(QDialogButtonBox.Ok).setText("Bu eşleşmeyi kullan")
        dugmeler.button(QDialogButtonBox.Cancel).setText("Vazgeç")
        oto = dugmeler.addButton("Otomatiğe dön", QDialogButtonBox.ResetRole)
        dugmeler.accepted.connect(self._sec)
        dugmeler.rejected.connect(self.reject)
        oto.clicked.connect(self._otomatik)
        ana.addWidget(dugmeler)
        self._ara()

    def _ara(self):
        q = self.arama.text().strip()
        if not q:
            return
        self._jeton += 1
        self.liste.clear()
        self.adaylar = []
        self.durum.setText("Aranıyor…")
        QThreadPool.globalInstance().start(AdayAramaIsci(q, self.film, self.sinyal, self.iptal, self._jeton))

    def _bulundu(self, jeton, adaylar):
        if jeton != self._jeton:
            return
        self.adaylar = adaylar
        for i, a in enumerate(adaylar):
            kaynak = {"tvmaze": "TVMAZE", "imdb": "IMDB", "itunes": "İTUNES"}.get(a["kaynak"], "ANİLİST")
            parcalar = [kaynak, FORMAT_ADI.get(a.get("format"), a.get("format") or "")]
            if a.get("yil"):
                parcalar.append(str(a["yil"]))
            oge = QListWidgetItem(f"{a['ad']}\n" + "  ·  ".join(p for p in parcalar if p))
            oge.setData(Qt.UserRole, i)
            self.liste.addItem(oge)
        self.durum.setText("" if adaylar else "Sonuç bulunamadı. Adı değiştirip tekrar ara.")
        if adaylar:
            self.liste.setCurrentRow(0)

    def _resim(self, jeton, sira, img):
        if jeton != self._jeton:
            return
        oge = self.liste.item(sira)
        if oge is not None:
            oge.setIcon(QIcon(QPixmap.fromImage(img)))

    def _sec(self, *_):
        oge = self.liste.currentItem()
        if oge is None:
            return
        self.secim = self.adaylar[oge.data(Qt.UserRole)]
        self.accept()

    def _otomatik(self):
        self.secim = "otomatik"
        self.accept()

    def done(self, kod):
        self.iptal.set()
        super().done(kod)


class Pencere(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(UYGULAMA_ADI)
        self.setWindowIcon(simge_olustur())
        self.setMinimumSize(860, 560)
        self.setStyleSheet(stil_uret())
        self._dis = QVBoxLayout(self)
        self._dis.setContentsMargins(0, 0, 0, 0)
        self._dis.setSpacing(0)

        self.liste, self.gizli = veri_yukle()
        self.son_silinen = None
        self.arama_metni = ""
        self.filtre = "tum"
        self.siralayici = QCollator(QLocale("tr_TR"))
        self.mica_var = False
        self._mica_denendi = False
        self._zemin = QPixmap()
        self._zemin_ust = QPixmap()
        self._zemin_boyut = (0, 0)
        self._zemin_mica = None
        self.kartlar = {}              # id(d) -> DiziKarti
        self.ad_kartlari = {}          # ad.casefold() -> [DiziKarti]
        self.resimler = {}             # ad.casefold() -> QPixmap
        self.metadata_cache = {}
        self.ag_bekleyen = set()
        self._oturum_alinan = set()       # bu oturumda ağdan güncellenenler
        self._toplu_bekleyen = set()      # 'şimdi güncelle' sırasında bekleyenler
        self._toplu_toplam = 0
        self._toplu_basarili = 0
        self._toplu_son = ""
        self._tek_bekleyen = set()
        self._sutun_sayisi = 0
        self._kayit_bekliyor = False

        self.yerel_sinyal = IsciSinyali()
        self.yerel_sinyal.bitti.connect(self._yerel_geldi)
        self.ag_sinyal = IsciSinyali()
        self.ag_sinyal.bitti.connect(self._ag_geldi)
        self.yerel_havuz = QThreadPool(self)
        self.yerel_havuz.setMaxThreadCount(3)
        self.ag_havuz = QThreadPool(self)
        self.ag_havuz.setMaxThreadCount(1)

        self._kayit_zamanlayici = QTimer(self)
        self._kayit_zamanlayici.setSingleShot(True)
        self._kayit_zamanlayici.timeout.connect(self._kaydet_simdi)
        self._yerlesim_zamanlayici = QTimer(self)
        self._yerlesim_zamanlayici.setSingleShot(True)
        self._yerlesim_zamanlayici.timeout.connect(self._boyut_degisti)
        self._arama_zamanlayici = QTimer(self)
        self._arama_zamanlayici.setSingleShot(True)
        self._arama_zamanlayici.timeout.connect(self.satirlari_kur)

        self._periyodik = QTimer(self)    # uygulama günlerce açık kalsa da süresi dolanları yeniler
        self._periyodik.timeout.connect(self._periyodik_kontrol)
        self._periyodik.start(30 * 60 * 1000)
        self._arayuzu_kur()
        self._pencere_konumunu_yukle()
        self.satirlari_kur()
        QShortcut(QKeySequence("Ctrl+F"), self, activated=self._aramaya_odaklan)
        QShortcut(QKeySequence("F5"), self, activated=lambda: self.guncelle_hepsi(False))
        QTimer.singleShot(30, self._yerel_yuklemeyi_baslat)
        QTimer.singleShot(350, eski_keep_ayarini_temizle)

    # ---------------------------------------------------------------- arayüz
    def _arayuzu_kur(self):
        self.arayuz = QWidget()
        self._dis.addWidget(self.arayuz)
        kok = QHBoxLayout(self.arayuz)
        kok.setContentsMargins(12, 12, 12, 12)
        kok.setSpacing(12)

        sidebar = CamKatman(kes=24, taban=238)
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(238)
        side = QVBoxLayout(sidebar)
        side.setContentsMargins(12, 16, 12, 12)
        side.setSpacing(8)

        marka_satiri = QHBoxLayout()
        marka_satiri.setSpacing(11)
        marka = MarkaSimgesi()
        marka.setFixedSize(48, 48)
        marka_satiri.addWidget(marka)
        marka_yazi = QVBoxLayout()
        marka_yazi.setSpacing(3)
        isim = QLabel("DİZİ İZLEME")
        isim.setObjectName("brandName")
        alt = QLabel(T.marka_alt)
        alt.setObjectName("brandSub")
        marka_yazi.addWidget(isim)
        marka_yazi.addWidget(alt)
        marka_satiri.addLayout(marka_yazi, 1)
        side.addLayout(marka_satiri)
        side.addSpacing(24)

        side.addWidget(self._side_caption("KÜTÜPHANE"))
        self.nav_tum = self._nav_button("tum", "TÜM DİZİLER", "tum")
        self.nav_izlenen = self._nav_button("izle", "İZLEMEYE DEVAM", "izlenen")
        self.nav_bekleyen = self._nav_button("bekle", "SEZON BEKLİYOR", "bekleyen")
        self.nav_film = self._nav_button("film", "FİLMLER", "film")
        for nav in (self.nav_tum, self.nav_izlenen, self.nav_bekleyen, self.nav_film):
            side.addWidget(nav)
        self.nav_tum.setChecked(True)

        side.addStretch(1)
        side.addWidget(self._side_caption("HIZLI İŞLEMLER"))
        self.btn_ekle = CyberDugme("DİZİ / FİLM EKLE", ikon="ekle", stil="birincil", kes=10, yukseklik=44, ikon_px=17, kalinlik=2.8, yazi_px=14)
        self.btn_ekle.clicked.connect(self.dizi_ekle)
        side.addWidget(self.btn_ekle)

        self.btn_yapistir = CyberDugme("PANODAN İÇE AKTAR", ikon="iceri", yukseklik=40, ikon_px=17)
        self.btn_yapistir.clicked.connect(self.yapistir)
        side.addWidget(self.btn_yapistir)

        self.btn_kopyala = CyberDugme("LİSTEYİ KOPYALA", ikon="kopya", yukseklik=40, ikon_px=17)
        self.btn_kopyala.clicked.connect(self.kopyala)
        side.addWidget(self.btn_kopyala)

        side.addSpacing(8)
        self.geri_al_btn = CyberDugme("SON SİLMEYİ GERİ AL", ikon="geri", stil="uyari", yukseklik=36, ikon_px=16, yazi_px=12)
        self.geri_al_btn.setToolTip("En son sildiğin diziyi listeye geri ekle")
        self.geri_al_btn.clicked.connect(self.geri_al)
        self.geri_al_btn.hide()
        side.addWidget(self.geri_al_btn)

        side.addSpacing(4)
        self.btn_ayar = CyberDugme("AYARLAR  ·  TEMA", ikon="ayar", yukseklik=40, ikon_px=17)
        self.btn_ayar.setToolTip("Görünüm temasını değiştir")
        self.btn_ayar.clicked.connect(self.ayarlari_ac)
        side.addWidget(self.btn_ayar)
        side.addSpacing(4)
        side.addWidget(self._side_caption("KİŞİSEL ARŞİV  ·  YEREL KAYIT"))
        kok.addWidget(sidebar)

        content = QVBoxLayout()
        content.setContentsMargins(6, 5, 5, 4)
        content.setSpacing(10)
        kok.addLayout(content, 1)

        header = QHBoxLayout()
        left = QVBoxLayout()
        left.setSpacing(4)
        eyebrow = QLabel(T.eyebrow)
        eyebrow.setObjectName("eyebrow")
        title = SayfaBasligi("DİZİLERİM")
        title.setObjectName("pageTitle")
        subtitle = QLabel("Kaldığın yeri kaydet. Hikâyeye hazır olduğunda devam et.")
        subtitle.setObjectName("pageSubtitle")
        left.addWidget(eyebrow)
        left.addWidget(title)
        left.addWidget(subtitle)
        header.addLayout(left, 1)
        self.counter = QLabel("00 DİZİ  ·  00 İZLENİYOR")
        self.counter.setObjectName("counter")
        header.addWidget(self.counter, 0, Qt.AlignVCenter)
        content.addLayout(header)

        self.arama = QLineEdit()
        self.arama.setPlaceholderText("Dizi ve filmlerde ara...   (Ctrl+F)")
        self.arama.setClearButtonEnabled(True)
        self.arama.addAction(QIcon(ikon_pixmap("ara", C(T.p2))), QLineEdit.LeadingPosition)
        self.arama.textChanged.connect(self.arama_degisti)
        content.addWidget(self.arama)

        self.kaydirma = QScrollArea()
        self.kaydirma.setWidgetResizable(True)
        self.kaydirma.setFrameShape(QFrame.NoFrame)
        self.kaydirma.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.kaydirma.viewport().setAutoFillBackground(False)
        self.kap = QWidget()
        self.kap.setObjectName("listContainer")
        self.kap_duzen = QGridLayout(self.kap)
        self.kap_duzen.setContentsMargins(2, 3, 9, 8)
        self.kap_duzen.setHorizontalSpacing(12)
        self.kap_duzen.setVerticalSpacing(14)
        self.kap_duzen.setAlignment(Qt.AlignTop)
        self.kaydirma.setWidget(self.kap)
        content.addWidget(self.kaydirma, 1)

        self.durum = QLabel(T.durum_on + "ARŞİV HAZIR  ·  DEĞİŞİKLİKLER OTOMATİK KAYDEDİLİR")
        self.durum.setObjectName("footerStatus")
        content.addWidget(self.durum)

        esc = QShortcut(QKeySequence(Qt.Key_Escape), self.arama)
        esc.setContext(Qt.WidgetShortcut)
        esc.activated.connect(self.arama.clear)

    def _side_caption(self, metin):
        lab = QLabel(metin)
        lab.setObjectName("sideCaption")
        return lab

    def _nav_button(self, simge, metin, filtre):
        dugme = NavDugme(simge, metin)
        dugme.clicked.connect(lambda _=False, f=filtre: self.filtre_degistir(f))
        return dugme

    def _aramaya_odaklan(self):
        self.arama.setFocus()
        self.arama.selectAll()

    # ------------------------------------------------------------ zemin (tema deseni)
    def _zemin_uret(self):
        w, h = max(2, self.width()), max(2, self.height())
        self._zemin = zemin_taban(w, h)
        self._zemin_ust = zemin_ust(w, h)
        self._zemin_boyut = (self.width(), self.height())

    def paintEvent(self, _):
        if self._zemin.isNull():
            self._zemin_uret()
        p = QPainter(self)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        p.drawPixmap(self.rect(), self._zemin)
        if not self._zemin_ust.isNull():
            p.drawPixmap(self.rect(), self._zemin_ust)
        t = T
        if t.ust_cizgi:
            w = float(self.width())
            g = QLinearGradient(0, 0, w, 0)
            for pos, rgb, a in t.ust_cizgi:
                g.setColorAt(pos, C(rgb, a))
            p.fillRect(QRectF(0, 0, w, t.ust_h), g)
        p.end()

    # ------------------------------------------------------------------ tema
    def ayarlari_ac(self):
        AyarlarPenceresi(self).exec()

    def tema_degistir(self, anahtar, zorla=False):
        if anahtar not in TEMALAR or (anahtar == T.anahtar and not zorla):
            return
        tema_uygula(anahtar)
        tema_ayarini_kaydet(anahtar)
        self.setStyleSheet(stil_uret())
        aranan = self.arama.text()
        filtre = self.filtre
        eski = self.arayuz
        self._dis.removeWidget(eski)
        eski.hide()
        eski.setParent(None)
        eski.deleteLater()
        self.kartlar.clear()
        self.ad_kartlari.clear()
        self._arayuzu_kur()
        self.arayuz.setGeometry(self.rect())      # yerleşim oturmadan sütun sayısı hesaplanmasın
        self.arayuz.show()
        self.arayuz.layout().activate()
        self._dis.activate()
        self.arama.blockSignals(True)
        self.arama.setText(aranan)
        self.arama.blockSignals(False)
        self.filtre = filtre
        for nav, f in self._nav_listesi():
            nav.setChecked(f == filtre)
        self._zemin = QPixmap()
        self._zemin_ust = QPixmap()
        self._sutun_sayisi = 0
        simge = simge_olustur()
        self.setWindowIcon(simge)
        QApplication.instance().setWindowIcon(simge)
        QApplication.instance().setFont(fontu(10))
        if os.name == "nt":
            baslik_boya(int(self.winId()))
        self.satirlari_kur()
        self.durum.setText(f"{T.durum_on}{T.ad.upper()} TEMASI UYGULANDI")
        self.update()
        QTimer.singleShot(0, self._boyut_degisti)
        QTimer.singleShot(120, self._boyut_degisti)

    def showEvent(self, e):
        super().showEvent(e)
        if os.name == "nt" and not self._mica_denendi:
            self._mica_denendi = True
            baslik_boya(int(self.winId()))

    # ------------------------------------------------------------- pencere ayarı
    def _pencere_konumunu_yukle(self):
        self.resize(1120, 690)
        try:
            with open(PENCERE_AYARI, "r", encoding="utf-8") as f:
                ayar = json.load(f)
            ham = ayar.get("geometri")
            if ham:
                self.restoreGeometry(QByteArray.fromBase64(ham.encode("ascii")))
        except Exception:
            pass

    def _pencere_konumunu_kaydet(self):
        try:
            os.makedirs(VERI_KLASORU, exist_ok=True)
            with open(PENCERE_AYARI, "w", encoding="utf-8") as f:
                json.dump({"geometri": bytes(self.saveGeometry().toBase64()).decode("ascii")}, f)
        except Exception:
            pass

    def closeEvent(self, e):
        KAPANIYOR.set()
        self._pencere_konumunu_kaydet()
        self._kayit_zamanlayici.stop()
        veri_kaydet(self.liste, self.gizli, kesin=True)
        super().closeEvent(e)

    # ------------------------------------------------------------- liste durumu
    def _meta_al(self, d):
        m = self.metadata_cache.get(d["ad"].casefold())
        return m if isinstance(m, dict) else {}

    def _yil_al(self, d):
        m = self._meta_al(d)
        y = m.get("yil")
        if y is None and isinstance(m.get("film"), dict):
            y = m["film"].get("yil")
        try:
            return int(y) if y else None
        except (TypeError, ValueError):
            return None

    def _sira_anahtari(self, d, mod, indeks):
        """Seçili sıralamanın sayısal anahtarı (küçük olan önce). Bilgisi olmayan kayıt None döner ve sona gider."""
        if mod in ("yil_yeni", "yil_eski"):
            y = self._yil_al(d)
            return None if y is None else (-y if mod == "yil_yeni" else y)
        if mod == "puan":
            p = self._meta_al(d).get("puan")
            return -float(p) if isinstance(p, (int, float)) else None
        if mod == "ekleme_yeni":
            return -indeks.get(id(d), 0)
        if mod == "ekleme_eski":
            return indeks.get(id(d), 0)
        if mod == "ilerleme":
            return None if d.get("film") else -(int(d.get("s", 1)) * 100000 + int(d.get("b", 1)))
        if mod == "sonraki":
            s = self._meta_al(d).get("sonraki")
            t = tarih_coz(s.get("t")) if isinstance(s, dict) else None
            return t.toordinal() if t is not None and t >= datetime.date.today() else None
        return 0

    def sirali(self, liste):
        mod = GUNC.get("siralama", "uzunluk")
        indeks = {id(x): i for i, x in enumerate(self.liste)}

        def kiyas(a, b):
            fa, fb = bool(a.get("film")), bool(b.get("film"))
            if fa != fb:                                   # diziler önce, filmler sonra
                return 1 if fa else -1
            if fa:
                ia, ib = bool(a.get("izlendi")), bool(b.get("izlendi"))
                if ia != ib:                               # izlenmemiş filmler öne
                    return 1 if ia else -1
            ka, kb = self._sira_anahtari(a, mod, indeks), self._sira_anahtari(b, mod, indeks)
            if ka is None and kb is not None:
                return 1
            if kb is None and ka is not None:
                return -1
            if ka is not None and kb is not None and ka != kb:
                return -1 if ka < kb else 1
            if mod == "uzunluk":
                fark = len(a["ad"]) - len(b["ad"])
                if fark:
                    return fark
            ad_farki = self.siralayici.compare(a["ad"], b["ad"])
            return -ad_farki if mod == "za" else ad_farki
        return sorted(liste, key=functools.cmp_to_key(kiyas))

    def _yeniden_sirala_iste(self):
        """Sıralama yıl/puan gibi ağdan gelen bilgiye bağlıysa, bilgiler geldikçe listeyi (gecikmeli) yeniden dizer."""
        if GUNC.get("siralama") not in META_GEREKTIREN:
            return
        zm = getattr(self, "_sirala_zm", None)
        if zm is None:
            zm = self._sirala_zm = QTimer(self)
            zm.setSingleShot(True)
            zm.timeout.connect(self.satirlari_kur)
        zm.start(1500)

    def siralama_degisti(self):
        self.satirlari_kur()
        ad = dict(SIRALAMALAR).get(GUNC.get("siralama"), "")
        self.durum.setText(f"Sıralama: {ad.split('  ·')[0].strip()}")

    def kaydet(self):
        """Gecikmeli kayıt: art arda tıklamalar tek yazmaya birleşir."""
        self._kayit_zamanlayici.start(450)

    def _kaydet_simdi(self):
        if not veri_kaydet(self.liste, self.gizli):
            self.durum.setText("KAYDEDİLEMEDİ  ·  DOSYA/KLASÖR ERİŞİMİNİ KONTROL ET")

    def arama_degisti(self, metin):
        self.arama_metni = metin.strip().casefold()
        self._arama_zamanlayici.start(90)

    def _nav_listesi(self):
        return ((self.nav_tum, "tum"), (self.nav_izlenen, "izlenen"),
                (self.nav_bekleyen, "bekleyen"), (self.nav_film, "film"))

    def _nav_sec(self, filtre):
        self.filtre = filtre
        for dugme, anahtar in self._nav_listesi():
            dugme.setChecked(anahtar == filtre)

    def filtre_degistir(self, filtre):
        self._nav_sec(filtre)
        self.satirlari_kur()

    def _kolon_sayisi(self):
        kaydirma = getattr(self, "kaydirma", None)
        genislik = kaydirma.viewport().width() if kaydirma is not None else self.width() - 240
        if genislik < 300:                       # henüz yerleşmemiş: pencere genişliğinden tahmin et
            genislik = self.width() - 300
        if kaydirma is not None and not kaydirma.verticalScrollBar().isVisible():
            genislik -= kaydirma.verticalScrollBar().sizeHint().width()   # kaydırma çubuğu sonradan çıkabilir
        genislik -= 12                           # ızgara kenar boşlukları
        bosluk = self.kap_duzen.horizontalSpacing() if hasattr(self, "kap_duzen") else 12
        bosluk = bosluk if bosluk >= 0 else 12
        kart_min = 440
        kartlar = list(self.kartlar.values())[:1] if hasattr(self, "kartlar") else []
        if kartlar:
            kart_min = max(kart_min, kartlar[0].en_az_genislik() + 6)     # tema/yazı ölçeği büyütürse ona uy
        return max(1, min(4, (genislik + bosluk) // (kart_min + bosluk)))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "kaydirma"):
            self._yerlesim_zamanlayici.start(100)

    def _boyut_degisti(self):
        if self._zemin_boyut != (self.width(), self.height()):
            self._zemin_uret()
            self.update()
        if self._kolon_sayisi() != self._sutun_sayisi:
            self.satirlari_kur()

    # ---------------------------------------------------------------- kart yönetimi
    def _kart_al(self, d):
        kart = self.kartlar.get(id(d))
        if kart is None:
            kart = DiziKarti(self, d)
            kart.setParent(self.kap)
            self.kartlar[id(d)] = kart
            self.ad_kartlari.setdefault(kart.ad_anahtar, []).append(kart)
            px = self.resimler.get(kart.ad_anahtar)
            if px is not None:
                kart.poster.pixmap_ayarla(px)
            elif getattr(self, "_yerel_basladi", False):
                self.yerel_havuz.start(YerelYukleyici(d["ad"], self.yerel_sinyal, bool(d.get("film"))))
        return kart

    def _kartlari_temizle(self):
        canli = {id(d) for d in self.liste}
        for anahtar in [k for k in self.kartlar if k not in canli]:
            kart = self.kartlar.pop(anahtar)
            kartlar = self.ad_kartlari.get(kart.ad_anahtar, [])
            if kart in kartlar:
                kartlar.remove(kart)
            kart.hide()
            kart.setParent(None)
            kart.deleteLater()

    def _kartlari_gridde_goster(self, kayitlar, bekliyor, baslangic_satiri, sutun):
        for i, d in enumerate(kayitlar):
            kart = self._kart_al(d)
            if kart.bekliyor != bekliyor:
                kart.durum_ayarla(bekliyor)
                kart.ilerleme_guncelle(animasyon=False)
            self.kap_duzen.addWidget(kart, baslangic_satiri + i // sutun, i % sutun)
            kart.show()
        return baslangic_satiri + (len(kayitlar) + sutun - 1) // sutun

    def satirlari_kur(self):
        """Kartları yok edip yeniden yaratmaz; yalnızca görünür olanları yeniden dizer."""
        if not hasattr(self, "kap_duzen"):
            return
        sutun = self._kolon_sayisi()
        self._sutun_sayisi = sutun
        bar = self.kaydirma.verticalScrollBar()
        eski_deger = bar.value()
        self.kap.setUpdatesEnabled(False)
        try:
            while self.kap_duzen.count():
                oge = self.kap_duzen.takeAt(0)
                w = oge.widget()
                if w is None:
                    continue
                if isinstance(w, DiziKarti):
                    w.hide()
                else:
                    w.hide()
                    w.setParent(None)
                    w.deleteLater()
            self._kartlari_temizle()

            eslesen = [d for d in self.liste
                       if not self.arama_metni or self.arama_metni in d["ad"].casefold()]
            izle = [d for d in eslesen if not d.get("bekle") and not d.get("film")]
            bekle = [d for d in eslesen if d.get("bekle") and not d.get("film")]
            filmler = [d for d in eslesen if d.get("film")]
            if self.filtre == "izlenen":
                bekle, filmler = [], []
            elif self.filtre == "bekleyen":
                izle, filmler = [], []
            elif self.filtre == "film":
                izle, bekle = [], []

            satir = 0
            if not (izle or bekle or filmler):
                if not self.liste:
                    metin = "Arşivinde henüz kayıt yok. DİZİ / FİLM EKLE ile başlayabilirsin."
                elif self.filtre == "film" and not any(d.get("film") for d in self.liste):
                    metin = "Henüz film eklemedin. DİZİ / FİLM EKLE ile film ekleyebilirsin."
                else:
                    metin = "Bu görünümde eşleşen kayıt bulunamadı."
                self.kap_duzen.addWidget(self._empty_hint(metin), 0, 0, 1, sutun)
            else:
                if self.filtre in ("tum", "izlenen"):
                    izlenen = self.sirali(izle)
                    if self.filtre == "tum":
                        self.kap_duzen.addWidget(self._bolum_baslik("İZLEMEYE DEVAM", len(izlenen)), satir, 0, 1, sutun)
                        satir += 1
                    satir = self._kartlari_gridde_goster(izlenen, False, satir, sutun)
                    if self.filtre == "tum":
                        satir += 1
                if self.filtre in ("tum", "bekleyen"):
                    bekleyen = self.sirali(bekle)
                    if self.filtre == "tum":
                        self.kap_duzen.addWidget(self._bolum_baslik("YENİ SEZON BEKLENİYOR", len(bekleyen), True), satir, 0, 1, sutun)
                        satir += 1
                    if not self.gizli or self.filtre == "bekleyen":
                        if bekleyen:
                            satir = self._kartlari_gridde_goster(bekleyen, True, satir, sutun)
                        elif self.filtre == "tum":
                            self.kap_duzen.addWidget(self._empty_hint("Yeni sezon bekleyen dizi bulunmuyor."), satir, 0, 1, sutun)
                            satir += 1
                if self.filtre in ("tum", "film") and filmler:
                    if self.filtre == "tum":
                        satir += 1
                        self.kap_duzen.addWidget(self._bolum_baslik("FİLMLER", len(filmler)), satir, 0, 1, sutun)
                        satir += 1
                    satir = self._kartlari_gridde_goster(self.sirali(filmler), False, satir, sutun)
            for i in range(6):
                self.kap_duzen.setColumnStretch(i, 1 if i < sutun else 0)
            self.kap_duzen.setRowStretch(satir + 1, 1)
        finally:
            self.kap.setUpdatesEnabled(True)

        film_say = sum(1 for d in self.liste if d.get("film"))
        izlenen_say = sum(1 for d in self.liste if not d.get("bekle") and not d.get("film"))
        bekleyen_say = sum(1 for d in self.liste if d.get("bekle") and not d.get("film"))
        metin = (f"{izlenen_say + bekleyen_say:02d} DİZİ   ·   {izlenen_say:02d} İZLENİYOR   ·   "
                 f"{bekleyen_say:02d} BEKLİYOR")
        if film_say:
            metin += f"   ·   {film_say:02d} FİLM"
        self.counter.setText(metin)
        self.nav_tum.sayi_ayarla(len(self.liste))
        self.nav_izlenen.sayi_ayarla(izlenen_say)
        self.nav_bekleyen.sayi_ayarla(bekleyen_say)
        self.nav_film.sayi_ayarla(film_say)
        QTimer.singleShot(0, lambda: bar.setValue(eski_deger))

    def _empty_hint(self, metin):
        lab = QLabel(metin)
        lab.setObjectName("emptyLabel")
        lab.setAlignment(Qt.AlignCenter)
        return lab

    def _bolum_baslik(self, metin, sayi, gizlenebilir=False):
        cerceve = QFrame()
        satir = QHBoxLayout(cerceve)
        satir.setContentsMargins(3, 7, 2, 2)
        baslik = QLabel(metin)
        baslik.setObjectName("sectionTitle")
        satir.addWidget(baslik)
        adet = QLabel(f"{sayi:02d} KAYIT")
        adet.setObjectName("sectionCount")
        satir.addWidget(adet)
        cizgi = QFrame()
        cizgi.setObjectName("sectionLine")
        cizgi.setFixedHeight(1)
        satir.addWidget(cizgi, 1, Qt.AlignVCenter)
        if gizlenebilir:
            dugme = QPushButton("GÖSTER" if self.gizli else "GİZLE")
            dugme.setObjectName("hideButton")
            dugme.setCursor(Qt.PointingHandCursor)
            dugme.clicked.connect(self.gizle_degistir)
            satir.addWidget(dugme)
        return cerceve

    # ------------------------------------------------------- afiş / sezon bilgisi
    def _yerel_yuklemeyi_baslat(self):
        self._yerel_basladi = True
        gorulen = set()
        # Ekranda önce görünecek kartlar (izlenenler, sonra bekleyenler) ilk yüklensin.
        sira = (self.sirali([d for d in self.liste if not d.get("bekle")])
                + self.sirali([d for d in self.liste if d.get("bekle")]))
        for d in sira:
            anahtar = d["ad"].casefold()
            if anahtar not in gorulen:
                gorulen.add(anahtar)
                self.yerel_havuz.start(YerelYukleyici(d["ad"], self.yerel_sinyal, bool(d.get("film"))))

    def _yerel_geldi(self, ad, img, meta):
        anahtar = ad.casefold()
        if isinstance(meta, dict):
            self.metadata_cache[anahtar] = meta
        if img is not None:
            self._resmi_uygula(anahtar, img)
        for kart in self.ad_kartlari.get(anahtar, []):
            kart.ilerleme_guncelle(animasyon=False)
        self._ag_degerlendir(ad, meta, img is not None)

    def _resmi_uygula(self, anahtar, img):
        px = QPixmap.fromImage(img)
        self.resimler[anahtar] = px
        for kart in self.ad_kartlari.get(anahtar, []):
            kart.poster.pixmap_ayarla(px)

    def _kayit_bul(self, anahtar):
        for d in self.liste:
            if d["ad"].casefold() == anahtar:
                return d
        return None

    def _ag_baslat(self, d, afis_zorla=False):
        anahtar = d["ad"].casefold()
        if anahtar in self.ag_bekleyen:
            return False
        meta = self.metadata_cache.get(anahtar)
        film = bool(d.get("film"))
        v2 = isinstance(meta, dict) and bool(meta.get("kapak_v2"))
        guncel = isinstance(meta, dict) and int(meta.get("surum", 0) or 0) >= META_SURUM
        pin = meta.get("pin") if isinstance(meta, dict) else None
        self.ag_bekleyen.add(anahtar)
        self.ag_havuz.start(AgIsci(d["ad"], afis_zorla or (anahtar not in self.resimler) or (not v2)
                                   or (film and not guncel),
                                   self.ag_sinyal, bool(d.get("film")), pin))
        return True

    def _ag_degerlendir(self, ad, meta, resim_var):
        """Kaydın bilgileri ayarlardaki süreye göre eskidiyse ağdan yeniden alır."""
        anahtar = ad.casefold()
        if anahtar in self.ag_bekleyen:
            return
        d = self._kayit_bul(anahtar)
        if d is None:
            return
        try:
            if isinstance(meta, dict):
                alindi = int(meta.get("fetched_at", 0))
                if meta.get("episodes_ok"):
                    aralik = GUNC["bekleyen"] if d.get("bekle") else GUNC["aralik"]
                    bekleme = None if aralik < 0 else aralik * 86400
                elif meta.get("lookup_ok"):
                    bekleme = 15 * 60
                else:
                    bekleme = 6 * 3600
                if meta.get("kapak_v2") and int(meta.get("surum", 0) or 0) < META_SURUM:
                    pass                               # eski sürüm bilgi: yıl/puan/dikey afiş için bir kez yenile
                elif meta.get("kapak_v2"):
                    if bekleme is None:
                        return
                    if bekleme == 0:
                        if anahtar in self._oturum_alinan:
                            return
                    elif alindi > time.time() - bekleme:
                        return
        except (TypeError, ValueError):
            pass
        self._ag_baslat(d)

    def _periyodik_kontrol(self):
        if not getattr(self, "_yerel_basladi", False):
            return
        for d in list(self.liste):
            k = d["ad"].casefold()
            self._ag_degerlendir(d["ad"], self.metadata_cache.get(k), k in self.resimler)

    def guncelleme_ayari_degisti(self):
        for kartlar in list(self.ad_kartlari.values()):
            for kart in kartlar:
                kart.ilerleme_guncelle(animasyon=False)
        QTimer.singleShot(0, self._periyodik_kontrol)

    def guncelleme_suruyor(self):
        return bool(self._toplu_bekleyen)

    def guncelleme_durumu(self):
        if self._toplu_bekleyen:
            biten = self._toplu_toplam - len(self._toplu_bekleyen)
            return f"GÜNCELLENİYOR  ·  {biten} / {self._toplu_toplam}"
        return self._toplu_son

    def _toplu_durumu_yaz(self):
        metin = self.guncelleme_durumu()
        if not self._toplu_bekleyen:
            self._toplu_son = ("GÜNCELLEME BİTTİ" if self._toplu_basarili
                               else "BİLGİ ALINAMADI  ·  İNTERNET BAĞLANTISINI KONTROL ET")
            metin = self._toplu_son
        self.durum.setText(metin)

    def guncelle_hepsi(self, sadece_bekleyen=False):
        """Ayarlardaki süreye bakmadan tüm kayıtları (ya da yalnızca sezon bekleyenleri) şimdi günceller."""
        if self._toplu_bekleyen:
            return
        gorulen, kayitlar = set(), []
        for d in self.liste:
            if sadece_bekleyen and not d.get("bekle"):
                continue
            k = d["ad"].casefold()
            if k not in gorulen:
                gorulen.add(k)
                kayitlar.append(d)
        if not kayitlar:
            self.durum.setText("Güncellenecek kayıt yok.")
            return
        self._toplu_bekleyen = {d["ad"].casefold() for d in kayitlar}
        self._toplu_toplam = len(kayitlar)
        self._toplu_basarili = 0
        for d in kayitlar:
            self._ag_baslat(d)       # zaten çalışanlar da sayıma dahil, bitince düşerler
        self._toplu_durumu_yaz()

    def tek_yenile(self, d):
        k = d["ad"].casefold()
        if k in self.ag_bekleyen:
            self.durum.setText("Bu kayıt için güncelleme zaten sürüyor.")
            return
        self._tek_bekleyen.add(k)
        self._ag_baslat(d, True)
        self.durum.setText(f"{d['ad']}  ·  güncelleniyor…")

    def kart_menusu(self, kart, poz):
        d = kart.d
        film = bool(d.get("film"))
        menu = QMenu(self)
        menu.setStyleSheet(
            f"QMenu {{ background: {hx(T.panel)}; color: {hx(T.metin)}; border: 1px solid {hx(T.cok_soluk)}; padding: 4px; }}"
            f"QMenu::item {{ padding: 7px 24px; border-radius: 4px; }}"
            f"QMenu::item:selected {{ background: {hx(T.p1)}; color: {hx(T.on_p1)}; }}"
            f"QMenu::separator {{ height: 1px; background: {hx(T.cok_soluk)}; margin: 4px 8px; }}")
        a_yenile = menu.addAction("Bu filmi şimdi güncelle" if film else "Bu diziyi şimdi güncelle")
        a_esles = menu.addAction("Eşleşmeyi seç…")
        a_iz = None
        if film:
            menu.addSeparator()
            a_iz = menu.addAction("İzlenmedi olarak işaretle" if d.get("izlendi") else "İzlendi olarak işaretle")
        secim = menu.exec(poz)
        if secim is None:
            return
        if secim == a_yenile:
            self.tek_yenile(d)
        elif secim == a_esles:
            self.eslesme_sec(d)
        elif a_iz is not None and secim == a_iz:
            self.film_izlendi(kart)

    def eslesme_sec(self, d):
        dlg = EslesmeSecici(self, d)
        if dlg.exec() != QDialog.Accepted or dlg.secim is None:
            return
        pin = None if dlg.secim == "otomatik" else {"kaynak": dlg.secim["kaynak"], "id": dlg.secim["id"]}
        self._pin_ile_yenile(d, pin)

    def _pin_ile_yenile(self, d, pin):
        k = d["ad"].casefold()
        if k in self.ag_bekleyen:
            self.durum.setText("Bu kayıt için bir güncelleme sürüyor; birazdan tekrar dene.")
            return
        for yol in (kucuk_yolu(d["ad"]), portre_yolu(d["ad"]), afis_yolu(d["ad"]), meta_yolu(d["ad"])):
            try:
                os.remove(yol)
            except OSError:
                pass
        self.resimler.pop(k, None)
        self.metadata_cache.pop(k, None)
        for kart in self.ad_kartlari.get(k, []):
            kart.poster.pixmap_ayarla(None)
            kart.ilerleme_guncelle(animasyon=False)
        self._tek_bekleyen.add(k)
        self.ag_bekleyen.add(k)
        self.ag_havuz.start(AgIsci(d["ad"], True, self.ag_sinyal, bool(d.get("film")), pin))
        self.durum.setText(f"{d['ad']}  ·  seçilen kayıttan bilgiler alınıyor…")

    def film_izlendi(self, kart):
        d = kart.d
        d["izlendi"] = not d.get("izlendi")
        self.kaydet()
        kart.ilerleme_guncelle(animasyon=True)
        self.satirlari_kur()
        self.durum.setText(f"{d['ad']}  ·  " + ("izlendi olarak işaretlendi." if d["izlendi"] else "izlenmedi olarak işaretlendi."))

    def _ag_geldi(self, ad, img, meta):
        anahtar = ad.casefold()
        self.ag_bekleyen.discard(anahtar)
        self._oturum_alinan.add(anahtar)
        basarili = isinstance(meta, dict) and bool(meta.get("lookup_ok"))
        eski = self.metadata_cache.get(anahtar)
        if isinstance(meta, dict) and isinstance(eski, dict) and eski.get("lookup_ok"):
            if not basarili:
                meta = None                       # ağ yoksa eski, iyi bilgiyi bozma
            elif not meta.get("episodes_ok") and eski.get("source") == meta.get("source"):
                for alan in ("seasons", "aired_sezon", "sonraki", "film", "yil", "puan"):
                    if alan in eski and alan not in meta:
                        meta[alan] = eski[alan]   # bölümler alınamadıysa eski sayıları koru
        if isinstance(meta, dict):
            self.metadata_cache[anahtar] = meta
            try:
                os.makedirs(AFIS_KLASORU, exist_ok=True)
                with open(meta_yolu(ad), "w", encoding="utf-8") as f:
                    json.dump(meta, f, ensure_ascii=False)
            except Exception:
                pass
        if img is not None:
            self._resmi_uygula(anahtar, img)
        for kart in self.ad_kartlari.get(anahtar, []):
            kart.ilerleme_guncelle(animasyon=True)
        self._yeniden_sirala_iste()
        if anahtar in self._toplu_bekleyen:
            self._toplu_bekleyen.discard(anahtar)
            if basarili:
                self._toplu_basarili += 1
            self._toplu_durumu_yaz()
        if anahtar in self._tek_bekleyen:
            self._tek_bekleyen.discard(anahtar)
            self.durum.setText(f"{ad}  ·  bilgiler güncellendi." if basarili
                               else f"{ad}  ·  bilgi alınamadı, bağlantıyı kontrol et.")

    def sezon_bolum_toplami(self, ad, sezon):
        meta = self.metadata_cache.get(ad.casefold())
        if not isinstance(meta, dict):
            return None
        try:
            toplam = int((meta.get("seasons") or {}).get(str(sezon), 0))
            return toplam if toplam > 0 else None
        except (TypeError, ValueError, AttributeError):
            return None

    # ------------------------------------------------------------------ işlemler
    def degistir(self, kart, alan, fark):
        d = kart.d
        yeni = d[alan] + fark
        if yeni < 1:
            self.durum.setText(f"{'Sezon' if alan == 's' else 'Bölüm'} değeri 1'den küçük olamaz.")
            return
        d[alan] = yeni
        if alan == "s":
            d["b"] = 1
        kart.degerleri_yaz()
        kart.ilerleme_guncelle(animasyon=True)
        self.kaydet()
        self.durum.setText(f"{d['ad']}  ·  {d['s']}. sezon, {d['b']}. bölüm kaydedildi.")

    def tasi(self, d):
        d["bekle"] = not d.get("bekle", False)
        self.kaydet()
        self.satirlari_kur()
        self.durum.setText(
            f"{d['ad']} yeni sezon bekleyenlere taşındı." if d["bekle"]
            else f"{d['ad']} izlemeye devam listesine döndü.")

    def gizle_degistir(self):
        self.gizli = not self.gizli
        self.kaydet()
        self.satirlari_kur()

    def yapistir(self):
        yeni, tanimsiz = metni_ayristir(QGuiApplication.clipboard().text())
        if not yeni:
            self.durum.setText("Panoda tanınan satır yok. Biçim: Dizi Adı 2.Sezon 1.Bölüm  ya da  Film Adı Film")
            return
        if self.liste:
            mesaj = (f"Panoda {len(yeni)} kayıt bulundu.\n\n"
                     f"Mevcut {len(self.liste)} kayıtlık listen yenisiyle değiştirilecek.\n"
                     "Beklemeye aldığın dizilerin durumu, aynı isimle listede bulunuyorsa korunur.\n\n"
                     "Devam etmek istiyor musun?")
            cevap = QMessageBox.question(self, "Listeyi yenile", mesaj,
                                         QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
            if cevap != QMessageBox.Yes:
                self.durum.setText("Yapıştırma iptal edildi; mevcut listen korundu.")
                return
        eski_bekleyenler = {d["ad"].casefold() for d in self.liste if d.get("bekle")}
        for d in yeni:
            d["bekle"] = (not d.get("film")) and d["ad"].casefold() in eski_bekleyenler
        self.liste = yeni
        self._nav_sec("tum")
        self.son_silinen = None
        self.geri_al_btn.hide()
        self.kaydet()
        self.satirlari_kur()
        ek = f" ({tanimsiz} satır tanınmadı, atlandı)" if tanimsiz else ""
        self.durum.setText(f"{len(yeni)} kayıt içe aktarıldı; bekleme durumları korundu{ek}.")

    def kopyala(self):
        if not self.liste:
            self.durum.setText("Kopyalanacak liste yok.")
            return
        sirali = self.sirali([d for d in self.liste if not d.get("bekle") and not d.get("film")]) + \
            self.sirali([d for d in self.liste if d.get("bekle") and not d.get("film")]) + \
            self.sirali([d for d in self.liste if d.get("film")])
        QGuiApplication.clipboard().setText("\n".join(satir_metni(d) for d in sirali))
        self.durum.setText("Liste panoya kopyalandı.")

    def sil(self, d):
        if d not in self.liste:
            return
        cevap = QMessageBox.question(
            self, "Diziyi sil",
            f"‘{d['ad']}’ arşivinden tamamen silinsin mi?\n\nSon silme işlemini geri alabilirsin.",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        if cevap != QMessageBox.Yes:
            return
        indeks = self.liste.index(d)
        self.son_silinen = (indeks, dict(d))
        self.liste.remove(d)
        self.kaydet()
        self.satirlari_kur()
        self.geri_al_btn.show()
        self.durum.setText(f"{d['ad']} silindi. Son işlemi geri alabilirsin.")

    def geri_al(self):
        if not self.son_silinen:
            return
        indeks, d = self.son_silinen
        self.liste.insert(min(indeks, len(self.liste)), d)
        self.son_silinen = None
        self.kaydet()
        self.satirlari_kur()
        self.geri_al_btn.hide()
        self.durum.setText(f"{d['ad']} arşive geri eklendi.")

    def dizi_ekle(self):
        pencere = QDialog(self)
        pencere.setWindowTitle("Arşive yeni dizi / film ekle")
        pencere.setModal(True)
        pencere.setMinimumWidth(400)
        pencere.setStyleSheet(self.styleSheet())
        duzen = QVBoxLayout(pencere)
        duzen.setContentsMargins(20, 18, 20, 18)
        form = QFormLayout()
        form.setSpacing(11)
        tur = QComboBox()
        tur.addItem("Dizi", False)
        tur.addItem("Film", True)
        ad = QLineEdit()
        ad.setPlaceholderText("Örn. The Last of Us")
        sezon = QSpinBox()
        sezon.setRange(1, 999)
        sezon.setValue(1)
        bolum = QSpinBox()
        bolum.setRange(1, 9999)
        bolum.setValue(1)
        et_sezon, et_bolum = QLabel("Sezon"), QLabel("Bölüm")
        form.addRow("Tür", tur)
        form.addRow("Ad", ad)
        form.addRow(et_sezon, sezon)
        form.addRow(et_bolum, bolum)

        def tur_degisti(_=0):
            film_mi = bool(tur.currentData())
            for w in (et_sezon, sezon, et_bolum, bolum):
                w.setVisible(not film_mi)
            ad.setPlaceholderText("Örn. Kimetsu no Yaiba: Mugen Train" if film_mi else "Örn. The Last of Us")
        tur.currentIndexChanged.connect(tur_degisti)
        duzen.addLayout(form)
        dugmeler = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        dugmeler.button(QDialogButtonBox.Ok).setText("Arşive ekle")
        dugmeler.button(QDialogButtonBox.Cancel).setText("Vazgeç")
        dugmeler.accepted.connect(pencere.accept)
        dugmeler.rejected.connect(pencere.reject)
        duzen.addWidget(dugmeler)
        ad.setFocus()
        if pencere.exec() != QDialog.Accepted:
            return
        film = bool(tur.currentData())
        isim = ad.text().strip()
        if not isim:
            self.durum.setText("Ad boş bırakılamaz.")
            return
        if any(x["ad"].casefold() == isim.casefold() for x in self.liste):
            QMessageBox.information(self, "Zaten arşivde", f"‘{isim}’ zaten listende bulunuyor.")
            return
        if film:
            self.liste.append({"ad": isim, "s": 1, "b": 1, "bekle": False, "film": True, "izlendi": False})
        else:
            self.liste.append({"ad": isim, "s": sezon.value(), "b": bolum.value(), "bekle": False})
        self._nav_sec("film" if film else "tum")
        self.arama.clear()
        self.kaydet()
        self.satirlari_kur()
        self.durum.setText(f"{isim} arşive eklendi; afişi aranıyor.")


def main():
    if os.name == "nt":
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("batuhan.diziizlemelistesi")
        except Exception:
            pass
    app = QApplication(sys.argv)
    guncelleme_ayari_yukle()
    ozel_temalari_yukle()
    tema_uygula(tema_ayarini_yukle())
    app.setWindowIcon(simge_olustur())
    app.setFont(fontu(10))
    pencere = Pencere()
    pencere.show()
    kod = app.exec()
    # Veri closeEvent'te kaydedildi; bekleyen ağ isteklerini beklemeden çık.
    os._exit(kod)


if __name__ == "__main__":
    main()
