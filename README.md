# egm_demhat_gokboru

EGM Demhat Gökbörü Yazılım Birimi Aday Görevi

Her görev kendi klasöründedir. Komutlar deponun kök dizininden çalıştırılır.

| Klasör | Görev | Çalıştırma |
|---|---|---|
| `gorev_01/` | YOLO tabanlı dost-düşman hedef ayrımı | `cd gorev_01` ve `python hava_savunma.py` |
| `gorev_02/` | İKA rota planlama ve engelden kaçınma | `python gorev_02/main.py` |

## Gereksinimler

- Python 3.9 veya üstü
- Görev 1: `pip install ultralytics opencv-python lap`
- Görev 2: `pip install -r gorev_02/requirements.txt`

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
