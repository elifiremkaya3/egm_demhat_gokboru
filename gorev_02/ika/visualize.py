"""Harita, rota ve simülasyon görselleri (Madde 02 ve 03).

Not: Etkileşimsiz kullanımda ``main.py`` matplotlib arka ucunu ``Agg`` olarak
seçer; bu modül arka uç seçmez.
"""

from __future__ import annotations

from pathlib import Path
from typing import Iterable, Optional, Sequence

import matplotlib.pyplot as plt
from matplotlib import animation
from matplotlib.axes import Axes
from matplotlib.colors import ListedColormap
from matplotlib.lines import Line2D
from matplotlib.patches import Circle, Patch, Rectangle

from .astar import SearchResult
from .grid_map import Cell, GridMap
from .simulator import Frame, SimulationResult
from .telemetry import STATUS_TR, Status

# Renk paleti
C_FREE = "#f7f7f5"
C_EXPLORED = "#dbe8f5"
C_OBST = "#2f3640"
C_DYN = "#e67e22"
C_DYN_UNSEEN = "#f5cba7"
C_PATH = "#1f6fd1"
C_OLD = "#9aa5b1"
C_TRAVELED = "#0b3d91"
C_START = "#27ae60"
C_GOAL = "#c0392b"
C_SENSOR = "#f1c40f"

STATUS_COLOR = {
    Status.IDLE: "#7f8c8d",
    Status.MOVING: "#27ae60",
    Status.OBSTACLE_STOP: "#c0392b",
    Status.REPLANNING: "#e67e22",
    Status.GOAL_REACHED: "#1f6fd1",
    Status.NO_PATH: "#8e44ad",
    Status.AVOIDING: "#e67e22",
    Status.FAULT: "#c0392b",
}


def _base(ax: Axes, grid: GridMap, explored: Iterable[Cell] = ()) -> None:
    """Izgara, statik engeller ve (isteğe bağlı) A*'ın incelediği hücreler."""
    layer = [[0] * grid.width for _ in range(grid.height)]
    for x, y in explored:
        layer[y][x] = 1
    for x, y in grid.obstacles:
        layer[y][x] = 2
    ax.imshow(
        layer,
        cmap=ListedColormap([C_FREE, C_EXPLORED, C_OBST]),
        vmin=0,
        vmax=2,
        origin="upper",
        extent=(-0.5, grid.width - 0.5, grid.height - 0.5, -0.5),
        interpolation="nearest",
        zorder=0,
    )
    ax.set_xticks(range(grid.width))
    ax.set_yticks(range(grid.height))
    ax.set_xticks([i - 0.5 for i in range(grid.width + 1)], minor=True)
    ax.set_yticks([i - 0.5 for i in range(grid.height + 1)], minor=True)
    ax.grid(which="minor", color="#c8ccd0", linewidth=0.5)
    ax.tick_params(which="both", length=0, labelsize=7)
    ax.set_xlabel("x (sütun) →  doğu", fontsize=8)
    ax.set_ylabel("y (satır) →  güney", fontsize=8)
    ax.set_xlim(-0.5, grid.width - 0.5)
    ax.set_ylim(grid.height - 0.5, -0.5)
    ax.set_aspect("equal")


def _cells(ax: Axes, cells: Iterable[Cell], color: str, hatch: Optional[str] = None, z: int = 2) -> None:
    for x, y in cells:
        ax.add_patch(
            Rectangle(
                (x - 0.5, y - 0.5), 1, 1,
                facecolor=color, edgecolor="#a04000" if hatch else "none",
                hatch=hatch, linewidth=0.6, zorder=z,
            )
        )


def _path(ax: Axes, path: Sequence[Cell], color: str, lw: float = 2.4, ls: str = "-", z: int = 3, label: str = "") -> None:
    if len(path) < 2:
        return
    xs, ys = zip(*path)
    ax.plot(xs, ys, color=color, linewidth=lw, linestyle=ls, zorder=z, solid_capstyle="round", label=label)


def _endpoints(ax: Axes, start: Cell, goal: Cell) -> None:
    ax.scatter(*start, s=170, c=C_START, edgecolors="white", linewidths=1.5, zorder=6)
    ax.text(*start, "S", color="white", ha="center", va="center", fontsize=8, fontweight="bold", zorder=7)
    ax.scatter(*goal, s=230, marker="*", c=C_GOAL, edgecolors="white", linewidths=1.0, zorder=6)


