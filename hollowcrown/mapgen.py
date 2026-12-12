"""Level representation and procedural / authored map generation."""
from .entities import Item, Monster

# glyph: (walkable, transparent, move_cost, name)
TILE_INFO = {
    "#": (False, False, 1, "granite wall"),
    ".": (True, True, 1, "floor"),
    "+": (False, False, 1, "closed door"),
    "'": (True, True, 1, "open door"),
    "<": (True, True, 1, "up staircase"),
    ">": (True, True, 1, "down staircase"),
    "~": (True, True, 2, "black water"),
    ",": (True, True, 1, "cursed ground"),
    ";": (True, True, 1, "fungal growth"),
    "=": (True, True, 1, "rotten bridge"),
    "%": (True, True, 1, "rune of suppression"),
    "`": (True, True, 1, "warped stone"),
    ":": (True, True, 2, "rubble"),
    "&": (True, True, 1, "remains"),
    "T": (False, False, 1, "dead tree"),
    "0": (True, True, 1, "grave"),
    "o": (True, True, 1, "open grave"),
    "w": (False, True, 1, "village well"),
    "s": (False, True, 1, "statue"),
    " ": (False, False, 1, "darkness"),
}
for _n in "1234567":
    TILE_INFO[_n] = (True, True, 1, "shop entrance")

WIDTH = 96
HEIGHT = 36


class Level:
    def __init__(self, width, height, depth):
        self.width = width
        self.height = height
        self.depth = depth
        self.tiles = [["#"] * width for _ in range(height)]
        self.lit = [[False] * width for _ in range(height)]
        self.seen = [[False] * width for _ in range(height)]
        self.monsters = []
        self.items = {}       # "x,y" -> [Item]
        self.traps = {}       # "x,y" -> {"type": str, "found": bool}
        self.features = {}    # "x,y" -> dict (vignette / shrine / npc text)
        self.rooms = []       # [x, y, w, h]
        self.haunted = []     # [{"room": [x,y,w,h], "triggered": bool}]
        self.locked_stairs = []  # [[x,y]] become '>' when boss dies
        self.name = None
        self.authored = False
        self.storms = False
        self.spawns = []      # transient: authored spawn markers

    # --- geometry helpers ---------------------------------------------
    def in_bounds(self, x, y):
        return 0 <= x < self.width and 0 <= y < self.height

    def tile(self, x, y):
        if not self.in_bounds(x, y):
            return " "
        return self.tiles[y][x]

    def set(self, x, y, g):
        if self.in_bounds(x, y):
            self.tiles[y][x] = g

    def walkable(self, x, y):
        return TILE_INFO.get(self.tile(x, y), TILE_INFO["#"])[0]

    def transparent(self, x, y):
        return TILE_INFO.get(self.tile(x, y), TILE_INFO["#"])[1]

    def move_cost(self, x, y):
        return TILE_INFO.get(self.tile(x, y), TILE_INFO["#"])[2]

    def monster_at(self, x, y):
        for m in self.monsters:
            if m.x == x and m.y == y and m.hp > 0:
                return m
        return None

    def items_at(self, x, y):
        return self.items.get(f"{x},{y}", [])

    def add_item(self, x, y, item):
        self.items.setdefault(f"{x},{y}", []).append(item)

    def remove_item(self, x, y, item):
        k = f"{x},{y}"
        lst = self.items.get(k, [])
        if item in lst:
            lst.remove(item)
        if not lst and k in self.items:
            del self.items[k]

    def floor_cells(self, glyphs="."):
        return [(x, y) for y in range(self.height) for x in range(self.width)
                if self.tiles[y][x] in glyphs]

    def free_floor(self, rng, avoid=None, glyphs="."):
        cells = self.floor_cells(glyphs)
        rng.shuffle(cells)
        for (x, y) in cells:
            if self.monster_at(x, y):
                continue
            if avoid and (x, y) in avoid:
                continue
            if f"{x},{y}" in self.traps or f"{x},{y}" in self.features:
                continue
            return x, y
        return None

    def room_at(self, x, y):
        for r in self.rooms:
            rx, ry, rw, rh = r
            if rx <= x < rx + rw and ry <= y < ry + rh:
                return r
        return None

    # --- serialisation ----------------------------------------------------
    def to_dict(self):
        return {
            "width": self.width, "height": self.height, "depth": self.depth,
            "tiles": ["".join(r) for r in self.tiles],
            "lit": ["".join("1" if c else "0" for c in r) for r in self.lit],
            "seen": ["".join("1" if c else "0" for c in r) for r in self.seen],
            "monsters": [m.to_dict() for m in self.monsters if m.hp > 0],
            "items": {k: [i.to_dict() for i in v] for k, v in self.items.items()},
            "traps": self.traps, "features": self.features,
            "rooms": self.rooms, "haunted": self.haunted,
            "locked_stairs": self.locked_stairs, "name": self.name,
            "authored": self.authored, "storms": self.storms,
        }

    @classmethod
    def from_dict(cls, d):
        lv = cls(d["width"], d["height"], d["depth"])
        lv.tiles = [list(r) for r in d["tiles"]]
        lv.lit = [[c == "1" for c in r] for r in d["lit"]]
        lv.seen = [[c == "1" for c in r] for r in d["seen"]]
        lv.monsters = [Monster.from_dict(m) for m in d["monsters"]]
        lv.items = {k: [Item.from_dict(i) for i in v] for k, v in d["items"].items()}
        lv.traps = d["traps"]
        lv.features = d["features"]
        lv.rooms = d["rooms"]
        lv.haunted = d["haunted"]
        lv.locked_stairs = d["locked_stairs"]
        lv.name = d["name"]
        lv.authored = d["authored"]
        lv.storms = d.get("storms", False)
        return lv


