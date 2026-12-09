"""Görev 2 — İKA rota planlama ve engelden kaçınma: komut satırı arayüzü.

Varsayılan kullanım
-------------------
    python main.py

Önce harita düzenleyici açılır. Başlangıcı, hedefi, statik ve dinamik engelleri
fareyle düzenleyip BAŞLAT'a basınca simülasyon canlı pencerede adım adım çalışır.
Araç yoldayken haritaya tıklayarak yeni engel eklenebilir; araç engeli görünce durur
ve rotayı yeniden hesaplar. Simülasyon penceresi kapanınca çıktılar outputs/ klasörüne
yazılır ve düzenleyiciye dönülür; programdan çıkmak için düzenleyici penceresini kapatın.

Diğer örnekler
--------------
    python main.py --map maps/harita_20x20.json      # düzenleyici JSON haritayla açılır
    python main.py --gif                             # düzenleyici modunda GIF de üret
    python main.py --no-editor                       # düzenleyicisiz, doğrudan çalıştır (GIF dahil)
    python main.py --no-editor --live                # düzenleyicisiz + canlı pencere
    python main.py --no-editor --start 0,19 --goal 19,0 --events ""
"""

from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path
from typing import Optional

import matplotlib

ROOT = Path(__file__).resolve().parent
NON_INTERACTIVE_BACKENDS = {"agg", "pdf", "ps", "svg", "pgf", "cairo", "template"}


def parse_cell(text: str):
    try:
        x, y = (int(v) for v in text.split(","))
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"hücre 'x,y' biçiminde olmalı: {text!r}") from exc
    return x, y


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="İKA A* rota planlama ve dinamik engelden kaçınma simülasyonu")
    p.add_argument("--map", default=str(ROOT / "maps" / "harita_20x20.csv"), help="Harita dosyası (.csv veya .json)")
    p.add_argument("--events", default=str(ROOT / "maps" / "dinamik_engeller.json"),
                   help="Dinamik engel olayları (.json); boş bırakılırsa dinamik engel yok")
    p.add_argument("--start", type=parse_cell, help="Başlangıç 'x,y' (haritadaki S'yi geçersiz kılar)")
    p.add_argument("--goal", type=parse_cell, help="Hedef 'x,y' (haritadaki G'yi geçersiz kılar)")
    p.add_argument("--diagonal", action="store_true", help="8 komşuluk (çapraz hareket) kullan")
    p.add_argument("--sensor-range", type=float, default=3.0,
                   help="Sensör menzili, hücre; görüş hattıyla birlikte (varsayılan 3)")
    p.add_argument("--step-time", type=float, default=1.0, help="Bir adımın süresi, s (varsayılan 1.0)")
    p.add_argument("--out", default=str(ROOT / "outputs"), help="Çıktı klasörü")
    p.add_argument("--no-editor", action="store_true",
                   help="Harita düzenleyiciyi açmadan doğrudan çalıştır (eski davranış)")
    p.add_argument("--gif", action="store_true", help="Düzenleyici modunda GIF animasyonu da üret")
    p.add_argument("--live", action="store_true",
                   help="--no-editor modunda canlı pencere aç (tıklayarak yeni engel eklenebilir)")
    p.add_argument("--no-gif", action="store_true", help="--no-editor modunda GIF üretme (daha hızlı)")
    p.add_argument("--quiet", action="store_true", help="Adım adım konsol kaydını gösterme")
    return p


def plan_first(grid, start, goal, events, config, out: Path):
    """Senaryo özetini yazar, ilk A* rotasını hesaplayıp çizer (Madde 02)."""
    from ika.astar import astar
    from ika import visualize as viz

    out.mkdir(parents=True, exist_ok=True)
    print(f"\nHarita: {grid.width}x{grid.height}, {len(grid.obstacles)} engel "
          f"(%{100 * grid.obstacle_ratio:.1f}), hücre {grid.cell_size_m:g} m")
    print(f"Başlangıç {start} -> Hedef {goal} | {'8' if config.diagonal else '4'} komşuluk | "
          f"sensör menzili {config.sensor_range:g} hücre (görüş hattı) | "
          f"{sum(len(e.cells) for e in events)} dinamik engel")
    first = astar(grid, start, goal, config.diagonal)
    f1 = viz.plot_route(grid, start, goal, first, out / "1_ilk_rota.png", config.diagonal)
    if first.found:
        print(f"A*: rota {round(first.cost, 2):g} hücre, {len(first.path) - 1} adım, {first.turns} dönüş, "
              f"{first.expanded} düğüm açıldı -> {f1.name}")
    else:
        print(f"A*: hedefe rota yok ({first.expanded} düğüm açıldı) -> {f1.name}")
    return first