def _vehicle(ax: Axes, pos: Cell, heading: float, status: Status) -> None:
    # Üçgen işaretçi varsayılan olarak yukarı (kuzey) bakar; matplotlib saat yönünün
    # tersine döndürdüğü için açı -heading verilir.
    ax.plot(
        pos[0], pos[1], marker=(3, 0, -heading), markersize=13,
        color=STATUS_COLOR[status], markeredgecolor="white", markeredgewidth=1.2, zorder=8,
    )


def plot_route(grid: GridMap, start: Cell, goal: Cell, result: SearchResult, out: Path, diagonal: bool = False) -> Path:
    """Şekil 1: harita + A* rotası + A*'ın incelediği hücreler."""
    fig, ax = plt.subplots(figsize=(7.2, 7.6), dpi=150)
    _base(ax, grid, result.explored)
    if result.path:
        _path(ax, result.path, C_PATH)
    _endpoints(ax, start, goal)
    mode = "8 komşuluk / oktil" if diagonal else "4 komşuluk / Manhattan"
    if result.found:
        title = (
            f"A* en kısa rota — {grid.width}×{grid.height} harita ({mode})\n"
            f"Rota uzunluğu: {round(result.cost, 2):g} hücre · açılan düğüm: {result.expanded} · dönüş: {result.turns}"
        )
    else:
        title = f"A* — hedefe rota bulunamadı ({mode}) · açılan düğüm: {result.expanded}"
    ax.set_title(title, fontsize=10)
    handles = [
        Patch(facecolor=C_OBST, label="Engel"),
        Patch(facecolor=C_EXPLORED, edgecolor="#c8ccd0", label="A*'ın incelediği hücre"),
        Line2D([], [], color=C_PATH, lw=2.4, label="En kısa rota"),
        Line2D([], [], marker="o", color="w", markerfacecolor=C_START, markersize=10, label="Başlangıç (S)"),
        Line2D([], [], marker="*", color="w", markerfacecolor=C_GOAL, markersize=13, label="Hedef (G)"),
    ]
    ax.legend(handles=handles, loc="upper center", bbox_to_anchor=(0.5, -0.07), ncol=3, fontsize=8, frameon=False)
    fig.tight_layout()
    fig.savefig(out, bbox_inches="tight", pad_inches=0.15)
    plt.close(fig)
    return out


BANNERS = {
    Status.OBSTACLE_STOP: ("ENGEL ALGILANDI — ARAÇ DURDU", "#c0392b"),
    Status.REPLANNING: ("ROTA YENİDEN HESAPLANIYOR", "#d35400"),
    Status.NO_PATH: ("ROTA YOK — ARAÇ GÜVENLİ BEKLİYOR", "#8e44ad"),
    Status.GOAL_REACHED: ("HEDEFE ULAŞILDI", "#1f6fd1"),
    Status.FAULT: ("ARIZA — ARAÇ DURDU", "#c0392b"),
}


def draw_state(
    ax: Axes,
    grid: GridMap,
    start: Cell,
    goal: Cell,
    sensor_range: float,
    f: Frame,
    pending: Iterable[Cell] = (),
) -> None:
    """Bir simülasyon karesini çizer (GIF, canlı pencere ve raporda ortak)."""
    ax.clear()
    _base(ax, grid)
    _cells(ax, set(f.unseen_dynamic) | set(pending), C_DYN_UNSEEN, hatch="////")
    _cells(ax, f.known_dynamic, C_DYN)
    x, y = f.position
    ax.add_patch(Circle((x, y), sensor_range, facecolor=C_SENSOR, alpha=0.13,
                        edgecolor=C_SENSOR, linewidth=1.0, zorder=1))
    if f.previous_path:
        _path(ax, f.previous_path, C_OLD, lw=2.2, ls="--", z=3)
    _path(ax, f.planned_path, C_PATH, lw=2.0, ls="--", z=4)
    _path(ax, f.traveled, C_TRAVELED, lw=3.0, z=5)
    for c in f.blocking:
        ax.scatter(*c, s=320, marker="x", c="#c0392b", linewidths=3.5, zorder=9)
    _endpoints(ax, start, goal)
    _vehicle(ax, f.position, f.heading_deg, f.status)
    ax.set_title(
        f"Adım {f.step} · t = {f.time_s:.1f} s · {STATUS_TR[f.status]}",
        fontsize=11, color=STATUS_COLOR[f.status], fontweight="bold",
    )
    banner = BANNERS.get(f.status)
    if banner:
        text, color = banner
        # Bandı aracın olmadığı yarıya koy ki aracı örtmesin
        yb = 0.06 if y < grid.height / 2 else 0.94
        ax.text(0.5, yb, text, transform=ax.transAxes, ha="center", va="center",
                fontsize=14, fontweight="bold", color="white", zorder=20,
                bbox=dict(boxstyle="round,pad=0.45", fc=color, ec="white", lw=1.5, alpha=0.93))