# ---------------------------------------------------------------------------
# Procedural generation
# ---------------------------------------------------------------------------

def _carve_room(lv, x, y, w, h, lit, rng):
    for yy in range(y, y + h):
        for xx in range(x, x + w):
            lv.tiles[yy][xx] = "."
            lv.lit[yy][xx] = lit
    # light the walls too so lit rooms show their outline
    if lit:
        for yy in range(y - 1, y + h + 1):
            for xx in range(x - 1, x + w + 1):
                if lv.in_bounds(xx, yy):
                    lv.lit[yy][xx] = True
    kind = rng.random()
    if kind < 0.12 and w >= 7 and h >= 5:
        # pillared hall
        for yy in range(y + 1, y + h - 1, 2):
            for xx in range(x + 1, x + w - 1, 2):
                lv.tiles[yy][xx] = "#"
    elif kind < 0.20 and w >= 9 and h >= 7:
        # inner chamber with a door
        ix, iy, iw, ih = x + 2, y + 2, w - 4, h - 4
        for yy in range(iy, iy + ih):
            for xx in range(ix, ix + iw):
                edge = yy in (iy, iy + ih - 1) or xx in (ix, ix + iw - 1)
                lv.tiles[yy][xx] = "#" if edge else "."
        lv.tiles[iy][ix + iw // 2] = "+"


def _tunnel(lv, x0, y0, x1, y1, rng):
    x, y = x0, y0
    horizontal_first = rng.random() < 0.5
    path = []
    if horizontal_first:
        while x != x1:
            x += 1 if x1 > x else -1
            path.append((x, y))
        while y != y1:
            y += 1 if y1 > y else -1
            path.append((x, y))
    else:
        while y != y1:
            y += 1 if y1 > y else -1
            path.append((x, y))
        while x != x1:
            x += 1 if x1 > x else -1
            path.append((x, y))
    for (px, py) in path:
        if 0 < px < lv.width - 1 and 0 < py < lv.height - 1:
            if lv.tiles[py][px] == "#":
                lv.tiles[py][px] = "."


def _place_doors(lv, rng):
    for (rx, ry, rw, rh) in lv.rooms:
        ring = []
        for xx in range(rx - 1, rx + rw + 1):
            ring += [(xx, ry - 1), (xx, ry + rh)]
        for yy in range(ry, ry + rh):
            ring += [(rx - 1, yy), (rx + rw, yy)]
        for (x, y) in ring:
            if not (0 < x < lv.width - 1 and 0 < y < lv.height - 1):
                continue
            if lv.tiles[y][x] != ".":
                continue
            ns = lv.tiles[y - 1][x] == "#" and lv.tiles[y + 1][x] == "#"
            ew = lv.tiles[y][x - 1] == "#" and lv.tiles[y][x + 1] == "#"
            if (ns or ew) and rng.random() < 0.55:
                lv.tiles[y][x] = "+" if rng.random() < 0.6 else "'"


def gen_rooms(rng, depth, lit_chance):
    lv = Level(WIDTH, HEIGHT, depth)
    target = rng.randint(9, 15)
    for _ in range(300):
        if len(lv.rooms) >= target:
            break
        w = rng.randint(4, 15)
        h = rng.randint(3, 7)
        x = rng.randint(2, WIDTH - w - 3)
        y = rng.randint(2, HEIGHT - h - 3)
        ok = True
        for (rx, ry, rw, rh) in lv.rooms:
            if x < rx + rw + 2 and x + w + 2 > rx and y < ry + rh + 2 and y + h + 2 > ry:
                ok = False
                break
        if not ok:
            continue
        lv.rooms.append([x, y, w, h])
        _carve_room(lv, x, y, w, h, rng.random() < lit_chance, rng)
    order = sorted(lv.rooms, key=lambda r: r[0])
    centers = [(r[0] + r[2] // 2, r[1] + r[3] // 2) for r in order]
    for a, b in zip(centers, centers[1:]):
        _tunnel(lv, a[0], a[1], b[0], b[1], rng)
    for _ in range(rng.randint(2, 5)):
        a, b = rng.sample(centers, 2)
        _tunnel(lv, a[0], a[1], b[0], b[1], rng)
    _place_doors(lv, rng)
    _ensure_connected(lv)
    return lv


def gen_cave(rng, depth, lit_chance):
    lv = Level(WIDTH, HEIGHT, depth)
    grid = [[(rng.random() < 0.45) if 0 < x < WIDTH - 1 and 0 < y < HEIGHT - 1 else True
             for x in range(WIDTH)] for y in range(HEIGHT)]
    for _ in range(5):
        new = [[True] * WIDTH for _ in range(HEIGHT)]
        for y in range(1, HEIGHT - 1):
            for x in range(1, WIDTH - 1):
                walls = sum(grid[y + dy][x + dx] for dy in (-1, 0, 1) for dx in (-1, 0, 1))
                new[y][x] = walls >= 5
        grid = new
    for y in range(HEIGHT):
        for x in range(WIDTH):
            lv.tiles[y][x] = "#" if grid[y][x] else "."
    _ensure_connected(lv)
    # carve a few "rooms" (open chambers) for features & lighting
    for _ in range(rng.randint(4, 7)):
        w, h = rng.randint(5, 10), rng.randint(3, 6)
        x, y = rng.randint(2, WIDTH - w - 3), rng.randint(2, HEIGHT - h - 3)
        lit = rng.random() < lit_chance
        lv.rooms.append([x, y, w, h])
        for yy in range(y, y + h):
            for xx in range(x, x + w):
                lv.tiles[yy][xx] = "."
                lv.lit[yy][xx] = lit
    _ensure_connected(lv, carve=True)
    return lv


def _regions(lv):
    seen = set()
    regions = []
    for y in range(lv.height):
        for x in range(lv.width):
            if (x, y) in seen or lv.tiles[y][x] == "#":
                continue
            stack = [(x, y)]
            seen.add((x, y))
            reg = []
            while stack:
                cx, cy = stack.pop()
                reg.append((cx, cy))
                for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                    nx, ny = cx + dx, cy + dy
                    if lv.in_bounds(nx, ny) and (nx, ny) not in seen and lv.tiles[ny][nx] != "#":
                        seen.add((nx, ny))
                        stack.append((nx, ny))
            regions.append(reg)
    return regions


def _ensure_connected(lv, carve=False):
    regions = _regions(lv)
    if len(regions) <= 1:
        return
    regions.sort(key=len, reverse=True)
    main = regions[0]
    if not carve:
        for reg in regions[1:]:
            if len(reg) < 12:
                for (x, y) in reg:
                    lv.tiles[y][x] = "#"
            else:
                a = reg[len(reg) // 2]
                b = min(main, key=lambda p: abs(p[0] - a[0]) + abs(p[1] - a[1]))
                _dig_straight(lv, a, b)
        # recurse once in case digging created new partitions (it cannot, but be safe)
        if len(_regions(lv)) > 1:
            _ensure_connected(lv, carve=True)
        return
    for reg in regions[1:]:
        a = reg[len(reg) // 2]
        b = min(main, key=lambda p: abs(p[0] - a[0]) + abs(p[1] - a[1]))
        _dig_straight(lv, a, b)


def _dig_straight(lv, a, b):
    x, y = a
    while (x, y) != tuple(b):
        if x != b[0]:
            x += 1 if b[0] > x else -1
        elif y != b[1]:
            y += 1 if b[1] > y else -1
        if 0 < x < lv.width - 1 and 0 < y < lv.height - 1 and lv.tiles[y][x] == "#":
            lv.tiles[y][x] = "."


def place_hazard_patches(lv, rng, glyph, patches, size):
    floors = lv.floor_cells(".")
    if not floors:
        return
    for _ in range(patches):
        x, y = rng.choice(floors)
        for _ in range(size):
            if lv.tiles[y][x] == ".":
                lv.tiles[y][x] = glyph
            dx, dy = rng.choice(((1, 0), (-1, 0), (0, 1), (0, -1)))
            if lv.tile(x + dx, y + dy) == ".":
                x, y = x + dx, y + dy


def place_bridges(lv, rng, count):
    """Rotten bridges: replace single-width corridor cells."""
    cands = []
    for y in range(1, lv.height - 1):
        for x in range(1, lv.width - 1):
            if lv.tiles[y][x] != "." or lv.room_at(x, y):
                continue
            ns = lv.tiles[y - 1][x] == "#" and lv.tiles[y + 1][x] == "#"
            ew = lv.tiles[y][x - 1] == "#" and lv.tiles[y][x + 1] == "#"
            if ns or ew:
                cands.append((x, y))
    rng.shuffle(cands)
    for (x, y) in cands[:count]:
        lv.tiles[y][x] = "="


# ---------------------------------------------------------------------------
# Authored maps
# ---------------------------------------------------------------------------
AUTHORED_FLOOR = {"@": ".", "B": ".", "m": ".", "J": ".", "Q": ".", "X": ".",
                  "!": ".", "N": "."}


def build_authored(rows, depth, lit=True):
    h = len(rows)
    w = max(len(r) for r in rows)
    lv = Level(w, h, depth)
    lv.authored = True
    for y, row in enumerate(rows):
        for x in range(w):
            ch = row[x] if x < len(row) else " "
            base = AUTHORED_FLOOR.get(ch, ch)
            if base not in TILE_INFO:
                base = "."
            lv.tiles[y][x] = base
            lv.lit[y][x] = lit and base != " "
            if ch == "@":
                lv.spawns.append(("player", x, y))
            elif ch == "B":
                lv.spawns.append(("boss", x, y))
            elif ch == "m":
                lv.spawns.append(("minion", x, y))
            elif ch == "J":
                lv.spawns.append(("journal", x, y))
            elif ch == "Q":
                lv.spawns.append(("npc", x, y))
            elif ch == "X":
                lv.locked_stairs.append([x, y])
            elif ch == "!":
                lv.spawns.append(("treasure", x, y))
            elif ch == "&":
                lv.spawns.append(("vignette", x, y))
            elif ch == "N":
                lv.spawns.append(("neutral", x, y))
    return lv
