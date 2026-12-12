"""Game engine: state, turn loop, movement, inventory, levels, persistence.

The engine has no curses dependency. The UI (ui.py) and the test bot both
drive it through the public action methods and drain `self.pending` for
modal events (pagers, dialogs, shops, endings).
"""
import json
import os
import random

from .ai import AIMixin
from .combat import CombatMixin
from .data import content
from .entities import (EQUIP_SLOTS, INV_MAX, Item, Monster, Player, roll)
from .fov import compute_fov
from .itemgen import FLAVORED, STACKABLE, ItemFactory, kind_slot
from .magic import MagicMixin
from .narrative import NarrativeMixin
from .populate import generate_level
from .town import TownMixin

SAVE_VERSION = 1
DIRS = {(-1, -1), (0, -1), (1, -1), (-1, 0), (1, 0), (-1, 1), (0, 1), (1, 1)}
TYPE_ORDER = ["quest", "weapon", "bow", "ammo", "armor", "light", "ring", "amulet",
              "book", "potion", "scroll", "wand", "journal", "manuscript"]


def data_home():
    base = os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")
    path = os.path.join(base, "hollow_crown")
    os.makedirs(path, exist_ok=True)
    return path


def xp_for_level(lvl):
    if lvl <= 1:
        return 0
    n = lvl - 1
    return int(10 * n ** 2.2 + 0.02 * n ** 4.2)


MAX_LEVEL = 50


