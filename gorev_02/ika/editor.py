"""Etkileşimli harita düzenleyici: simülasyon BAŞLAT düğmesine basılınca çalışır.

Kullanıcı simülasyondan önce fareyle şunları değiştirir:

* statik engeller (tıkla veya sürükleyerek duvar çiz / sil),
* başlangıç hücresi (S, aracın ilk konumu),
* hedef hücresi (G),
* dinamik engeller (simülasyonun belirli bir adımında beliren engeller).

Her değişiklikten sonra A* yeniden çalışır ve en kısa rota haritada canlı
olarak gösterilir. Rota sabit değildir; her düzenlemede baştan hesaplanır.

Modül iki katmandan oluşur:

* ``EditorState``: arayüzden bağımsız model. Tüm kurallar burada; birim testleriyle
  doğrulanır.
* ``MapEditor``: matplotlib penceresi (harita, mod seçimi, düğmeler).
"""

from __future__ import annotations

import json
import random
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

import matplotlib as mpl
import matplotlib.pyplot as plt
from matplotlib.backend_bases import MouseButton
from matplotlib.colors import ListedColormap
from matplotlib.lines import Line2D
from matplotlib.patches import Patch, Rectangle
from matplotlib.widgets import Button, RadioButtons, TextBox

from .astar import SearchResult, astar
from .grid_map import Cell, GridMap, save_csv, save_json
from .simulator import ObstacleEvent
from .visualize import C_DYN, C_FREE, C_GOAL, C_OBST, C_PATH, C_START

MODE_OBSTACLE = "obstacle"
MODE_START = "start"
MODE_GOAL = "goal"
MODE_DYNAMIC = "dynamic"

MODE_LABELS: Tuple[Tuple[str, str], ...] = (
    (MODE_OBSTACLE, "Engel çiz / sil"),
    (MODE_START, "Başlangıç (S) taşı"),
    (MODE_GOAL, "Hedef (G) taşı"),
    (MODE_DYNAMIC, "Dinamik engel ekle / sil"),
)

MODE_HELP = {
    MODE_OBSTACLE: "Engel modu: hücreye tıkla ya da sürükleyerek duvar çiz. Engelin üstüne tıklamak siler.",
    MODE_START: "Başlangıç modu: aracın başlayacağı hücreye tıkla.",
    MODE_GOAL: "Hedef modu: hedef hücreye tıkla.",
    MODE_DYNAMIC: "Dinamik engel modu: tıkla. Engel, kutudaki adımda belirir. Tekrar tıklamak siler.",
}


