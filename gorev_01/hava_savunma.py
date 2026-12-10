# =============================================================================
#  EGM DEMHAT GÖKBÖRÜ · HAVA SAVUNMA SİSTEMİ · YAZILIM BİRİMİ
#  GÖREV-01 : YOLO Tabanlı Dost-Düşman Hedef Ayrımı
# -----------------------------------------------------------------------------
#  Ad Soyad : Elif İrem Kaya
#
#  Kullanılan sürümler (aşağıdaki komutu çalıştırıp çıktıyı buraya yapıştırın):
#    python gokboru_dost_dusman.py --versions
#
#    Python         : 3.14.6
#    ultralytics    : 8.4.230
#    opencv-python  : 5.1.0
#    numpy          : 2.5.5
#    torch          : 2.15.0+cpu
#    lap            : 0.5.14   (ByteTrack takibi için)
#
#  Kurulum:
#    pip install ultralytics opencv-python lap
#  Kodlar ai ile hazırlanmıştır.
#  Çalıştırma:
#    python hava_savunma.py                      -> webcam (0),
#    python hava_savunma.py --source video.mp4   -> video dosyası
#    python hava_savunma.py --cls person         -> başka bir sınıf
#    python hava_savunma.py--save kayit.mp4     -> çıktıyı videoya kaydet
#    python hava_savunma.py --debug              -> YOK dahil tüm tespitler ve renk oranları
#    python hava_savunma.py --versions           -> kurulu sürümleri yazdır ve çık
#    python hava_savunma.py --help               -> tüm parametreler
#
#  Tuşlar:
#    q / ESC = çıkış   |   s = ekran görüntüsü   |   r = video kaydı başlat/durdur   |   d = debug
#
#  Çalışma mantığı (her karede):
#    1) YOLO hazır ağırlıkla yalnızca seçilen tek sınıfı tespit eder.
#    2) Kutunun iç kısmı kırpılır, gri-dünya renk dengesi ve parlaklık normalizasyonu
#       uygulanarak ışık değişimine dayanıklı HSV renk analizi yapılır.
#    3) Kırmızı ve mavi piksel oranı hesaplanır:
#         kırmızı baskın -> DUSMAN (kırmızı kutu)
#         mavi baskın    -> DOST   (mavi kutu)
#         diğer renkler  -> YOK SAY (kutu çizilmez)
#    4) ByteTrack takip ID'si ile son N karede çoğunluk oyu alınır (etiket titremez).
#    5) Kutu, etiket, merkez noktası, (x, y) koordinatı ve conf ekrana çizilir.
# =============================================================================

import argparse
import os
import platform
import sys
import time
from collections import Counter, deque
from dataclasses import dataclass
from importlib import metadata

import cv2
import numpy as np
import ultralytics
from ultralytics import YOLO

# ------------------------------- Sabitler ------------------------------------
# OpenCV renkleri BGR sırasıyla tutar (RGB değil).
RED_BGR = (0, 0, 255)
BLUE_BGR = (255, 0, 0)
WHITE = (255, 255, 255)
GRAY = (128, 128, 128)
BLACK = (0, 0, 0)

# cv2.putText Türkçe karakter (Ş, Ü...) basamadığı için etiketler ASCII.
DUSMAN, DOST, YOK = "DUSMAN", "DOST", "YOK"
LABEL_COLOR = {DUSMAN: RED_BGR, DOST: BLUE_BGR}

MAIN_WIN = "GOKBORU - Dost/Dusman Ayrimi"
TUNE_WIN = "Esik Ayarlari (maske onizleme)"

V_NOISE_FLOOR = 20          # Ham parlaklığı bunun altındaki pikseller gürültü sayılır.
V_TARGET = 170              # Parlaklık normalizasyonu hedef seviyesi.
MAX_GAIN = 3.0              # Karanlıkta en fazla 3 kat parlatılır (gürültü büyümesin).
WB_GAIN_RANGE = (0.5, 2.0)  # Renk dengesi kanal kazancı sınırları.
MORPH_KERNEL = np.ones((3, 3), np.uint8)  # Tek tük gürültü piksellerini temizler.


