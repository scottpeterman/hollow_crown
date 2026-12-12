"""Spells and the shared effect engine used by spells, potions, scrolls and wands."""
import math

from .entities import roll

BUFF_NAMES = {"bless": "You feel righteous!", "shield": "A mystic shield forms around you.",
              "hero": "You feel like a hero!", "haste": "You feel yourself moving faster!",
              "see_invis": "Your eyes feel very sensitive!",
              "resist_fire": "You feel resistant to fire.", "resist_cold": "You feel resistant to cold.",
              "resist_poison": "You feel resistant to poison.",
              "resist_dark": "You feel the dark recede from you.",
              "resist_elec": "You feel resistant to lightning.",
              "bear_form": "Your body twists and swells into the shape of a great bear!",
              "slow": "You feel yourself slow down."}


class MagicMixin:
    # ------------------------------------------------------------------
    # spells
    # ------------------------------------------------------------------
    def spell_req_level(self, spell):
        cls = self.c.classes[self.player.cls]
        return max(1, int(math.ceil(spell["level"] * cls.get("spell_mult", 1.0))))

    def spell_mana(self, spell):
        cls = self.c.classes[self.player.cls]
        return max(1, int(round(spell["mana"] * cls.get("mana_cost_mult", 1.0))))

    def spell_fail(self, spell):
        p = self.player
        cls = self.c.classes[p.cls]
        st = self.derived["stats"][cls["cast_stat"]]
        fail = spell["fail"] - 3 * (p.level - self.spell_req_level(spell)) - (st - 10) * 2
        if "confused" in p.effects:
            fail += 25
        if "afraid" in p.effects:
            fail += 10
        floor = 5 if cls.get("spell_mult", 1.0) <= 1.0 else 8
        return max(floor, min(95, fail))

    def realm_spells(self):
        cls = self.c.classes[self.player.cls]
        realm = cls.get("realm")
        if not realm:
            return []
        out = []
        for book in self.c.books:
            if book["realm"] == realm:
                out += [self.c.spells[s] for s in book["spells"]]
        return out

    def available_spells(self):
        """Spells from books currently carried, with castability info."""
        p = self.player
        cls = self.c.classes[p.cls]
        realm = cls.get("realm")
        if not realm:
            return []
        carried = {it.kind for it in p.inv}
        out = []
        for book in self.c.books:
            if book["realm"] != realm or book["kind"] not in carried:
                continue
            for sid in book["spells"]:
                sp = self.c.spells[sid]
                req = self.spell_req_level(sp)
                out.append({"spell": sp, "req": req, "mana": self.spell_mana(sp),
                            "fail": self.spell_fail(sp), "ok": p.level >= req,
                            "book": book["kind"]})
        return out

    def learn_spells(self, quiet=False):
        p = self.player
        for sp in self.realm_spells():
            if self.spell_req_level(sp) <= p.level and sp["id"] not in p.known_spells:
                p.known_spells.append(sp["id"])
                if not quiet:
                    self.msg(f"You have learned the spell of {sp['name']}.", "bright_cyan")

    def cast(self, spell_id, target=None, target_idx=None):
        p = self.player
        avail = {a["spell"]["id"]: a for a in self.available_spells()}
        if spell_id not in avail:
            self.msg("You don't know that spell.", "grey")
            return False
        a = avail[spell_id]
        sp = a["spell"]
        if not a["ok"]:
            self.msg("You are not yet powerful enough to cast that.", "grey")
            return False
        if a["mana"] > p.mp:
            self.msg("You do not have enough mana to cast this spell.", "grey")
            return False
        if self.level.tile(p.x, p.y) == "%":
            self.msg("The rune beneath you swallows the spell before it forms.", "magenta")
            p.mp -= a["mana"] // 2
            self.end_turn()
            return False
        p.mp -= a["mana"]
        if self.rng.randint(1, 100) <= a["fail"]:
            self.msg("You failed to concentrate hard enough!", "grey")
            self.end_turn()
            return True
        if sp.get("corruption"):
            self.add_corruption(sp["corruption"], quiet=True)
        self.apply_effect(sp["effect"], source="spell", target=target, target_idx=target_idx)
        if sp["id"] not in self.flags.setdefault("cast_once", []):
            self.flags["cast_once"].append(sp["id"])
            self.gain_xp(sp["level"] * 2)
        self.end_turn()
        return True

    def spell_needs_target(self, spell):
        return _needs_target(spell["effect"])

    def item_needs_target(self, kind_id):
        k = self.c.kinds[kind_id]
        return _needs_target(k.get("effect", {}))

    def browse_book(self, it):
        book = next((b for b in self.c.books if b["kind"] == it.kind), None)
        if not book:
            return
        lines = [f"{'Spell':28} Lvl Mana Fail  Info", ""]
        cls = self.c.classes[self.player.cls]
        usable = cls.get("realm") == book["realm"]
        for sid in book["spells"]:
            sp = self.c.spells[sid]
            if usable:
                lines.append(f"{sp['name']:28} {self.spell_req_level(sp):3} {self.spell_mana(sp):4} "
                             f"{self.spell_fail(sp):3}%  {sp.get('desc', '')}")
            else:
                lines.append(f"{sp['name']:28}   -    -    -  {sp.get('desc', '')}")
        if not usable:
            lines += ["", "You cannot cast spells from this realm."]
        self.pager(self.c.kinds[it.kind]["name"], lines, "cyan")

    # ------------------------------------------------------------------
    # effect engine
    # ------------------------------------------------------------------
    def _dmg(self, eff, source):
        p = self.player
        dmg = roll(self.rng, eff.get("dice", "0d0")) + int(p.level * eff.get("per_level", 0))
        if source in ("spell", "wand"):
            dmg = int(dmg * self.magic_mult())
        return max(1, dmg)

    def apply_effect(self, eff, source="item", target=None, target_idx=None):
        if isinstance(eff, list):
            for e in eff:
                self.apply_effect(e, source, target, target_idx)
                if self.dead:
                    return
            return
        p = self.player
        t = eff["type"]
        lv = self.level
        if t == "heal":
            amt = roll(self.rng, eff.get("amount", "0d0")) + p.mhp * eff.get("percent", 0) // 100
            if amt:
                p.hp = min(p.mhp, p.hp + amt)
                self.msg("You feel better." if amt < 60 else "You feel very good.", "bright_green")
            for c in eff.get("cure", []):
                if c in p.effects:
                    del p.effects[c]
        elif t == "mana":
            p.mp = min(p.mmp, p.mp + roll(self.rng, eff["amount"]))
            self.msg("Your mind feels clear.", "bright_blue")
        elif t == "cure":
            for c in eff["list"]:
                if c in p.effects:
                    del p.effects[c]
            self.msg("You feel steadier.", "green")
        elif t == "buff":
            name = eff["name"]
            turns = roll(self.rng, eff["turns"])
            if name not in p.effects:
                self.msg(BUFF_NAMES.get(name, "You feel different."), "bright_cyan")
            p.effects[name] = max(p.effects.get(name, 0), turns)
            old = p.mhp
            self.calc()
            if name == "bear_form":
                p.hp += max(0, p.mhp - old)
        elif t == "bolt":
            if target:
                self.player_bolt(eff["elem"], self._dmg(eff, source), target,
                                 color=_col(eff["elem"]))
        elif t == "ball":
            if target:
                self.player_ball(eff["elem"], self._dmg(eff, source), target, eff.get("radius", 2),
                                 color=_col(eff["elem"]))
        elif t == "drain":
            if target:
                m = None
                path = self.project_path(p.x, p.y, target[0], target[1], 20)
                for (x, y) in path:
                    m = lv.monster_at(x, y)
                    if m:
                        break
                self.pending.append({"type": "anim", "path": path, "glyph": "*", "color": "magenta"})
                if m:
                    mdef = self.c.monsters[m.mid]
                    if "undead" in mdef["flags"] or "construct" in mdef["flags"]:
                        self.msg(f"{self.mname(m, cap=True)} has no life to drain.", "grey")
                    else:
                        dmg = min(m.hp, self._dmg(eff, source))
                        self.spell_hit(m, "dark", dmg)
                        p.hp = min(p.mhp, p.hp + dmg // 2)
                        self.msg("You feel life flow into you.", "magenta")
        elif t == "nova":
            self.pending.append({"type": "anim", "path": [], "glyph": "*", "color": _col(eff["elem"]),
                                 "burst": [p.x, p.y, eff.get("radius", 2)]})
            self.explode((p.x, p.y), eff["elem"], self._dmg(eff, source), eff.get("radius", 2))
        elif t == "dispel":
            hit = 0
            for m in list(lv.monsters):
                if m.hp > 0 and (m.x, m.y) in self.los and \
                        (not eff.get("flag") or eff["flag"] in self.c.monsters[m.mid]["flags"]):
                    hit += 1
                    self.spell_hit(m, eff["elem"], self._dmg(eff, source))
            if not hit:
                self.msg("The air shimmers, but nothing answers.", "grey")
        elif t == "turn_undead":
            hit = 0
            for m in list(lv.monsters):
                mdef = self.c.monsters[m.mid]
                if m.hp > 0 and "undead" in mdef["flags"] and (m.x, m.y) in self.los and \
                        max(abs(m.x - p.x), abs(m.y - p.y)) <= eff.get("radius", 8):
                    hit += 1
                    self.spell_hit(m, "holy", self._dmg(eff, source))
                    if m.hp > 0 and mdef["level"] <= p.level + 5 and "boss" not in mdef["flags"]:
                        m.status["afraid"] = self.rng.randint(4, 10)
            self.msg("You present your holy symbol." if hit else
                     "You present your holy symbol to no one.", "bright_yellow")
        elif t == "hex":
            if target:
                path = self.project_path(p.x, p.y, target[0], target[1], 20)
                self.pending.append({"type": "anim", "path": path, "glyph": "*", "color": "magenta"})
                for (x, y) in path:
                    m = lv.monster_at(x, y)
                    if m:
                        mdef = self.c.monsters[m.mid]
                        if not m.hostile:
                            self.turn_hostile(m)
                        if "unique" in mdef["flags"] and self.rng.random() < 0.6 or \
                                self.rng.randint(1, 100) < mdef["level"] * 2 - p.level:
                            self.msg(f"{self.mname(m, cap=True)} is unaffected.", "grey")
                        else:
                            m.status[eff["status"]] = roll(self.rng, eff["turns"])
                            word = {"held": "is held fast", "confused": "looks confused",
                                    "afraid": "flees in terror", "slow": "starts moving slower"}
                            self.msg(f"{self.mname(m, cap=True)} {word.get(eff['status'], 'is hexed')}.",
                                     "yellow")
                        m.sleep = 0
                        break
        elif t == "phase":
            self.teleport_player(eff.get("range", 10))
        elif t == "teleport":
            self.teleport_player(eff.get("range", 60))
        elif t == "recall":
            if p.recall:
                p.recall = 0
                self.msg("A tension leaves the air around you...", "grey")
            else:
                p.recall = 15 + self.rng.randint(1, 20)
                self.msg("The air about you becomes charged...", "bright_cyan")
        elif t == "light_area":
            room = lv.room_at(p.x, p.y)
            rad = eff.get("radius", 3)
            for y in range(p.y - rad, p.y + rad + 1):
                for x in range(p.x - rad, p.x + rad + 1):
                    if lv.in_bounds(x, y):
                        lv.lit[y][x] = True
            if room:
                rx, ry, rw, rh = room
                for y in range(ry - 1, ry + rh + 1):
                    for x in range(rx - 1, rx + rw + 1):
                        if lv.in_bounds(x, y):
                            lv.lit[y][x] = True
            self.msg("You are surrounded by a white light.", "bright_yellow")
            for m in lv.monsters:
                mdef = self.c.monsters[m.mid]
                if "hurt_light" in mdef["flags"] and max(abs(m.x - p.x), abs(m.y - p.y)) <= rad + 2:
                    self.spell_hit(m, "holy", roll(self.rng, "4d6"))
        elif t == "map_area":
            rad = eff.get("radius", 30)
            for y in range(max(0, p.y - rad), min(lv.height, p.y + rad + 1)):
                for x in range(max(0, p.x - rad), min(lv.width, p.x + rad + 1)):
                    tch = lv.tiles[y][x]
                    if tch != "#":
                        lv.seen[y][x] = True
                        for dy in (-1, 0, 1):
                            for dx in (-1, 0, 1):
                                if lv.in_bounds(x + dx, y + dy):
                                    lv.seen[y + dy][x + dx] = True
            self.msg("You sense the dungeon around you.", "bright_cyan")
        elif t == "detect_monsters":
            rad = eff.get("radius", 25)
            n = 0
            for m in lv.monsters:
                if m.hp > 0 and abs(m.x - p.x) <= rad and abs(m.y - p.y) <= rad * 0.6 + 3:
                    if eff.get("flag") and eff["flag"] not in self.c.monsters[m.mid]["flags"]:
                        continue
                    self.detected.add(m.uid)
                    n += 1
            self._keep_detect = True
            self.msg("You sense the presence of creatures!" if n else
                     "You sense no creatures nearby.", "bright_cyan")
        elif t == "detect_traps":
            rad = eff.get("radius", 20)
            n = 0
            for k, tr in lv.traps.items():
                x, y = map(int, k.split(","))
                if abs(x - p.x) <= rad and abs(y - p.y) <= rad:
                    if not tr["found"]:
                        n += 1
                    tr["found"] = True
            for y in range(max(0, p.y - rad), min(lv.height, p.y + rad + 1)):
                for x in range(max(0, p.x - rad), min(lv.width, p.x + rad + 1)):
                    if lv.tiles[y][x] in "+'":
                        lv.seen[y][x] = True
            self.msg("You sense traps and doors nearby." if n else "You sense no hidden traps.",
                     "bright_cyan")
        elif t == "identify":
            n = 0
            for it in list(p.inv) + [e for e in p.equip.values() if e]:
                kind = self.c.kinds[it.kind]
                if not it.identified or (kind["type"] in ("ring", "amulet", "potion", "scroll", "wand")
                                         and it.kind not in self.aware):
                    it.identified = True
                    if kind["type"] in ("ring", "amulet", "potion", "scroll", "wand"):
                        self.aware.add(it.kind)
                    n += 1
            self.msg("Your possessions glow and reveal their natures." if n else
                     "You have nothing left to identify.", "bright_cyan")
        elif t == "enchant":
            what = eff["what"]
            if what == "weapon":
                it = p.equip.get("weapon")
                if not it:
                    self.msg("You have no weapon to enchant.", "grey")
                elif it.to_h + it.to_d > 24 or it.artifact and self.rng.random() < 0.5:
                    self.msg("The enchantment fails.", "grey")
                else:
                    it.to_h += self.rng.randint(0, 2)
                    it.to_d += self.rng.randint(1, 2)
                    if it.cursed and self.rng.random() < 0.5:
                        it.cursed = False
                    self.msg(f"Your {self.items.name(it, article=False)} glows brightly!", "bright_cyan")
            else:
                pieces = [s for s in ("body", "shield", "head", "hands", "feet", "cloak")
                          if p.equip.get(s)]
                if not pieces:
                    self.msg("You have no armour to enchant.", "grey")
                else:
                    it = p.equip[self.rng.choice(pieces)]
                    if it.to_a > 15:
                        self.msg("The enchantment fails.", "grey")
                    else:
                        it.to_a += self.rng.randint(1, 2)
                        self.msg(f"Your {self.items.name(it, article=False)} glows faintly!", "bright_cyan")
            self.calc()
        elif t == "remove_curse":
            n = 0
            for it in p.equip.values():
                if it and it.cursed and not (it.artifact and self.c.artifacts[it.artifact].get("perma_curse")):
                    it.cursed = False
                    n += 1
            self.msg("You feel as if someone is watching over you." if n else
                     "You feel a brief warmth.", "bright_cyan")
        elif t == "corruption":
            self.add_corruption(eff["amount"])
        elif t == "stat":
            stt = eff["stat"]
            if p.stats[stt] >= 25:
                self.msg("You feel no different.", "grey")
            else:
                p.stats[stt] += eff.get("amount", 1)
                self.msg({"str": "You feel stronger!", "dex": "You feel more agile!",
                          "con": "You feel tougher!", "int": "You feel smarter!",
                          "wis": "You feel wiser!"}[stt], "bright_green")
                self.calc()
        elif t == "xp":
            self.msg("You feel more experienced.", "bright_green")
            self.gain_xp(roll(self.rng, eff["amount"]) + p.xp // 20)
        elif t == "aggravate":
            for m in lv.monsters:
                m.sleep = 0
            self.msg("There is a high-pitched humming noise.", "red")
        elif t == "summon":
            n = self.summon_near(p.x, p.y, eff["what"], roll(self.rng, eff.get("count", "1d3")),
                                 max(1, lv.depth))
            if n:
                self.msg("You hear something appear nearby!", "red")
        elif t == "darkness":
            for y in range(p.y - 4, p.y + 5):
                for x in range(p.x - 4, p.x + 5):
                    if lv.in_bounds(x, y):
                        lv.lit[y][x] = False
            self.msg("Darkness surrounds you.", "blue")
        elif t == "status":
            p.effects[eff["name"]] = p.effects.get(eff["name"], 0) + roll(self.rng, eff["turns"])
            self.msg(eff.get("msg", "You feel strange."), "magenta")
        elif t == "damage_self":
            self.take_damage(roll(self.rng, eff["dice"]), eff.get("cause", "a foul draught"), eff.get("elem"))
        elif t == "message":
            self.msg(eff["text"], eff.get("color", "white"))
        else:
            self.msg(f"(unknown effect {t})", "grey")
        self.compute_view()

    def teleport_player(self, dist):
        p = self.player
        lv = self.level
        best = None
        for _ in range(500):
            x = p.x + self.rng.randint(-dist, dist)
            y = p.y + self.rng.randint(-dist, dist)
            if not lv.in_bounds(x, y) or not lv.walkable(x, y) or lv.monster_at(x, y):
                continue
            if lv.tile(x, y) in "1234567":
                continue
            d = max(abs(x - p.x), abs(y - p.y))
            if d >= dist // 3:
                best = (x, y)
                break
            if best is None:
                best = (x, y)
        if best:
            p.x, p.y = best
            self.msg("You feel yourself yanked through space." if dist > 15 else "You blink.", "cyan")
            self.compute_view()


def _needs_target(eff):
    if isinstance(eff, list):
        return any(_needs_target(e) for e in eff)
    return eff.get("type") in ("bolt", "ball", "drain", "hex")


def _col(elem):
    return {"fire": "red", "cold": "bright_white", "elec": "bright_blue", "acid": "green",
            "poison": "bright_green", "dark": "magenta", "holy": "bright_yellow",
            "arcane": "bright_cyan", "void": "bright_magenta", "water": "blue"}.get(elem, "red")
