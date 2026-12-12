"""Minimal stand-in for the parts of curses the Hollow Crown UI uses.

The generated web UI imports this module as `curses`. A Screen keeps a cell
buffer (char, colour, flags, tag) and hands a snapshot to the browser on every
refresh(). Input arrives from the browser through Screen.push_key().
"""
import asyncio
import json

COLORS = 256
COLOR_PAIRS = 256
A_BOLD = 1 << 16
A_REVERSE = 1 << 17
A_NORMAL = 0
KEY_RESIZE = -1000


class error(Exception):
    pass


_pairs = {}


def start_color():
    pass


def use_default_colors():
    pass


def curs_set(n):
    if _screen is not None:
        _screen.cursor_on = bool(n)


def init_pair(pair, fg, bg):
    _pairs[pair] = fg


def color_pair(n):
    return n << 8


def keyname(k):
    return str(k).encode("ascii")


async def napms(ms):
    await asyncio.sleep(ms / 1000.0)


_screen = None


class Screen:
    """A rows x cols cell grid. present(payload) is the browser callback."""

    def __init__(self, rows, cols, present):
        global _screen
        _screen = self
        self.rows = rows
        self.cols = cols
        self.present = present
        self.cursor_on = False
        self.cursor = None
        self.player_pos = None
        self.mode = "crt"
        self.on_wait = None
        self._keys = []
        self._waiter = None
        self.erase()

    # --- curses window API -------------------------------------------
    def keypad(self, flag):
        pass

    def getmaxyx(self):
        return self.rows, self.cols

    def erase(self):
        n = self.rows * self.cols
        self.chars = [" "] * n
        self.attrs = [0] * n
        self.tags = {}
        self.cursor = None
        self.player_pos = None

    clear = erase

    def addstr(self, y, x, s, attr=0):
        if y < 0 or y >= self.rows:
            raise error("row out of range")
        base = y * self.cols
        for i, ch in enumerate(s):
            cx = x + i
            if cx < 0:
                continue
            if cx >= self.cols:
                break
            self.chars[base + cx] = ch
            self.attrs[base + cx] = attr
            self.tags.pop(base + cx, None)
        if self.cursor_on:
            self.cursor = (y, min(self.cols - 1, x + len(s)))

    def tag(self, y, x, key, wide):
        if 0 <= y < self.rows and 0 <= x < self.cols:
            self.tags[y * self.cols + x] = (key, wide)

    def refresh(self):
        fg = []
        for a in self.attrs:
            pair = (a >> 8) & 0xFF
            code = _pairs.get(pair, 7) & 15
            if a & A_REVERSE:
                code |= 16
            if a & A_BOLD:
                code |= 32
            fg.append(chr(48 + code))
        payload = {
            "rows": self.rows, "cols": self.cols, "mode": self.mode,
            "text": "".join(self.chars), "attr": "".join(fg),
            "tags": [[i, k, 1 if w else 0] for i, (k, w) in self.tags.items()],
            "cursor": list(self.cursor) if (self.cursor_on and self.cursor) else None,
            "player": list(self.player_pos) if self.player_pos else None,
        }
        self.present(json.dumps(payload))

    noutrefresh = refresh

    # --- input -------------------------------------------------------------
    def push_key(self, k):
        if self._waiter is not None and not self._waiter.done():
            self._waiter.set_result(k)
            self._waiter = None
        else:
            self._keys.append(k)

    async def get_wch(self):
        if self._keys:
            return self._keys.pop(0)
        self._waiter = asyncio.get_event_loop().create_future()
        return await self._waiter
