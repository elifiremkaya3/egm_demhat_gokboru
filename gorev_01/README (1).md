# Görev 1 — YOLO Tabanlı Dost-Düşman Hedef Ayrımı

Kamera veya video akışında seçilen tek nesne sınıfını (varsayılan: şişe) hazır YOLO ağırlıklarıyla tespit eder. Nesnenin rengine göre kırmızıyı DUSMAN, maviyi DOST olarak işaretler; başka renkteki nesneler için kutu çizilmez.

## Kurulum

```
pip install ultralytics opencv-python lap
```

İlk çalıştırmada `yolo11n.pt` ağırlığı internetten otomatik indirilir. Kurulu sürümleri görmek için `python hava_savunma.py --versions` kullanılır.

## Çalıştırma

Komutlar `gorev_01` klasöründen çalıştırılır:

```
cd gorev_01
python hava_savunma.py                      # webcam (0), sınıf: bottle
python hava_savunma.py --source video.mp4   # video dosyası
python hava_savunma.py --cls person         # başka bir sınıf
python hava_savunma.py --save kayit.mp4     # çıktıyı videoya kaydet
python hava_savunma.py --debug              # YOK dahil tüm tespitler ve renk oranları
python hava_savunma.py --help               # tüm parametreler
```

## Tuşlar

| Tuş | İşlev |
|---|---|
| `q` / `ESC` | Çıkış |
| `s` | Ekran görüntüsü (`ekran_YYYYAAGG_SSDDss.png`, çalıştırılan klasöre) |
| `r` | Video kaydını başlat / durdur |
| `d` | Hata ayıklama görünümünü aç / kapat |

## Çalışma mantığı (her karede)

1. YOLO, hazır ağırlıkla yalnızca seçilen sınıfı tespit eder.
2. Kutunun orta kısmı (varsayılan %60) kırpılır; gri-dünya renk dengesi ve parlaklık normalizasyonundan sonra HSV renk analizi yapılır.
3. Kırmızı baskınsa DUSMAN (kırmızı kutu), mavi baskınsa DOST (mavi kutu) olarak işaretlenir. Baskın sayılması için kutunun en az %30'u o renkte olmalıdır.
4. ByteTrack takip kimliğiyle son 8 karede çoğunluk oyu alınır, böylece etiket titremez.
5. Ekrana kutu, etiket, merkez noktası, (x, y) koordinatı ve güven değeri çizilir.

Eşik ayar penceresindeki kaydırıcılar renk eşiklerini çalışırken değiştirmeye ve maskeyi canlı görmeye yarar.

## Parametreler

| Parametre | Varsayılan | Açıklama |
|---|---|---|
| `--source` | `0` | Webcam indeksi veya video dosyası yolu |
| `--model` | `yolo11n.pt` | `yolov8n.pt` de kullanılabilir |
| `--cls` | `bottle` | Tespit edilecek tek sınıf (ad veya ID) |
| `--conf` | `0.35` | YOLO güven eşiği |
| `--imgsz` | `640` | YOLO giriş boyutu |
| `--roi` | `0.6` | Renk analizi için kutunun ortadan alınan oranı (0,1–1,0) |
| `--min-ratio` | `0.30` | Baskın renk için en az piksel oranı |
| `--s-min` / `--v-min` | `80` / `50` | HSV doygunluk / parlaklık alt eşiği |
| `--history` | `8` | Çoğunluk oyu için kare sayısı |
| `--save` | — | Çıktı video yolu (ör. `kayit.mp4`) |
| `--no-track` | — | Takibi ve oylamayı kapatır |
| `--no-wb` | — | Gri-dünya renk dengesini kapatır |
| `--no-norm` | — | Parlaklık normalizasyonunu kapatır |
| `--no-tune` | — | Eşik ayar penceresini açmaz |
| `--no-show` | — | Pencere açmadan çalışır (yalnızca kayıt) |
| `--versions` | — | Kurulu sürümleri yazdırır ve çıkar |