@dataclass
class ColorThresholds:
    """HSV renk eşikleri. OpenCV'de H: 0-179, S: 0-255, V: 0-255."""
    red_h_low_max: int = 10    # Kırmızı 1. aralık: 0..10
    red_h_high_min: int = 170  # Kırmızı 2. aralık: 170..179
    blue_h_min: int = 100      # Mavi aralık: 100..130
    blue_h_max: int = 130
    s_min: int = 80            # Doygunluğu bunun altındakiler beyaz/gri sayılır
    v_min: int = 50            # Parlaklığı bunun altındakiler siyah sayılır
    min_ratio: float = 0.30    # Kutunun en az bu oranı kırmızı/mavi olmalı


# --------------------------- Argümanlar --------------------------------------
def parse_args():
    p = argparse.ArgumentParser(description="YOLO tabanlı dost-düşman hedef ayrımı")
    p.add_argument("--source", default="0", help="Webcam indeksi (0, 1...) veya video yolu")
    p.add_argument("--model", default="yolo11n.pt", help="yolo11n.pt veya yolov8n.pt")
    p.add_argument("--cls", default="bottle", help="Tespit edilecek tek sınıf (ad veya ID)")
    p.add_argument("--conf", type=float, default=0.35, help="YOLO güven eşiği")
    p.add_argument("--imgsz", type=int, default=640, help="YOLO giriş boyutu")
    p.add_argument("--roi", type=float, default=0.6,
                   help="Renk analizi için kutunun merkezden alınan oranı (0.1-1.0)")
    p.add_argument("--min-ratio", type=float, default=0.30, help="Baskın renk için min. piksel oranı")
    p.add_argument("--s-min", type=int, default=80, help="HSV doygunluk alt eşiği")
    p.add_argument("--v-min", type=int, default=50, help="HSV parlaklık alt eşiği")
    p.add_argument("--history", type=int, default=8, help="Çoğunluk oyu için kare sayısı")
    p.add_argument("--save", default="", help="Çıktı video yolu (ör. kayit.mp4)")
    p.add_argument("--no-track", action="store_true", help="Takibi ve oylamayı kapat")
    p.add_argument("--no-wb", action="store_true", help="Gri-dünya renk dengesini kapat")
    p.add_argument("--no-norm", action="store_true", help="Parlaklık normalizasyonunu kapat")
    p.add_argument("--no-tune", action="store_true", help="Eşik ayar penceresini açma")
    p.add_argument("--debug", action="store_true",
                   help="Hata ayıklama: YOK dahil her tespiti ve renk oranlarını göster")
    p.add_argument("--no-show", action="store_true", help="Pencere açmadan çalış (sadece kayıt)")
    p.add_argument("--versions", action="store_true", help="Kurulu sürümleri yazdır ve çık")
    return p.parse_args()


# --------------------------- Kurulum yardımcıları ----------------------------
def _pkg_version(pkg_name, fallback="kurulu degil"):
    try:
        return metadata.version(pkg_name)
    except metadata.PackageNotFoundError:
        return fallback


def print_versions():
    """Dosya başındaki sürüm bloğuna doğrudan kopyalanabilecek ortam bilgisini yazar."""
    try:
        import torch
        torch_v = torch.__version__
    except ImportError:
        torch_v = "kurulu degil"

    lap_v = _pkg_version("lap")
    print("-" * 50)
    print(f"#    Python         : {platform.python_version()}")
    print(f"#    ultralytics    : {ultralytics.__version__}")
    print(f"#    opencv-python  : {cv2.__version__}")
    print(f"#    numpy          : {np.__version__}")
    print(f"#    torch          : {torch_v}")
    print(f"#    lap            : {lap_v}")
    print("-" * 50)


def resolve_class_id(model, cls):
    """Sınıf adını (ör. 'bottle') modeldeki ID'ye çevirir."""
    names = model.names  # {0: 'person', 1: 'bicycle', ...}
    cls = cls.strip().lower()
    if cls.isdigit() and int(cls) in names:
        return int(cls)
    for idx, name in names.items():
        if name.lower() == cls:
            return idx
    sys.exit(f"[HATA] '{cls}' sınıfı modelde yok. Örnekler: person, bottle, cup, sports ball")


def open_source(src):
    """Webcam veya video dosyasını açar. (kaynak, webcam_mi) döndürür."""
    if src.isdigit():
        idx = int(src)
        cap = cv2.VideoCapture(idx, cv2.CAP_DSHOW) if os.name == "nt" else cv2.VideoCapture(idx)
        if not cap.isOpened():
            cap = cv2.VideoCapture(idx)
        is_cam = True
    else:
        cap = cv2.VideoCapture(src)
        is_cam = False
    if not cap.isOpened():
        sys.exit(f"[HATA] Kaynak açılamadı: {src}")
    return cap, is_cam


