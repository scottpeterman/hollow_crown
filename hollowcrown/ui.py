"""Curses front end for The Hollow Crown."""
import curses
import json
import os
import textwrap

from .data import DATA_DIR
from .entities import EQUIP_SLOTS, LETTERS, SLOT_NAMES
from .game import Game, xp_for_level
from .itemgen import FLAVORED
from .town import STAT_NAMES

SIDEBAR = 14
DIR_KEYS = {"move_n": (0, -1), "move_s": (0, 1), "move_w": (-1, 0), "move_e": (1, 0),
            "move_nw": (-1, -1), "move_ne": (1, -1), "move_sw": (-1, 1), "move_se": (1, 1)}
TILE_COLOR = {"#": "white", ".": "white", "+": "yellow", "'": "yellow", "<": "bright_white",
              ">": "bright_white", "~": "blue", ",": "magenta", ";": "green", "=": "yellow",
              "%": "bright_magenta", "`": "magenta", ":": "yellow", "&": "bright_white",
              "T": "green", "0": "white", "o": "bright_black", "w": "bright_blue", "s": "bright_white",
              " ": "white"}
HIDDEN_EFFECTS = {"paralyzed_grace", "afraid_grace"}

HELP = [
    "Movement     hjkl yubn / arrow keys / numpad.  Shift+direction runs.",
    "             Walking into a monster attacks it.  A + direction attacks anything.",
    "  .  5       Stay in place one turn          R   Rest until healed or disturbed",
    "  g  ,       Pick up items                   s   Search for traps",
    "  i          Inventory                       e   Equipment",
    "  w          Wear / wield                    t   Take off",
    "  d          Drop                            I   Inspect an item",
    "  q          Quaff a potion                  r   Read a scroll, journal or book",
    "  a          Aim a wand                      f   Fire your bow",
    "  m          Cast a spell (r on a book browses it)",
    "  c          Close a door                    D   Disarm a trap",
    "  >  <       Take stairs                     x   Look around",
    "  M          Level map                       C   Character sheet (+ quest progress)",
    "  z  Z       Lore journal                    P   Message history",
    "  S          Save and quit                   Q   Quit (abandon character)",
    "  /          Identify a map symbol           ?   This help + symbol key",
    "",
    "Targeting:  when a spell, wand or bow asks for a direction, press t, ' or",
    "Enter to aim at the nearest visible enemy, or a direction key.",
    "",
    "Ashwick: walk onto a numbered doorway to enter. 1 Garrick (smith),",
    "2 Fenwick (alchemist), 3 Sister Elara (healer), 4 Mira (archivist),",
    "5 Osric (trainer), 6 the Wanderer (inn), 7 the Gravedigger.",
    "",
    "Corruption:  forbidden power, dark artifacts and certain choices raise it.",
    "It makes you stronger and changes how the world treats you - and which",
    "endings remain open. Elara and Potions of Purity reduce it.",
    "",
    "Key bindings can be overridden in ~/.config/hollow_crown/keys.json",
]


TERRAIN_LEGEND = [
    ("@", "you (or, rarely, someone who needs your help)"),
    ("#", "granite wall"), (".", "floor"), ("+", "closed door (walk into it to open)"),
    ("'", "open door"), ("<", "up staircase"), (">", "down staircase"),
    ("^", "a trap you have found"), ("&", "remains, an inscription or a shrine - step on it"),
    ("~", "black water (slow to wade)"), (",", "cursed ground (drains warmth, a little corruption)"),
    (";", "fungal growth (poison spores)"), ("=", "rotten bridge (may collapse)"),
    ("%", "rune of suppression (no spellcasting)"), ("`", "warped stone (teleports you)"),
    (":", "rubble (slow to cross)"),
    ("1-7", "Ashwick shop doorways"), ("T", "dead tree"), ("0 o", "grave / open grave"),
    ("w", "the village well"),
]
ITEM_LEGEND = [
    ("|", "edged weapon"), ("\\", "blunt weapon"), ("/", "polearm or axe"), ("}", "bow or sling"),
    ("{", "arrows"), ("(", "soft armour or cloak"), ("[", "hard armour"), (")", "shield"),
    ("]", "helm, gloves or boots"), ("~", "light source"), ("=", "ring"), ('"', "amulet"),
    ("!", "potion"), ("?", "scroll, book, journal or manuscript"), ("-", "wand"),
    ("*", "quest item"), ("$", "gold"),
]
MONSTER_KINDS = {
    "r": "rodent", "S": "spider", "k": "kobold", "c": "centipede or crawler", "p": "human or humanoid",
    "s": "skeleton", "C": "dog or hound", "W": "wight or wraith", "G": "ghost or spirit",
    "z": "zombie, ghoul or revenant", "K": "knight", "V": "royal undead", "J": "serpent or eel",
    "T": "troll", "E": "elemental", ",": "mushroom or fungus", "m": "mold", "R": "reptile",
    "u": "minor demon", "U": "major demon", "d": "drake or young dragon", "D": "ancient dragon",
    "g": "construct", "N": "nightmare", "L": "lich", "j": "gibbering thing", "v": "vortex",
    "e": "floating eye", "X": "horror from beyond", "A": "fallen celestial",
    "@": "a person",
}


def symbol_legend(c):
    lines = ["Map symbols   (press / in game to look one up)", "", "Terrain:"]
    lines += [f"  {g:<4} {d}" for g, d in TERRAIN_LEGEND]
    lines += ["", "Items:"]
    lines += [f"  {g:<4} {d}" for g, d in ITEM_LEGEND]
    lines += ["", "Creatures (letters are monsters; colour tells kinds apart):"]
    glyphs = []
    for m in c.monsters.values():
        if m["glyph"] not in glyphs:
            glyphs.append(m["glyph"])
    for g in sorted(glyphs, key=lambda x: (x.lower(), x)):
        lines.append(f"  {g:<4} {MONSTER_KINDS.get(g, 'creature')}")
    lines += ["", "A creature shown in magenta that you can't see is a spirit you sense",
              "through your corruption."]
    return lines


def describe_symbol(c, ch):
    out = []
    for g, d in TERRAIN_LEGEND:
        if ch in g.split() or ch == g or (g == "1-7" and ch in "1234567"):
            out.append(d)
    for g, d in ITEM_LEGEND:
        if ch == g:
            out.append(d)
    if any(m["glyph"] == ch for m in c.monsters.values()):
        out.append(MONSTER_KINDS.get(ch, "creature"))
    return out


def load_keymap():
    with open(os.path.join(DATA_DIR, "keys.json"), encoding="utf-8") as f:
        km = {k: v for k, v in json.load(f).items() if not k.startswith("_")}
    km.setdefault("z", "journal")
    user = os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"),
                        "hollow_crown", "keys.json")
    if os.path.exists(user):
        try:
            with open(user, encoding="utf-8") as f:
                km.update({k: v for k, v in json.load(f).items() if not k.startswith("_")})
        except (OSError, ValueError):
            pass
    return km


