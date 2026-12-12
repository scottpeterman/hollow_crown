"""A simple autoplayer that drives the engine headlessly.

Used by the tests to exercise combat, AI, items, spells, levels, dialogs and
endings across the whole campaign. Not a good player - a thorough one.
"""
import os
import sys
from collections import deque

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from hollowcrown.game import DIRS, Game  # noqa: E402


class Bot:
    def __init__(self, game, god=False, verbose=False):
        self.g = game
        self.g.god_mode = god
        self.verbose = verbose
        self.events = []
        self.stuck = 0
        self.last_pos = None
        self.level_turns = 0

    # --------------------------------------------------------------
    def drain(self):
        g = self.g
        while g.pending:
            ev = g.pending.pop(0)
            self.events.append(ev["type"])
            if ev["type"] == "dialog":
                title, text, choices = g.dialog_view(ev["id"])
                if choices:
                    # prefer the least corrupting, non-hostile choice
                    dlg = g.c.story["dialogs"][ev["id"]]

                    def score(c):
                        eff = dlg["choices"][c[0]].get("effects", {})
                        return (eff.get("hostile", False), dlg["choices"][c[0]].get("next") == ev["id"],
                                eff.get("corruption", 0))
                    best = min(choices, key=score)
                    g.choose(ev["id"], best[0], ev.get("speaker"))
            elif ev["type"] == "shop":
                pass
        g.take_messages()

    def path_to(self, goal_fn, allow_unknown=False):
        g = self.g
        lv = g.level
        p = g.player
        start = (p.x, p.y)
        prev = {start: None}
        q = deque([start])
        while q:
            cur = q.popleft()
            if cur != start and goal_fn(*cur):
                path = []
                while cur != start:
                    path.append(cur)
                    cur = prev[cur]
                return path[::-1]
            for dx, dy in DIRS:
                nx, ny = cur[0] + dx, cur[1] + dy
                if (nx, ny) in prev or not lv.in_bounds(nx, ny):
                    continue
                if not (lv.seen[ny][nx] or allow_unknown):
                    continue
                t = lv.tile(nx, ny)
                if not (lv.walkable(nx, ny) or t == "+"):
                    continue
                tr = lv.traps.get(f"{nx},{ny}")
                if tr and tr["found"] and not goal_fn(nx, ny):
                    continue
                if t in "1234567" and lv.depth == 0:
                    continue
                prev[(nx, ny)] = cur
                q.append((nx, ny))
        return None

    def step_toward(self, path):
        g = self.g
        p = g.player
        nx, ny = path[0]
        g.move(nx - p.x, ny - p.y)

    def act(self):
        g = self.g
        p = g.player
        lv = g.level
        self.drain()
        if g.dead or g.won:
            return False
        self.level_turns += 1
        # heal
        if p.hp < p.mhp * 0.35:
            for i, it in enumerate(p.inv):
                if g.c.kinds[it.kind]["type"] == "potion" and it.kind in (
                        "cure_light", "cure_serious", "cure_critical", "healing"):
                    g.quaff(i)
                    return True
        if p.hp < p.mhp * 0.3 and g.nearest_target():
            for i, it in enumerate(p.inv):
                if it.kind == "phase_door":
                    g.read(i)
                    return True
        if p.depth > 0 and p.hp < p.mhp * 0.25 and p.recall == 0:
            for i, it in enumerate(p.inv):
                if it.kind == "word_of_recall":
                    g.read(i)
                    return True
        if g.nearest_target() is None and (p.hp < p.mhp * 0.9 or p.mp < p.mmp * 0.7) and g.can_rest():
            g.rest()
            return True
        if "afraid" in p.effects and not g.derived["fear_immune"]:
            for i, it in enumerate(p.inv):
                if it.kind in ("heroism", "cure_serious", "cure_critical", "healing"):
                    g.quaff(i)
                    return True
            g.rest()
            return True
        # adjacent hostile -> attack
        for m in lv.monsters:
            if m.hp > 0 and m.hostile and max(abs(m.x - p.x), abs(m.y - p.y)) == 1:
                g.move(m.x - p.x, m.y - p.y)
                return True
        target = g.nearest_target()
        if target:
            # try a bolt spell
            for a in g.available_spells():
                sp = a["spell"]
                if a["ok"] and a["mana"] <= p.mp and g.spell_needs_target(sp):
                    g.cast(sp["id"], target=target)
                    return True
            # fire if we have a bow
            if p.equip.get("bow") and any(g.c.kinds[i.kind]["type"] == "ammo" for i in p.inv):
                g.fire(target)
                return True
            path = self.path_to(lambda x, y: (x, y) == target, allow_unknown=True)
            if path:
                self.step_toward(path)
                return True
        # pick up items here
        if lv.items_at(p.x, p.y) and len(p.inv) < 20:
            g.pickup()
            return True
        # town: shop for potions, then head for the stairs
        if lv.depth == 0 and not getattr(self, "_shopped", False):
            self._shopped = True
            for _ in range(6):
                stock = g.stores.get("fenwick", [])
                idx = next((i for i, it in enumerate(stock) if it.kind == "cure_light"), None)
                if idx is None or p.gold < g.buy_price("fenwick", stock[idx]) + 20:
                    break
                g.buy("fenwick", idx)
        if lv.depth > 0:
            self._shopped = False
        if lv.depth == 0:
            path = self.path_to(lambda x, y: lv.tile(x, y) == ">", allow_unknown=True)
            if path:
                if len(path) == 0:
                    g.take_stairs(True)
                else:
                    self.step_toward(path)
                return True
        if lv.tile(p.x, p.y) == ">" and (self.level_turns > 400 or self.explored()) and \
                (self.g.god_mode or p.level >= lv.depth * 0.8):
            self.level_turns = 0
            g.take_stairs(True)
            return True
        # items nearby
        path = self.path_to(lambda x, y: bool(lv.items_at(x, y)) and len(p.inv) < 20)
        if path and len(path) < 25:
            self.step_toward(path)
            return True
        # explore
        if self.level_turns < 400:
            path = self.path_to(lambda x, y: self.frontier(x, y))
            if path:
                self.step_toward(path)
                return True
        if self.g.god_mode or p.level >= lv.depth * 0.8:
            path = self.path_to(lambda x, y: lv.tile(x, y) == ">", allow_unknown=True)
            if path:
                self.step_toward(path)
                return True
            if lv.tile(p.x, p.y) == ">":
                self.level_turns = 0
                g.take_stairs(True)
                return True
        else:
            # under-levelled: take the up stairs to get a fresh level at the same depth band
            path = self.path_to(lambda x, y: lv.tile(x, y) in "<>", allow_unknown=True)
            if path:
                self.step_toward(path)
                return True
            if lv.tile(p.x, p.y) == "<":
                self.level_turns = 0
                g.take_stairs(False)
                return True
            if lv.tile(p.x, p.y) == ">":
                self.level_turns = 0
                g.take_stairs(True)
                return True
        g.rest()
        return True

    def explored(self):
        return self.path_to(lambda x, y: self.frontier(x, y)) is None

    def frontier(self, x, y):
        lv = self.g.level
        if not lv.walkable(x, y) and lv.tile(x, y) != "+":
            return False
        for dx, dy in DIRS:
            nx, ny = x + dx, y + dy
            if lv.in_bounds(nx, ny) and not lv.seen[ny][nx]:
                return True
        return False

    def run(self, max_turns=20000, stop_depth=None):
        for _ in range(max_turns):
            if not self.act():
                break
            if stop_depth and self.g.player.depth >= stop_depth:
                break
        self.drain()
        return self.g


if __name__ == "__main__":
    import time
    seed = int(sys.argv[1]) if len(sys.argv) > 1 else 7
    cls = sys.argv[2] if len(sys.argv) > 2 else "warrior"
    god = "--god" in sys.argv
    g = Game(seed)
    g.new_game("Bot", cls)
    t = time.time()
    b = Bot(g, god=god)
    b.run(int(os.environ.get("TURNS", "20000")))
    p = g.player
    print(f"class={cls} seed={seed} depth={p.depth} max={p.max_depth} lvl={p.level} "
          f"kills={p.kills} turn={g.turn} dead={g.dead} cause={g.death_cause!r} "
          f"won={g.won} ending={g.ending} corr={p.corruption:.1f} t={time.time()-t:.1f}s")