def open_writer(path, fps, w, h):
    """VideoWriter açar; başarısız olursa programı çökertmeden None döndürür."""
    writer = cv2.VideoWriter(path, cv2.VideoWriter_fourcc(*"mp4v"), fps, (w, h))
    if not writer.isOpened():
        print(f"[UYARI] Video kaydı başlatılamadı: {path}")
        return None
    print(f"Kayıt başladı: {path} ({fps:.0f} FPS)")
    return writer


# --------------------------- Renk analizi ------------------------------------
def gray_world_gains(frame):
    """Işık dayanıklılığı (1) - Gri-dünya beyaz dengesi kazançlarını hesaplar."""
    means = np.array(cv2.mean(frame)[:3], np.float32)
    gains = means.mean() / np.maximum(means, 1.0)
    return np.clip(gains, *WB_GAIN_RANGE)


def apply_gains(bgr, gains):
    """Kanal kazançlarını uygular (gains=None ise görüntü aynen döner)."""
    if gains is None:
        return bgr
    return np.clip(bgr.astype(np.float32) * gains, 0, 255).astype(np.uint8)


def color_masks(bgr, th, normalize=True):
    """Görüntüdeki kırmızı ve mavi pikselleri ikili maske (0/1) olarak döndürür."""
    hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)
    h, s, v = cv2.split(hsv)

    # Işık dayanıklılığı (2-3): HSV dönüşümü + 90. yüzdelik parlaklık normalizasyonu
    v_n = v.astype(np.float32)
    if normalize:
        gain = np.clip(V_TARGET / max(float(np.percentile(v_n, 90)), 1.0), 1.0, MAX_GAIN)
        v_n *= gain

    colored = (s >= th.s_min) & (v_n >= th.v_min) & (v >= V_NOISE_FLOOR)
    red = colored & ((h <= th.red_h_low_max) | (h >= th.red_h_high_min))
    blue = colored & (h >= th.blue_h_min) & (h <= th.blue_h_max)

    # Morfolojik açma: tek tük gürültü piksellerini temizler.
    red = cv2.morphologyEx(red.astype(np.uint8), cv2.MORPH_OPEN, MORPH_KERNEL)
    blue = cv2.morphologyEx(blue.astype(np.uint8), cv2.MORPH_OPEN, MORPH_KERNEL)
    return red, blue


def classify_roi(roi_bgr, th, wb_gains=None, normalize=True):
    """Kutu içini DUSMAN / DOST / YOK olarak sınıflandırır. (etiket, kırmızı%, mavi%)"""
    if roi_bgr.size == 0:
        return YOK, 0.0, 0.0
    red, blue = color_masks(apply_gains(roi_bgr, wb_gains), th, normalize)
    total = red.shape[0] * red.shape[1]
    red_ratio = cv2.countNonZero(red) / total
    blue_ratio = cv2.countNonZero(blue) / total

    if red_ratio >= th.min_ratio and red_ratio > blue_ratio:
        return DUSMAN, red_ratio, blue_ratio
    if blue_ratio >= th.min_ratio and blue_ratio > red_ratio:
        return DOST, red_ratio, blue_ratio
    return YOK, red_ratio, blue_ratio


def inner_box(x1, y1, x2, y2, frac, w, h):
    """Kutunun merkezdeki 'frac' oranlık kısmını verir; boş çıkarsa tam kutuya döner."""
    cx, cy = (x1 + x2) / 2, (y1 + y2) / 2
    bw, bh = (x2 - x1) * frac / 2, (y2 - y1) * frac / 2
    ix1, iy1 = int(max(0, cx - bw)), int(max(0, cy - bh))
    ix2, iy2 = int(min(w, cx + bw)), int(min(h, cy + bh))
    if ix2 <= ix1 or iy2 <= iy1:
        return x1, y1, x2, y2
    return ix1, iy1, ix2, iy2


class LabelSmoother:
    """Her takip ID'si için son N kararın çoğunluk oyunu verir (etiket titremesini önler)."""

    def __init__(self, history=8, forget_after=30):
        self.history = max(1, history)
        self.forget_after = forget_after
        self.votes = {}
        self.last_seen = {}
        self.frame = 0

    def update(self, track_id, label):
        if track_id is None:
            return label
        d = self.votes.setdefault(track_id, deque(maxlen=self.history))
        d.append(label)
        self.last_seen[track_id] = self.frame
        return Counter(d).most_common(1)[0][0]

    def next_frame(self):
        self.frame += 1
        stale = [i for i, f in self.last_seen.items() if self.frame - f > self.forget_after]
        for i in stale:
            self.votes.pop(i, None)
            self.last_seen.pop(i, None)


