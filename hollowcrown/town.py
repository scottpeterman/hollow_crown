"""Ashwick: merchants, services and the people who live there."""
from .entities import Item
from .itemgen import FLAVORED

STAT_NAMES = {"str": "Strength", "dex": "Dexterity", "con": "Constitution",
              "int": "Intelligence", "wis": "Wisdom"}


class TownMixin:
    def npc_for_door(self, door):
        for nid in self.c.npc_order:
            if self.c.npcs[nid]["door"] == door:
                return nid
        return None

    def npc_display(self, nid):
        n = self.c.npcs[nid]
        name, title = n["name"], n["title"]
        for alt in n.get("alt", []):
            if self.check_cond(alt.get("cond")):
                name, title = alt["name"], alt["title"]
        return name, title

    def npc_talk(self, nid):
        n = self.c.npcs[nid]
        lines = ["..."]
        for entry in n["talk"]:
            if self.check_cond(entry.get("cond")):
                lines = entry["lines"]
        return lines

    def npc_refuses(self, nid):
        n = self.c.npcs[nid]
        ra = n.get("refuse_at")
        return ra is not None and self.player.corruption >= ra

    # ------------------------------------------------------------------
    def refresh_stores(self):
        depth_base = 5 + self.max_act() * 5
        for nid in self.c.npc_order:
            n = self.c.npcs[nid]
            st = n.get("store")
            if not st:
                continue
            stock = []
            for kid in st.get("always", []):
                if self.check_cond(st.get("always_cond", {}).get(kid)):
                    it = self.items.make(kid, 0, magic=False)
                    it.identified = True
                    if self.c.kinds[kid]["type"] == "ammo":
                        it.qty = 40
                    stock.append(it)
            good = st.get("good", False)
            depth = depth_base + (10 if good else 0)
            tries = 0
            while len(stock) < st["count"] and tries < 200:
                tries += 1
                it = self.items.random_item(depth if good else min(depth, 40),
                                            types=st["types"], good=good)
                if not it or it.cursed:
                    continue
                kind = self.c.kinds[it.kind]
                if kind.get("quest") or kind["type"] in ("journal", "manuscript", "quest"):
                    continue
                if kind.get("no_store"):
                    continue
                it.identified = True
                if kind["type"] in FLAVORED:
                    pass
                stock.append(it)
            self.stores[nid] = stock

    def price_mult(self, nid):
        n = self.c.npcs[nid]
        return n.get("markup", 1.0) * self.derived["stage"].get("price_mult", 1.0)

    def buy_price(self, nid, it):
        base = self.items.value(it)
        if base <= 0:
            base = self.c.kinds[it.kind].get("cost", 10)
        return max(1, int(base * self.price_mult(nid)))

    def sell_price(self, it):
        kind = self.c.kinds[it.kind]
        if kind["type"] in ("quest",) or kind.get("no_sell"):
            return 0
        if kind["type"] in FLAVORED and it.kind not in self.aware:
            return max(1, kind.get("cost", 10) // 6)
        return max(0, self.items.value(it) // 3)

    def store_name(self, nid, it):
        kind = self.c.kinds[it.kind]
        # everything in a shop is known to the shopkeeper; show the true name
        if kind["type"] in FLAVORED:
            was = it.kind in self.aware
            self.aware.add(it.kind)
            name = self.items.name(it)
            if not was:
                self.aware.discard(it.kind)
            return name
        return self.items.name(it)

    def buy(self, nid, idx):
        p = self.player
        if self.npc_refuses(nid):
            return self.c.npcs[nid].get("refuse_text", "They will not trade with you.")
        stock = self.stores.get(nid, [])
        if not (0 <= idx < len(stock)):
            return None
        it = stock[idx]
        kind = self.c.kinds[it.kind]
        unit = it.qty if kind["type"] == "ammo" else 1
        price_each = self.buy_price(nid, it)
        price = price_each if kind["type"] == "ammo" else price_each
        if kind["type"] == "ammo":
            price = max(1, price_each * it.qty // 20)
        if p.gold < price:
            return "You do not have enough gold."
        new = Item.from_dict(it.to_dict())
        new.uid = Item._next_uid
        Item._next_uid += 1
        new.qty = unit
        if not self.add_to_inv(new, quiet=True):
            return "You cannot carry that many items."
        p.gold -= price
        if kind["type"] in FLAVORED:
            self.aware.add(it.kind)
        it.qty -= unit
        if it.qty <= 0:
            if kind["id"] in self.c.npcs[nid].get("store", {}).get("always", []) and kind["type"] != "ammo":
                it.qty = 1  # staples never run out
            else:
                stock.pop(idx)
        return f"You bought {self.items.name(new)} for {price} gold."

    def sell(self, nid, inv_idx):
        p = self.player
        n = self.c.npcs[nid]
        if self.npc_refuses(nid):
            return n.get("refuse_text", "They will not trade with you.")
        it = p.inv[inv_idx]
        kind = self.c.kinds[it.kind]
        if kind["type"] not in n.get("buys", []):
            return f"{n['name']} has no interest in that."
        price_each = self.sell_price(it)
        if price_each <= 0:
            return f"{n['name']} will not buy that."
        qty = it.qty
        price = price_each * qty if kind["type"] != "ammo" else max(1, price_each * qty // 20)
        p.inv.pop(inv_idx)
        it.identified = True
        if kind["type"] in FLAVORED:
            self.aware.add(it.kind)
        p.gold += price
        stock = self.stores.setdefault(nid, [])
        if len(stock) < 22:
            stock.append(it)
        return f"You sold {self.items.name(it)} for {price} gold."

    # ------------------------------------------------------------------
    def services(self, nid):
        p = self.player
        n = self.c.npcs[nid]
        out = []
        for sid in n.get("services", []):
            if sid == "heal":
                cost = 10 * max(1, self.max_act())
                if p.corruption >= 50:
                    out.append({"id": sid, "label": "Healing", "cost": cost, "ok": False,
                                "reason": "Elara will not lay hands on what you are becoming."})
                else:
                    out.append({"id": sid, "label": "Healing (restore body and mind)", "cost": cost,
                                "ok": p.gold >= cost, "reason": "Not enough gold."})
            elif sid == "purify":
                cost = 200 * (self.purify_count + 1)
                ok = p.corruption >= 1 and p.gold >= cost
                out.append({"id": sid, "label": "Purification (-10 corruption)", "cost": cost,
                            "ok": ok, "reason": "You carry no taint she can lift." if p.corruption < 1
                            else "Not enough gold."})
            elif sid == "train":
                cost = 250 * (p.trained + 1) ** 2
                allowed = p.trained < 1 + p.level // 5
                out.append({"id": sid, "label": "Training (+1 to a stat)", "cost": cost,
                            "ok": allowed and p.gold >= cost, "arg": "stat",
                            "reason": "Osric says you need more experience first." if not allowed
                            else "Not enough gold."})
            elif sid == "identify":
                unk = [i for i in p.inv if not i.identified or
                       (self.c.kinds[i.kind]["type"] in FLAVORED and i.kind not in self.aware)]
                cost = 40 * len(unk)
                out.append({"id": sid, "label": f"Identify pack ({len(unk)} unknown)", "cost": cost,
                            "ok": bool(unk) and p.gold >= cost,
                            "reason": "Nothing to identify." if not unk else "Not enough gold."})
            elif sid == "translate":
                cands = [i for i in p.inv if self.c.kinds[i.kind]["type"] == "manuscript" or
                         (self.c.kinds[i.kind].get("translatable") and
                          not self.flags.get(self.c.kinds[i.kind]["translatable"]))]
                out.append({"id": sid, "label": "Translate a manuscript", "cost": 0,
                            "ok": bool(cands), "arg": "translate",
                            "reason": "You carry nothing she needs to read."})
            elif sid == "reforge":
                has = any(i.kind == "broken_blade" for i in p.inv)
                out.append({"id": sid, "label": "Reforge the Blade of Severance", "cost": 0,
                            "ok": has, "reason": "You have nothing worth that fire." if not has else ""})
            elif sid == "enchant_weapon":
                w = p.equip.get("weapon")
                cost = 120 * (1 + max(0, (w.to_h + w.to_d) if w else 0))
                ok = bool(w) and not w.artifact and (w.to_h + w.to_d) < 20 and p.gold >= cost
                out.append({"id": sid, "label": "Hone your weapon (+1,+1)", "cost": cost, "ok": ok,
                            "reason": "Garrick shakes his head." if not w or w.artifact or
                            (w.to_h + w.to_d) >= 20 else "Not enough gold."})
            elif sid == "enchant_armor":
                body = p.equip.get("body")
                cost = 120 * (1 + max(0, body.to_a if body else 0))
                ok = bool(body) and not body.artifact and body.to_a < 12 and p.gold >= cost
                out.append({"id": sid, "label": "Reinforce your armour (+1)", "cost": cost, "ok": ok,
                            "reason": "Garrick shakes his head." if not body or body.artifact or
                            body.to_a >= 12 else "Not enough gold."})
            elif sid == "recharge":
                wands = [i for i in p.inv if self.c.kinds[i.kind]["type"] == "wand"]
                cost = 60 * len(wands)
                out.append({"id": sid, "label": "Recharge your wands", "cost": cost,
                            "ok": bool(wands) and p.gold >= cost,
                            "reason": "You carry no wands." if not wands else "Not enough gold."})
        if self.npc_refuses(nid):
            for s in out:
                if s["id"] not in ("purify",):
                    s["ok"] = False
                    s["reason"] = n.get("refuse_text", "They will not deal with you.")
        return out

    def do_service(self, nid, sid, arg=None):
        p = self.player
        svc = next((s for s in self.services(nid) if s["id"] == sid), None)
        if not svc:
            return ["That is not offered here."]
        if not svc["ok"]:
            return [svc["reason"]]
        if sid == "heal":
            p.gold -= svc["cost"]
            p.hp = p.mhp
            p.mp = p.mmp
            for e in ("poison", "confused", "afraid", "paralyzed"):
                p.effects.pop(e, None)
            return ["Sister Elara's hands are warm. Your wounds close."]
        if sid == "purify":
            p.gold -= svc["cost"]
            self.purify_count += 1
            self.add_corruption(-10, quiet=True)
            self.calc()
            return ["Elara chants in a language older than the chapel.",
                    "Something black and slick leaves you like a held breath."]
        if sid == "train":
            if arg not in STAT_NAMES:
                return ["Osric waits for you to choose."]
            if p.stats[arg] >= 25:
                return ["Osric: 'There's nothing left I can teach you there.'"]
            p.gold -= svc["cost"]
            p.trained += 1
            p.stats[arg] += 1
            self.calc()
            return [f"Osric drills you until you cannot stand. Your {STAT_NAMES[arg]} improves."]
        if sid == "identify":
            p.gold -= svc["cost"]
            self.apply_effect({"type": "identify"}, source="service")
            return ["Mira peers at each item through a cracked lens and names it."]
        if sid == "translate":
            if arg is None or not (0 <= arg < len(p.inv)):
                return ["Mira waits for you to hand her something."]
            it = p.inv[arg]
            kind = self.c.kinds[it.kind]
            if kind["type"] == "manuscript":
                p.inv.pop(arg)
                self.read_lore(it.lore)
                return ["Mira works by candlelight for an hour, then reads it aloud to you."]
            if kind.get("translatable") and not self.flags.get(kind["translatable"]):
                self.flags[kind["translatable"]] = True
                tr = kind.get("translation", {})
                if tr.get("corruption"):
                    self.add_corruption(tr["corruption"], quiet=True)
                if tr.get("xp"):
                    self.gain_xp(tr["xp"])
                if tr.get("lines"):
                    self.pager(kind["name"], tr["lines"], "bright_white")
                return [tr.get("short", "Mira translates it.")]
            return ["Mira has already read that."]
        if sid == "reforge":
            for it in list(p.inv):
                if it.kind == "broken_blade":
                    p.inv.remove(it)
                    break
            art = self.items.make_artifact("blade_of_severance")
            if not self.add_to_inv(art, quiet=True):
                self.level.add_item(p.x, p.y, art)
            self.flags["blade_reforged"] = True
            self.pager("The Blade of Severance", self.c.story["reforge"], "bright_yellow")
            return ["Garrick hands you the blade without a word. His hands are shaking."]
        if sid == "enchant_weapon":
            w = p.equip["weapon"]
            p.gold -= svc["cost"]
            w.to_h += 1
            w.to_d += 1
            self.calc()
            return [f"Garrick hones your {self.items.name(w, article=False)}."]
        if sid == "enchant_armor":
            b = p.equip["body"]
            p.gold -= svc["cost"]
            b.to_a += 1
            self.calc()
            return [f"Garrick reinforces your {self.items.name(b, article=False)}."]
        if sid == "recharge":
            p.gold -= svc["cost"]
            for i in p.inv:
                k = self.c.kinds[i.kind]
                if k["type"] == "wand":
                    i.charges += self.rng.randint(2, 6)
            return ["Fenwick mutters over each wand. They grow warm."]
        return ["Nothing happens."]

    def translate_candidates(self):
        p = self.player
        out = []
        for i, it in enumerate(p.inv):
            k = self.c.kinds[it.kind]
            if k["type"] == "manuscript" or (k.get("translatable") and not self.flags.get(k["translatable"])):
                out.append(i)
        return out