def _draw_frame(ax: Axes, sim: SimulationResult, f: Frame) -> None:
    draw_state(ax, sim.grid, sim.start, sim.goal, sim.config.sensor_range, f)


def _info_text(f: Frame) -> str:
    return (
        f"Konum ({f.position[0]}, {f.position[1]})   Yön {f.heading_deg:.0f}°   "
        f"Hız {f.speed_mps:.2f} m/s   Batarya %{f.battery_pct:.1f}   Durum kodu {int(f.status)}"
    )


def _legend_sim(fig: plt.Figure) -> None:
    handles = [
        Patch(facecolor=C_OBST, label="Statik engel"),
        Patch(facecolor=C_DYN, label="Algılanan dinamik engel"),
        Patch(facecolor=C_DYN_UNSEEN, edgecolor="#a04000", hatch="////", label="Henüz algılanmadı"),
        Patch(facecolor=C_SENSOR, alpha=0.35, label="Sensör menzili (görüş hattı)"),
        Line2D([], [], color=C_TRAVELED, lw=3, label="Gidilen yol"),
        Line2D([], [], color=C_PATH, lw=2, ls="--", label="Planlanan rota"),
        Line2D([], [], color=C_OLD, lw=2, ls="--", label="Kesilen eski rota"),
        Line2D([], [], marker="x", color="#c0392b", lw=0, markersize=9, markeredgewidth=3, label="Rotayı kesen engel"),
    ]
    fig.legend(handles=handles, loc="lower center", ncol=4, fontsize=7.5, frameon=False,
               bbox_to_anchor=(0.5, 0.0), columnspacing=0.9, handlelength=1.6)


def plot_replan(sim: SimulationResult, index: int, out: Path) -> Path:
    """Yeniden planlama anı: eski rota (gri, kesik) ve yeni rota (mavi)."""
    rec = sim.replans[index]
    f = next(fr for fr in sim.frames if fr.step == rec.step)
    fig, ax = plt.subplots(figsize=(7.2, 7.8), dpi=150)
    _base(ax, sim.grid)
    _cells(ax, f.unseen_dynamic, C_DYN_UNSEEN, hatch="////")
    _cells(ax, f.known_dynamic, C_DYN)
    _path(ax, rec.old_path, C_OLD, lw=2.2, ls="--", z=3)
    if rec.new_path:
        _path(ax, rec.new_path, C_PATH, lw=2.6, z=4)
    _path(ax, f.traveled, C_TRAVELED, lw=3.0, z=4)
    for c in rec.blocking:
        ax.scatter(*c, s=260, marker="x", c="#c0392b", linewidths=3, zorder=9)
    _endpoints(ax, sim.start, sim.goal)
    _vehicle(ax, f.position, f.heading_deg, Status.REPLANNING)
    old_len, new_len = len(rec.old_path) - 1, (len(rec.new_path) - 1 if rec.new_path else None)
    ax.set_title(
        f"Yeniden planlama #{index + 1} — adım {rec.step}, araç ({rec.position[0]}, {rec.position[1]})\n"
        f"Eski kalan rota {old_len} adım (kesildi) → yeni rota "
        + (f"{new_len} adım · {rec.expanded} düğüm" if new_len is not None else "YOK"),
        fontsize=10,
    )
    handles = [
        Line2D([], [], color=C_OLD, lw=2.2, ls="--", label="Eski rota (kesildi)"),
        Line2D([], [], color=C_PATH, lw=2.6, label="Yeni A* rotası"),
        Line2D([], [], color=C_TRAVELED, lw=3, label="Gidilen yol"),
        Line2D([], [], marker="x", color="#c0392b", lw=0, markersize=10, markeredgewidth=3, label="Rotayı kesen engel"),
        Patch(facecolor=C_DYN, label="Algılanan dinamik engel"),
        Patch(facecolor=C_OBST, label="Statik engel"),
    ]
    ax.legend(handles=handles, loc="upper center", bbox_to_anchor=(0.5, -0.07), ncol=3, fontsize=8, frameon=False)
    fig.tight_layout()
    fig.savefig(out, bbox_inches="tight", pad_inches=0.15)
    plt.close(fig)
    return out