def save_outputs(sim, out: Path, gif: bool) -> None:
    """Simülasyon görsellerini ve telemetri kayıtlarını yazar (Madde 03-04)."""
    from ika.telemetry import PACKET_SIZE, STATUS_TR, TelemetryPacket
    from ika import visualize as viz

    for old in out.glob("2_yeniden_planlama_*.png"):  # önceki çalıştırmadan kalanlar
        old.unlink()
    for i in range(len(sim.replans)):
        viz.plot_replan(sim, i, out / f"2_yeniden_planlama_{i + 1}.png")
    viz.plot_summary(sim, out / "3_simulasyon_sonucu.png")
    if gif:
        print("GIF hazırlanıyor (yaklaşık 15 s)...")
        viz.save_gif(sim, out / "simulasyon.gif")

    with open(out / "telemetri_log.csv", "w", newline="", encoding="utf-8") as fh:
        rows = [p.to_row() for p in sim.packets]
        writer = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)
    stream = b"".join(p.encode() for p in sim.packets)
    (out / "telemetri_paketleri.bin").write_bytes(stream)
    decoded = [TelemetryPacket.decode(stream[i:i + PACKET_SIZE]) for i in range(0, len(stream), PACKET_SIZE)]
    assert len(decoded) == len(sim.packets) and all(
        d.seq == p.seq and d.status == p.status for d, p in zip(decoded, sim.packets)
    ), "telemetri tur testi başarısız"

    last = sim.frames[-1]
    first_cost = sim.initial.cost if sim.initial is not None else float("inf")
    print("\n--- Özet ---")
    print(f"Sonuç: {STATUS_TR[last.status]} | {last.step} adım, {last.time_s:g} s | "
          f"gidilen yol {round(sim.distance_m, 2):g} m (ilk plan {round(first_cost, 2):g}) | "
          f"yeniden planlama {len(sim.replans)} | batarya %{last.battery_pct:.1f}")
    print(f"Telemetri: {len(sim.packets)} paket x {PACKET_SIZE} bayt = {len(stream)} bayt, CRC doğrulandı")
    print(f"Çıktılar: {out.resolve()}")


def run_batch(grid, start, goal, events, config, out: Path, quiet: bool, gif: bool):
    """Simülasyonu baştan sona hesaplar ve çıktıları yazar (pencere açmadan)."""
    from ika.simulator import Simulator, format_frame

    plan_first(grid, start, goal, events, config, out)
    print("\n--- Adım adım simülasyon ---")
    sim = Simulator(grid, start, goal, events, config).run()
    if not quiet:
        for f in sim.frames:
            print(format_frame(f))
    save_outputs(sim, out, gif)
    return sim


def run_live(grid, start, goal, events, config, out: Path, quiet: bool, gif: bool, footer: str):
    """Canlı pencerede adım adım çalıştırır; kullanıcı tıklayarak yeni engel ekleyebilir."""
    from ika.live import END_STATUSES, LiveSimulation
    from ika.simulator import Simulator

    plan_first(grid, start, goal, events, config, out)
    print("\n--- Canlı simülasyon (haritaya tıklayarak yeni engel ekleyebilirsiniz) ---")
    sim = LiveSimulation(Simulator(grid, start, goal, events, config), quiet=quiet, footer=footer).run()
    if sim.final_status not in END_STATUSES:
        print("Pencere simülasyon bitmeden kapatıldı; o ana kadarki adımlar kaydediliyor.")
    save_outputs(sim, out, gif)
    return sim


def main(argv: Optional[list] = None) -> int:
    args = build_parser().parse_args(argv)
    use_editor = not args.no_editor
    if args.no_editor and not args.live:
        matplotlib.use("Agg")

    # matplotlib arka ucu seçildikten sonra içe aktar
    from ika.grid_map import MapFormatError, load_map
    from ika.simulator import SimConfig, load_events
    from ika.telemetry import Status

    out = Path(args.out)

    # ---- Madde 01: harita ve senaryo girdileri
    try:
        grid = load_map(args.map)
        start = args.start or grid.start
        goal = args.goal or grid.goal
        if start is None or goal is None:
            raise MapFormatError("Başlangıç/hedef haritada (S/G) ya da --start/--goal ile verilmeli.")
        for name, c in (("Başlangıç", start), ("Hedef", goal)):
            if not grid.in_bounds(c):
                raise MapFormatError(f"{name} harita dışında: {c}")
            if c in grid.obstacles:
                raise MapFormatError(f"{name} bir engelin üzerinde: {c}")
        events = load_events(args.events, grid) if args.events else []
        config = SimConfig(step_time_s=args.step_time, sensor_range=args.sensor_range, diagonal=args.diagonal)
    except (MapFormatError, ValueError, OSError) as exc:
        print(f"HATA: {exc}", file=sys.stderr)
        return 2

    # ---- Düzenleyicisiz mod (eski davranış)
    if not use_editor:
        if args.live:
            sim = run_live(grid, start, goal, events, config, out, args.quiet, gif=not args.no_gif,
                           footer="Tıkla: yeni engel · Boşluk: duraklat · Kapat: bitir")
        else:
            sim = run_batch(grid, start, goal, events, config, out, args.quiet, gif=not args.no_gif)
        return 0 if sim.final_status == Status.GOAL_REACHED else 1

    # ---- Düzenleyici modu: düzenle -> BAŞLAT -> simülasyon -> düzenleyiciye dön
    backend = matplotlib.get_backend().lower()
    if backend in NON_INTERACTIVE_BACKENDS or "inline" in backend:
        print(f"HATA: grafik pencere açılamıyor (matplotlib arka ucu: {backend}). "
              "Düzenleyicisiz çalıştırmak için: python main.py --no-editor", file=sys.stderr)
        return 2

    from ika.editor import EditorState, MapEditor

    state = EditorState(grid, start, goal, events, diagonal=args.diagonal)
    runs = 0
    while True:
        print("\nHarita düzenleyici açıldı. Düzenleyip BAŞLAT'a basın; çıkmak için pencereyi kapatın.")
        if not MapEditor(state, save_dir=ROOT / "maps").run():
            break
        runs += 1
        run_live(state.grid(), state.start, state.goal, state.events(), config, out, args.quiet,
                 gif=args.gif,
                 footer="Tıkla: yeni engel · Boşluk: duraklat · Kapat: düzenleyiciye dön")
    print(f"\nProgram kapandı ({runs} simülasyon çalıştırıldı).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