# --------------------------- Eşik ayar penceresi -----------------------------
def create_trackbars(th):
    cv2.namedWindow(TUNE_WIN, cv2.WINDOW_AUTOSIZE)
    noop = lambda _: None
    cv2.createTrackbar("Kirmizi H <=", TUNE_WIN, th.red_h_low_max, 30, noop)
    cv2.createTrackbar("Kirmizi H >=", TUNE_WIN, th.red_h_high_min, 179, noop)
    cv2.createTrackbar("Mavi H min", TUNE_WIN, th.blue_h_min, 179, noop)
    cv2.createTrackbar("Mavi H max", TUNE_WIN, th.blue_h_max, 179, noop)
    cv2.createTrackbar("S min", TUNE_WIN, th.s_min, 255, noop)
    cv2.createTrackbar("V min", TUNE_WIN, th.v_min, 255, noop)
    cv2.createTrackbar("Min oran %", TUNE_WIN, int(th.min_ratio * 100), 100, noop)


def read_trackbars(th):
    """Kaydırıcı değerlerini güvenli biçimde okur; pencere kapandıysa False döner."""
    try:
        r_low = cv2.getTrackbarPos("Kirmizi H <=", TUNE_WIN)
        r_high = cv2.getTrackbarPos("Kirmizi H >=", TUNE_WIN)
        b_min = cv2.getTrackbarPos("Mavi H min", TUNE_WIN)
        b_max = cv2.getTrackbarPos("Mavi H max", TUNE_WIN)
        s_min = cv2.getTrackbarPos("S min", TUNE_WIN)
        v_min = cv2.getTrackbarPos("V min", TUNE_WIN)
        min_r = cv2.getTrackbarPos("Min oran %", TUNE_WIN)
    except cv2.error:
        return False

    if min(r_low, r_high, b_min, b_max, s_min, v_min, min_r) < 0:
        return False

    th.red_h_low_max = r_low
    th.red_h_high_min = r_high
    th.blue_h_min = min(b_min, b_max)
    th.blue_h_max = max(b_min, b_max)
    th.s_min = s_min
    th.v_min = v_min
    th.min_ratio = max(1, min_r) / 100.0
    return True


def mask_preview(frame, rois, th, wb_gains, normalize, cls_name, width=360):
    """Yalnızca YOLO'nun bulduğu kutuların iç bölgesindeki (ROI) renk maskesini gösterir."""
    preview = (frame * 0.25).astype(np.uint8)
    for ix1, iy1, ix2, iy2 in rois:
        roi = frame[iy1:iy2, ix1:ix2]
        if roi.size == 0:
            continue
        red, blue = color_masks(apply_gains(roi, wb_gains), th, normalize)
        sub = preview[iy1:iy2, ix1:ix2]
        sub[red > 0] = RED_BGR
        sub[blue > 0] = BLUE_BGR
        cv2.rectangle(preview, (ix1, iy1), (ix2, iy2), WHITE, 2)
    scale = width / frame.shape[1]
    preview = cv2.resize(preview, (width, max(1, int(frame.shape[0] * scale))),
                         interpolation=cv2.INTER_AREA)
    caption = f"Sadece YOLO kutulari: {cls_name}" if rois else f"'{cls_name}' bulunamadi"
    cv2.putText(preview, caption, (6, 18), cv2.FONT_HERSHEY_SIMPLEX, 0.5, WHITE, 1, cv2.LINE_AA)
    return preview


# --------------------------- Çizim -------------------------------------------
def put_label(img, text, org, bg_color, scale=0.55, thickness=1):
    """Arka planı dolu, kare sınırından taşmayan okunaklı yazı çizer."""
    (tw, th_), base = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, scale, thickness)
    x, y = int(org[0]), int(org[1])
    y = max(y, th_ + 4)
    x = max(0, min(x, img.shape[1] - tw - 4))
    cv2.rectangle(img, (x, y - th_ - 4), (x + tw + 4, y + base), bg_color, -1)
    cv2.putText(img, text, (x + 2, y - 2), cv2.FONT_HERSHEY_SIMPLEX, scale, WHITE,
                thickness, cv2.LINE_AA)


