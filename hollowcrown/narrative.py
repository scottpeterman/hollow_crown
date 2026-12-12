"""Quest flags, story events, dialogs, corruption, traps/hazards, lore and endings."""
from .entities import roll

DIRS8 = [(-1, -1), (0, -1), (1, -1), (-1, 0), (1, 0), (-1, 1), (0, 1), (1, 1)]


class NarrativeMixin:
    # ------------------------------------------------------------------
    # conditions
    # ------------------------------------------------------------------
    def check_cond(self, cond):
        if not cond:
            return True
        p = self.player
        f = self.flags
        if "flag" in cond and not f.get(cond["flag"]):
            return False
        if "not_flag" in cond and f.get(cond["not_flag"]):
            return False
        for fl in cond.get("flags", []):
            if not f.get(fl):
                return False
        for fl in cond.get("not_flags", []):
            if f.get(fl):
                return False
        if cond.get("any_not_flags") and all(f.get(fl) for fl in cond["any_not_flags"]):
            return False
        if "min_corruption" in cond and p.corruption < cond["min_corruption"]:
            return False
        if "max_corruption" in cond and p.corruption >= cond["max_corruption"]:
            return False
        if "class" in cond and p.cls not in cond["class"]:
            return False
        if "not_class" in cond and p.cls in cond["not_class"]:
            return False
        if "min_act" in cond and self.max_act() < cond["min_act"]:
            return False
        if "max_act" in cond and self.max_act() > cond["max_act"]:
            return False
        if "has_item" in cond and not any(i.kind == cond["has_item"] for i in p.inv):
            return False
        if "min_gold" in cond and p.gold < cond["min_gold"]:
            return False
        if "min_level" in cond and p.level < cond["min_level"]:
            return False
        return True

    # ------------------------------------------------------------------
    # corruption
    # ------------------------------------------------------------------
    def add_corruption(self, amt, quiet=False):
        p = self.player
        if amt == 0:
            return
        old_stage = self.c.corruption_stage(p.corruption)
        p.corruption = max(0.0, min(100.0, p.corruption + amt))
        new_stage = self.c.corruption_stage(p.corruption)
        if not quiet:
            if amt > 0:
                self.msg(self.rng.choice(self.c.corruption["gain_msgs"]), "magenta")
            else:
                self.msg("Something cold loosens its grip on you.", "bright_white")
        if new_stage["name"] != old_stage["name"]:
            rising = new_stage["min"] > old_stage["min"]
            self.msg(f"Corruption: {new_stage['name']}", "bright_magenta" if rising else "bright_white")
            if rising and new_stage.get("enter_text"):
                self.pager(new_stage["name"], new_stage["enter_text"], "magenta")
            self.calc()
        if p.corruption >= 100 and not self.dead:
            self.pager("Hollow", self.c.corruption["consumed"], "magenta")
            self.die("the whisper of the Hollow Crown")

    def corruption_visions(self):
        stage = self.derived["stage"]
        ch = stage.get("vision_chance", 0)
        if ch and self.level.depth > 0 and self.rng.random() < ch:
            self.msg(self.rng.choice(self.c.corruption["visions"]), "magenta")
            if self.rng.random() < 0.3 and "confused" not in self.player.effects:
                self.player.effects["confused"] = self.rng.randint(1, 3)
            self.disturb = True

    # ------------------------------------------------------------------
    # level events
    # ------------------------------------------------------------------
    def on_first_visit(self, depth, old):
        act = self.c.act_for_depth(depth)
        if act and depth == act["min_depth"]:
            self.pager(f"Act {act['roman']} - {act['name']}", act["intro"], "yellow")
        for ev in self.c.story["depth_events"]:
            if ev["depth"] == depth and self.check_cond(ev.get("cond")):
                self.pager(ev["title"], ev["lines"], ev.get("color", "white"))

    def on_enter_level(self, depth, old):
        lv = self.level
        if depth == 0:
            if old != 0 or not self.stores:
                self.refresh_stores()
            for i, tr in enumerate(self.c.story["town_returns"]):
                key = f"town_msg_{i}"
                if not self.flags.get(key) and self.check_cond(tr.get("cond")):
                    self.flags[key] = True
                    for line in tr["lines"]:
                        self.msg(line, tr.get("color", "yellow"))
            return
        if lv.name:
            self.msg(lv.name, "yellow")
        if lv.storms:
            self.msg("Thunder rolls through the stone. A magical storm rages here.", "bright_blue")
        act = self.c.act_for_depth(depth)
        boss = act.get("boss")
        if boss and boss["depth"] == depth and not self.flags.get(boss["flag"]):
            self.msg(boss.get("arrive", "You feel a terrible presence."), "bright_red")

    def on_monster_death(self, m, mdef):
        od = mdef.get("on_death")
        if not od:
            return
        if od.get("flag"):
            self.flags[od["flag"]] = True
        if od.get("unlock_stairs"):
            for (x, y) in self.level.locked_stairs:
                self.level.set(x, y, ">")
            if self.level.locked_stairs:
                self.msg("Somewhere, stone grinds against stone. A way down is open.", "yellow")
        if od.get("next_phase"):
            nm = self.spawn_monster(od["next_phase"], m.x, m.y, asleep=False, force=True)
            if nm and od.get("phase_text"):
                self.pager(od["phase_title"], od["phase_text"], "bright_magenta")
        if od.get("corruption"):
            self.add_corruption(od["corruption"], quiet=True)
        if od.get("message"):
            self.msg(od["message"], "bright_white")
        if od.get("spawn_npc"):
            for key, f in list(self.level.features.items()):
                if f.get("kind") == "npc_spot":
                    x, y = map(int, key.split(","))
                    self.spawn_monster(od["spawn_npc"], x, y, asleep=False, force=True)
                    break
        if od.get("dialog"):
            self.start_dialog(od["dialog"])
        if od.get("pager"):
            self.pager(od["pager"]["title"], od["pager"]["lines"], od["pager"].get("color", "yellow"))
        if od.get("ending"):
            self.finish_game()

    # ------------------------------------------------------------------
    # dialogs
    # ------------------------------------------------------------------
    def start_dialog(self, did, speaker=None):
        self.pending.append({"type": "dialog", "id": did, "speaker": speaker})

    def dialog_view(self, did):
        dlg = self.c.story["dialogs"][did]
        choices = [(i, ch["text"]) for i, ch in enumerate(dlg["choices"])
                   if self.check_cond(ch.get("cond"))]
        return dlg["title"], dlg["text"], choices

    def choose(self, did, idx, speaker=None):
        dlg = self.c.story["dialogs"][did]
        ch = dlg["choices"][idx]
        if not self.check_cond(ch.get("cond")):
            return []
        self.apply_dialog_effects(ch.get("effects", {}), speaker)
        if ch.get("next"):
            self.start_dialog(ch["next"], speaker)
        return ch.get("result", [])

    def apply_dialog_effects(self, eff, speaker=None):
        p = self.player
        for k, v in eff.get("flags", {}).items():
            self.flags[k] = v
        if eff.get("corruption"):
            self.add_corruption(eff["corruption"])
        for stt, v in eff.get("stats", {}).items():
            p.stats[stt] = min(25, p.stats[stt] + v)
            self.msg(f"Your {stt.upper()} changes.", "bright_green" if v > 0 else "red")
        if eff.get("xp"):
            self.gain_xp(eff["xp"])
        if eff.get("gold"):
            p.gold = max(0, p.gold + eff["gold"])
        if eff.get("max_hp"):
            p.hp_rolls.append(eff["max_hp"])
        if eff.get("kind"):
            it = self.items.make(eff["kind"], max(1, p.depth), magic=False)
            if not self.add_to_inv(it):
                self.level.add_item(p.x, p.y, it)
        if eff.get("artifact") and eff["artifact"] not in self.artifacts_made:
            it = self.items.make_artifact(eff["artifact"])
            if not self.add_to_inv(it):
                self.level.add_item(p.x, p.y, it)
        if eff.get("take_item"):
            for it in list(p.inv):
                if it.kind == eff["take_item"]:
                    p.inv.remove(it)
                    break
        if eff.get("heal"):
            p.hp = p.mhp
            p.mp = p.mmp
        if eff.get("lore"):
            self.read_lore(eff["lore"])
        sp = None
        if isinstance(speaker, str) and speaker.startswith("f:"):
            if eff.get("consume"):
                self.level.features.pop(speaker[2:], None)
        elif speaker is not None:
            sp = next((m for m in self.level.monsters if m.uid == speaker), None)
        if sp and eff.get("remove_speaker"):
            sp.hp = 0
            self.level.monsters = [m for m in self.level.monsters if m.hp > 0]
        if sp and eff.get("hostile"):
            self.turn_hostile(sp)
        if eff.get("spawn_hostile"):
            self.summon_near(p.x, p.y, eff["spawn_hostile"], eff.get("count", 2), max(1, p.depth))
        if eff.get("message"):
            self.msg(eff["message"], "yellow")
        self.calc()

    # ------------------------------------------------------------------
    # neutral monsters / features
    # ------------------------------------------------------------------
    def bump_neutral(self, m):
        mdef = self.c.monsters[m.mid]
        if mdef.get("dialog") and not self.flags.get(mdef.get("dialog_done", "")):
            self.start_dialog(mdef["dialog"], m.uid)
            return
        if mdef.get("plea"):
            self.msg(f"{self.mname(m, cap=True)}: \"{self.rng.choice(mdef['plea'])}\"", "grey")
        else:
            self.msg(f"{self.mname(m, cap=True)} is in your way. (Use A to attack.)", "grey")
        # swap places with harmless neutrals
        p = self.player
        if "never_move" not in mdef["flags"]:
            m.x, m.y, p.x, p.y = p.x, p.y, m.x, m.y
            self.end_turn()

    def trigger_feature(self, key):
        lv = self.level
        f = lv.features[key]
        if f["kind"] == "vignette":
            if not f.get("read"):
                f["read"] = True
                self.msg(f["text"], "bright_black")
                self.disturb = True
        elif f["kind"] == "shrine":
            self.start_dialog(f["dialog"], "f:" + key)

    # ------------------------------------------------------------------
    # traps and hazards
    # ------------------------------------------------------------------
    def trigger_trap(self, key):
        p = self.player
        lv = self.level
        tr = lv.traps[key]
        cls = self.c.classes[p.cls]
        avoid = 0.95 if tr["found"] else cls.get("trap_avoid", 0.0)
        if self.rng.random() < avoid:
            if tr["found"]:
                self.msg("You carefully step around the trap.", "grey")
            else:
                tr["found"] = True
                self.msg("You notice a trap just in time and step around it.", "yellow")
            return
        tr["found"] = True
        t = tr["type"]
        depth = max(1, lv.depth)
        self.disturb = True
        if t == "pit":
            self.msg("You fall into a pit!", "red")
            self.take_damage(roll(self.rng, "2d6") + depth // 3, "a pit")
        elif t == "dart":
            self.msg("A small dart hits you!", "red")
            self.take_damage(roll(self.rng, "1d4") + depth // 4, "a dart trap")
            if "poison" not in self.derived["resist"]:
                p.effects["poison"] = min(20, p.effects.get("poison", 0) + self.rng.randint(5, 10))
                self.msg("You are poisoned!", "green")
        elif t == "teleport":
            self.msg("You hit a teleport trap!", "cyan")
            self.teleport_player(60)
        elif t == "summon":
            self.msg("You trigger a summoning rune!", "red")
            self.summon_near(p.x, p.y, "any", self.rng.randint(2, 3), depth)
            del lv.traps[key]
        elif t == "alarm":
            self.msg("An ancient bell clangs somewhere above you!", "red")
            for m in lv.monsters:
                m.sleep = 0
        elif t == "fire":
            self.msg("You are enveloped in flames!", "red")
            self.take_damage(roll(self.rng, "4d6") + depth, "a fire trap", "fire")
        elif t == "trapdoor":
            nxt = lv.depth + 1
            if self.c.act_for_depth(nxt) is None or nxt > 70:
                return
            self.msg("You fall through a trap door!", "red")
            self.take_damage(roll(self.rng, "2d8"), "a trap door")
            if not self.dead:
                self.change_level(nxt, "fall")

    def disarm(self, dx, dy):
        p = self.player
        key = f"{p.x + dx},{p.y + dy}"
        lv = self.level
        tr = lv.traps.get(key)
        if not tr or not tr["found"]:
            self.msg("You see nothing there to disarm.", "grey")
            return
        cls = self.c.classes[p.cls]
        skill = cls.get("disarm", 30) + p.level * 2 + (self.derived["stats"]["dex"] - 10) * 2
        diff = 10 + lv.depth
        chance = max(5, min(95, skill - diff))
        r = self.rng.randint(1, 100)
        if r <= chance:
            del lv.traps[key]
            self.msg("You have disarmed the trap.", "bright_green")
            self.gain_xp(1 + lv.depth // 2)
        elif r > 90:
            self.msg("You set off the trap!", "red")
            ox, oy = p.x, p.y
            p.x, p.y = p.x + dx, p.y + dy
            self.trigger_trap(key)
            if not self.dead and self.level is lv and (p.x, p.y) == (ox + dx, oy + dy):
                p.x, p.y = ox, oy
        else:
            self.msg("You failed to disarm the trap.", "grey")
        self.end_turn()

    def passive_search(self):
        p = self.player
        lv = self.level
        chance = self.derived["search"]
        for dx, dy in DIRS8:
            key = f"{p.x + dx},{p.y + dy}"
            tr = lv.traps.get(key)
            if tr and not tr["found"] and self.rng.randint(1, 100) <= chance // 3:
                tr["found"] = True
                self.msg("You have found a trap.", "yellow")
                self.disturb = True

    def search(self):
        p = self.player
        lv = self.level
        chance = self.derived["search"] * 2 + 20
        found = False
        for dx, dy in DIRS8:
            key = f"{p.x + dx},{p.y + dy}"
            tr = lv.traps.get(key)
            if tr and not tr["found"] and self.rng.randint(1, 100) <= chance:
                tr["found"] = True
                found = True
                self.msg("You have found a trap.", "yellow")
        if not found:
            self.msg("You search but find nothing.", "grey")
        self.end_turn()

    def tile_hazard(self, t):
        p = self.player
        lv = self.level
        depth = max(1, lv.depth)
        if t == ",":
            if "dark" not in self.derived["resist"]:
                self.msg("The cursed ground drinks at your warmth.", "magenta")
                self.take_damage(roll(self.rng, "1d4") + depth // 6, "cursed ground", "dark")
                self.add_corruption(0.03, quiet=True)
        elif t == ";":
            if self.rng.random() < 0.35 and "poison" not in self.derived["resist"]:
                self.msg("A cloud of spores bursts around you!", "green")
                p.effects["poison"] = min(20, p.effects.get("poison", 0) + self.rng.randint(3, 6))
        elif t == "=":
            if self.rng.random() < 0.05:
                self.msg("The rotten bridge gives way beneath you!", "bright_red")
                self.take_damage(roll(self.rng, "2d8"), "a collapsing bridge")
                if not self.dead and lv.depth < 70:
                    self.change_level(lv.depth + 1, "fall")
        elif t == "`":
            self.msg("Space folds around you!", "bright_magenta")
            self.teleport_player(self.rng.randint(6, 14))
        elif t == "%":
            self.msg("A rune of suppression hums beneath your feet. Your magic grows faint.", "magenta")

    def check_haunted(self):
        p = self.player
        lv = self.level
        for h in lv.haunted:
            if h["triggered"]:
                continue
            rx, ry, rw, rh = h["room"]
            if rx <= p.x < rx + rw and ry <= p.y < ry + rh:
                h["triggered"] = True
                act = self.c.act_for_depth(lv.depth)
                pool = act.get("haunt_monsters", [])
                if not pool:
                    return
                self.msg("The air turns to frost. Pale shapes rise from the floor!", "bright_white")
                n = 0
                for _ in range(self.rng.randint(2, 4)):
                    for _ in range(30):
                        x = self.rng.randint(rx, rx + rw - 1)
                        y = self.rng.randint(ry, ry + rh - 1)
                        if lv.walkable(x, y) and not lv.monster_at(x, y) and (x, y) != (p.x, p.y):
                            if self.spawn_monster(self.rng.choice(pool), x, y, asleep=False):
                                n += 1
                            break
                self.disturb = True

    def storm_tick(self):
        lv = self.level
        if not lv.storms or self.rng.random() > 1 / 30:
            return
        p = self.player
        x = p.x + self.rng.randint(-6, 6)
        y = p.y + self.rng.randint(-4, 4)
        self.pending.append({"type": "anim", "path": [(x, y)], "glyph": "*", "color": "bright_blue",
                             "burst": [x, y, 1]})
        if (x, y) in self.visible:
            self.msg("Lightning arcs through the chamber!", "bright_blue")
        if max(abs(x - p.x), abs(y - p.y)) <= 1:
            self.take_damage(roll(self.rng, "3d8") + lv.depth // 3, "a magical storm", "elec")
        for m in list(lv.monsters):
            if m.hp > 0 and max(abs(m.x - x), abs(m.y - y)) <= 1:
                self.damage_monster(m, roll(self.rng, "3d8"))

    # ------------------------------------------------------------------
    # recall
    # ------------------------------------------------------------------
    def do_recall(self):
        p = self.player
        if p.depth > 0:
            self.msg("You feel yourself yanked upwards!", "bright_cyan")
            self.change_level(0, "recall")
        elif p.max_depth > 0:
            self.msg("You feel yourself yanked downwards!", "bright_cyan")
            self.change_level(p.max_depth, "recall")
        else:
            self.msg("The air settles. There is nowhere to go.", "grey")

    # ------------------------------------------------------------------
    # lore and quest items
    # ------------------------------------------------------------------
    def read_lore(self, lore_id):
        j = self.c.journals.get(lore_id)
        if not j:
            return
        first = lore_id not in self.lore_read
        if first:
            self.lore_read.append(lore_id)
        self.pager(j["title"], j["text"], j.get("color", "white"))
        if first:
            self.gain_xp(5 + j.get("act", 1) * 10)
            for k, v in j.get("flags", {}).items():
                self.flags[k] = v

    def on_pickup(self, it):
        kind = self.c.kinds[it.kind]
        if kind.get("sets_flag") and not self.flags.get(kind["sets_flag"]):
            self.flags[kind["sets_flag"]] = True
            if kind.get("pickup_text"):
                self.pager(kind["name"], kind["pickup_text"], "bright_yellow")

    def read_quest_item(self, it):
        kind = self.c.kinds[it.kind]
        r = kind.get("readable")
        if r == "codex":
            self.try_learn_ritual()
        elif r == "names":
            if self.flags.get("names_translated"):
                self.pager("The Book of Names", self.c.story["book_of_names"], "bright_white")
            else:
                self.msg("Thousands of names in a court script you cannot read. Mira could.", "grey")
        elif kind.get("desc"):
            self.pager(kind["name"], kind["desc"], "yellow")
        else:
            self.msg("You cannot read that.", "grey")

    def try_learn_ritual(self):
        if self.flags.get("ritual_known"):
            self.pager("The Ritual of Unbinding", self.c.story["ritual_known"], "bright_cyan")
            return
        missing = []
        for fl, label in (("frag1", "the First Fragment of the Final Seal"),
                          ("frag2", "the Second Fragment of the Final Seal"),
                          ("frag3", "the Third Fragment of the Final Seal"),
                          ("crown_origin_known", "an understanding of what the crown truly is "
                                                 "(the Drowned Tablet, translated)")):
            if not self.flags.get(fl):
                missing.append(label)
        if missing:
            lines = list(self.c.story["ritual_incomplete"]) + [""] + [f"  - {m}" for m in missing]
            self.pager("The Codex of Unbinding", lines, "cyan")
            return
        self.flags["ritual_known"] = True
        self.gain_xp(5000)
        self.pager("The Ritual of Unbinding", self.c.story["ritual_learned"], "bright_cyan")

    # ------------------------------------------------------------------
    # endings
    # ------------------------------------------------------------------
    def determine_ending(self):
        for e in sorted(self.c.endings.values(), key=lambda e: e["priority"]):
            if self.check_cond(e.get("requires")):
                return e["id"]
        return "broken_seal"

    def ending_eligibility(self):
        """Human-readable status of each ending's requirements (for the character sheet)."""
        f = self.flags
        p = self.player
        return [
            ("Book of Names recovered", bool(f.get("has_book_of_names"))),
            ("Book of Names translated", bool(f.get("names_translated"))),
            ("Blade of Severance reforged", bool(f.get("blade_reforged"))),
            ("Ritual of Unbinding learned", bool(f.get("ritual_known"))),
            (f"Corruption below 25 (now {int(p.corruption)})", p.corruption < 25),
        ]

    def finish_game(self):
        eid = self.determine_ending()
        self.ending = eid
        self.won = True
        e = self.c.endings[eid]
        p = self.player
        self.chronicle(f"{p.name} the level {p.level} {self.c.classes[p.cls]['name']} "
                       f"defeated the Hollow King. Ending: {e['title']} "
                       f"(corruption {int(p.corruption)}, turn {self.turn}).")
        self.pending.append({"type": "ending", "id": eid})
