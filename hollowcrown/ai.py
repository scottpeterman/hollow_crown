"""Monster behaviour: waking, movement, melee, spells."""
from .entities import roll

DIRS8 = [(-1, -1), (0, -1), (1, -1), (-1, 0), (1, 0), (-1, 1), (0, 1), (1, 1)]


def sgn(v):
    return (v > 0) - (v < 0)


class AIMixin:
    def monster_speed(self, m):
        mdef = self.c.monsters[m.mid]
        s = mdef.get("speed", 10)
        if "slow" in m.status:
            s -= 4
        return max(2, s)

    def monster_act(self, m):
        mdef = self.c.monsters[m.mid]
        p = self.player
        lv = self.level
        flags = mdef["flags"]
        # status ticks
        for k in list(m.status):
            m.status[k] -= 1
            if m.status[k] <= 0:
                del m.status[k]
        if "regen" in flags and m.hp < m.mhp:
            m.hp = min(m.mhp, m.hp + max(1, m.mhp // 50))
        if mdef.get("needs_blade") and not self.derived["severance"] and m.hp < m.mhp:
            m.hp = min(m.mhp, m.hp + max(1, m.mhp // 40))
        if "held" in m.status:
            return
        dist = max(abs(m.x - p.x), abs(m.y - p.y))
        # sleeping
        if m.sleep > 0:
            if dist <= 20:
                noise = max(1, 14 - self.derived["stealth"])
                m.sleep -= self.rng.randint(0, noise)
                if m.sleep <= 0:
                    m.sleep = 0
                    if self.monster_visible(m):
                        self.msg(f"{self.mname(m, cap=True)} wakes up.", "yellow")
                        self.disturb = True
            return
        if not m.hostile:
            self.neutral_act(m, mdef, dist)
            return
        in_los = (m.x, m.y) in self.los
        # spells
        spells = mdef.get("spells")
        if spells and in_los and dist <= 18 and "never_cast" not in m.status:
            freq = spells["freq"]
            if "ranged" in flags and dist > 1:
                freq = max(2, freq - 1)
            if self.rng.randint(1, freq) == 1:
                if self.monster_cast(m, mdef):
                    return
        # fleeing
        afraid = "afraid" in m.status
        if "ranged" in flags and in_los and dist <= 2 and "never_move" not in flags and \
                m.hp > m.mhp // 2 and self.rng.random() < 0.4:
            afraid = True
        if afraid:
            self.monster_flee(m, mdef)
            return
        if "confused" in m.status or ("erratic" in mdef and self.rng.randint(1, 100) <= mdef["erratic"]):
            self.monster_step(m, mdef, *self.rng.choice(DIRS8))
            return
        if dist == 1 and abs(m.x - p.x) <= 1 and abs(m.y - p.y) <= 1:
            self.monster_melee(m, mdef)
            return
        if "never_move" in flags:
            return
        self.monster_approach(m, mdef, in_los)

    def neutral_act(self, m, mdef, dist):
        if "never_move" in mdef["flags"] or self.rng.random() < 0.7:
            if dist <= 3 and mdef.get("plea") and self.rng.random() < 0.05 and self.monster_visible(m):
                self.msg(f"{self.mname(m, cap=True)} whispers: \"{self.rng.choice(mdef['plea'])}\"", "grey")
            return
        self.monster_step(m, mdef, *self.rng.choice(DIRS8))

    # ------------------------------------------------------------------
    def can_enter(self, m, mdef, x, y):
        lv = self.level
        if not lv.in_bounds(x, y) or x in (0, lv.width - 1) or y in (0, lv.height - 1):
            return False
        if (x, y) == (self.player.x, self.player.y):
            return False
        if lv.monster_at(x, y):
            return False
        t = lv.tile(x, y)
        if "pass_wall" in mdef["flags"]:
            return t != " "
        if t == "+":
            return True
        return lv.walkable(x, y) and t not in "1234567"

    def monster_step(self, m, mdef, dx, dy):
        nx, ny = m.x + dx, m.y + dy
        if not self.can_enter(m, mdef, nx, ny):
            return False
        lv = self.level
        if lv.tile(nx, ny) == "+" and "pass_wall" not in mdef["flags"]:
            lv.set(nx, ny, "'")
            if (nx, ny) in self.visible:
                self.msg("You hear a door burst open!", "grey")
            return True
        m.x, m.y = nx, ny
        return True

    def monster_approach(self, m, mdef, in_los):
        p = self.player
        if in_los or "pass_wall" in mdef["flags"]:
            dx, dy = sgn(p.x - m.x), sgn(p.y - m.y)
            tries = [(dx, dy)]
            if dx and dy:
                tries += [(dx, 0), (0, dy)]
            elif dx:
                tries += [(dx, 1), (dx, -1)]
            else:
                tries += [(1, dy), (-1, dy)]
            for (tx, ty) in tries:
                if self.monster_step(m, mdef, tx, ty):
                    return
        # follow the flow map (sound of the player)
        here = self.flow.get((m.x, m.y))
        best = None
        for dx, dy in DIRS8:
            v = self.flow.get((m.x + dx, m.y + dy))
            if v is None:
                continue
            if here is not None and v >= here:
                continue
            if best is None or v < best[0]:
                best = (v, dx, dy)
        if best and self.monster_step(m, mdef, best[1], best[2]):
            return
        if self.rng.random() < 0.3:
            self.monster_step(m, mdef, *self.rng.choice(DIRS8))

    def monster_flee(self, m, mdef):
        p = self.player
        best = None
        for dx, dy in DIRS8:
            nx, ny = m.x + dx, m.y + dy
            if not self.can_enter(m, mdef, nx, ny):
                continue
            d = (nx - p.x) ** 2 + (ny - p.y) ** 2
            if best is None or d > best[0]:
                best = (d, dx, dy)
        if best:
            self.monster_step(m, mdef, best[1], best[2])
        elif max(abs(m.x - p.x), abs(m.y - p.y)) == 1:
            self.monster_melee(m, mdef)

    # ------------------------------------------------------------------
    def monster_melee(self, m, mdef):
        p = self.player
        d = self.derived
        name = self.mname(m, cap=True)
        power = 60 + mdef["level"] * 3
        for blow in mdef.get("blows", []):
            if self.dead:
                return
            method, dice = blow[0], blow[1]
            effect = blow[2] if len(blow) > 2 else "HURT"
            if not self.test_hit(power, d["ac"]):
                self.msg(f"{name} misses you.", "grey")
                continue
            dmg = roll(self.rng, dice)
            if effect == "HURT" or effect in ("POISON", "PARALYZE", "CONFUSE", "TERRIFY",
                                               "EXP", "CORRUPT", "DRAIN_MANA", "EAT_GOLD"):
                ac = min(240, d["ac"])
                dmg -= dmg * ac // 400
            self.msg(f"{name} {VERBS.get(method, method.lower() + 's')} you.", "red")
            elem = {"FIRE": "fire", "COLD": "cold", "ELEC": "elec", "ACID": "acid",
                    "DARK": "dark", "NETHER": "dark"}.get(effect)
            self.take_damage(dmg, self.cause_name(mdef), elem)
            if self.dead:
                return
            self.melee_effect(m, mdef, effect)
            if m.hp <= 0 or self.level is None:
                return

    def melee_effect(self, m, mdef, effect):
        p = self.player
        if effect == "POISON" and "poison" not in self.derived["resist"]:
            p.effects["poison"] = min(20, p.effects.get("poison", 0) + self.rng.randint(3, 8))
            self.msg("You are poisoned!", "green")
        elif effect == "PARALYZE":
            if self.derived["free_act"]:
                self.msg("You are unaffected!", "grey")
            elif self.can_afflict("paralyzed") and not self.player_save():
                p.effects["paralyzed"] = self.rng.randint(1, 3)
                self.msg("You are paralysed!", "magenta")
        elif effect == "CONFUSE" and not self.player_save():
            p.effects["confused"] = max(p.effects.get("confused", 0), self.rng.randint(2, 4))
            self.msg("You are confused!", "magenta")
        elif effect == "TERRIFY" and not self.derived["fear_immune"] and self.can_afflict("afraid") \
                and not self.player_save():
            p.effects["afraid"] = max(p.effects.get("afraid", 0), self.rng.randint(3, 6))
            self.msg("You are terrified!", "magenta")
        elif effect == "EXP" and not self.player_save():
            loss = max(1, p.xp // 50)
            p.xp = max(0, p.xp - loss)
            self.msg("You feel your life draining away!", "magenta")
        elif effect == "CORRUPT":
            amt = 0.5 + mdef["level"] / 40.0
            self.add_corruption(amt)
        elif effect == "DRAIN_MANA" and p.mp > 0:
            p.mp = max(0, p.mp - self.rng.randint(2, 8))
            self.msg("Your mana drains away.", "blue")
        elif effect == "EAT_GOLD" and p.gold > 0:
            if self.rng.randint(1, 100) < self.derived["stats"]["dex"] * 3:
                self.msg("You quickly protect your money pouch!", "yellow")
                return
            amt = min(p.gold, max(10, p.gold // 10 + self.rng.randint(0, 25)))
            p.gold -= amt
            self.msg(f"Your purse feels lighter! ({amt} gold)", "yellow")
            self.msg(f"{self.mname(m, cap=True)} vanishes into the dark.", "yellow")
            self.monster_teleport(m, 25)

    def monster_teleport(self, m, dist):
        lv = self.level
        for _ in range(200):
            x = m.x + self.rng.randint(-dist, dist)
            y = m.y + self.rng.randint(-dist, dist)
            if lv.in_bounds(x, y) and lv.walkable(x, y) and not lv.monster_at(x, y) and \
                    (x, y) != (self.player.x, self.player.y):
                m.x, m.y = x, y
                return

    # ------------------------------------------------------------------
    def monster_cast(self, m, mdef):
        spells = mdef["spells"]["list"]
        spell = self.rng.choice(spells)
        parts = spell.split(":")
        kind = parts[0]
        p = self.player
        name = self.mname(m, cap=True)
        seen = self.monster_visible(m)
        caster = name if seen else "Something"
        if kind == "bolt":
            elem, dice = parts[1], parts[2]
            path = self.project_path(m.x, m.y, p.x, p.y, 20)
            if not path or path[-1] != (p.x, p.y):
                return False
            self.pending.append({"type": "anim", "path": path, "glyph": "*",
                                 "color": _ECOL.get(elem, "red")})
            self.msg(f"{caster} casts a {elem_name(elem)} bolt.", "red")
            self.take_damage(roll(self.rng, dice), f"{mdef['name']}'s magic", elem)
            return True
        if kind == "arrow":
            path = self.project_path(m.x, m.y, p.x, p.y, 20)
            if not path or path[-1] != (p.x, p.y):
                return False
            self.pending.append({"type": "anim", "path": path, "glyph": "-", "color": "white"})
            if self.test_hit(60 + mdef["level"] * 3, self.derived["ac"]):
                self.msg(f"{caster} fires a missile. It hits you.", "red")
                self.take_damage(roll(self.rng, parts[1]), "an arrow")
            else:
                self.msg(f"{caster} fires a missile, but misses.", "grey")
            return True
        if kind == "breath":
            elem = parts[1]
            path = self.project_path(m.x, m.y, p.x, p.y, 20)
            if not path or path[-1] != (p.x, p.y):
                return False
            dmg = min(int(parts[2]) if len(parts) > 2 else 400, m.hp // 4 + 5)
            self.pending.append({"type": "anim", "path": path, "glyph": "*",
                                 "color": _ECOL.get(elem, "red"), "burst": [p.x, p.y, 1]})
            self.msg(f"{caster} breathes {elem_name(elem)}.", "bright_red")
            self.take_damage(dmg, f"the breath of {mdef['name']}", elem)
            return True
        if kind == "ball":
            elem, dice = parts[1], parts[2]
            self.msg(f"{caster} invokes a storm of {elem_name(elem)}.", "red")
            self.pending.append({"type": "anim", "path": [(p.x, p.y)], "glyph": "*",
                                 "color": _ECOL.get(elem, "red"), "burst": [p.x, p.y, 2]})
            self.take_damage(roll(self.rng, dice), f"{mdef['name']}'s sorcery", elem)
            return True
        if kind == "heal":
            if m.hp >= m.mhp:
                return False
            m.hp = min(m.mhp, m.hp + m.mhp // 3)
            if seen:
                self.msg(f"{name} looks healthier.", "yellow")
            return True
        if kind == "blink":
            self.monster_teleport(m, 8)
            if seen:
                self.msg(f"{name} blinks away.", "yellow")
            return True
        if kind == "tele_to":
            self.msg(f"{caster} commands you to return.", "magenta")
            for dx, dy in DIRS8:
                x, y = m.x + dx, m.y + dy
                if self.level.walkable(x, y) and not self.level.monster_at(x, y):
                    p.x, p.y = x, y
                    break
            return True
        if kind == "summon":
            what = parts[1]
            n = self.summon_near(m.x, m.y, what, int(parts[2]) if len(parts) > 2 else 2,
                                 mdef["level"], mdef.get("kin"))
            if n:
                self.msg(f"{caster} calls for aid!" if what != "undead"
                         else f"{caster} calls the dead to rise!", "bright_red")
                return True
            return False
        if kind == "scare":
            self.msg(f"{caster} casts a fearful illusion.", "magenta")
            if self.derived["fear_immune"] or not self.can_afflict("afraid") or self.player_save():
                self.msg("You refuse to be frightened.", "grey")
            else:
                p.effects["afraid"] = max(p.effects.get("afraid", 0), self.rng.randint(3, 6))
                self.msg("You are terrified!", "magenta")
            return True
        if kind == "confuse":
            self.msg(f"{caster} whispers a maddening word.", "magenta")
            if self.player_save():
                self.msg("You disbelieve the feeble spell.", "grey")
            else:
                p.effects["confused"] = max(p.effects.get("confused", 0), self.rng.randint(2, 4))
                self.msg("You are confused!", "magenta")
            return True
        if kind == "paralyze":
            self.msg(f"{caster} stares deep into your eyes.", "magenta")
            if self.derived["free_act"] or not self.can_afflict("paralyzed") or self.player_save():
                self.msg("You resist the effects.", "grey")
            else:
                p.effects["paralyzed"] = self.rng.randint(1, 3)
                self.msg("You are paralysed!", "magenta")
            return True
        if kind == "curse":
            self.msg(f"{caster} points at you and curses.", "red")
            if self.player_save():
                self.msg("You resist the curse.", "grey")
            else:
                self.take_damage(roll(self.rng, parts[1]), f"{mdef['name']}'s curse")
            return True
        if kind == "drain_mana":
            if p.mp <= 0:
                return False
            amt = min(p.mp, self.rng.randint(3, 12))
            p.mp -= amt
            m.hp = min(m.mhp, m.hp + amt * 4)
            self.msg(f"{caster} draws psychic energy from you.", "blue")
            return True
        if kind == "darkness":
            lv = self.level
            for y in range(p.y - 3, p.y + 4):
                for x in range(p.x - 3, p.x + 4):
                    if lv.in_bounds(x, y):
                        lv.lit[y][x] = False
            self.msg(f"{caster} gestures, and darkness falls.", "blue")
            return True
        if kind == "corrupt":
            self.msg(f"{caster} speaks a word that should not exist.", "magenta")
            if self.player_save() and self.rng.random() < 0.5:
                self.msg("You close your mind to it.", "grey")
            else:
                self.add_corruption(float(parts[1]))
            return True
        if kind == "shriek":
            self.msg(f"{caster} makes a high-pitched shriek.", "yellow")
            for o in self.level.monsters:
                o.sleep = 0
            return True
        return False

    def summon_near(self, x, y, what, count, level, kin=None):
        lv = self.level
        pool = []
        if what in self.c.monsters:
            pool = [what]
        else:
            for mm in self.c.monsters.values():
                if "unique" in mm["flags"] or "boss" in mm["flags"] or mm.get("no_summon"):
                    continue
                if mm["level"] > level + 3 or mm["level"] < level - 25:
                    continue
                if what == "kin" and (not kin or mm.get("kin") != kin):
                    continue
                if what in ("undead", "demon", "animal") and what not in mm["flags"]:
                    continue
                pool.append(mm["id"])
        if not pool:
            return 0
        made = 0
        for _ in range(count):
            for _ in range(20):
                nx = x + self.rng.randint(-2, 2)
                ny = y + self.rng.randint(-2, 2)
                if lv.walkable(nx, ny) and not lv.monster_at(nx, ny) and \
                        (nx, ny) != (self.player.x, self.player.y):
                    m = self.spawn_monster(self.rng.choice(pool), nx, ny, asleep=False)
                    if m:
                        made += 1
                    break
        return made


VERBS = {"BASH": "bashes", "CRUSH": "crushes", "TOUCH": "touches", "GAZE": "gazes at",
         "ENGULF": "engulfs", "HIT": "hits", "BITE": "bites", "CLAW": "claws", "STING": "stings"}

_ECOL = {"fire": "red", "cold": "bright_white", "elec": "bright_blue", "acid": "green",
         "poison": "bright_green", "dark": "magenta", "nether": "magenta", "water": "blue",
         "holy": "bright_yellow", "arcane": "bright_cyan", "void": "bright_magenta"}


def elem_name(e):
    return {"elec": "lightning", "nether": "nether", "void": "void"}.get(e, e)