def draw_target(img, box, label, conf, track_id):
    """Dost/düşman hedef için kutu, etiket, merkez noktası, (x, y) ve conf çizer."""
    x1, y1, x2, y2 = box
    color = LABEL_COLOR[label]
    cv2.rectangle(img, (x1, y1), (x2, y2), color, 2)

    tag = f"{label} | conf {conf:.2f}" + (f" | #{track_id}" if track_id is not None else "")
    put_label(img, tag, (x1, y1 - 2), color)

    cx, cy = (x1 + x2) // 2, (y1 + y2) // 2
    cv2.circle(img, (cx, cy), 6, color, -1)
    cv2.circle(img, (cx, cy), 6, WHITE, 1)
    put_label(img, f"({cx}, {cy})", (cx + 10, cy + 5), color, scale=0.5)


def draw_debug(img, box, roi, label, conf, red_r, blue_r, min_ratio):
    """Debug modunda YOK dahil her tespiti ve ölçülen kırmızı/mavi oranlarını gösterir."""
    x1, y1, x2, y2 = box
    if label == YOK:
        cv2.rectangle(img, (x1, y1), (x2, y2), GRAY, 1)
    cv2.rectangle(img, roi[:2], roi[2:], WHITE, 1)
    text = f"{label} K%{red_r * 100:.0f} M%{blue_r * 100:.0f} esik%{min_ratio * 100:.0f} conf {conf:.2f}"
    put_label(img, text, (x1 + 2, y2 - 6), GRAY if label == YOK else LABEL_COLOR[label], scale=0.45)


def draw_hud(img, fps, cls_name, n_dost, n_dusman, debug=False, recording=False):
    status = ("  [DEBUG]" if debug else "") + ("  [KAYIT]" if recording else "")
    lines = [
        f"FPS: {fps:.1f}{status}",
        f"Sinif: {cls_name}",
        f"DOST: {n_dost}   DUSMAN: {n_dusman}",
        "q cikis | s foto | r kayit | d debug",
    ]
    overlay = img.copy()
    cv2.rectangle(overlay, (5, 5), (345, 20 + 22 * len(lines)), BLACK, -1)
    cv2.addWeighted(overlay, 0.55, img, 0.45, 0, img)
    for i, text in enumerate(lines):
        color = RED_BGR if (i == 0 and recording) else WHITE
        cv2.putText(img, text, (14, 28 + 22 * i), cv2.FONT_HERSHEY_SIMPLEX, 0.52, color, 1,
                    cv2.LINE_AA)


# --------------------------- Ana döngü ---------------------------------------
def detect(model, frame, cls_id, args, use_track):
    """YOLO çıkarımı. classes=[cls_id] ile yalnızca seçilen tek sınıf döndürülür."""
    kw = dict(classes=[cls_id], conf=args.conf, imgsz=args.imgsz, verbose=False)
    if use_track:
        return model.track(frame, persist=True, tracker="bytetrack.yaml", **kw)[0]
    return model.predict(frame, **kw)[0]