# ====================================================================== model
class EditorState:
    """Düzenleyicinin arayüzden bağımsız modeli."""

    def __init__(
        self,
        grid: GridMap,
        start: Cell,
        goal: Cell,
        events: Sequence[ObstacleEvent] = (),
        diagonal: bool = False,
    ) -> None:
        self.width = grid.width
        self.height = grid.height
        self.cell_size_m = grid.cell_size_m
        self.diagonal = diagonal
        self._initial = (set(grid.obstacles), start, goal, self._events_to_dict(events))
        self.message = ""
        self.reset()
        self.message = "Haritayı düzenle, sonra BAŞLAT'a bas."

    # ------------------------------------------------------------ yardımcılar
    @staticmethod
    def _events_to_dict(events: Sequence[ObstacleEvent]) -> Dict[Cell, int]:
        cells: Dict[Cell, int] = {}
        for ev in sorted(events, key=lambda e: e.step):
            for c in ev.cells:
                cells.setdefault(c, ev.step)
        return cells

    def in_bounds(self, c: Cell) -> bool:
        return 0 <= c[0] < self.width and 0 <= c[1] < self.height

    # ------------------------------------------------------------ işlemler
    def reset(self) -> None:
        """Dosyadan yüklenen ilk duruma döner."""
        obstacles, start, goal, dynamic = self._initial
        self.obstacles = set(obstacles)
        self.start = start
        self.goal = goal
        self.dynamic: Dict[Cell, int] = dict(dynamic)
        self.message = "Harita ilk hâline döndü."

    def clear(self) -> None:
        """Tüm statik ve dinamik engelleri kaldırır (başlangıç ve hedef kalır)."""
        self.obstacles.clear()
        self.dynamic.clear()
        self.message = "Bütün engeller kaldırıldı."

    def set_obstacle(self, c: Cell, value: bool) -> bool:
        """Hücreye engel koyar (value=True) veya kaldırır. Değişiklik olduysa True."""
        if not self.in_bounds(c):
            return False
        if c in (self.start, self.goal):
            self.message = "Başlangıç veya hedef hücresine engel konamaz."
            return False
        if value:
            if c in self.obstacles:
                return False
            self.obstacles.add(c)
            self.dynamic.pop(c, None)
            self.message = f"Engel eklendi: {c}"
        else:
            if c not in self.obstacles:
                return False
            self.obstacles.discard(c)
            self.message = f"Engel silindi: {c}"
        return True

    def set_start(self, c: Cell) -> bool:
        if not self.in_bounds(c):
            return False
        if c == self.goal:
            self.message = "Başlangıç ve hedef aynı hücre olamaz."
            return False
        self.obstacles.discard(c)
        self.dynamic.pop(c, None)
        self.start = c
        self.message = f"Başlangıç taşındı: {c}"
        return True

    def set_goal(self, c: Cell) -> bool:
        if not self.in_bounds(c):
            return False
        if c == self.start:
            self.message = "Başlangıç ve hedef aynı hücre olamaz."
            return False
        self.obstacles.discard(c)
        self.dynamic.pop(c, None)
        self.goal = c
        self.message = f"Hedef taşındı: {c}"
        return True

    def toggle_dynamic(self, c: Cell, step: int) -> bool:
        """Dinamik engel ekler; hücrede zaten varsa siler."""
        if not self.in_bounds(c):
            return False
        if c in self.dynamic:
            del self.dynamic[c]
            self.message = f"Dinamik engel silindi: {c}"
            return True
        if c in (self.start, self.goal):
            self.message = "Başlangıç veya hedef hücresine dinamik engel konamaz."
            return False
        if c in self.obstacles:
            self.message = "Bu hücre zaten statik engel."
            return False
        if step < 1:
            self.message = "Adım 1 veya daha büyük bir tam sayı olmalı."
            return False
        self.dynamic[c] = step
        self.message = f"Dinamik engel eklendi: {c}, adım {step}'te belirecek."
        return True

    def randomize(self, rng: random.Random, density: float = 0.25, tries: int = 200) -> bool:
        """Rastgele statik engeller üretir; başlangıçtan hedefe yol kalmasını garanti eder."""
        free = [
            (x, y)
            for x in range(self.width)
            for y in range(self.height)
            if (x, y) not in (self.start, self.goal)
        ]
        for _ in range(tries):
            obstacles = {c for c in free if rng.random() < density}
            grid = GridMap(self.width, self.height, obstacles, self.start, self.goal, self.cell_size_m)
            if astar(grid, self.start, self.goal, self.diagonal).found:
                self.obstacles = obstacles
                self.dynamic.clear()
                self.message = f"Rastgele harita: {len(obstacles)} engel. Dinamik engeller temizlendi."
                return True
        self.message = "Yolu olan rastgele harita üretilemedi; yoğunluğu azaltın."
        return False

    # ------------------------------------------------------------ çıktılar
    def grid(self) -> GridMap:
        return GridMap(self.width, self.height, set(self.obstacles), self.start, self.goal, self.cell_size_m)

    def events(self) -> List[ObstacleEvent]:
        by_step: Dict[int, List[Cell]] = {}
        for c, step in self.dynamic.items():
            by_step.setdefault(step, []).append(c)
        return [
            ObstacleEvent(step, tuple(sorted(cells, key=lambda c: (c[1], c[0]))), "düzenleyicide eklendi")
            for step, cells in sorted(by_step.items())
        ]

    def preview(self) -> SearchResult:
        """Statik engellere göre en kısa rota (dinamik engeller başta bilinmez)."""
        return astar(self.grid(), self.start, self.goal, self.diagonal)

    def save(self, directory: Path, name: str = "harita_kullanici") -> Tuple[Path, Path, Path]:
        """Haritayı CSV + JSON, dinamik engelleri JSON olarak kaydeder."""
        directory = Path(directory)
        directory.mkdir(parents=True, exist_ok=True)
        grid = self.grid()
        csv_path = directory / f"{name}.csv"
        json_path = directory / f"{name}.json"
        events_path = directory / f"dinamik_engeller_{name.replace('harita_', '')}.json"
        save_csv(grid, csv_path, header="Harita düzenleyicide oluşturuldu. 0: serbest, 1: engel, S: başlangıç, G: hedef")
        save_json(grid, json_path, description="Harita düzenleyicide oluşturuldu")
        payload = {
            "description": "Harita düzenleyicide eklenen dinamik engeller",
            "events": [
                {"step": ev.step, "cells": [list(c) for c in ev.cells], "note": ev.note}
                for ev in self.events()
            ],
        }
        events_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        self.message = f"Kaydedildi: {csv_path.name}, {json_path.name}, {events_path.name}"
        return csv_path, json_path, events_path


