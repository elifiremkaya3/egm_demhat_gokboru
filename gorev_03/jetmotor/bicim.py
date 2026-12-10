"""Sayıların Türkçe yazımı (binlik ayırıcı boşluk, ondalık ayırıcı virgül)."""

from __future__ import annotations

import math


def sayi(deger: float | None, basamak: int = 1) -> str:
    """148523.4 -> '148 523,4'. Değer yoksa veya sonlu değilse '—'."""
    if deger is None or not math.isfinite(deger):
        return "—"
    return f"{deger:,.{basamak}f}".replace(",", " ").replace(".", ",")