def main():
    args = parse_args()
    print_versions()
    if args.versions:
        return

    model = YOLO(args.model)
    cls_id = resolve_class_id(model, args.cls)
    cls_name = model.names[cls_id]
    print(f"Model: {args.model} | Sınıf: {cls_name} (ID {cls_id})")

    cap, is_cam = open_source(args.source)
    src_fps = cap.get(cv2.CAP_PROP_FPS) or 0

    th = ColorThresholds(s_min=args.s_min, v_min=args.v_min, min_ratio=args.min_ratio)
    normalize = not args.no_norm
    smoother = LabelSmoother(history=args.history)
    roi_frac = min(1.0, max(0.1, args.roi))
    use_track = not args.no_track
    debug = args.debug
    show = not args.no_show
    tune = show and not args.no_tune
    auto_save = bool(args.save)

    if show:
        cv2.namedWindow(MAIN_WIN, cv2.WINDOW_AUTOSIZE)
    if tune:
        create_trackbars(th)

    writer = None
    fps, prev_t, frame_idx = 0.0, time.perf_counter(), 0

    while True:
        ok, frame = cap.read()
        if not ok:
            print("Akış bitti veya kare okunamadı.")
            break
        H, W = frame.shape[:2]

        if tune:
            if frame_idx > 0 and cv2.getWindowProperty(TUNE_WIN, cv2.WND_PROP_VISIBLE) < 1:
                tune = False
            elif not read_trackbars(th):
                tune = False
            else:
                raw = frame.copy()

        # 1) YOLO tespiti (takip başlatılamazsa takipsiz devam eder)
        try:
            result = detect(model, frame, cls_id, args, use_track)
        except Exception as e:
            if not use_track:
                raise
            print(f"[UYARI] Takip başlatılamadı ({e}). Takipsiz devam ediliyor.")
            use_track = False
            result = detect(model, frame, cls_id, args, use_track)

        boxes = result.boxes
        xyxy = boxes.xyxy.cpu().numpy().astype(int) if len(boxes) else []
        confs = boxes.conf.cpu().numpy() if len(boxes) else []
        ids = boxes.id.int().cpu().tolist() if (len(boxes) and boxes.id is not None) else [None] * len(xyxy)

        # 2-5) Her kutu için renk analizi ve çizim
        wb_gains = None if args.no_wb else gray_world_gains(frame)
        n_dost = n_dusman = 0
        rois = []
        for (x1, y1, x2, y2), conf, tid in zip(xyxy, confs, ids):
            x1, y1 = max(0, x1), max(0, y1)
            x2, y2 = min(W - 1, x2), min(H - 1, y2)
            ix1, iy1, ix2, iy2 = inner_box(x1, y1, x2, y2, roi_frac, W, H)
            rois.append((ix1, iy1, ix2, iy2))

            raw_label, red_r, blue_r = classify_roi(frame[iy1:iy2, ix1:ix2], th, wb_gains, normalize)
            label = smoother.update(tid, raw_label)
            if debug:
                draw_debug(frame, (x1, y1, x2, y2), (ix1, iy1, ix2, iy2), label, float(conf),
                           red_r, blue_r, th.min_ratio)

            if label == YOK:
                continue
            draw_target(frame, (x1, y1, x2, y2), label, float(conf), tid)
            if label == DOST:
                n_dost += 1
            else:
                n_dusman += 1
        smoother.next_frame()

        # FPS hesaplama (üstel hareketli ortalama)
        now = time.perf_counter()
        inst = 1.0 / max(now - prev_t, 1e-6)
        fps = inst if fps == 0 else 0.9 * fps + 0.1 * inst
        prev_t = now

        # --save verildiyse kaydı otomatik başlat (webcam'de 10 kare FPS ısınması)
        if auto_save and writer is None and (not is_cam or frame_idx >= 10):
            out_fps = src_fps if (not is_cam and src_fps > 0) else max(5.0, round(fps))
            writer = open_writer(args.save, out_fps, W, H)
            if writer is None:
                auto_save = False

        draw_hud(frame, fps, cls_name, n_dost, n_dusman, debug, recording=(writer is not None))

        if writer is not None:
            writer.write(frame)

        if show:
            cv2.imshow(MAIN_WIN, frame)
            if tune:
                cv2.imshow(TUNE_WIN, mask_preview(raw, rois, th, wb_gains, normalize, cls_name))
                if frame_idx == 0:
                    cv2.moveWindow(MAIN_WIN, 0, 0)
                    cv2.moveWindow(TUNE_WIN, W + 10, 0)

            key = cv2.waitKey(1) & 0xFF
            if key in (ord("q"), 27):
                break
            if key == ord("d"):
                debug = not debug
            if key == ord("s"):
                name = time.strftime("ekran_%Y%m%d_%H%M%S.png")
                cv2.imwrite(name, frame)
                print(f"Ekran görüntüsü kaydedildi: {name}")
            if key == ord("r"):
                if writer is None:
                    rec_name = args.save or time.strftime("kayit_%Y%m%d_%H%M%S.mp4")
                    out_fps = src_fps if (not is_cam and src_fps > 0) else max(5.0, round(fps or 20.0))
                    writer = open_writer(rec_name, out_fps, W, H)
                else:
                    writer.release()
                    writer = None
                    auto_save = False
                    print("Video kaydı durduruldu.")

            if cv2.getWindowProperty(MAIN_WIN, cv2.WND_PROP_VISIBLE) < 1:
                break
        elif frame_idx % 50 == 0:
            print(f"Kare {frame_idx} | FPS {fps:.1f} | DOST {n_dost} | DUSMAN {n_dusman}")
        frame_idx += 1

    cap.release()
    if writer is not None:
        writer.release()
    cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
