"""Recursive shadowcasting field of view."""

_MULT = [
    [1, 0, 0, -1, -1, 0, 0, 1],
    [0, 1, -1, 0, 0, -1, 1, 0],
    [0, 1, 1, 0, 0, -1, -1, 0],
    [1, 0, 0, 1, -1, 0, 0, -1],
]


def compute_fov(ox, oy, radius, transparent, width, height):
    """Return the set of (x, y) visible from (ox, oy) within radius.

    transparent(x, y) -> bool. Walls are visible but block sight.
    """
    visible = {(ox, oy)}
    r2 = radius * radius

    def cast(row, start, end, xx, xy, yx, yy):
        if start < end:
            return
        new_start = 0.0
        for j in range(row, radius + 1):
            dx, dy = -j - 1, -j
            blocked = False
            while dx <= 0:
                dx += 1
                X, Y = ox + dx * xx + dy * xy, oy + dx * yx + dy * yy
                l_slope = (dx - 0.5) / (dy + 0.5)
                r_slope = (dx + 0.5) / (dy - 0.5)
                if start < r_slope:
                    continue
                if end > l_slope:
                    break
                if not (0 <= X < width and 0 <= Y < height):
                    continue
                if dx * dx + dy * dy <= r2:
                    visible.add((X, Y))
                if blocked:
                    if not transparent(X, Y):
                        new_start = r_slope
                        continue
                    blocked = False
                    start = new_start
                else:
                    if not transparent(X, Y) and j < radius:
                        blocked = True
                        cast(j + 1, start, l_slope, xx, xy, yx, yy)
                        new_start = r_slope
            if blocked:
                break

    for o in range(8):
        cast(1, 1.0, 0.0, _MULT[0][o], _MULT[1][o], _MULT[2][o], _MULT[3][o])
    return visible


def line(x0, y0, x1, y1):
    """Bresenham line from (x0,y0) to (x1,y1), excluding the start."""
    pts = []
    dx, dy = abs(x1 - x0), -abs(y1 - y0)
    sx = 1 if x0 < x1 else -1
    sy = 1 if y0 < y1 else -1
    err = dx + dy
    x, y = x0, y0
    while (x, y) != (x1, y1):
        e2 = 2 * err
        if e2 >= dy:
            err += dy
            x += sx
        if e2 <= dx:
            err += dx
            y += sy
        pts.append((x, y))
    return pts
