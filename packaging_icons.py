"""Shapes of the green honeycomb icon, on a 48 x 48 canvas."""
import math

RADIUS, GAP = 8.1, 8.6  # hexagon size and spacing on a 48 x 48 canvas
ARROW = [(21.7, 18.5), (26.3, 18.5), (26.3, 24), (29.8, 24), (24, 30.2), (18.2, 24), (21.7, 24)]


def hexagon(cx, cy):
    return [(cx + RADIUS * math.cos(math.radians(a)), cy + RADIUS * math.sin(math.radians(a)))
            for a in range(-90, 270, 60)]


def cells():
    """Six cells around a darker middle one."""
    step = GAP * math.sqrt(3)
    ring = [(24 + step * math.cos(math.radians(a)), 24 + step * math.sin(math.radians(a)))
            for a in range(0, 360, 60)]
    greens = ["#22C55E", "#16A34A"] * 3
    return [(hexagon(x, y), color) for (x, y), color in zip(ring, greens)] + [(hexagon(24, 24), "#166534")]


def shapes():
    return cells() + [(ARROW, "#FFFFFF")]