def plot_summary(sim: SimulationResult, out: Path) -> Path:
    """Simülasyon sonu: gidilen yol, ilk rota, tüm dinamik engeller, durma noktaları."""
    last = sim.frames[-1]
    fig, ax = plt.subplots(figsize=(7.2, 7.8), dpi=150)
    _base(ax, sim.grid)
    _cells(ax, last.unseen_dynamic, C_DYN_UNSEEN, hatch="////")
    _cells(ax, last.known_dynamic, C_DYN)
    if sim.initial.path:
        _path(ax, sim.initial.path, C_OLD, lw=2.0, ls="--", z=3)
    _path(ax, last.traveled, C_TRAVELED, lw=3.0, z=4)
    for i, rec in enumerate(sim.replans, start=1):
        ax.scatter(*rec.position, s=240, marker="o", facecolors="none", edgecolors="#c0392b", linewidths=2.2, zorder=9)
        ax.annotate(
            f"Yeniden plan #{i}\n(adım {rec.step})", rec.position, xytext=(10, -14), textcoords="offset points",
            fontsize=7.5, color="#c0392b", fontweight="bold", zorder=10,
            bbox=dict(boxstyle="round,pad=0.2", fc="white", ec="#c0392b", lw=0.8, alpha=0.9),
        )
    _endpoints(ax, sim.start, sim.goal)
    _vehicle(ax, last.position, last.heading_deg, last.status)
    planned = sim.initial.cost
    ax.set_title(
        f"Simülasyon sonucu: {STATUS_TR[last.status]} — {last.step} adım, {round(sim.distance_m, 2):g} m\n"
        f"İlk plan {round(planned, 2):g} m · yeniden planlama: {len(sim.replans)} · son batarya %{last.battery_pct:.1f}",
        fontsize=10,
    )
    handles = [
        Line2D([], [], color=C_OLD, lw=2, ls="--", label="İlk A* rotası"),
        Line2D([], [], color=C_TRAVELED, lw=3, label="Gidilen yol"),
        Line2D([], [], marker="o", color="#c0392b", lw=0, markerfacecolor="none", markersize=11, markeredgewidth=2, label="Durup yeniden planladığı yer"),
        Patch(facecolor=C_DYN, label="Dinamik engel"),
        Patch(facecolor=C_OBST, label="Statik engel"),
    ]
    ax.legend(handles=handles, loc="upper center", bbox_to_anchor=(0.5, -0.07), ncol=3, fontsize=8, frameon=False)
    fig.tight_layout()
    fig.savefig(out, bbox_inches="tight", pad_inches=0.15)
    plt.close(fig)
    return out


HOLD_STATUSES = (Status.OBSTACLE_STOP, Status.REPLANNING)


def _animation(sim: SimulationResult, fig_dpi: int = 90, hold_last: int = 0, footer: Optional[str] = None,
               hold_stop: int = 3):
    fig = plt.figure(figsize=(7.0, 8.0), dpi=fig_dpi)
    ax = fig.add_axes((0.08, 0.16, 0.86, 0.76))
    if footer:
        fig.text(0.5, 0.975, footer, ha="center", va="top", fontsize=8.5, color="#666")
    info = fig.text(0.5, 0.105, "", ha="center", fontsize=8.5, family="monospace")
    msg = fig.text(0.5, 0.08, "", ha="center", fontsize=8, color="#444", wrap=True)
    _legend_sim(fig)

    def update(i: int):
        f = sim.frames[i]
        _draw_frame(ax, sim, f)
        info.set_text(_info_text(f))
        text = f.message if len(f.message) <= 110 else f.message[:107] + "..."
        msg.set_text(text)
        return []

    order = []
    for i, f in enumerate(sim.frames):  # durma ve yeniden planlama kareleri daha uzun görünsün
        order += [i] * (1 + (hold_stop if f.status in HOLD_STATUSES else 0))
    order += [len(sim.frames) - 1] * hold_last
    anim = animation.FuncAnimation(fig, update, frames=order, interval=450, blit=False, repeat=False)
    return fig, anim


def save_gif(sim: SimulationResult, out: Path, fps: int = 3) -> Path:
    fig, anim = _animation(sim, hold_last=2 * fps)  # son kare ~2 s ekranda kalsın
    anim.save(out, writer=animation.PillowWriter(fps=fps))
    plt.close(fig)
    return out


def show_live(sim: SimulationResult, footer: Optional[str] = None) -> None:
    """Etkileşimli pencerede adım adım oynatır."""
    fig, anim = _animation(sim, fig_dpi=100, footer=footer)
    try:
        fig.canvas.manager.set_window_title("İKA Simülasyonu — Görev 2")
    except AttributeError:
        pass
    fig._ika_anim = anim  # animasyon nesnesi çöp toplayıcıya gitmesin
    plt.show()
