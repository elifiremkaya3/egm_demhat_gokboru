# egm_demhat_gokboru

EGM Demhat Gökbörü Yazılım Birimi Aday Görevi

Her görev kendi klasöründedir. Komutlar deponun kök dizininden çalıştırılır.

| Klasör | Görev | Çalıştırma |
|---|---|---|
| `gorev_01/` | YOLO tabanlı dost-düşman hedef ayrımı | `cd gorev_01` ve `python hava_savunma.py` |
| `gorev_02/` | İKA rota planlama ve engelden kaçınma | `python gorev_02/main.py` |
| `gorev_03/` | Jet motoru veri toplama ve güvenlik izleme | `python gorev_03/main.py` |

## Gereksinimler

- Python 3.9 veya üstü (Görev 3 için 3.11 veya üstü)
- Görev 1: `pip install ultralytics opencv-python lap`
- Görev 2: `pip install -r gorev_02/requirements.txt`
- Görev 3: `pip install -r gorev_03/requirements.txt`

## Görev 1 — Dost-düşman hedef ayrımı

```
cd gorev_01
python hava_savunma.py                      # webcam (0), sınıf: bottle
python hava_savunma.py --source video.mp4   # video dosyası
python hava_savunma.py --cls person         # başka bir sınıf
python hava_savunma.py --save kayit.mp4     # çıktıyı videoya kaydet
python hava_savunma.py --versions           # kurulu sürümleri yazdır
```

Tuşlar: `q` / `ESC` çıkış, `s` ekran görüntüsü, `r` video kaydı, `d` hata ayıklama görünümü.

## Görev 2 — İKA rota planlama ve engelden kaçınma

```
python gorev_02/main.py                 # harita düzenleyici -> BAŞLAT -> canlı simülasyon
python gorev_02/main.py --no-editor     # düzenleyicisiz; çıktılar gorev_02/outputs/ altına yazılır
python -m pytest gorev_02/tests -q      # birim testleri
```

- Canlı simülasyonda bir hücreye tıklamak yeni engel ekler; araç engeli görünce durur ve rotayı yeniden hesaplar.
- ESP32 aracı: `gorev_02/esp32_engelden_kacan_arac/` · Wokwi: https://wokwi.com/projects/482876081386606593
- Ayrıntılar: [gorev_02/README.md](gorev_02/README.md)

## Görev 3 — Jet motoru veri toplama ve güvenlik izleme

```
python gorev_03/main.py                              # canlı pencere: BAŞLAT'a basın; test bitince pencereyi kapatın, rapor üretilir
python gorev_03/main.py --senaryo asiri_sicaklik     # EGT yükselir: uyarı -> 2 s sonra acil durdurma
python gorev_03/main.py --senaryo kritik_sicaklik    # EGT kritik sınırı geçer: beklemeden acil durdurma
python gorev_03/main.py --senaryo baglanti_kopmasi   # sensör verisi kesilir -> güvenli durum
python gorev_03/main.py --grafiksiz --sure 30        # pencere açmadan
python gorev_03/main.py --rapor gorev_03/kayitlar/<test_klasoru>   # raporu kayıttan yeniden üret
python -m pytest gorev_03/tests -q                   # birim testleri
```

- Sensör simülatörü devir, egzoz sıcaklığı, itki ve yakıt akışını saniyede 20 örnekle (en az 10) gürültülü üretir.
- Güvenlik sınırları `gorev_03/ayarlar.toml` dosyasındadır: uyarı sınırı aşılınca uyarı, aşım sürerse ya da kritik sınır geçilirse acil durdurma ve yakıt kesme; alt sınırla alev sönmesi algılanır.
- Sensör bağlantısı koparsa, saçma değer gelirse (ör. eksi devir) ya da sensör donarsa güvenli duruma geçilir.
- Her test `gorev_03/kayitlar/` altında kendi klasörüne yazılır: zaman damgalı veri, olay kaydı, özet rapor ve grafikler. Örnek kayıt: `gorev_03/ornek_kayit/`.
- Testler her yüklemede GitHub Actions ile Windows ve Linux'ta çalışır (`.github/workflows/gorev_03_testler.yml`).
- Ayrıntılar: [gorev_03/README.md](gorev_03/README.md)
