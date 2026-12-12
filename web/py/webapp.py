"""Browser front end: the generated async UI plus icon-mode tagging.

start() is called from web/hc.js inside Pyodide. The engine is untouched;
webui_gen.UI is ui.py converted to async by tools/build_web.py.
"""
import asyncio
import os
import sys
import traceback

from . import webcurses
from .itemgen import FLAVORED
from .webui_gen import ITEM_LEGEND, SIDEBAR, TERRAIN_LEGEND, UI

# icon shown for each item line in the help key (one representative per glyph)
ITEM_LEGEND_KEYS = {
    "|": "k:long_sword", "\\": "k:mace", "/": "k:battle_axe", "}": "k:long_bow", "{": "k:arrow",
    "(": "k:soft_leather", "[": "k:chain_mail", ")": "k:kite_shield", "]": "k:iron_helm",
    "~": "k:lantern", "=": "f:ring", '"': "f:amulet", "!": "f:potion", "?": "f:scroll", "-": "f:wand",
    "*": "k:royal_seal_1", "$": "k:gold",
}

_current = None
_screen = None


class WebUI(UI):
    def __init__(self, scr, start_level=None, **kw):
        self.start_level = start_level
        self._tag = None
        self._notag = False
        self._legend = None
        self._idle = False
        self._want_mode = scr.mode
        self.icon = scr.mode == "icons"
        self.map_drawn = False
        super().__init__(scr, **kw)

    # --- icon mode geometry ---------------------------------------------------
    def _mx(self, v):
        return SIDEBAR + 1 + (2 * v if self.icon else v)

    def camera(self):
        cx, cy, vw, vh = super().camera()
        if not self.icon:
            return cx, cy, vw, vh
        g = self.g
        h, w = self.scr.getmaxyx()
        vw = (w - SIDEBAR - 1) // 2
        lv, p = g.level, g.player
        cx = 0 if lv.width <= vw else max(0, min(lv.width - vw, p.x - vw // 2))
        return cx, cy, vw, vh

    # --- tagging map cells with what is there -------------------------------------
    def glyph_at(self, x, y):
        ch, col = super().glyph_at(x, y)
        self._tag = self._identity(x, y, ch) if self.icon else None
        return ch, col

    def _identity(self, x, y, ch):
        g = self.g
        lv, p = g.level, g.player
        if (x, y) == (p.x, p.y):
            return "p:" + p.cls
        mm = getattr(self, "_mon", None)
        m = mm.get((x, y)) if mm is not None else lv.monster_at(x, y)
        if m and (g.monster_visible(m) or m.uid in g.sensed):
            return "m:" + m.mid
        if not lv.seen[y][x]:
            return None
        items = lv.items.get(f"{x},{y}")
        if items and (x, y) in g.visible:
            it = items[-1]
            k = g.c.kinds[it.kind]
            if k["type"] in FLAVORED:
                return "f:" + k["type"]
            return "k:" + it.kind
        tr = lv.traps.get(f"{x},{y}")
        if tr and tr["found"]:
            return "trap"
        return "t:" + ch

    def put(self, y, x, s, color="white", extra=0):
        super().put(y, x, s, color, extra)
        if self._legend and s in self._legend:
            for off, key in self._legend[s]:
                self.scr.tag(y, x + off, key, True)
            return
        tag, self._tag = self._tag, None
        if not self.icon or self._notag or len(s) != 1:
            return
        h, w = self.scr.getmaxyx()
        if 1 <= y <= h - 2 and x >= SIDEBAR + 1:
            self.scr.tag(y, x, tag or ("g:" + s), True)

    async def create_character(self):
        ok = await super().create_character()
        if ok and self.start_level:
            # ?level=N: drop a new character straight onto depth N (a testing shortcut)
            last = max(a["max_depth"] for a in self.g.c.acts)
            depth = max(1, min(last, self.start_level))
            self.g.change_level(depth, "down")
            self.g.save()
            self.msg_line = self.g.take_messages()
        return ok

    def render_sidebar(self):
        super().render_sidebar()
        # render() calls this after drawing the map and before refresh(): note where the player is
        p = self.g.player
        cx, cy, vw, vh = self.camera()
        self.scr.player_pos = (1 + p.y - cy, self._mx(p.x - cx))
        if not self.icon:
            return
        # the rows UI.render_sidebar used for its visible-monster list
        for yy, m in getattr(self, "sidebar_rows", []):
            self.scr.tag(yy, 0, "m:" + m.mid, True)

    def _legend_keys(self):
        """Help-screen key line -> [(column offset, icon)], built as symbol_legend() writes the lines."""
        c = self.g.c if self.g else None
        keys = {}
        for g, d in TERRAIN_LEGEND:
            line = f"  {g:<4} {d}"
            if g == "0 o":
                keys[line] = [(2, "t:0"), (4, "t:o")]
                continue
            if len(g) != 1:
                continue
            if g == "@":
                key = "p:" + (self.g.player.cls if self.g else "warrior")
            elif g == "^":
                key = "trap"
            else:
                key = "t:" + g
            keys[line] = [(2, key)]
        for g, d in ITEM_LEGEND:
            if g in ITEM_LEGEND_KEYS:
                keys[f"  {g:<4} {d}"] = [(2, ITEM_LEGEND_KEYS[g])]
        if c is not None:
            from .webui_gen import MONSTER_KINDS
            seen = set()
            for m in c.monsters.values():
                g = m["glyph"]
                if g in seen:
                    continue
                seen.add(g)
                keys[f"  {g:<4} {MONSTER_KINDS.get(g, 'creature')}"] = [(2, "m:" + m["id"])]
        return keys

    async def dispatch(self, act):
        if act == "help" and self.icon:
            self._legend = self._legend_keys()
            try:
                return await super().dispatch(act)
            finally:
                self._legend = None
        return await super().dispatch(act)

    def render(self):
        super().render()
        if self.g is not None:
            self.map_drawn = True

    async def level_map(self):
        self._notag = True
        try:
            await super().level_map()
        finally:
            self._notag = False

    async def _yield(self):
        await asyncio.sleep(0.01)

    # --- renderer switching ---------------------------------------------------------
    def request_mode(self, mode):
        self._want_mode = mode
        self._apply_mode(idle=self._idle)

    def _apply_mode(self, idle):
        if self._want_mode == self.scr.mode:
            return
        if self.map_drawn and not idle:
            return  # a menu is over the map: switch when it closes
        self.scr.mode = self._want_mode
        self.icon = self._want_mode == "icons"
        if self.map_drawn:
            self.render()
        else:
            self.scr.refresh()

    async def getkey(self):
        caller = sys._getframe(1).f_code.co_name
        self._idle = caller == "main_loop"
        self._apply_mode(self._idle)
        if self.scr.on_wait is not None:
            self.scr.on_wait(caller)  # lets the touch UI know what kind of input is wanted
        try:
            return await super().getkey()
        finally:
            self._idle = False


def _erase_hook(scr):
    orig = scr.erase

    def erase():
        orig()
        if _current is not None:
            _current.map_drawn = False
    scr.erase = erase
    scr.clear = erase


def push_key(k):
    if _screen is not None:
        _screen.push_key(k)


def set_mode(mode):
    if _current is not None:
        _current.request_mode(mode)
    elif _screen is not None:
        _screen.mode = mode


async def start(present, rows=32, cols=100, mode="crt", seed=None, name=None, cls=None, no_anim=False,
                level=None, on_wait=None):
    global _current, _screen
    seed = seed if isinstance(seed, int) else None
    name = name if isinstance(name, str) and name else None
    cls = cls if isinstance(cls, str) and cls else None
    level = level if isinstance(level, int) and level > 0 else None
    scr = webcurses.Screen(rows, cols, present)
    scr.mode = mode
    scr.on_wait = on_wait
    _screen = scr
    _erase_hook(scr)
    while True:
        try:
            _current = WebUI(scr, start_level=level, seed=seed, no_anim=no_anim, name=name, cls=cls)
            await _current.run()
            name = cls = level = None  # URL presets apply to the first game only
        except Exception:
            lines = traceback.format_exc().splitlines()
            scr.erase()
            scr.addstr(0, 0, "The Hollow Crown hit an error. Please send this screen to Scott."[:cols],
                       webcurses.color_pair(2))
            for i, ln in enumerate(lines[-(rows - 3):]):
                scr.addstr(2 + i, 0, ln[:cols])
            scr.addstr(rows - 1, 0, "Press any key to return to the title screen.")
            scr.refresh()
            await scr.get_wch()
        _current = None
