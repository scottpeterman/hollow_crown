"""Melee, missiles, projectiles, damage and death."""
from .entities import roll
from .fov import line

ELEM_VERB = {"fire": "burned", "cold": "frozen", "elec": "shocked", "acid": "dissolved",
             "poison": "poisoned", "dark": "engulfed in darkness", "holy": "seared by light",
             "arcane": "struck by raw force", "water": "battered by water",
             "nether": "chilled to the soul", "void": "unmade"}


class CombatMixin:
    # ------------------------------------------------------------------
    def test_hit(self, skill, ac, visible=True):
        k = self.rng.randint(0, 99)
        if k < 10:
            return k < 6
        skill = int(skill)
        if not visible:
            skill //= 2
        if skill <= 0:
            return False
        return self.rng.randint(0, skill) >= (ac * 3) // 4

    def monster_elem_mult(self, mdef, elem):
        if not elem:
            return 1.0
        if elem in mdef.get("immune", []):
            return 0.0
        mult = 1.0
        if elem in mdef.get("resist", []):
            mult = 1 / 3
        if elem in mdef.get("vuln", []):
            mult = 2.0
        if elem == "holy":
            fl = mdef["flags"]
            if "undead" in fl:
                mult *= 1.5
            elif "evil" not in fl:
                mult *= 0.5
        return mult

    # ------------------------------------------------------------------
    def player_attack(self, m):
        p = self.player
        d = self.derived
        mdef = self.c.monsters[m.mid]
        cls = self.c.classes[p.cls]
        if "afraid" in p.effects and not d["fear_immune"]:
            self.msg("You are too afraid to attack!", "magenta")
            self.end_turn()
            return
        weapon = p.equip.get("weapon")
        dice = self.c.kinds[weapon.kind]["dice"] if weapon else "1d3"
        if "bear_form" in p.effects:
            dice = "2d8" if not weapon else dice
        sleeping = m.sleep > 0
        vis = self.monster_visible(m)
        name = self.mname(m)
        blade_note = False
        for _ in range(d["blows"]):
            if m.hp <= 0:
                break
            skill = d["melee_skill"] + d["to_h"] * 3
            if self.test_hit(skill, mdef["ac"], vis):
                dmg = roll(self.rng, dice)
                mult = 1
                for flag, sm in d["slay"].items():
                    if flag in mdef["flags"] and sm > mult:
                        mult = sm
                if cls.get("holy_strike") and ("undead" in mdef["flags"] or "evil" in mdef["flags"]):
                    mult = max(mult, 1.5)
                dmg = int(dmg * mult)
                crit_txt = ""
                if sleeping and cls.get("sneak"):
                    dmg = dmg * 3
                    crit_txt = " It was a sneak attack!"
                    sleeping = False
                elif self.rng.randint(1, 100) <= d["crit"]:
                    if self.rng.random() < 0.25:
                        dmg = dmg * 3
                        crit_txt = " It was a *GREAT* hit!"
                    else:
                        dmg = dmg * 2
                        crit_txt = " It was a good hit!"
                dmg = max(1, dmg + d["to_d"])
                if mdef.get("needs_blade") and not d["severance"]:
                    dmg = max(1, dmg // 4)
                    blade_note = True
                self.msg(f"You hit {name}.{crit_txt}")
                leech = d["stage"].get("leech", 0)
                if leech:
                    p.hp = min(p.mhp, p.hp + int(dmg * leech))
                self.damage_monster(m, dmg)
            else:
                self.msg(f"You miss {name}.", "grey")
        if blade_note and m.hp > 0:
            self.msg("Your weapon cannot sever what binds it. You need the Blade of Severance.", "magenta")
        self.end_turn()

    def ranged_attack(self, bow, ammo, target):
        p = self.player
        d = self.derived
        akind = self.c.kinds[ammo.kind]
        bkind = self.c.kinds[bow.kind]
        path = self.project_path(p.x, p.y, target[0], target[1], 20)
        self.pending.append({"type": "anim", "path": path, "glyph": "-", "color": "white"})
        ammo_copy = self._split_one(ammo)
        hit_pos = path[-1] if path else (p.x, p.y)
        for (x, y) in path:
            m = self.level.monster_at(x, y)
            if m and m.hp > 0:
                mdef = self.c.monsters[m.mid]
                skill = d["bow_skill"] + (d["bow_to_h"] + ammo_copy.to_h) * 3
                dist = max(abs(x - p.x), abs(y - p.y))
                if self.test_hit(skill - dist, mdef["ac"], self.monster_visible(m)):
                    dmg = roll(self.rng, akind["dice"]) + ammo_copy.to_d + d["bow_to_d"]
                    dmg = int(dmg * bkind["mult"])
                    for flag, sm in d["slay"].items():
                        if flag in mdef["flags"]:
                            dmg = int(dmg * max(1, sm - 0.5))
                    if self.rng.randint(1, 100) <= d["crit"]:
                        dmg *= 2
                        self.msg(f"The {akind['name'].lower()} strikes deep!", "white")
                    if mdef.get("needs_blade") and not d["severance"]:
                        dmg = max(1, dmg // 4)
                    self.msg(f"The {akind['name'].lower()} hits {self.mname(m)}.")
                    if not m.hostile:
                        self.turn_hostile(m)
                    self.damage_monster(m, max(1, dmg))
                else:
                    self.msg(f"The {akind['name'].lower()} misses {self.mname(m)}.", "grey")
                hit_pos = (x, y)
                break
        if self.rng.random() > 0.35:
            x, y = hit_pos
            if not self.level.walkable(x, y):
                x, y = path[-2] if len(path) >= 2 else (p.x, p.y)
            self.level.add_item(x, y, ammo_copy)

    def _split_one(self, it):
        from .entities import Item
        one = Item.from_dict(it.to_dict())
        one.uid = Item._next_uid
        Item._next_uid += 1
        one.qty = 1
        self.consume(it)
        return one

    # ------------------------------------------------------------------
    def project_path(self, sx, sy, tx, ty, rng_max=20, stop_at_monster=True):
        lv = self.level
        out = []
        if (sx, sy) == (tx, ty):
            return out
        # extend the line to max range in the same direction
        dx, dy = tx - sx, ty - sy
        steps = max(abs(dx), abs(dy))
        scale = max(1, rng_max // max(1, steps)) if steps < rng_max else 1
        ex, ey = sx + dx * scale, sy + dy * scale
        for (x, y) in line(sx, sy, ex, ey)[:rng_max]:
            if not lv.in_bounds(x, y):
                break
            if not lv.transparent(x, y):
                out.append((x, y))
                break
            out.append((x, y))
            if stop_at_monster and (lv.monster_at(x, y) or (x, y) == (self.player.x, self.player.y)):
                break
            if (x, y) == (tx, ty) and not stop_at_monster:
                break
        return out

    def magic_mult(self):
        d = self.derived
        return d["stage"].get("magic_damage", 1.0) * (1 + d["magic_bonus"] / 100.0)

    def player_bolt(self, elem, dmg, target, glyph="*", color="red"):
        p = self.player
        path = self.project_path(p.x, p.y, target[0], target[1], 20)
        self.pending.append({"type": "anim", "path": path, "glyph": glyph, "color": color})
        for (x, y) in path:
            m = self.level.monster_at(x, y)
            if m:
                self.spell_hit(m, elem, dmg)
                return m
        return None

    def player_ball(self, elem, dmg, target, radius, glyph="*", color="red"):
        p = self.player
        path = self.project_path(p.x, p.y, target[0], target[1], 20)
        center = (p.x, p.y)
        for (x, y) in path:
            if not self.level.transparent(x, y):
                break
            center = (x, y)
            if self.level.monster_at(x, y):
                break
        self.pending.append({"type": "anim", "path": path, "glyph": glyph, "color": color,
                             "burst": [center[0], center[1], radius]})
        self.explode(center, elem, dmg, radius)

    def explode(self, center, elem, dmg, radius, hurt_player=False):
        from .fov import compute_fov
        lv = self.level
        area = compute_fov(center[0], center[1], radius, lv.transparent, lv.width, lv.height)
        for m in list(lv.monsters):
            if m.hp > 0 and (m.x, m.y) in area:
                dist = max(abs(m.x - center[0]), abs(m.y - center[1]))
                self.spell_hit(m, elem, dmg // (1 + dist // 2) if dist else dmg)
        p = self.player
        if hurt_player and (p.x, p.y) in area:
            self.take_damage(dmg // 2, "an explosion", elem)

    def spell_hit(self, m, elem, dmg):
        mdef = self.c.monsters[m.mid]
        mult = self.monster_elem_mult(mdef, elem)
        dmg = int(dmg * mult)
        if mdef.get("needs_blade") and not self.derived["severance"]:
            dmg //= 4
        if not m.hostile:
            self.turn_hostile(m)
        if dmg <= 0:
            self.msg(f"{self.mname(m, cap=True)} is unaffected.", "grey")
            m.sleep = 0
            return
        verb = ELEM_VERB.get(elem, "hit")
        if mult > 1.4:
            self.msg(f"{self.mname(m, cap=True)} is hit hard.", "bright_white")
        elif mult < 0.5:
            self.msg(f"{self.mname(m, cap=True)} resists.", "grey")
        else:
            self.msg(f"{self.mname(m, cap=True)} is {verb}.")
        self.damage_monster(m, dmg)

    # ------------------------------------------------------------------
    def damage_monster(self, m, dmg):
        mdef = self.c.monsters[m.mid]
        m.sleep = 0
        m.hp -= dmg
        if m.hp <= 0:
            self.kill_monster(m)
            return True
        if "coward" in mdef["flags"] and m.hp < m.mhp // 4 and "afraid" not in m.status:
            if self.rng.random() < 0.6:
                m.status["afraid"] = self.rng.randint(5, 12)
                if self.monster_visible(m):
                    self.msg(f"{self.mname(m, cap=True)} flees in terror!", "yellow")
        return False

    def kill_monster(self, m):
        mdef = self.c.monsters[m.mid]
        p = self.player
        m.hp = 0
        verb = "destroyed" if "undead" in mdef["flags"] or "construct" in mdef["flags"] else "slain"
        self.msg(f"You have {verb} {self.mname(m)}.", "bright_white")
        p.kills += 1
        self.gain_xp(mdef["exp"] * mdef["level"] / max(1, p.level))
        if "unique" in mdef["flags"] and m.mid not in self.uniques_killed:
            self.uniques_killed.append(m.mid)
        self.drop_loot(m, mdef)
        self.on_monster_death(m, mdef)

    def drop_loot(self, m, mdef):
        drop = mdef.get("drop", {})
        lv = self.level
        n = 0
        good = drop.get("good", False)
        for _ in range(drop.get("count", 1)):
            if self.rng.random() < drop.get("chance", 0.0):
                n += 1
        for _ in range(n):
            it = self.items.random_item(max(lv.depth, mdef["level"]), good=good)
            if it:
                self._drop_near(m.x, m.y, it)
        if self.rng.random() < drop.get("gold", 0.0):
            self._drop_near(m.x, m.y, self.items.gold(lv.depth))
        for kid in drop.get("items", []):
            if kid in self.c.artifacts:
                if kid not in self.artifacts_made:
                    self._drop_near(m.x, m.y, self.items.make_artifact(kid))
            else:
                it = self.items.make(kid, lv.depth, magic=False)
                self._drop_near(m.x, m.y, it)

    def _drop_near(self, x, y, it):
        lv = self.level
        for r in range(0, 4):
            cells = [(x + dx, y + dy) for dx in range(-r, r + 1) for dy in range(-r, r + 1)]
            self.rng.shuffle(cells)
            for (cx, cy) in cells:
                if lv.walkable(cx, cy) and lv.tile(cx, cy) not in "<>" and \
                        len(lv.items_at(cx, cy)) < 3:
                    lv.add_item(cx, cy, it)
                    return
        lv.add_item(x, y, it)

    # ------------------------------------------------------------------
    def take_damage(self, dmg, cause, elem=None, quiet=False):
        p = self.player
        d = self.derived
        if elem:
            if elem in d["resist"]:
                dmg = dmg // 3
            if elem == "dark":
                dmg = int(dmg * d["stage"].get("dark_vuln", 1.0))
        dmg = max(0, int(dmg))
        if dmg <= 0:
            return
        p.hp -= dmg
        self.disturb = True
        if p.hp <= 0:
            self.die(cause)
            return
        if p.hp < p.mhp // 5 and not quiet:
            self.msg("*** LOW HITPOINT WARNING! ***", "bright_red")

    def cause_name(self, mdef):
        n = mdef["name"]
        if "unique" in mdef["flags"]:
            return n
        return ("an " if n[0].lower() in "aeiou" else "a ") + n

    def player_save(self):
        return self.rng.randint(1, 100) <= self.derived["save"]

    def turn_hostile(self, m):
        mdef = self.c.monsters[m.mid]
        m.hostile = True
        m.sleep = 0
        if "legion" in mdef["flags"] and self.flags.get("legion_truce"):
            self.flags["legion_truce"] = False
            self.flags["legion_betrayed"] = True
            self.msg("The Ashen Legion will remember this betrayal.", "red")
            for o in self.level.monsters:
                if "legion" in self.c.monsters[o.mid]["flags"]:
                    o.hostile = True