class Game(CombatMixin, AIMixin, MagicMixin, NarrativeMixin, TownMixin):
    def __init__(self, seed=None):
        self.c = content()
        self.seed = seed if seed is not None else random.randrange(1, 1 << 30)
        self.rng = random.Random(self.seed)
        self.items = ItemFactory(self)
        self.player = None
        self.level = None
        self.flags = {}
        self.turn = 0
        self.tick = 0
        self.messages = []      # [(text, color)] since last UI flush
        self.history = []       # last 300 messages
        self.pending = []       # modal events for the UI
        self.flavor_map = {}
        self.aware = set()
        self.artifacts_made = []
        self.lore_read = []
        self.visible = set()
        self.los = set()
        self.sensed = set()
        self.detected = set()
        self.flow = {}
        self.dead = False
        self.death_cause = ""
        self.won = False
        self.ending = None
        self.permadeath = True
        self.gen_count = 0
        self.stores = {}
        self.purify_count = 0
        self.disturb = False
        self.derived = {}
        self.uniques_killed = []
        self.visited_depths = []
        self.regen_acc = 0.0
        self.mregen_acc = 0.0
        self.needs_save = False
        self.seen_monster_uids = set()
        self.god_mode = False

    # ------------------------------------------------------------------
    # messages / events
    # ------------------------------------------------------------------
    def msg(self, text, color="white"):
        self.messages.append((text, color))
        self.history.append((text, color))
        if len(self.history) > 300:
            self.history = self.history[-300:]

    def take_messages(self):
        m = self.messages
        self.messages = []
        return m

    def pager(self, title, lines, color="white"):
        self.pending.append({"type": "pager", "title": title, "lines": list(lines),
                             "color": color})

    # ------------------------------------------------------------------
    # new game
    # ------------------------------------------------------------------
    def new_game(self, name, cls_id, permadeath=True):
        cls = self.c.classes[cls_id]
        p = Player(name, cls_id)
        self.player = p
        self.permadeath = permadeath
        p.stats = {s: v + self.rng.randint(-1, 1) for s, v in cls["stats"].items()}
        p.hp_rolls = [cls["hit_die"]]
        p.gold = 150 + self.rng.randint(0, 100)
        self._assign_flavors()
        for entry in cls["kit"]:
            kid = entry["kind"]
            it = self.items.make(kid, 0, magic=False, qty=entry.get("qty", 1))
            it.identified = True
            if self.c.kinds[kid]["type"] in FLAVORED:
                self.aware.add(kid)
            self.add_to_inv(it, quiet=True)
        # auto-equip starting gear
        for it in list(p.inv):
            if kind_slot(self.c.kinds[it.kind]):
                slot = self._slot_for(it)
                if slot and p.equip[slot] is None:
                    p.inv.remove(it)
                    p.equip[slot] = it
        p.corruption = float(cls.get("start_corruption", 0))
        self.calc()
        p.hp = p.mhp
        p.mp = p.mmp
        self.learn_spells(quiet=True)
        story = self.c.story["intro"]
        self.pager(story["title"], story["lines"], "yellow")
        self.change_level(0, "new")
        self.msg(f"Welcome to Ashwick, {p.name} the {cls['name']}.", "yellow")

    def _assign_flavors(self):
        groups = {}
        for k in self.c.kinds.values():
            if k["type"] in FLAVORED:
                groups.setdefault(k["type"], []).append(k["id"])
        for t, kinds in groups.items():
            names = list(self.c.flavors[t])
            if t == "scroll":
                names = [self._scroll_title() for _ in kinds]
            self.rng.shuffle(names)
            for kid, name in zip(sorted(kinds), names):
                self.flavor_map[kid] = name

    def _scroll_title(self):
        syl = ["ash", "vel", "dra", "kor", "mun", "eth", "zul", "ira", "noth",
               "bel", "qua", "tor", "sil", "gar", "om", "ryn", "xi", "hal"]
        return " ".join("".join(self.rng.choice(syl) for _ in range(self.rng.randint(1, 3)))
                        for _ in range(self.rng.randint(1, 2)))

    # ------------------------------------------------------------------
    # derived stats
    # ------------------------------------------------------------------
    def calc(self):
        p = self.player
        c = self.c
        cls = c.classes[p.cls]
        st = dict(p.stats)
        d = {"ac": 0, "to_h": 0, "to_d": 0, "light": 0, "resist": set(),
             "see_invis": False, "speed": 10, "stealth": cls["stealth"], "slay": {},
             "regen": False, "free_act": False, "magic_bonus": 0, "corrupt_rate": 0.0,
             "severance": False, "reveal_undead": False, "bow_to_h": 0, "bow_to_d": 0,
             "fear_immune": False}
        for slot, it in p.equip.items():
            if not it:
                continue
            k = c.kinds[it.kind]
            srcs = [k]
            if it.ego:
                srcs.append(c.egos[it.ego])
            if it.artifact:
                srcs.append(c.artifacts[it.artifact])
            d["ac"] += k.get("ac", 0) + it.to_a
            if slot == "bow":
                d["bow_to_h"] += it.to_h
                d["bow_to_d"] += it.to_d
            elif slot == "weapon":
                d["to_h"] += it.to_h
                d["to_d"] += it.to_d
            else:
                d["to_h"] += it.to_h
                d["to_d"] += it.to_d
            if slot == "light":
                d["light"] = max(d["light"], k.get("radius", 1))
            for s in srcs:
                for r in s.get("resist", []):
                    d["resist"].add(r)
                for stt, v in s.get("stats", {}).items():
                    st[stt] = st.get(stt, 10) + v
                d["light"] = max(d["light"], s.get("light", 0))
                d["speed"] += s.get("speed", 0)
                d["stealth"] += s.get("stealth", 0)
                for flag, mult in s.get("slay", {}).items():
                    d["slay"][flag] = max(d["slay"].get(flag, 1), mult)
                for f in ("see_invis", "regen", "free_act", "severance", "reveal_undead",
                          "fear_immune"):
                    if s.get(f):
                        d[f] = True
                d["corrupt_rate"] += s.get("corrupt_rate", 0)
                d["magic_bonus"] += s.get("magic_bonus", 0)
        eff = p.effects
        if "bless" in eff:
            d["to_h"] += 10
            d["ac"] += 5
        if "shield" in eff:
            d["ac"] += 30
        if "hero" in eff:
            d["to_h"] += 12
            d["fear_immune"] = True
        if "haste" in eff:
            d["speed"] += 10
        if "slow" in eff:
            d["speed"] -= 5
        if "see_invis" in eff:
            d["see_invis"] = True
        for r in ("fire", "cold", "poison", "dark", "elec", "acid"):
            if f"resist_{r}" in eff:
                d["resist"].add(r)
        bear = "bear_form" in eff
        if bear:
            st["str"] = st.get("str", 10) + 4
            d["ac"] += 15
            d["to_d"] += 3 + p.level // 4
        if cls.get("bold_level") and p.level >= cls["bold_level"]:
            d["fear_immune"] = True
        stage = c.corruption_stage(p.corruption)
        if stage.get("fear_immune"):
            d["fear_immune"] = True
        d["stage"] = stage
        # stat effects
        d["to_d"] += (st["str"] - 10) // 2
        d["to_h"] += (st["dex"] - 10)
        d["ac"] += max(-3, (st["dex"] - 10) // 2)
        d["melee_skill"] = int(cls["melee"] + cls["melee_lvl"] * p.level)
        d["bow_skill"] = int(cls["bows"] + cls["bows_lvl"] * p.level)
        d["device_skill"] = int(cls["device"] + cls["device_lvl"] * p.level + (st["int"] - 10) * 2)
        d["save"] = min(95, cls["save"] + int(cls["save_lvl"] * p.level))
        d["search"] = cls["search"] + p.level // 2
        blows = 1 + (1 if st["dex"] >= 16 else 0) + (1 if st["dex"] >= 20 else 0)
        blows += sum(1 for lv in cls.get("blow_levels", []) if p.level >= lv)
        if bear:
            blows += 1
        d["blows"] = min(6, blows)
        d["crit"] = cls.get("crit", 5) + p.level // 3
        d["shots"] = 1 + sum(1 for lv in cls.get("shot_levels", []) if p.level >= lv)
        d["stats"] = st
        # hit points
        con_b = (st["con"] - 10) // 3
        mhp = 12 + sum(p.hp_rolls) + p.level * con_b
        if bear:
            mhp = int(mhp * 1.25)
        mhp = int(mhp * stage.get("max_hp_mult", 1.0))
        p.mhp = max(5, mhp)
        # mana
        if cls.get("realm"):
            cst = st[cls["cast_stat"]]
            mod = 0.5 + max(0, cst - 8) * 0.12
            p.mmp = int(3 + p.level * mod * cls.get("mana_mult", 1.0))
        else:
            p.mmp = 0
        p.hp = min(p.hp, p.mhp)
        p.mp = min(p.mp, p.mmp)
        if self.level and self.level.depth == 0:
            d["light"] = max(d["light"], 1)
        self.derived = d
        return d

    # ------------------------------------------------------------------
    # levels
    # ------------------------------------------------------------------
    def change_level(self, depth, how):
        p = self.player
        old = p.depth
        self.gen_count += 1
        lv = generate_level(self, depth)
        self.level = lv
        p.depth = depth
        if depth > p.max_depth:
            p.max_depth = depth
        start = None
        for (kind, x, y, *rest) in lv.spawns:
            if kind == "player":
                start = (x, y)
        want = None
        if how == "down":
            want = "<"
        elif how == "up":
            want = ">"
        if depth == 0 and how in ("up",):
            want = ">"
        if want:
            cells = lv.floor_cells(want)
            if cells:
                start = self.rng.choice(cells)
        if start is None:
            start = lv.free_floor(self.rng) or (1, 1)
        p.x, p.y = start
        lv.spawns = []
        p.energy = 100
        self.detected = set()
        self.calc()
        self.compute_view()
        self.seen_monster_uids = {m.uid for m in lv.monsters if self.monster_visible(m)}
        if depth not in self.visited_depths:
            self.visited_depths.append(depth)
            self.on_first_visit(depth, old)
        self.on_enter_level(depth, old)
        self.needs_save = True

    # ------------------------------------------------------------------
    # vision
    # ------------------------------------------------------------------
    def compute_view(self):
        lv = self.level
        p = self.player
        self.los = compute_fov(p.x, p.y, 20, lv.transparent, lv.width, lv.height)
        rad = max(1, self.derived.get("light", 1))
        r2 = rad * rad
        vis = set()
        for (x, y) in self.los:
            if lv.lit[y][x] or (x - p.x) ** 2 + (y - p.y) ** 2 <= r2:
                vis.add((x, y))
        self.visible = vis
        for (x, y) in vis:
            lv.seen[y][x] = True
        # sense spirits (corruption stage II+)
        self.sensed = set()
        rad_s = self.derived["stage"].get("sense_spirits", 0)
        if rad_s:
            for m in lv.monsters:
                if m.hp > 0 and "undead" in self.c.monsters[m.mid]["flags"]:
                    if abs(m.x - p.x) <= rad_s and abs(m.y - p.y) <= rad_s:
                        self.sensed.add(m.uid)

    def monster_visible(self, m):
        if (m.x, m.y) not in self.visible:
            return m.uid in self.detected
        mdef = self.c.monsters[m.mid]
        if "invisible" in mdef["flags"]:
            if self.derived.get("see_invis"):
                return True
            if self.derived.get("reveal_undead") and "undead" in mdef["flags"]:
                return True
            return m.uid in self.detected
        return True

    def mname(self, m, cap=False, definite=True):
        mdef = self.c.monsters[m.mid]
        if not self.monster_visible(m):
            n = "it"
        elif "unique" in mdef["flags"]:
            n = mdef["name"]
        else:
            n = ("the " if definite else ("an " if mdef["name"][0] in "aeiou" else "a ")) + mdef["name"]
        return n[0].upper() + n[1:] if cap else n

    # ------------------------------------------------------------------
    # turn processing
    # ------------------------------------------------------------------
    def end_turn(self, cost=1.0):
        if self.dead or self.won:
            return
        p = self.player
        lv = self.level
        p.energy -= int(100 * cost)
        self.turn += 1
        self.player_turn_effects()
        if self.dead:
            return
        if self.level is not lv:
            return
        self.compute_flow()
        speed_p = max(2, self.derived["speed"])
        while p.energy < 100 and not self.dead and self.level is lv:
            self.tick += 1
            for m in list(lv.monsters):
                if m.hp <= 0:
                    continue
                m.energy += self.monster_speed(m)
                while m.energy >= 100 and m.hp > 0 and not self.dead and self.level is lv:
                    m.energy -= 100
                    self.monster_act(m)
            p.energy += speed_p
        lv.monsters = [m for m in lv.monsters if m.hp > 0]
        if self.dead:
            return
        self.detected = set() if self.turn % 1 == 0 and not self._keep_detect else self.detected
        self._keep_detect = False
        self.compute_view()
        newly = [m for m in lv.monsters if self.monster_visible(m)
                 and m.hp > 0 and m.uid not in self.seen_monster_uids and m.hostile]
        for m in newly:
            self.seen_monster_uids.add(m.uid)
            self.disturb = True
        if any(self.monster_visible(m) and m.hostile and m.sleep == 0 for m in lv.monsters):
            self.disturb = True

    _keep_detect = False

    def player_turn_effects(self):
        p = self.player
        d = self.derived
        changed = False
        for name in list(p.effects):
            p.effects[name] -= 1
            if name == "poison" and p.effects[name] >= 0:
                self.take_damage(1 + p.depth // 12, "poison", quiet=True)
                if self.dead:
                    return
            if p.effects[name] <= 0:
                del p.effects[name]
                changed = True
                if name in ("paralyzed", "afraid"):
                    p.effects[name + "_grace"] = 3 if name == "paralyzed" else 2
                end_msgs = self.c.corruption["effect_end"]
                if name in end_msgs:
                    self.msg(end_msgs[name], "grey")
        if changed:
            self.calc()
        # regeneration
        rate = 0.0035 + p.level * 0.00005
        if d["regen"]:
            rate *= 2
        if "poison" in p.effects:
            rate = 0
        self.regen_acc += p.mhp * rate + 0.08
        if self.regen_acc >= 1:
            gain = int(self.regen_acc)
            self.regen_acc -= gain
            p.hp = min(p.mhp, p.hp + gain)
        if p.mmp:
            self.mregen_acc += p.mmp * 0.006 + 0.05
            if self.mregen_acc >= 1:
                gain = int(self.mregen_acc)
                self.mregen_acc -= gain
                p.mp = min(p.mmp, p.mp + gain)
        # corruption from worn items
        if d["corrupt_rate"]:
            self.add_corruption(d["corrupt_rate"] / 1000.0, quiet=True)
        self.corruption_visions()
        if self.dead:
            return
        # word of recall
        if p.recall > 0:
            p.recall -= 1
            if p.recall == 0:
                self.do_recall()
                return
        self.passive_search()
        self.check_haunted()
        self.storm_tick()

    def compute_flow(self):
        lv = self.level
        p = self.player
        flow = {(p.x, p.y): 0}
        frontier = [(p.x, p.y)]
        dist = 0
        while frontier and dist < 40:
            dist += 1
            nxt = []
            for (x, y) in frontier:
                for dx, dy in DIRS:
                    nx, ny = x + dx, y + dy
                    if (nx, ny) in flow:
                        continue
                    t = lv.tile(nx, ny)
                    if lv.walkable(nx, ny) or t == "+":
                        flow[(nx, ny)] = dist
                        nxt.append((nx, ny))
            frontier = nxt
        self.flow = flow

    # ------------------------------------------------------------------
    # movement
    # ------------------------------------------------------------------
    def move(self, dx, dy):
        p = self.player
        if self.dead:
            return
        if "paralyzed" in p.effects:
            self.msg("You are paralysed!", "red")
            self.end_turn()
            return
        if "confused" in p.effects and self.rng.random() < 0.4:
            dx, dy = self.rng.choice(sorted(DIRS))
            self.msg("You are confused.", "magenta")
        nx, ny = p.x + dx, p.y + dy
        lv = self.level
        m = lv.monster_at(nx, ny)
        if m:
            if m.hostile:
                self.player_attack(m)
            else:
                self.bump_neutral(m)
            return
        t = lv.tile(nx, ny)
        if t == "+":
            lv.set(nx, ny, "'")
            self.msg("You open the door.", "grey")
            self.end_turn()
            return
        if not lv.walkable(nx, ny):
            from .mapgen import TILE_INFO
            name = TILE_INFO.get(t, TILE_INFO["#"])[3]
            self.msg(f"There is a {name} in the way.", "grey")
            self.disturb = True
            return
        cost = lv.move_cost(nx, ny)
        p.x, p.y = nx, ny
        self.on_enter_tile()
        if self.dead or self.level is not lv:
            return
        self.end_turn(cost)

    def force_attack(self, dx, dy):
        p = self.player
        m = self.level.monster_at(p.x + dx, p.y + dy)
        if not m:
            self.msg("You swing at the empty air.", "grey")
            self.end_turn()
            return
        if not m.hostile:
            self.turn_hostile(m)
        self.player_attack(m)

    def on_enter_tile(self):
        p = self.player
        lv = self.level
        key = f"{p.x},{p.y}"
        t = lv.tile(p.x, p.y)
        if key in lv.traps:
            self.trigger_trap(key)
            if self.dead or self.level is not lv:
                return
        self.tile_hazard(t)
        if self.dead or self.level is not lv:
            return
        if key in lv.features:
            self.trigger_feature(key)
        # auto-pickup gold and quest items
        for it in list(lv.items_at(p.x, p.y)):
            kt = self.c.kinds[it.kind]["type"]
            if kt == "gold":
                p.gold += it.qty
                self.msg(f"You have found {it.qty} gold pieces worth of coins.", "yellow")
                lv.remove_item(p.x, p.y, it)
            elif kt == "quest":
                if self.add_to_inv(it):
                    lv.remove_item(p.x, p.y, it)
        rest = lv.items_at(p.x, p.y)
        if len(rest) == 1:
            self.msg(f"You see {self.items.name(rest[0])}.")
            self.disturb = True
        elif rest:
            self.msg(f"You see a pile of {len(rest)} items.")
            self.disturb = True
        if t in "1234567" and lv.depth == 0:
            npc = self.npc_for_door(t)
            if npc:
                self.pending.append({"type": "shop", "npc": npc})
                self.disturb = True
        elif t == ">":
            self.msg("There is a down staircase here.", "grey")
        elif t == "<":
            self.msg("There is an up staircase here.", "grey")

    def rest(self):
        """One turn of resting / searching in place."""
        self.end_turn()

    def can_afflict(self, name):
        p = self.player
        return name not in p.effects and (name + "_grace") not in p.effects

    def can_rest(self):
        p = self.player
        if self.dead or self.won:
            return False
        if any(self.monster_visible(m) and m.hostile for m in self.level.monsters):
            return False
        return p.hp < p.mhp or p.mp < p.mmp or "poison" in p.effects or \
            "confused" in p.effects or "afraid" in p.effects

    def take_stairs(self, down):
        p = self.player
        t = self.level.tile(p.x, p.y)
        if down and t != ">":
            self.msg("There is no down staircase here.", "grey")
            return False
        if not down and t != "<":
            self.msg("There is no up staircase here.", "grey")
            return False
        if down:
            self.msg("You enter a maze of down staircases.", "grey")
            self.change_level(p.depth + 1, "down")
        else:
            self.msg("You enter a maze of up staircases.", "grey")
            self.change_level(p.depth - 1, "up")
        return True

    def close_door(self, dx, dy):
        p = self.player
        x, y = p.x + dx, p.y + dy
        if self.level.tile(x, y) != "'":
            self.msg("You see nothing there to close.", "grey")
            return
        if self.level.monster_at(x, y) or self.level.items_at(x, y):
            self.msg("Something is in the way.", "grey")
            return
        self.level.set(x, y, "+")
        self.end_turn()

    # ------------------------------------------------------------------
    # inventory
    # ------------------------------------------------------------------
    def add_to_inv(self, it, quiet=False):
        p = self.player
        kind = self.c.kinds[it.kind]
        if kind["type"] in STACKABLE or kind["type"] == "ammo":
            for other in p.inv:
                if other.stack_key() == it.stack_key():
                    other.qty += it.qty
                    if not quiet:
                        self.msg(f"You have {self.items.name(other)} ({self.inv_letter(other)}).")
                    self.on_pickup(other)
                    return True
        if len(p.inv) >= INV_MAX and kind["type"] != "quest":
            if not quiet:
                self.msg("You have no room for that.", "red")
            return False
        p.inv.append(it)
        self.sort_inv()
        if not quiet:
            self.msg(f"You have {self.items.name(it)} ({self.inv_letter(it)}).")
        self.on_pickup(it)
        return True

    def sort_inv(self):
        def key(i):
            t = self.c.kinds[i.kind]["type"]
            return (TYPE_ORDER.index(t) if t in TYPE_ORDER else 99,
                    -self.c.kinds[i.kind]["level"], i.kind)
        self.player.inv.sort(key=key)

    def inv_letter(self, it):
        from .entities import LETTERS
        return LETTERS[self.player.inv.index(it)]

    def pickup(self):
        p = self.player
        lv = self.level
        items = list(lv.items_at(p.x, p.y))
        if not items:
            self.msg("There is nothing here to pick up.", "grey")
            return
        took = False
        for it in items:
            if self.add_to_inv(it):
                lv.remove_item(p.x, p.y, it)
                took = True
            else:
                break
        if took:
            self.end_turn()

    def drop(self, idx, qty=None):
        p = self.player
        it = p.inv[idx]
        if self.c.kinds[it.kind]["type"] == "quest" and not self.c.kinds[it.kind].get("droppable"):
            self.msg("You cannot bring yourself to abandon that.", "grey")
            return
        if qty is None or qty >= it.qty:
            p.inv.pop(idx)
            dropped = it
        else:
            it.qty -= qty
            dropped = Item.from_dict(it.to_dict())
            dropped.uid = Item._next_uid
            Item._next_uid += 1
            dropped.qty = qty
        self.level.add_item(p.x, p.y, dropped)
        self.msg(f"You drop {self.items.name(dropped)}.")
        self.end_turn(0.5)

    def _slot_for(self, it):
        kind = self.c.kinds[it.kind]
        s = kind_slot(kind)
        if s == "ring":
            p = self.player
            if p.equip["ring1"] is None:
                return "ring1"
            if p.equip["ring2"] is None:
                return "ring2"
            return "ring1"
        return s

    def wield(self, idx):
        p = self.player
        it = p.inv[idx]
        slot = self._slot_for(it)
        if not slot:
            self.msg("You cannot wear or wield that.", "grey")
            return
        cur = p.equip[slot]
        if cur and cur.cursed:
            self.msg(f"Your {self.items.name(cur, article=False)} is cursed; you cannot remove it!", "red")
            return
        p.inv.pop(idx)
        p.equip[slot] = it
        if cur:
            self.add_to_inv(cur, quiet=True)
        was_unknown = not it.identified
        it.identified = True
        if self.c.kinds[it.kind]["type"] in FLAVORED:
            self.aware.add(it.kind)
        verb = {"weapon": "wielding", "bow": "shooting with", "light": "using"}.get(slot, "wearing")
        self.msg(f"You are {verb} {self.items.name(it)}.")
        if it.cursed:
            self.msg("Oops! It feels deathly cold!", "red")
        elif was_unknown and (it.to_h > 0 or it.to_d > 0 or it.to_a > 0 or it.ego):
            self.msg("You feel the hum of hidden enchantment.", "cyan")
        if it.artifact:
            art = self.c.artifacts[it.artifact]
            if art.get("wield_text"):
                self.msg(art["wield_text"], "magenta")
        self.calc()
        self.end_turn()

    def takeoff(self, slot):
        p = self.player
        it = p.equip.get(slot)
        if not it:
            return
        if it.cursed:
            self.msg("Hmmm, it seems to be cursed.", "red")
            return
        if len(p.inv) >= INV_MAX:
            self.msg("Your pack is full.", "red")
            return
        p.equip[slot] = None
        self.add_to_inv(it, quiet=True)
        self.msg(f"You take off {self.items.name(it)}.")
        self.calc()
        self.end_turn()

    def consume(self, it, n=1):
        p = self.player
        it.qty -= n
        if it.qty <= 0 and it in p.inv:
            p.inv.remove(it)

    def quaff(self, idx):
        it = self.player.inv[idx]
        kind = self.c.kinds[it.kind]
        if kind["type"] != "potion":
            self.msg("You can't drink that.", "grey")
            return
        self.consume(it)
        self.msg(f"You quaff {self.items.name(Item(it.kind))}.")
        self.apply_effect(kind["effect"], source="potion")
        self.aware.add(it.kind)
        self.end_turn()

    def read(self, idx, target_idx=None, target=None):
        p = self.player
        it = p.inv[idx]
        kind = self.c.kinds[it.kind]
        t = kind["type"]
        if "confused" in p.effects and t == "scroll":
            self.msg("You are too confused to read!", "magenta")
            return
        if t == "journal":
            self.read_lore(it.lore)
            return
        if t == "manuscript":
            self.msg("The script is older than Eldrath. Mira the archivist might read it.", "grey")
            return
        if t == "quest":
            self.read_quest_item(it)
            return
        if t == "book":
            self.browse_book(it)
            return
        if t != "scroll":
            self.msg("You cannot read that.", "grey")
            return
        if self.level.tile(p.x, p.y) == "%" and kind["effect"].get("magic", True) is not False:
            pass  # scrolls still work on suppression runes (only spells are blocked)
        self.consume(it)
        name_was = self.items.name(Item(it.kind))
        self.aware.add(it.kind)
        self.msg(f"You read {name_was}.")
        self.apply_effect(kind["effect"], source="scroll", target=target, target_idx=target_idx)
        self.end_turn()

    def aim(self, idx, target):
        p = self.player
        it = p.inv[idx]
        kind = self.c.kinds[it.kind]
        if kind["type"] != "wand":
            self.msg("You cannot aim that.", "grey")
            return
        if it.charges <= 0:
            self.msg("The wand has no charges left.", "grey")
            self.end_turn()
            return
        skill = self.derived["device_skill"]
        fail = max(5, min(90, 60 + kind["level"] - skill))
        if self.rng.randint(1, 100) <= fail:
            self.msg("You failed to use the wand properly.", "grey")
            self.end_turn()
            return
        it.charges -= 1
        self.aware.add(it.kind)
        self.apply_effect(kind["effect"], source="wand", target=target)
        self.end_turn()

    def fire(self, target):
        p = self.player
        bow = p.equip.get("bow")
        if not bow:
            self.msg("You have nothing to fire with.", "grey")
            return
        ammo = None
        for it in p.inv:
            if self.c.kinds[it.kind]["type"] == "ammo":
                ammo = it
                break
        if not ammo:
            self.msg("You have no ammunition to fire.", "grey")
            return
        shots = self.derived["shots"]
        self.ranged_attack(bow, ammo, target)
        self.end_turn(1.0 / shots)

    # ------------------------------------------------------------------
    # experience
    # ------------------------------------------------------------------
    def gain_xp(self, amount):
        p = self.player
        p.xp += max(0, int(amount))
        cls = self.c.classes[p.cls]
        while p.level < MAX_LEVEL and p.xp >= xp_for_level(p.level + 1):
            p.level += 1
            if p.level > p.max_level:
                p.max_level = p.level
                p.hp_rolls.append(self.rng.randint(max(1, cls["hit_die"] // 2), cls["hit_die"]))
            self.msg(f"Welcome to level {p.level}.", "bright_yellow")
            old_m = p.mhp
            self.calc()
            p.hp += p.mhp - old_m
            self.learn_spells()
            self.disturb = True

    # ------------------------------------------------------------------
    # death / persistence
    # ------------------------------------------------------------------
    def die(self, cause):
        if self.god_mode:
            self.player.hp = self.player.mhp
            return
        self.dead = True
        self.death_cause = cause
        self.msg(f"You die. ({cause})", "bright_red")
        self.chronicle(f"{self.player.name} the level {self.player.level} "
                       f"{self.c.classes[self.player.cls]['name']} was slain by {cause} "
                       f"at depth {self.player.depth} (max {self.player.max_depth}).")

    def chronicle(self, line):
        try:
            with open(os.path.join(data_home(), "chronicle.txt"), "a", encoding="utf-8") as f:
                f.write(line + "\n")
        except OSError:
            pass

    def to_dict(self):
        st = self.rng.getstate()
        return {
            "version": SAVE_VERSION, "seed": self.seed,
            "rng": [st[0], list(st[1]), st[2]],
            "player": self.player.to_dict(), "level": self.level.to_dict(),
            "flags": self.flags, "turn": self.turn, "tick": self.tick,
            "history": self.history[-100:], "flavor_map": self.flavor_map,
            "aware": sorted(self.aware), "artifacts_made": self.artifacts_made,
            "lore_read": self.lore_read, "permadeath": self.permadeath,
            "gen_count": self.gen_count,
            "stores": {k: [i.to_dict() for i in v] for k, v in self.stores.items()},
            "purify_count": self.purify_count, "uniques_killed": self.uniques_killed,
            "visited_depths": self.visited_depths,
            "dead": self.dead, "death_cause": self.death_cause, "won": self.won, "ending": self.ending,
            "regen_acc": self.regen_acc, "mregen_acc": self.mregen_acc,
            "item_uid": Item._next_uid, "monster_uid": Monster._next_uid,
        }

    @classmethod
    def from_dict(cls, d):
        g = cls(d["seed"])
        st = d["rng"]
        g.rng.setstate((st[0], tuple(st[1]), st[2]))
        g.player = Player.from_dict(d["player"])
        from .mapgen import Level
        g.level = Level.from_dict(d["level"])
        g.flags = d["flags"]
        g.turn = d["turn"]
        g.tick = d["tick"]
        g.history = [tuple(h) for h in d["history"]]
        g.flavor_map = d["flavor_map"]
        g.aware = set(d["aware"])
        g.artifacts_made = d["artifacts_made"]
        g.lore_read = d["lore_read"]
        g.permadeath = d["permadeath"]
        g.gen_count = d["gen_count"]
        g.stores = {k: [Item.from_dict(i) for i in v] for k, v in d["stores"].items()}
        g.purify_count = d["purify_count"]
        g.uniques_killed = d["uniques_killed"]
        g.visited_depths = d["visited_depths"]
        g.dead = d.get("dead", False)
        g.death_cause = d.get("death_cause", "")
        g.won = d.get("won", False)
        g.ending = d.get("ending")
        g.regen_acc = d.get("regen_acc", 0.0)
        g.mregen_acc = d.get("mregen_acc", 0.0)
        Item._next_uid = max(Item._next_uid, d.get("item_uid", 1))
        Monster._next_uid = max(Monster._next_uid, d.get("monster_uid", 1))
        g.calc()
        g.compute_view()
        g.seen_monster_uids = {m.uid for m in g.level.monsters if g.monster_visible(m)}
        return g

    @staticmethod
    def save_path(name="save"):
        return os.path.join(data_home(), f"{name}.json")

    def save(self, name="save"):
        path = self.save_path(name)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.to_dict(), f, separators=(",", ":"))
        os.replace(tmp, path)
        self.needs_save = False
        return path

    @classmethod
    def load(cls, name="save"):
        with open(cls.save_path(name), encoding="utf-8") as f:
            return cls.from_dict(json.load(f))

    @classmethod
    def delete_save(cls, name="save"):
        for n in (name, name + "_checkpoint"):
            try:
                os.remove(cls.save_path(n))
            except OSError:
                pass

    # ------------------------------------------------------------------
    # misc helpers
    # ------------------------------------------------------------------
    def spawn_monster(self, mid, x, y, asleep=True, force=False):
        from .populate import spawn_monster
        return spawn_monster(self, mid, x, y, asleep, force)

    def roll(self, dice):
        return roll(self.rng, dice)

    def act_num(self, depth=None):
        depth = self.player.depth if depth is None else depth
        act = self.c.act_for_depth(depth)
        return act["num"] if act else 0

    def max_act(self):
        return self.act_num(self.player.max_depth) if self.player.max_depth else 0

    def nearest_target(self):
        p = self.player
        best = None
        for m in self.level.monsters:
            if m.hp > 0 and m.hostile and self.monster_visible(m) and (m.x, m.y) in self.los:
                dist = max(abs(m.x - p.x), abs(m.y - p.y))
                if best is None or dist < best[0]:
                    best = (dist, m)
        return (best[1].x, best[1].y) if best else None

    def dir_target(self, dx, dy):
        p = self.player
        return (p.x + dx * 20, p.y + dy * 20)

    def visible_monsters(self):
        p = self.player
        ms = [m for m in self.level.monsters if m.hp > 0 and
              (self.monster_visible(m) or m.uid in self.sensed)]
        ms.sort(key=lambda m: max(abs(m.x - p.x), abs(m.y - p.y)))
        return ms


__all__ = ["Game", "xp_for_level", "EQUIP_SLOTS", "DIRS"]
