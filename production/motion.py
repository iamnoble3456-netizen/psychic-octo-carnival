"""Motion kit shared by every niche: springs, easing, stagger, Ken Burns. Pure functions of time, no state.

The rules (from motion-design practice; see skills/frame-review.md for checking them on real frames):
- Things enter with ease-OUT (fast start, soft landing) or a spring that overshoots a little and settles. Linear motion looks robotic.
- Never grow from nothing: start at ~0.55 (a punchy pop) or ~0.85 (a calm entrance) and fade in over the first ~0.1 s, so there
  is no hard frame where a full-colour object appears from a dot.
- Entrances last 0.25-0.45 s. Things that arrive together are staggered by 60-90 ms, so the eye reads them in order.
- Exits are faster than entrances (ease-in, ~0.2 s).
- Pictures that stay on screen keep moving slowly (Ken Burns: a 4-10 % push and a small pan), so the frame never freezes.
"""
import math


def clamp01(x: float) -> float:
    return min(max(x, 0.0), 1.0)


def ease_out(x: float, p: float = 3.0) -> float:
    """Fast start, soft landing (cubic by default)."""
    return 1 - (1 - clamp01(x)) ** p


def ease_in(x: float, p: float = 3.0) -> float:
    return clamp01(x) ** p


def ease_in_out(x: float) -> float:
    x = clamp01(x)
    return 4 * x ** 3 if x < 0.5 else 1 - (-2 * x + 2) ** 3 / 2


def spring(t: float, freq: float = 2.6, damping: float = 0.55) -> float:
    """Damped spring from 0 to 1 at time t (s): overshoots (about 12 % with the defaults) and settles. freq in Hz, damping 0..1."""
    if t <= 0:
        return 0.0
    w = 2 * math.pi * freq
    if damping >= 1:
        return 1 - math.exp(-w * t) * (1 + w * t)
    wd = w * math.sqrt(1 - damping ** 2)
    return 1 - math.exp(-damping * w * t) * (math.cos(wd * t) + damping * w / wd * math.sin(wd * t))


def stagger(i: int, step: float = 0.075) -> float:
    """Delay of the i-th of several things that arrive together."""
    return max(0, i) * step


def enter(age: float, start: float = 0.55, fade: float = 0.1, freq: float = 2.6, damping: float = 0.55) -> tuple[float, float]:
    """(scale, alpha) of an entrance `age` seconds after it began: a spring from `start` to 1 with a quick fade-in."""
    if age < 0:
        return start, 0.0
    return start + (1 - start) * spring(age, freq, damping), clamp01(age / fade) if fade > 0 else 1.0


def exit_(age: float, dur: float = 0.2, end: float = 0.85) -> tuple[float, float]:
    """(scale, alpha) of an exit `age` seconds after it began: ease-in shrink to `end` and fade out."""
    k = ease_in(age / dur, 2.0)
    return 1 - (1 - end) * k, 1 - k


def ken_burns(t: float, dur: float, z0: float = 1.0, z1: float = 1.08, pan: tuple[float, float] = (0.0, 0.0)) -> tuple[float, float, float]:
    """(zoom, dx, dy) for a still picture shown for `dur` s: a slow eased push from z0 to z1 and a pan of `pan` (share of the size)."""
    k = ease_in_out(t / dur) if dur > 0 else 1.0
    return z0 + (z1 - z0) * k, pan[0] * k, pan[1] * k
