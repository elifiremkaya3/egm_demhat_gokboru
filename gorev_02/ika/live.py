"""Canlı simülasyon penceresi: araç adım adım ilerlerken haritaya tıklayıp engel eklenir.

Şartname (Madde 03): "Rota sırasında yeni bir engel çıkarsa aracı durdurup rotayı
yeniden hesaplayın." Bu pencerede yeni engeli kullanıcı, araç yoldayken koyar:

* Haritaya sol tık  -> o hücrede bir sonraki adımda engel belirir.
* Araç engeli sensörüyle görünce (menzil + görüş hattı) durur; kırmızı
  "ENGEL ALGILANDI — ARAÇ DURDU" bandı çıkar, rotayı kesen engel X ile işaretlenir.
* Bir sonraki adımda A* aracın bulunduğu hücreden yeniden çalışır; eski rota gri,
  yeni rota mavi çizilir.
* Durma ve yeniden planlama kareleri ekranda daha uzun kalır.

Simülasyon önceden hesaplanmaz: her adım zamanlayıcı ile o an üretilir.
"""

from __future__ import annotations

from typing import Callable, List, Optional, Set

import matplotlib.pyplot as plt
from matplotlib.widgets import Button

from .grid_map import Cell
from .simulator import Frame, SimulationResult, Simulator, format_frame
from .telemetry import Status
from .visualize import HOLD_STATUSES, _info_text, _legend_sim, draw_state

END_STATUSES = (Status.GOAL_REACHED, Status.NO_PATH, Status.FAULT)


class LiveSimulation:
    """Adım adım canlı simülasyon. ``run()`` pencere kapanınca sonucu döndürür."""

    def __init__(
        self,
        simulator: Simulator,
        step_ms: int = 500,
        hold_ms: int = 1800,
        quiet: bool = False,
        footer: str = "",
        on_frame: Optional[Callable[[Frame], None]] = None,
    ) -> None:
        self.sim = simulator
        self.step_ms = step_ms
        self.hold_ms = hold_ms
        self.quiet = quiet
        self.footer = footer
        self.on_frame = on_frame
        self.frames: List[Frame] = []
        self.pending: Set[Cell] = set()  # tıklanmış, bir sonraki adımda belirecek hücreler
        self.paused = False
        self.finished = False
        self.message = "Haritaya tıkla: araç yoldayken yeni engel ekle."
        self._gen = simulator.steps()
        self.fig = None
        self.timer = None

    # ------------------------------------------------------------ kurulum
    def build(self):
        self.fig = plt.figure(figsize=(7.4, 8.6), dpi=100)
        try:
            self.fig.canvas.manager.set_window_title("İKA Canlı Simülasyon — Görev 2")
        except AttributeError:
            pass
        self.ax = self.fig.add_axes((0.08, 0.20, 0.86, 0.72))
        if self.footer:
            self.fig.text(0.5, 0.985, self.footer, ha="center", va="top", fontsize=8.5, color="#666")
        self._info = self.fig.text(0.5, 0.135, "", ha="center", fontsize=8.5, family="monospace")
        self._msg = self.fig.text(0.5, 0.108, "", ha="center", fontsize=8.5, color="#1f6fd1")
        _legend_sim(self.fig)

        ax_btn = self.fig.add_axes((0.80, 0.935, 0.16, 0.04))
        self.btn_pause = Button(ax_btn, "Duraklat")
        self.btn_pause.label.set_fontsize(9)
        self.btn_pause.on_clicked(self._toggle_pause)

        self.fig.canvas.mpl_connect("button_press_event", self._on_click)
        self.fig.canvas.mpl_connect("key_press_event", self._on_key)
        self._advance()  # ilk kare (BEKLEMEDE, ilk rota)
        self.timer = self.fig.canvas.new_timer(interval=self.step_ms)
        self.timer.add_callback(self._tick)
        return self.fig

    def run(self) -> SimulationResult:
        self.build()
        self.timer.start()
        plt.show()
        if self.timer is not None:
            self.timer.stop()
        return self.result()

    def result(self) -> SimulationResult:
        return self.sim.result(self.frames)

    # ------------------------------------------------------------ adım
    def _advance(self) -> Optional[Frame]:
        if self.finished:
            return None
        f = next(self._gen, None)
        if f is None:
            self.finished = True
            return None
        self.frames.append(f)
        self.pending -= set(f.known_dynamic) | set(f.unseen_dynamic)
        if not self.quiet:
            print(format_frame(f))
        if self.on_frame:
            self.on_frame(f)
        if f.status in END_STATUSES:
            self.finished = True
            self.message = "Simülasyon bitti. Pencereyi kapatınca çıktılar kaydedilir."
        elif f.status == Status.OBSTACLE_STOP:
            self.message = "Araç durdu: rotayı kesen engel X ile işaretli."
        elif f.status == Status.REPLANNING:
            self.message = "Gri: kesilen eski rota · Mavi: A* ile bulunan yeni rota."
        self.redraw()
        return f

    def _tick(self) -> None:
        if self.paused or self.finished:
            return
        f = self._advance()
        if self.timer is not None:
            if self.finished:
                self.timer.stop()
            else:
                hold = f is not None and f.status in HOLD_STATUSES
                self.timer.interval = self.hold_ms if hold else self.step_ms

    def redraw(self) -> None:
        f = self.frames[-1]
        draw_state(self.ax, self.sim.static, self.sim.start, self.sim.goal,
                   self.sim.cfg.sensor_range, f, self.pending)
        self._info.set_text(_info_text(f))
        state = "DURAKLATILDI · " if self.paused and not self.finished else ""
        self._msg.set_text(state + self.message)
        self.fig.canvas.draw_idle()

    # ------------------------------------------------------------ olaylar
    def _on_click(self, event) -> None:
        if event.inaxes is not self.ax or event.xdata is None or event.button != 1:
            return
        c = (int(round(event.xdata)), int(round(event.ydata)))
        if self.finished:
            self.message = "Simülasyon bitti; engel eklenemez."
        elif not self.sim.static.in_bounds(c):
            return
        elif c == self.frames[-1].position:
            self.message = "Aracın bulunduğu hücreye engel konamaz."
        elif c in self.sim.static.obstacles or c in self.frames[-1].known_dynamic \
                or c in self.frames[-1].unseen_dynamic or c in self.pending:
            self.message = f"{c} zaten engel."
        else:
            step = self.sim.inject_obstacle([c])
            self.pending.add(c)
            self.message = f"Yeni engel {c}: adım {step}'te belirecek."
            if not self.quiet:
                print(f"[Kullanıcı] Yeni engel eklendi: {c} (adım {step})")
        self.redraw()

    def _on_key(self, event) -> None:
        if event.key == " ":
            self._toggle_pause(event)

    def _toggle_pause(self, event) -> None:
        if self.finished:
            return
        self.paused = not self.paused
        self.btn_pause.label.set_text("▶ Devam" if self.paused else "Duraklat")
        self.redraw()