# ====================================================================== arayüz
class MapEditor:
    """Harita düzenleme penceresi. ``run()`` BAŞLAT'a basıldıysa True döner."""

    def __init__(self, state: EditorState, save_dir: Optional[Path] = None, default_step: int = 10) -> None:
        self.state = state
        self.save_dir = Path(save_dir) if save_dir else Path("maps")
        self.default_step = default_step
        self.mode = MODE_OBSTACLE
        self.started = False
        self._paint: Optional[bool] = None
        self._last_cell: Optional[Cell] = None
        self._dyn_artists: list = []
        self.fig = None

    # ------------------------------------------------------------ kurulum
    def build(self):
        # Araç çubuğu kapalı: yakınlaştırma/kaydırma modları tıklamaları yutmasın.
        # Harf kısayolları kapalı: 'l', 'k', 'g' gibi tuşlar eksenleri değiştirmesin.
        for key in ("keymap.yscale", "keymap.xscale", "keymap.grid", "keymap.grid_minor",
                    "keymap.pan", "keymap.zoom", "keymap.save", "keymap.home",
                    "keymap.back", "keymap.forward"):
            mpl.rcParams[key] = []
        with mpl.rc_context({"toolbar": "None"}):
            self.fig = plt.figure(figsize=(12.5, 8.2))
        try:
            self.fig.canvas.manager.set_window_title("İKA Harita Düzenleyici — Görev 2")
        except AttributeError:
            pass

        st = self.state
        self.ax = self.fig.add_axes((0.045, 0.085, 0.58, 0.84))
        self._img = self.ax.imshow(
            [[0] * st.width for _ in range(st.height)],
            cmap=ListedColormap([C_FREE, C_OBST]), vmin=0, vmax=1, origin="upper",
            extent=(-0.5, st.width - 0.5, st.height - 0.5, -0.5), interpolation="nearest", zorder=0,
        )
        self.ax.set_xticks(range(st.width))
        self.ax.set_yticks(range(st.height))
        self.ax.set_xticks([i - 0.5 for i in range(st.width + 1)], minor=True)
        self.ax.set_yticks([i - 0.5 for i in range(st.height + 1)], minor=True)
        self.ax.grid(which="minor", color="#c8ccd0", linewidth=0.5)
        self.ax.tick_params(which="both", length=0, labelsize=7)
        self.ax.set_xlabel("x (sütun) →  doğu", fontsize=8)
        self.ax.set_ylabel("y (satır) →  güney", fontsize=8)
        self.ax.set_xlim(-0.5, st.width - 0.5)
        self.ax.set_ylim(st.height - 0.5, -0.5)
        self.ax.set_aspect("equal")

        (self._path_line,) = self.ax.plot([], [], color=C_PATH, lw=2.4, ls="--", zorder=3)
        (self._start_mk,) = self.ax.plot([], [], "o", ms=14, color=C_START, mec="white", mew=1.5, zorder=6)
        self._start_txt = self.ax.text(0, 0, "S", color="white", ha="center", va="center",
                                       fontsize=8, fontweight="bold", zorder=7)
        (self._goal_mk,) = self.ax.plot([], [], "*", ms=19, color=C_GOAL, mec="white", mew=1.0, zorder=6)

        self.fig.text(
            0.045, 0.02,
            "Sol tık: seçili modu uygula  ·  Engel modunda sürükleyerek duvar çiz, sağ tıkla sürükleyerek sil"
            "  ·  Enter: BAŞLAT  ·  Pencereyi kapat: çıkış",
            fontsize=8.5, color="#555",
        )

        # --- sağ panel
        x0, w = 0.67, 0.30
        self.fig.text(x0, 0.935, "Düzenleme modu", fontsize=11, fontweight="bold")
        ax_radio = self.fig.add_axes((x0, 0.73, w, 0.19))
        ax_radio.set_frame_on(False)
        self.radio = RadioButtons(ax_radio, [label for _, label in MODE_LABELS], active=0)
        for t in self.radio.labels:
            t.set_fontsize(10.5)
        self.radio.on_clicked(self._on_mode)

        ax_step = self.fig.add_axes((x0 + 0.19, 0.675, 0.08, 0.042))
        self.step_box = TextBox(ax_step, "Dinamik engel adımı:  ", initial=str(self.default_step))
        self.step_box.label.set_fontsize(9.5)

        self._info = self.fig.text(x0, 0.635, "", fontsize=10, va="top", family="monospace")
        self.fig.legend(
            handles=[
                Patch(facecolor=C_OBST, label="Statik engel"),
                Line2D([], [], marker="o", color="w", markerfacecolor=C_START, markersize=10, label="Başlangıç (S)"),
                Patch(facecolor=C_DYN, alpha=0.55, edgecolor="#a04000", hatch="////",
                      label="Dinamik engel (sayı = adım)"),
                Line2D([], [], marker="*", color="w", markerfacecolor=C_GOAL, markersize=13, label="Hedef (G)"),
                Line2D([], [], color=C_PATH, lw=2.2, ls="--", label="A* en kısa rota"),
            ],
            loc="upper left", bbox_to_anchor=(x0 - 0.005, 0.49), ncol=2, fontsize=8.5,
            frameon=False, handlelength=1.6, columnspacing=1.0,
        )
        self._msg = self.fig.text(x0, 0.395, "", fontsize=9.5, va="top", color="#1f6fd1", wrap=True)

        ax_start = self.fig.add_axes((x0, 0.235, w, 0.085))
        self.btn_start = Button(ax_start, "▶  BAŞLAT", color="#2e9e5b", hovercolor="#37b36a")
        self.btn_start.label.set_fontsize(15)
        self.btn_start.label.set_fontweight("bold")
        self.btn_start.label.set_color("white")
        self.btn_start.on_clicked(self._on_start)

        bw, gap = 0.145, 0.01
        self.btn_random = Button(self.fig.add_axes((x0, 0.14, bw, 0.065)), "Rastgele engel")
        self.btn_clear = Button(self.fig.add_axes((x0 + bw + gap, 0.14, bw, 0.065)), "Temizle")
        self.btn_reset = Button(self.fig.add_axes((x0, 0.06, bw, 0.065)), "Sıfırla")
        self.btn_save = Button(self.fig.add_axes((x0 + bw + gap, 0.06, bw, 0.065)), "Kaydet")
        for b in (self.btn_random, self.btn_clear, self.btn_reset, self.btn_save):
            b.label.set_fontsize(10)
        self.btn_random.on_clicked(self._on_random)
        self.btn_clear.on_clicked(self._on_clear)
        self.btn_reset.on_clicked(self._on_reset)
        self.btn_save.on_clicked(self._on_save)

        c = self.fig.canvas
        c.mpl_connect("button_press_event", self._on_press)
        c.mpl_connect("motion_notify_event", self._on_motion)
        c.mpl_connect("button_release_event", self._on_release)
        c.mpl_connect("key_press_event", self._on_key)

        self.redraw()
        return self.fig

    def run(self) -> bool:
        """Pencereyi açar ve kapanana kadar bekler. BAŞLAT'a basıldıysa True."""
        self.build()
        plt.show()
        return self.started

    # ------------------------------------------------------------ çizim
    def redraw(self) -> None:
        st = self.state
        layer = [[0] * st.width for _ in range(st.height)]
        for x, y in st.obstacles:
            layer[y][x] = 1
        self._img.set_data(layer)

        for a in self._dyn_artists:
            a.remove()
        self._dyn_artists = []
        for (x, y), step in sorted(st.dynamic.items()):
            r = Rectangle((x - 0.5, y - 0.5), 1, 1, facecolor=C_DYN, alpha=0.55,
                          edgecolor="#a04000", hatch="////", linewidth=0.8, zorder=2)
            self.ax.add_patch(r)
            t = self.ax.text(x, y, str(step), ha="center", va="center", fontsize=7.5,
                             fontweight="bold", color="#5a2400", zorder=4)
            self._dyn_artists += [r, t]

        self._start_mk.set_data([st.start[0]], [st.start[1]])
        self._start_txt.set_position(st.start)
        self._goal_mk.set_data([st.goal[0]], [st.goal[1]])

        res = st.preview()
        if res.found:
            xs, ys = zip(*res.path)
            self._path_line.set_data(xs, ys)
            self.ax.set_title(
                f"Harita düzenleyici — {st.width}×{st.height}  ·  A* önizleme: {len(res.path) - 1} adım",
                fontsize=11, color="#222",
            )
        else:
            self._path_line.set_data([], [])
            self.ax.set_title("Harita düzenleyici — HEDEFE ROTA YOK: engelleri düzenleyin",
                              fontsize=11, color="#c0392b", fontweight="bold")

        route = f"{len(res.path) - 1} adım" if res.found else "YOK"
        self._info.set_text(
            f"Başlangıç (S) : {st.start}\n"
            f"Hedef (G)     : {st.goal}\n"
            f"Statik engel  : {len(st.obstacles)}\n"
            f"Dinamik engel : {len(st.dynamic)}\n"
            f"En kısa rota  : {route}\n"
            f"Komşuluk      : {'8 (çapraz)' if st.diagonal else '4'}"
        )
        self._msg.set_text(self._wrap(st.message))
        self.fig.canvas.draw_idle()

    @staticmethod
    def _wrap(text: str, width: int = 46) -> str:
        words, lines, line = text.split(), [], ""
        for w in words:
            if len(line) + len(w) + 1 > width:
                lines.append(line)
                line = w
            else:
                line = f"{line} {w}".strip()
        if line:
            lines.append(line)
        return "\n".join(lines)

    # ------------------------------------------------------------ olaylar
    def _cell(self, event) -> Optional[Cell]:
        if event.inaxes is not self.ax or event.xdata is None or event.ydata is None:
            return None
        c = (int(round(event.xdata)), int(round(event.ydata)))
        return c if self.state.in_bounds(c) else None

    def _current_step(self) -> Optional[int]:
        try:
            step = int(self.step_box.text.strip())
        except ValueError:
            step = 0
        if step < 1:
            self.state.message = "Dinamik engel adımı 1 veya daha büyük bir tam sayı olmalı."
            return None
        return step

    def _on_press(self, event) -> None:
        c = self._cell(event)
        if c is None:
            return
        st = self.state
        if self.mode == MODE_OBSTACLE:
            if event.button == MouseButton.LEFT:
                self._paint = c not in st.obstacles
            elif event.button == MouseButton.RIGHT:
                self._paint = False
            else:
                return
            self._last_cell = c
            st.set_obstacle(c, self._paint)
        elif event.button == MouseButton.LEFT:
            if self.mode == MODE_START:
                st.set_start(c)
            elif self.mode == MODE_GOAL:
                st.set_goal(c)
            elif self.mode == MODE_DYNAMIC:
                step = self._current_step()
                if step is not None:
                    st.toggle_dynamic(c, step)
        self.redraw()

    def _on_motion(self, event) -> None:
        if self._paint is None:
            return
        c = self._cell(event)
        if c is None or c == self._last_cell:
            return
        self._last_cell = c
        if self.state.set_obstacle(c, self._paint):
            self.redraw()

    def _on_release(self, event) -> None:
        self._paint = None
        self._last_cell = None

    def _on_key(self, event) -> None:
        if getattr(self.step_box, "capturekeystrokes", False):
            return  # kullanıcı adım kutusuna yazıyor
        if event.key == "enter":
            self._on_start(event)

    def _on_mode(self, label: str) -> None:
        self.mode = next(m for m, lbl in MODE_LABELS if lbl == label)
        self.state.message = MODE_HELP[self.mode]
        self.redraw()

    def _on_start(self, event) -> None:
        if not self.state.preview().found:
            self.state.message = "Başlatılamaz: hedefe rota yok. Engelleri düzenleyin."
            self.redraw()
            return
        self.started = True
        plt.close(self.fig)

    def _on_random(self, event) -> None:
        self.state.randomize(random.Random())
        self.redraw()

    def _on_clear(self, event) -> None:
        self.state.clear()
        self.redraw()

    def _on_reset(self, event) -> None:
        self.state.reset()
        self.redraw()

    def _on_save(self, event) -> None:
        paths = self.state.save(self.save_dir)
        print("Kaydedildi:", ", ".join(str(p) for p in paths))
        self.redraw()