class UI:
    def __init__(self, scr, seed=None, no_anim=False, name=None, cls=None):
        self.scr = scr
        self.seed = seed
        self.no_anim = no_anim
        self.pre_name = name
        self.pre_cls = cls
        self.g = None
        self.keymap = load_keymap()
        self.msg_line = []
        curses.curs_set(0)
        self.scr.keypad(True)
        self._init_colors()

    # ------------------------------------------------------------------
    # colours
    # ------------------------------------------------------------------
    def _init_colors(self):
        self.attrs = {}
        base = {"black": 0, "red": 1, "green": 2, "yellow": 3, "blue": 4, "magenta": 5,
                "cyan": 6, "white": 7}
        try:
            curses.start_color()
            curses.use_default_colors()
            bg = -1
        except curses.error:
            bg = 0
        colors = getattr(curses, "COLORS", 8)
        pair = 1
        self._pairs = {}

        def get_pair(fg):
            nonlocal pair
            if fg in self._pairs:
                return self._pairs[fg]
            try:
                curses.init_pair(pair, fg, bg)
                self._pairs[fg] = curses.color_pair(pair)
            except curses.error:
                self._pairs[fg] = 0
            pair += 1
            return self._pairs[fg]

        for name, c in base.items():
            self.attrs[name] = get_pair(c)
            if colors >= 16:
                self.attrs["bright_" + name] = get_pair(c + 8)
            else:
                self.attrs["bright_" + name] = get_pair(c) | curses.A_BOLD
        self.attrs["grey"] = self.attrs["bright_black"] if colors >= 16 else get_pair(7)
        if colors < 16:
            self.attrs["bright_black"] = get_pair(4) if colors >= 8 else 0

    def A(self, color):
        return self.attrs.get(color, self.attrs["white"])

    # ------------------------------------------------------------------
    # low level drawing
    # ------------------------------------------------------------------
    def put(self, y, x, s, color="white", extra=0):
        h, w = self.scr.getmaxyx()
        if y < 0 or y >= h or x >= w:
            return
        s = s[:max(0, w - x - (1 if y == h - 1 else 0))]
        try:
            self.scr.addstr(y, x, s, self.A(color) | extra)
        except curses.error:
            pass

    def getkey(self):
        while True:
            try:
                k = self.scr.get_wch()
            except curses.error:
                continue
            except KeyboardInterrupt:
                return "^C"
            if isinstance(k, int):
                if k == curses.KEY_RESIZE:
                    self.render()
                    continue
                return curses.keyname(k).decode("ascii", "replace")
            if k == "\x1b":
                return "ESC"
            if k in ("\n", "\r"):
                return "ENTER"
            if len(k) == 1 and ord(k) < 32:
                return "^" + chr(ord(k) + 64)
            if k == "\x7f":
                return "KEY_BACKSPACE"
            return k

    def size_ok(self):
        h, w = self.scr.getmaxyx()
        return h >= 24 and w >= 80

    # ------------------------------------------------------------------
    # main entry
    # ------------------------------------------------------------------
    def run(self):
        while not self.size_ok():
            self.scr.erase()
            self.put(0, 0, "The Hollow Crown needs a terminal of at least 80x24.", "yellow")
            self.put(1, 0, "Please enlarge the window (or press Q to quit).")
            self.scr.refresh()
            if self.getkey() in ("Q", "q", "ESC"):
                return
        if not self.title_screen():
            return
        self.main_loop()

    def title_screen(self):
        has_save = os.path.exists(Game.save_path())
        while True:
            self.scr.erase()
            h, w = self.scr.getmaxyx()
            art = [
                r" _____ _          _   _       _ _                ____                     ",
                r"|_   _| |__   ___| | | | ___ | | | _____      __/ ___|_ __ _____      ___ __",
                r"  | | | '_ \ / _ \ |_| |/ _ \| | |/ _ \ \ /\ / / |   | '__/ _ \ \ /\ / / '_ \ ",
                r"  | | | | | |  __/  _  | (_) | | | (_) \ V  V /| |___| | | (_) \ V  V /| | | |",
                r"  |_| |_| |_|\___|_| |_|\___/|_|_|\___/ \_/\_/  \____|_|  \___/ \_/\_/ |_| |_|",
            ]
            top = max(1, h // 2 - 10)
            ax = max(0, (w - max(len(a) for a in art)) // 2)
            for i, line in enumerate(art):
                self.put(top + i, ax, line, "bright_yellow")
            sub = "Beneath the ruins of a kingdom, something still remembers how to be king."
            self.put(top + 7, max(0, (w - len(sub)) // 2), sub, "grey")
            opts = ["(n) New game"]
            if has_save:
                opts.append("(c) Continue")
            opts.append("(q) Quit")
            for i, o in enumerate(opts):
                self.put(top + 10 + i, (w - 20) // 2, o, "bright_white")
            if self.seed is not None:
                self.put(top + 14, (w - 20) // 2, f"seed: {self.seed}", "grey")
            self.scr.refresh()
            k = self.getkey()
            if k in ("q", "Q", "ESC", "^C"):
                return False
            if k in ("c", "C") and has_save:
                try:
                    self.g = Game.load()
                except Exception as e:  # corrupt save: say so, don't crash
                    self.alert(["Could not load the saved game:", str(e)])
                    continue
                self.g.msg(f"Welcome back, {self.g.player.name}.", "yellow")
                return True
            if k in ("n", "N"):
                if has_save and not self.confirm("Start a new game? Your saved character will be lost. (y/n)"):
                    continue
                if self.create_character():
                    return True

    def create_character(self):
        name = self.pre_name or self.text_input("What is your name? ", 20) or "Wanderer"
        c = self.g_content()
        order = c.class_order
        cls_id = self.pre_cls if self.pre_cls in c.classes else None
        while cls_id is None:
            self.scr.erase()
            self.put(0, 2, f"Choose a class for {name}:", "bright_yellow")
            for i, cid in enumerate(order):
                cl = c.classes[cid]
                self.put(2 + i * 2, 4, f"{LETTERS[i]}) {cl['name']}", "bright_white")
                self.put(3 + i * 2, 8, cl["desc"], "grey")
            self.scr.refresh()
            k = self.getkey()
            if k == "ESC":
                return False
            if k in LETTERS[:len(order)]:
                cls_id = order[LETTERS.index(k)]
        perma = self.confirm("Permadeath? (y = one life; n = death restores your last level-entry save)")
        Game.delete_save()
        self.g = Game(self.seed)
        self.g.new_game(name, cls_id, permadeath=perma)
        self.g.save()
        self.msg_line = self.g.take_messages()
        return True

    def g_content(self):
        from .data import content
        return content()

    # ------------------------------------------------------------------
    # prompts
    # ------------------------------------------------------------------
    def text_input(self, prompt, maxlen):
        buf = ""
        curses.curs_set(1)
        while True:
            self.scr.erase()
            self.put(0, 0, prompt + buf, "bright_white")
            self.scr.refresh()
            k = self.getkey()
            if k == "ENTER":
                break
            if k == "ESC":
                buf = ""
                break
            if k in ("KEY_BACKSPACE", "^H"):
                buf = buf[:-1]
            elif len(k) == 1 and k.isprintable() and len(buf) < maxlen:
                buf += k
        curses.curs_set(0)
        return buf.strip()

    def confirm(self, prompt):
        self.put(0, 0, " " * (self.scr.getmaxyx()[1] - 1))
        self.put(0, 0, prompt, "bright_yellow")
        self.scr.refresh()
        while True:
            k = self.getkey()
            if k in ("y", "Y"):
                return True
            if k in ("n", "N", "ESC"):
                return False

    def prompt_line(self, text, color="bright_yellow"):
        w = self.scr.getmaxyx()[1]
        self.put(0, 0, " " * (w - 1))
        self.put(0, 0, text, color)
        self.scr.refresh()

    def alert(self, lines, title=None, color="white"):
        self.pager(title or "", lines, color)

    def pager(self, title, lines, color="white"):
        h, w = self.scr.getmaxyx()
        wrapped = []
        for ln in lines:
            if not ln:
                wrapped.append("")
            else:
                wrapped += textwrap.wrap(ln, w - 6, replace_whitespace=False,
                                         drop_whitespace=False) or [""]
        top = 0
        page = h - 4
        while True:
            self.scr.erase()
            if title:
                self.put(0, 2, title, "bright_yellow", curses.A_BOLD)
                self.put(1, 2, "-" * min(len(title) + 4, w - 4), "grey")
            for i, ln in enumerate(wrapped[top:top + page]):
                self.put(2 + i, 3, ln, color)
            more = top + page < len(wrapped)
            self.put(h - 1, 2, "[space/arrows to scroll, ESC to close]" if more else "[press any key]", "grey")
            self.scr.refresh()
            k = self.getkey()
            if more and k in (" ", "KEY_NPAGE", "j", "KEY_DOWN", "2"):
                top = min(len(wrapped) - page, top + (page if k in (" ", "KEY_NPAGE") else 1))
                continue
            if k in ("KEY_PPAGE", "k", "KEY_UP", "8", "-"):
                top = max(0, top - (page if k == "KEY_PPAGE" else 1))
                continue
            if more and k not in ("ESC", "q", "ENTER"):
                continue
            return

    def menu(self, title, rows, colors=None, footer=None):
        """rows: list of strings, selectable by letter. Returns index or None."""
        h, w = self.scr.getmaxyx()
        self.render()
        width = min(w - SIDEBAR - 1, max([len(title) + 4] + [len(r) + 6 for r in rows] + [30]))
        x0 = w - width - 1
        y0 = 1
        for i in range(len(rows) + 3):
            self.put(y0 + i, x0 - 1, " " * (width + 1))
        self.put(y0, x0, title, "bright_yellow")
        for i, r in enumerate(rows[:h - 4]):
            col = colors[i] if colors else "white"
            self.put(y0 + 1 + i, x0, f"{LETTERS[i]}) ", "bright_white")
            self.put(y0 + 1 + i, x0 + 3, r[:width - 4], col)
        if footer:
            self.put(y0 + 2 + len(rows), x0, footer, "grey")
        self.scr.refresh()
        while True:
            k = self.getkey()
            if k in ("ESC", "q") and "q" not in LETTERS[:len(rows)]:
                return None
            if k == "ESC":
                return None
            if k in LETTERS[:len(rows)]:
                return LETTERS.index(k)

    def item_prompt(self, title, filt, include_equip=False):
        g = self.g
        p = g.player
        choices = [(i, it) for i, it in enumerate(p.inv) if filt(it)]
        if not choices:
            self.flash_msg("You have nothing suitable.")
            return None
        rows = []
        cols = []
        for i, it in choices:
            rows.append(g.items.name(it))
            cols.append(g.c.kinds[it.kind]["color"] if g.c.kinds[it.kind]["type"] not in FLAVORED
                        else "white")
        # keep the real inventory letters
        h, w = self.scr.getmaxyx()
        self.render()
        width = min(w - SIDEBAR - 1, max([len(title) + 4] + [len(r) + 6 for r in rows] + [30]))
        x0 = w - width - 1
        for j in range(len(rows) + 2):
            self.put(1 + j, x0 - 1, " " * (width + 1))
        self.put(1, x0, title, "bright_yellow")
        for j, ((i, it), r) in enumerate(zip(choices, rows)):
            self.put(2 + j, x0, f"{LETTERS[i]}) ", "bright_white")
            self.put(2 + j, x0 + 3, r[:width - 4], cols[j])
        self.scr.refresh()
        valid = {LETTERS[i]: i for i, _ in choices}
        while True:
            k = self.getkey()
            if k == "ESC":
                return None
            if k in valid:
                return valid[k]

    def direction_prompt(self, allow_target=True):
        g = self.g
        tgt = g.nearest_target() if allow_target else None
        if tgt:
            m = g.level.monster_at(*tgt)
            name = g.mname(m) if m else "target"
            self.prompt_line(f"Direction? (t/'/Enter = {name}, ESC cancels)")
        else:
            self.prompt_line("Direction? (ESC cancels)")
        while True:
            k = self.getkey()
            if k == "ESC":
                return None
            act = self.keymap.get(k)
            if act in DIR_KEYS:
                dx, dy = DIR_KEYS[act]
                return ("dir", dx, dy)
            if act and act.startswith("run_"):
                dx, dy = DIR_KEYS["move_" + act[4:]]
                return ("dir", dx, dy)
            if tgt and k in ("t", "'", "ENTER", "*", "5", "."):
                return ("target", tgt[0], tgt[1])

    def target_point(self, allow_target=True):
        r = self.direction_prompt(allow_target)
        if r is None:
            return None
        if r[0] == "target":
            return (r[1], r[2])
        return self.g.dir_target(r[1], r[2])

    def flash_msg(self, text, color="white"):
        if self.g is not None:
            self.g.msg(text, color)
        else:
            self.msg_line = [(text, color)]

    # ------------------------------------------------------------------
    # rendering
    # ------------------------------------------------------------------
    def camera(self):
        g = self.g
        h, w = self.scr.getmaxyx()
        vw, vh = w - SIDEBAR - 1, h - 2
        lv = g.level
        p = g.player
        cx = 0 if lv.width <= vw else max(0, min(lv.width - vw, p.x - vw // 2))
        cy = 0 if lv.height <= vh else max(0, min(lv.height - vh, p.y - vh // 2))
        return cx, cy, vw, vh

    def glyph_at(self, x, y):
        g = self.g
        lv = g.level
        p = g.player
        if (x, y) == (p.x, p.y):
            return "@", "bright_white"
        vis = (x, y) in g.visible
        mm = getattr(self, "_mon", None)
        m = mm.get((x, y)) if mm is not None else lv.monster_at(x, y)
        if m:
            if g.monster_visible(m):
                mdef = g.c.monsters[m.mid]
                return mdef["glyph"], mdef["color"]
            if m.uid in g.sensed:
                return g.c.monsters[m.mid]["glyph"], "magenta"
        if not lv.seen[y][x]:
            return " ", "white"
        items = lv.items.get(f"{x},{y}")
        if items and vis:
            k = g.c.kinds[items[-1].kind]
            if items[-1].artifact:
                return k["glyph"], "bright_yellow"
            col = k["color"] if k["type"] not in FLAVORED or k["type"] in ("ring", "amulet") else "white"
            if k["type"] in FLAVORED:
                col = {"potion": "bright_cyan", "scroll": "white", "wand": "bright_green",
                       "ring": "bright_red", "amulet": "bright_yellow"}[k["type"]]
            return k["glyph"], col
        tr = lv.traps.get(f"{x},{y}")
        if tr and tr["found"]:
            return "^", "bright_red" if vis else "red"
        t = lv.tiles[y][x]
        if t in "1234567":
            return t, "bright_white"
        col = TILE_COLOR.get(t, "white")
        if not vis:
            if t in "#.":
                col = "bright_black" if t == "." else "grey"
            elif t not in "<>1234567":
                col = "grey" if t not in "+'" else "yellow"
        elif t == "." and not lv.lit[y][x]:
            col = "white"
        return t, col

    def render(self):
        g = self.g
        if g is None:
            return
        self.scr.erase()
        h, w = self.scr.getmaxyx()
        cx, cy, vw, vh = self.camera()
        lv = g.level
        self._mon = {(m.x, m.y): m for m in lv.monsters if m.hp > 0}
        for sy in range(vh):
            y = cy + sy
            if y >= lv.height:
                break
            for sx in range(vw):
                x = cx + sx
                if x >= lv.width:
                    break
                ch, col = self.glyph_at(x, y)
                if ch != " ":
                    self.put(1 + sy, SIDEBAR + 1 + sx, ch, col)
        self._mon = None
        self.render_sidebar()
        self.render_status()
        self.render_msgs()
        self.scr.refresh()

    def render_sidebar(self):
        g = self.g
        p = g.player
        d = g.derived
        c = g.c
        h, _ = self.scr.getmaxyx()
        y = 1
        self.put(y, 0, p.name[:SIDEBAR - 1], "bright_white")
        self.put(y + 1, 0, c.classes[p.cls]["name"][:SIDEBAR - 1], "white")
        self.put(y + 2, 0, f"LEVEL {p.level:>6}", "white")
        self.put(y + 3, 0, f"EXP {p.xp:>8}", "white")
        self.put(y + 4, 0, f"AU  {p.gold:>8}", "white")
        st = d["stats"]
        for i, s in enumerate(("str", "int", "wis", "dex", "con")):
            v = st[s]
            col = "bright_green" if v > p.stats[s] else "white"
            self.put(y + 6 + i, 0, f"{s.upper():<4}{v:>8}", col)
        self.put(y + 12, 0, f"Cur AC {d['ac']:>5}", "white")
        hpcol = "bright_green" if p.hp >= p.mhp * 0.7 else "yellow" if p.hp >= p.mhp * 0.3 else "bright_red"
        self.put(y + 13, 0, f"HP {p.hp:>4}/{p.mhp:<4}", hpcol)
        if p.mmp:
            self.put(y + 14, 0, f"MP {p.mp:>4}/{p.mmp:<4}", "bright_cyan")
        stage = d["stage"]
        ccol = ["white", "white", "magenta", "bright_magenta", "bright_red"][stage["num"]]
        self.put(y + 15, 0, f"Corrupt {int(p.corruption):>4}%", ccol)
        short = stage["name"].split(" - ")[-1]
        self.put(y + 16, 0, short[:SIDEBAR - 1], ccol)
        # visible monster list; a name too long for one line wraps onto a second
        yy = y + 18
        self.sidebar_rows = []
        for m in g.visible_monsters():
            mdef = c.monsters[m.mid]
            pct = m.hp * 100 // max(1, m.mhp)
            name = mdef["name"]
            if not m.hostile:
                name = "(" + name + ")"
            lines = textwrap.wrap(name, SIDEBAR - 3)[:2] or [""]
            lines = [ln[:SIDEBAR - 3] for ln in lines]
            if yy + len(lines) > h - 2:
                break
            self.put(yy, 0, mdef["glyph"], mdef["color"] if m.uid not in g.sensed or g.monster_visible(m) else "magenta")
            hcol = "bright_green" if pct > 66 else "yellow" if pct > 33 else "bright_red"
            for i, ln in enumerate(lines):
                self.put(yy + i, 2, ln, hcol if m.hostile else "grey")
            self.sidebar_rows.append((yy, m))
            yy += len(lines)

    def render_status(self):
        g = self.g
        p = g.player
        h, w = self.scr.getmaxyx()
        parts = []
        if p.depth == 0:
            loc = "Ashwick"
        else:
            act = g.c.act_for_depth(p.depth)
            loc = f"Depth {p.depth} - {act['name']}" if not g.level.name else f"Depth {p.depth} - {g.level.name}"
        parts.append((loc, "bright_white"))
        sp = g.derived["speed"] - 10
        if sp:
            parts.append((f"{'Fast' if sp > 0 else 'Slow'} ({sp:+d})", "bright_green" if sp > 0 else "yellow"))
        names = {"poison": ("Poisoned", "green"), "confused": ("Confused", "magenta"),
                 "afraid": ("Afraid", "magenta"), "paralyzed": ("Paralysed", "bright_red"),
                 "bless": ("Bless", "bright_white"), "hero": ("Hero", "bright_white"),
                 "shield": ("Shield", "bright_white"), "haste": ("Haste", "bright_green"),
                 "bear_form": ("Bear", "yellow"), "see_invis": ("SInv", "bright_cyan"),
                 "slow": ("Slow", "yellow")}
        for e in sorted(p.effects):
            if e in HIDDEN_EFFECTS:
                continue
            if e.startswith("resist_"):
                parts.append(("R" + e[7:].capitalize(), "bright_cyan"))
            elif e in names:
                parts.append(names[e])
        if p.recall:
            parts.append(("Recall", "bright_cyan"))
        x = 0
        for text, col in parts:
            self.put(h - 1, x, text, col)
            x += len(text) + 2

    def render_msgs(self):
        w = self.scr.getmaxyx()[1]
        x = 0
        for text, col in self.msg_line:
            if x + len(text) >= w - 1:
                break
            self.put(0, x, text, col)
            x += len(text) + 1

    def show_messages(self, msgs):
        """Show this turn's messages, paging with -more- when they don't fit."""
        if not msgs:
            self.msg_line = []
            return
        w = self.scr.getmaxyx()[1]
        line = []
        width = 0
        for text, col in msgs:
            if line and width + len(text) + 1 > w - 8:
                self.msg_line = line + [("-more-", "bright_cyan")]
                self.render()
                k = self.getkey()
                line, width = [], 0
                if k == "ESC":
                    # skip the rest, keep the last one on screen
                    line = [msgs[-1]]
                    break
            if len(text) > w - 8:
                text = text[:w - 11] + "..."
            line.append((text, col))
            width += len(text) + 1
        self.msg_line = line

    def animate(self, ev):
        if self.no_anim:
            return
        g = self.g
        cx, cy, vw, vh = self.camera()
        path = ev.get("path") or []
        drawn = False
        for (x, y) in path[:25]:
            if (x, y) in g.visible and 0 <= x - cx < vw and 0 <= y - cy < vh:
                self.render()
                self.put(1 + y - cy, SIDEBAR + 1 + x - cx, ev.get("glyph", "*"), ev.get("color", "red"))
                self.scr.refresh()
                curses.napms(12)
                drawn = True
        b = ev.get("burst")
        if b:
            bx, by, r = b
            for y in range(by - r, by + r + 1):
                for x in range(bx - r, bx + r + 1):
                    if (x, y) in g.visible and 0 <= x - cx < vw and 0 <= y - cy < vh:
                        self.put(1 + y - cy, SIDEBAR + 1 + x - cx, "*", ev.get("color", "red"))
                        drawn = True
            if drawn:
                self.scr.refresh()
                curses.napms(60)

    # ------------------------------------------------------------------
    # event handling
    # ------------------------------------------------------------------
    def after_action(self):
        g = self.g
        msgs = g.take_messages()
        # animations first, then messages, then modal screens
        anims = [e for e in g.pending if e["type"] == "anim"]
        g.pending = [e for e in g.pending if e["type"] != "anim"]
        for a in anims:
            self.animate(a)
        self.show_messages(msgs)
        self.render()
        while g.pending:
            ev = g.pending.pop(0)
            t = ev["type"]
            if t == "pager":
                self.pager(ev["title"], ev["lines"], ev.get("color", "white"))
            elif t == "dialog":
                self.dialog(ev["id"], ev.get("speaker"))
            elif t == "shop":
                self.shop(ev["npc"])
            elif t == "ending":
                self.ending(ev["id"])
            elif t == "anim":
                self.animate(ev)
            more = g.take_messages()
            if more:
                self.show_messages(more)
            self.render()
        if g.needs_save and not g.dead and not g.won:
            try:
                g.save()
            except OSError as e:
                self.msg_line = [(f"Autosave failed: {e}", "bright_red")]

    def dialog(self, did, speaker):
        g = self.g
        title, text, choices = g.dialog_view(did)
        h, w = self.scr.getmaxyx()
        lines = []
        for ln in text:
            lines += textwrap.wrap(ln, w - 8) if ln else [""]
        while True:
            self.scr.erase()
            self.put(0, 2, title, "bright_yellow", curses.A_BOLD)
            self.put(1, 2, "-" * min(len(title) + 4, w - 4), "grey")
            y = 2
            for ln in lines[:h - 6 - len(choices)]:
                self.put(y, 3, ln, "white")
                y += 1
            y += 1
            for n, (idx, ctext) in enumerate(choices):
                self.put(y + n, 4, f"{n + 1}) {ctext}", "bright_white")
            self.scr.refresh()
            k = self.getkey()
            if k.isdigit() and 1 <= int(k) <= len(choices):
                idx = choices[int(k) - 1][0]
                res = g.choose(did, idx, speaker)
                if res:
                    self.pager(title, res, "white")
                return

    def ending(self, eid):
        g = self.g
        e = g.c.endings[eid]
        p = g.player
        self.pager(e["title"], [e["subtitle"], ""] + e["lines"], "bright_white")
        summary = [e["why"], "",
                   f"{p.name} the {g.c.classes[p.cls]['name']}, level {p.level}",
                   f"Turns: {g.turn}   Kills: {p.kills}   Corruption: {int(p.corruption)}%",
                   "", "Endings are decided by what you carried down, what you set right,",
                   "and how much of the Hollow you let in. There are five.", "",
                   "Thank you for playing The Hollow Crown."]
        self.pager("THE END", summary, "yellow")

    # ------------------------------------------------------------------
    # shops
    # ------------------------------------------------------------------
    def shop(self, nid):
        g = self.g
        p = g.player
        name, title = g.npc_display(nid)
        talk = g.npc_talk(nid)
        note = ""
        while True:
            self.scr.erase()
            h, w = self.scr.getmaxyx()
            self.put(0, 2, f"{name}, {title}", "bright_yellow", curses.A_BOLD)
            self.put(0, w - 20, f"Gold: {p.gold}", "bright_yellow")
            y = 2
            for ln in talk[:6]:
                for sub in (textwrap.wrap(ln, w - 6) if ln else [""])[:2]:
                    self.put(y, 3, sub, "grey")
                    y += 1
            y += 1
            stock = g.stores.get(nid, [])
            refuses = g.npc_refuses(nid)
            if stock:
                self.put(y, 2, "For sale:", "bright_white")
                y += 1
                for i, it in enumerate(stock[:min(len(stock), h - y - 8)]):
                    price = g.buy_price(nid, it)
                    if g.c.kinds[it.kind]["type"] == "ammo":
                        price = max(1, price * it.qty // 20)
                    self.put(y, 3, f"{LETTERS[i]}) ", "bright_white")
                    self.put(y, 6, g.store_name(nid, it)[:w - 22], "white")
                    self.put(y, w - 14, f"{price:>8} au", "yellow")
                    y += 1
                y += 1
            svcs = g.services(nid)
            if svcs:
                self.put(y, 2, "Services:", "bright_white")
                y += 1
                for n, s in enumerate(svcs):
                    cost = f"{s['cost']} au" if s["cost"] else ""
                    self.put(y, 3, f"{n + 1}) {s['label']}", "white" if s["ok"] else "grey")
                    self.put(y, w - 14, f"{cost:>11}", "yellow" if s["ok"] else "grey")
                    y += 1
            keys = []
            if stock:
                keys.append("p) purchase")
            if self.c_buys(nid):
                keys.append("s) sell")
            if svcs:
                keys.append("1-9) service")
            keys += ["i) inventory", "x) examine", "ESC) leave"]
            self.put(h - 2, 2, "   ".join(keys), "bright_cyan")
            if note:
                self.put(h - 3, 2, note[:w - 4], "bright_yellow")
            if refuses:
                self.put(h - 4, 2, g.c.npcs[nid].get("refuse_text", "")[:w - 4], "bright_red")
            self.scr.refresh()
            k = self.getkey()
            if k == "ESC":
                return
            if k in ("p", "b") and stock:
                self.put(h - 3, 2, " " * (w - 4))
                self.put(h - 3, 2, "Purchase which item? ", "bright_yellow")
                self.scr.refresh()
                k2 = self.getkey()
                if k2 in LETTERS[:len(stock)]:
                    note = g.buy(nid, LETTERS.index(k2)) or ""
            elif k == "x" and stock:
                self.put(h - 3, 2, " " * (w - 4))
                self.put(h - 3, 2, "Examine which item? ", "bright_yellow")
                self.scr.refresh()
                k2 = self.getkey()
                if k2 in LETTERS[:len(stock)]:
                    self.inspect_item(stock[LETTERS.index(k2)], in_store=True)
            elif k == "s" and self.c_buys(nid):
                buys = g.c.npcs[nid].get("buys", [])
                idx = self.item_prompt("Sell which item?", lambda it: g.c.kinds[it.kind]["type"] in buys)
                if idx is not None:
                    it = p.inv[idx]
                    price = g.sell_price(it)
                    if price <= 0:
                        note = f"{name} will not buy that."
                    elif self.confirm(f"Sell {g.items.name(it)} for about {price * it.qty if g.c.kinds[it.kind]['type'] != 'ammo' else max(1, price * it.qty // 20)} gold? (y/n)"):
                        note = g.sell(nid, idx)
            elif k == "i":
                self.show_inventory()
            elif k.isdigit() and svcs and 1 <= int(k) <= len(svcs):
                s = svcs[int(k) - 1]
                if not s["ok"]:
                    note = s["reason"]
                    continue
                arg = None
                if s.get("arg") == "stat":
                    r = self.menu("Train which stat?", [f"{STAT_NAMES[x]} ({p.stats[x]})" for x in STAT_NAMES])
                    if r is None:
                        continue
                    arg = list(STAT_NAMES)[r]
                elif s.get("arg") == "translate":
                    cands = set(g.translate_candidates())
                    arg = self.item_prompt("Translate which?", lambda it: p.inv.index(it) in cands)
                    if arg is None:
                        continue
                res = g.do_service(nid, s["id"], arg)
                note = " ".join(res)
                msgs = g.take_messages()
                while g.pending:
                    ev = g.pending.pop(0)
                    if ev["type"] == "pager":
                        self.pager(ev["title"], ev["lines"], ev.get("color", "white"))
                if msgs and not note:
                    note = msgs[-1][0]
                talk = g.npc_talk(nid)

    def c_buys(self, nid):
        return bool(self.g.c.npcs[nid].get("buys"))

    # ------------------------------------------------------------------
    # info screens
    # ------------------------------------------------------------------
    def show_inventory(self):
        g = self.g
        p = g.player
        if not p.inv:
            self.flash_msg("You are carrying nothing.")
            return
        rows = []
        for i, it in enumerate(p.inv):
            rows.append(f"{LETTERS[i]}) {g.items.name(it)}")
        self.pager(f"Inventory ({len(p.inv)}/23)", rows, "white")

    def show_equipment(self):
        g = self.g
        p = g.player
        rows = []
        for s in EQUIP_SLOTS:
            it = p.equip[s]
            rows.append(f"{SLOT_NAMES[s]:<12}: {g.items.name(it) if it else '(nothing)'}")
        self.pager("Equipment", rows, "white")

    def describe_item(self, it):
        g = self.g
        c = g.c
        kind = c.kinds[it.kind]
        lines = []
        if it.artifact:
            lines += c.artifacts[it.artifact].get("desc", [])
            return lines
        t = kind["type"]
        if t == "weapon":
            lines.append(f"Damage {kind['dice']}, ({it.to_h:+d},{it.to_d:+d})" if it.identified
                         else f"Damage {kind['dice']}. Its enchantment is unknown until you wield it.")
        elif t == "bow":
            lines.append(f"Multiplier x{kind['mult']}.")
        elif t == "armor":
            lines.append(f"Base armour {kind.get('ac', 0)}." + (f" Enchantment {it.to_a:+d}." if it.identified else ""))
        elif t == "light":
            lines.append(f"Light radius {kind.get('radius', 1)}.")
        elif t in FLAVORED and it.kind not in g.aware:
            lines.append("You don't know what this does yet. Try it, or have Mira identify it.")
        elif t in ("potion", "scroll", "wand"):
            lines.append("A known item.")
        elif t == "book":
            book = next((b for b in c.books if b["kind"] == it.kind), None)
            if book:
                lines.append(f"A {book['realm']} spellbook:")
                for sid in book["spells"]:
                    lines.append(f"  {c.spells[sid]['name']} - {c.spells[sid].get('desc', '')}")
        elif t in ("quest",):
            lines += kind.get("desc", kind.get("pickup_text", []))
        elif t in ("journal", "manuscript"):
            lines.append("Read it (r)." if t == "journal" else "Mira in Ashwick can translate this.")
        if it.ego and it.identified:
            e = c.egos[it.ego]
            if e.get("slay"):
                lines.append("Slays: " + ", ".join(f"{k} (x{v})" for k, v in e["slay"].items()))
            if e.get("resist"):
                lines.append("Resists: " + ", ".join(e["resist"]))
            for f in ("see_invis", "free_act", "regen", "fear_immune"):
                if e.get(f):
                    lines.append({"see_invis": "Sees invisible.", "free_act": "Free action.",
                                  "regen": "Regeneration.", "fear_immune": "Protects from fear."}[f])
        if it.kind in g.aware or t not in FLAVORED:
            if kind.get("resist"):
                lines.append("Resists: " + ", ".join(kind["resist"]))
            if kind.get("stats"):
                lines.append("Stats: " + ", ".join(f"{k.upper()} {v:+d}" for k, v in kind["stats"].items()))
        if it.identified and it.cursed:
            lines.append("It is cursed.")
        lines.append("")
        lines.append(f"Worth about {g.items.value(it)} gold.")
        return lines

    def inspect_item(self, it=None, in_store=False):
        g = self.g
        if it is None:
            idx = self.item_prompt("Inspect which item?", lambda i: True)
            if idx is None:
                return
            it = g.player.inv[idx]
        name = g.store_name(None, it) if in_store else g.items.name(it)
        self.pager(name, self.describe_item(it), "white")

    def character_sheet(self):
        g = self.g
        p = g.player
        d = g.derived
        c = g.c
        st = d["stats"]
        stage = d["stage"]
        lines = [f"{p.name} the {c.classes[p.cls]['name']}", "",
                 f"Level {p.level}   Exp {p.xp} (next {xp_for_level(p.level + 1)})   Gold {p.gold}",
                 f"Turns {g.turn}   Kills {p.kills}   Max depth {p.max_depth}   "
                 f"{'Permadeath' if g.permadeath else 'Checkpoint saves'}   Seed {g.seed}", "",
                 "  ".join(f"{s.upper()} {st[s]}" for s in ("str", "int", "wis", "dex", "con")), "",
                 f"Armour {d['ac']}   To-hit {d['to_h']:+d}   To-dam {d['to_d']:+d}   Blows {d['blows']}   "
                 f"Shots {d['shots']}   Speed {d['speed'] - 10:+d}",
                 f"Melee skill {d['melee_skill']}   Bows {d['bow_skill']}   Devices {d['device_skill']}   "
                 f"Saving throw {d['save']}%   Stealth {d['stealth']}",
                 "Resists: " + (", ".join(sorted(d["resist"])) or "none") +
                 ("   Sees invisible" if d["see_invis"] else "") + ("   Free action" if d["free_act"] else "") +
                 ("   Fearless" if d["fear_immune"] else ""), "",
                 f"Corruption {int(p.corruption)}% - {stage['name']}"]
        for e in stage.get("effects", []):
            lines.append("   " + e)
        lines += ["", "The road to the Dawn:"]
        for label, ok in g.ending_eligibility():
            lines.append(f"   [{'x' if ok else ' '}] {label}")
        lines += ["", "Quest progress:"]
        f = g.flags
        prog = [("First Royal Seal", "first_seal"), ("Book of Names", "has_book_of_names"),
                ("Drowned Tablet translated", "crown_origin_known"), ("Blade reforged", "blade_reforged"),
                ("Seal fragments", None), ("Scholar freed", "scholar_rescued"),
                ("Ritual learned", "ritual_known"), ("Ashen Legion truce", "legion_truce")]
        for label, fl in prog:
            if fl is None:
                n = sum(1 for x in ("frag1", "frag2", "frag3") if f.get(x))
                lines.append(f"   Seal fragments: {n}/3")
            else:
                lines.append(f"   [{'x' if f.get(fl) else ' '}] {label}")
        self.pager("Character", lines, "white")

    def lore_journal(self):
        g = self.g
        if not g.lore_read:
            self.flash_msg("You have read nothing of note yet.")
            return
        rows = [g.c.journals[j]["title"] for j in g.lore_read]
        while True:
            idx = self.menu("Lore you have recovered", rows[:23])
            if idx is None:
                return
            j = g.c.journals[g.lore_read[idx]]
            self.pager(j["title"], j["text"], "white")

    def message_history(self):
        g = self.g
        self.pager("Messages", [t for t, _ in g.history[-200:]][::-1], "white")

    def level_map(self):
        g = self.g
        lv = g.level
        h, w = self.scr.getmaxyx()
        sx = max(1, -(-lv.width // (w - 1)))
        sy = max(1, -(-lv.height // (h - 2)))
        self.scr.erase()
        prio = "@>< +'^&~,;=%`:.#"
        for y in range(0, lv.height, sy):
            for x in range(0, lv.width, sx):
                best = None
                for yy in range(y, min(lv.height, y + sy)):
                    for xx in range(x, min(lv.width, x + sx)):
                        ch, col = self.glyph_at(xx, yy)
                        if ch == " ":
                            continue
                        r = prio.find(ch) if ch in prio else 1
                        if best is None or r < best[0]:
                            best = (r, ch, col)
                if best:
                    self.put(1 + y // sy, x // sx, best[1], best[2])
        self.put(0, 0, f"Map of {'Ashwick' if lv.depth == 0 else 'depth ' + str(lv.depth)} - any key", "bright_yellow")
        self.scr.refresh()
        self.getkey()

    def look(self):
        g = self.g
        targets = g.visible_monsters()
        lv = g.level
        objs = [(x, y) for k in lv.items for (x, y) in [tuple(map(int, k.split(",")))]
                if (x, y) in g.visible]
        things = [("m", m) for m in targets] + [("i", pos) for pos in objs]
        if not things:
            self.flash_msg("You see nothing of interest.")
            return
        i = 0
        cx, cy, vw, vh = self.camera()
        while True:
            self.render()
            kind, obj = things[i]
            if kind == "m":
                m = obj
                mdef = g.c.monsters[m.mid]
                pct = m.hp * 100 // max(1, m.mhp)
                health = "unhurt" if pct >= 100 else "somewhat wounded" if pct > 60 else \
                    "wounded" if pct > 25 else "almost dead"
                state = "asleep" if m.sleep else ("peaceful" if not m.hostile else "awake")
                text = f"{g.mname(m, cap=True)} ({health}, {state}). [r]ecall, space next, ESC"
                x, y = m.x, m.y
            else:
                x, y = obj
                its = lv.items_at(x, y)
                text = f"You see {g.items.name(its[-1])}" + (f" and {len(its) - 1} more" if len(its) > 1 else "") + ". space, ESC"
            if 0 <= x - cx < vw and 0 <= y - cy < vh:
                ch, col = self.glyph_at(x, y)
                self.put(1 + y - cy, SIDEBAR + 1 + x - cx, ch, col, curses.A_REVERSE)
            self.prompt_line(text, "bright_white")
            k = self.getkey()
            if k == "ESC":
                return
            if k == "r" and kind == "m":
                mdef = g.c.monsters[obj.mid]
                info = [mdef.get("desc", ""), "", f"Level {mdef['level']}."]
                if "undead" in mdef["flags"]:
                    info.append("It is undead.")
                if "evil" in mdef["flags"]:
                    info.append("It is evil.")
                if mdef.get("resist"):
                    info.append("It resists " + ", ".join(mdef["resist"]) + ".")
                if mdef.get("immune"):
                    info.append("It is immune to " + ", ".join(mdef["immune"]) + ".")
                if mdef.get("needs_blade"):
                    info.append("Only the Blade of Severance can truly wound it.")
                self.pager(mdef["name"].capitalize(), info, "white")
            elif k in (" ", "+", "ENTER"):
                i = (i + 1) % len(things)
            elif k == "-":
                i = (i - 1) % len(things)

    # ------------------------------------------------------------------
    # main loop
    # ------------------------------------------------------------------
    def main_loop(self):
        g = self.g
        self.render()
        self.after_action()
        while True:
            g = self.g
            if g.dead:
                self.death_screen()
                return
            if g.won:
                Game.delete_save()
                return
            self.render()
            k = self.getkey()
            if k == "^C":
                k = "S"
            act = self.keymap.get(k)
            if not act:
                if k not in ("ESC", " ", "ENTER"):
                    self.flash_msg(f"Unknown command '{k}'. Press ? for help.", "grey")
                continue
            self.msg_line = []
            r = self.dispatch(act)
            if r == "quit":
                return
            self.after_action()

    def dispatch(self, act):
        g = self.g
        p = g.player
        c = g.c
        if act in DIR_KEYS:
            g.move(*DIR_KEYS[act])
        elif act.startswith("run_"):
            self.run_dir(*DIR_KEYS["move_" + act[4:]])
        elif act == "wait":
            g.rest()
        elif act == "rest":
            self.rest()
        elif act == "search":
            g.search()
        elif act == "pickup":
            g.pickup()
        elif act == "inventory":
            self.show_inventory()
        elif act == "equipment":
            self.show_equipment()
        elif act == "wear":
            from .itemgen import kind_slot
            idx = self.item_prompt("Wear or wield which item?", lambda it: kind_slot(c.kinds[it.kind]) is not None)
            if idx is not None:
                g.wield(idx)
        elif act == "takeoff":
            slots = [s for s in EQUIP_SLOTS if p.equip[s]]
            if not slots:
                self.flash_msg("You are not wearing anything.")
            else:
                r = self.menu("Take off which item?", [f"{SLOT_NAMES[s]}: {g.items.name(p.equip[s])}" for s in slots])
                if r is not None:
                    g.takeoff(slots[r])
        elif act == "drop":
            idx = self.item_prompt("Drop which item?", lambda it: True)
            if idx is not None:
                it = p.inv[idx]
                qty = None
                if it.qty > 1:
                    self.prompt_line(f"Drop how many? (1-{it.qty}, Enter = all) ")
                    s = self.text_input_inline(f"Drop how many? (1-{it.qty}, Enter = all) ")
                    qty = int(s) if s.isdigit() else None
                g.drop(idx, qty)
        elif act == "quaff":
            idx = self.item_prompt("Quaff which potion?", lambda it: c.kinds[it.kind]["type"] == "potion")
            if idx is not None:
                g.quaff(idx)
        elif act == "read":
            idx = self.item_prompt("Read which?", lambda it: c.kinds[it.kind]["type"] in
                                   ("scroll", "journal", "manuscript", "book") or
                                   c.kinds[it.kind].get("readable") or c.kinds[it.kind].get("desc"))
            if idx is not None:
                it = p.inv[idx]
                target = None
                if c.kinds[it.kind]["type"] == "scroll" and g.item_needs_target(it.kind):
                    target = self.target_point()
                    if target is None:
                        return
                g.read(idx, target=target)
        elif act == "aim":
            idx = self.item_prompt("Aim which wand?", lambda it: c.kinds[it.kind]["type"] == "wand")
            if idx is not None:
                it = p.inv[idx]
                target = None
                if it.kind not in g.aware or g.item_needs_target(it.kind):
                    target = self.target_point()
                    if target is None:
                        return
                g.aim(idx, target)
        elif act == "cast":
            self.cast_menu()
        elif act == "fire":
            if not p.equip.get("bow"):
                self.flash_msg("You have nothing to fire with.")
                return
            target = self.target_point()
            if target:
                g.fire(target)
        elif act == "open":
            self.flash_msg("Doors open when you walk into them.")
        elif act == "close":
            r = self.direction_prompt(False)
            if r:
                g.close_door(r[1], r[2])
        elif act == "disarm":
            r = self.direction_prompt(False)
            if r:
                g.disarm(r[1], r[2])
        elif act == "attack":
            r = self.direction_prompt(False)
            if r:
                g.force_attack(r[1], r[2])
        elif act == "down":
            g.take_stairs(True)
        elif act == "up":
            g.take_stairs(False)
        elif act == "look":
            self.look()
        elif act == "inspect":
            self.inspect_item()
        elif act == "map":
            self.level_map()
        elif act == "character":
            self.character_sheet()
        elif act == "journal":
            self.lore_journal()
        elif act == "messages":
            self.message_history()
        elif act == "help":
            self.pager("Commands", HELP + ["", ""] + symbol_legend(c), "white")
        elif act == "symbol":
            self.prompt_line("Identify which symbol? ")
            k = self.getkey()
            if k != "ESC" and len(k) == 1:
                found = describe_symbol(c, k)
                self.flash_msg(f"'{k}': " + (" / ".join(found) if found else "nothing you'll see on the map."))
        elif act == "save":
            g.save()
            self.flash_msg("Game saved.", "bright_green")
        elif act == "save_quit":
            g.save()
            return "quit"
        elif act == "quit":
            if self.confirm("Abandon this character forever? (y/n)"):
                g.die("abandoning the quest")
                g.permadeath = True
        elif act == "redraw":
            self.scr.clear()
        return None

    def text_input_inline(self, prompt):
        buf = ""
        while True:
            self.prompt_line(prompt + buf)
            k = self.getkey()
            if k == "ENTER":
                return buf
            if k == "ESC":
                return ""
            if k in ("KEY_BACKSPACE", "^H"):
                buf = buf[:-1]
            elif k.isdigit():
                buf += k

    def cast_menu(self):
        g = self.g
        p = g.player
        if not g.c.classes[p.cls].get("realm"):
            self.flash_msg("You cannot cast spells.")
            return
        avail = g.available_spells()
        if not avail:
            self.flash_msg("You have no spellbooks you can use.")
            return
        rows, cols = [], []
        for a in avail:
            sp = a["spell"]
            rows.append(f"{sp['name']:<24} L{a['req']:<3} {a['mana']:>3}mp {a['fail']:>3}%  {sp.get('desc', '')}")
            cols.append("white" if a["ok"] and a["mana"] <= p.mp else "grey")
        r = self.menu(f"Cast which spell? (MP {p.mp}/{p.mmp})", rows, cols)
        if r is None:
            return
        sp = avail[r]["spell"]
        target = None
        if g.spell_needs_target(sp):
            target = self.target_point()
            if target is None:
                return
        g.cast(sp["id"], target=target)

    def run_dir(self, dx, dy):
        g = self.g
        g.disturb = False
        prev = None
        for steps in range(200):
            p = g.player
            lv = g.level
            nx, ny = p.x + dx, p.y + dy
            if not lv.walkable(nx, ny) or lv.monster_at(nx, ny):
                # corridor following: exactly one open way forward
                if steps == 0:
                    if lv.tile(nx, ny) == "+" or lv.monster_at(nx, ny):
                        g.move(dx, dy)
                    return
                opts = []
                for ddx in (-1, 0, 1):
                    for ddy in (-1, 0, 1):
                        if (ddx, ddy) == (0, 0) or (ddx, ddy) == (-dx, -dy):
                            continue
                        x2, y2 = p.x + ddx, p.y + ddy
                        if prev and max(abs(x2 - prev[0]), abs(y2 - prev[1])) <= 1:
                            continue
                        if lv.walkable(x2, y2) and not lv.monster_at(x2, y2):
                            opts.append((ddx, ddy))
                if len(opts) != 1:
                    return
                dx, dy = opts[0]
                nx, ny = p.x + dx, p.y + dy
            if lv.tile(nx, ny) in "1234567" and lv.depth == 0 and steps > 0:
                return
            tr = lv.traps.get(f"{nx},{ny}")
            if tr and tr["found"]:
                return
            prev = (p.x, p.y)
            g.move(dx, dy)
            if g.dead or g.level is not lv or g.disturb or g.pending:
                return
            t = lv.tile(p.x, p.y)
            if lv.items_at(p.x, p.y) or t in "<>&" or f"{p.x},{p.y}" in lv.features:
                return
            # stop at room entrances and junctions
            if steps > 0:
                open_n = sum(1 for ddx in (-1, 0, 1) for ddy in (-1, 0, 1)
                             if (ddx or ddy) and lv.walkable(p.x + ddx, p.y + ddy))
                if lv.room_at(p.x, p.y) is None and open_n > 3:
                    return
            if steps % 4 == 3:
                self.show_messages(g.take_messages())
                self.render()

    def rest(self):
        g = self.g
        g.disturb = False
        if not g.can_rest():
            self.flash_msg("You have no need to rest." if not any(
                g.monster_visible(m) and m.hostile for m in g.level.monsters)
                else "You cannot rest with enemies in view.")
            return
        n = 0
        while g.can_rest() and not g.disturb and not g.dead and n < 2000:
            g.rest()
            n += 1
            if g.pending:
                break
            if n % 25 == 0:
                self.render()

    def death_screen(self):
        g = self.g
        p = g.player
        lines = ["", "                 _______________",
                 "                /               \\",
                 "               /      REST       \\",
                 "              /        IN         \\",
                 "             /       PEACE         \\",
                 "            |                       |",
                 f"            | {p.name[:21]:^21} |",
                 f"            | {('the ' + g.c.classes[p.cls]['name'])[:21]:^21} |",
                 f"            | {('Level ' + str(p.level))[:21]:^21} |",
                 f"            | {('Depth ' + str(p.depth))[:21]:^21} |",
                 "            |                       |",
                 f"            | {('Killed by')[:21]:^21} |",
                 f"            | {g.death_cause[:21]:^21} |",
                 "            |                       |",
                 "           _|_______________________|_", ""]
        if g.permadeath:
            Game.delete_save()
            lines += ["Your story ends here. The bells of Eldrath keep ringing."]
            self.pager("You have died.", lines, "white")
            return
        lines += ["This was not a permadeath game. You can return to the start of the",
                  "level where you fell, as you were when you arrived."]
        self.pager("You have died.", lines, "white")
        if os.path.exists(Game.save_path()) and self.confirm("Restore your last level-entry save? (y/n)"):
            self.g = Game.load()
            self.g.msg("You wake, gasping, as if from a dream of dying.", "bright_magenta")
            self.main_loop()
        else:
            Game.delete_save()
