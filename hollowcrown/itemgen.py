"""Item creation, naming and valuation."""
from .entities import Item, roll

WEARABLE = {"weapon", "bow", "armor", "light", "ring", "amulet"}
FLAVORED = {"potion", "scroll", "wand", "ring", "amulet"}
STACKABLE = {"potion", "scroll", "ammo", "gold", "journal", "manuscript"}


def kind_slot(kind):
    t = kind["type"]
    if t == "weapon":
        return "weapon"
    if t == "bow":
        return "bow"
    if t == "armor":
        return kind["slot"]
    if t == "light":
        return "light"
    if t == "amulet":
        return "amulet"
    if t == "ring":
        return "ring"
    return None


class ItemFactory:
    def __init__(self, game):
        self.g = game
        self.c = game.c

    # ------------------------------------------------------------------
    def make(self, kind_id, depth=0, magic=True, qty=None):
        kind = self.c.kinds[kind_id]
        it = Item(kind_id, 1)
        t = kind["type"]
        rng = self.g.rng
        if qty is not None:
            it.qty = qty
        elif t == "ammo":
            it.qty = rng.randint(10, 25)
        elif t in ("potion", "scroll") and rng.random() < 0.25:
            it.qty = rng.randint(2, 4)
        if t == "wand":
            it.charges = roll(rng, kind.get("charges", "1d5+3"))
        if t in ("potion", "scroll", "wand", "book", "journal", "manuscript",
                 "quest", "gold", "ammo"):
            it.identified = True
        if t in ("ring", "amulet"):
            it.to_a = kind.get("to_a", 0)
            it.to_h = kind.get("to_h", 0)
            it.to_d = kind.get("to_d", 0)
            if kind.get("pval_dice"):
                bonus = roll(rng, kind["pval_dice"]) + depth // 15
                if kind.get("pval_field") == "to_a":
                    it.to_a = bonus
                elif kind.get("pval_field") == "to_d":
                    it.to_d = bonus
                    it.to_h = bonus
        if magic and t in ("weapon", "bow", "armor", "ammo"):
            self._apply_magic(it, kind, depth)
        if t == "light":
            it.identified = True
        return it

    def _apply_magic(self, it, kind, depth):
        rng = self.g.rng
        roll_ = rng.random()
        good = 0.10 + depth / 140.0
        great = 0.02 + depth / 400.0
        if roll_ < 0.07:
            it.cursed = True
            pen = rng.randint(1, 3 + depth // 10)
            if kind["type"] == "armor":
                it.to_a = -pen
            else:
                it.to_h, it.to_d = -pen, -pen
            return
        if roll_ < 0.07 + good:
            boost = rng.randint(1, 3 + depth // 8)
            if kind["type"] == "armor":
                it.to_a = boost
            else:
                it.to_h = rng.randint(1, boost)
                it.to_d = rng.randint(1, boost)
            if rng.random() < great / good * 2:
                egos = [e for e in self.c.egos.values()
                        if kind["type"] in e["applies"] and e["level"] <= depth + 5]
                if egos:
                    e = rng.choice(egos)
                    it.ego = e["id"]
                    it.to_h += e.get("to_h", 0)
                    it.to_d += e.get("to_d", 0)
                    it.to_a += e.get("to_a", 0)

    def make_artifact(self, art_id):
        art = self.c.artifacts[art_id]
        it = self.make(art["base"], magic=False)
        it.artifact = art_id
        it.to_h = art.get("to_h", 0)
        it.to_d = art.get("to_d", 0)
        it.to_a = art.get("to_a", 0)
        it.cursed = art.get("cursed", False)
        it.identified = True
        self.g.artifacts_made.append(art_id)
        return it

    def random_kind(self, depth, types=None):
        rng = self.g.rng
        pool = []
        for k in self.c.kinds.values():
            if k.get("rarity", 0) <= 0:
                continue
            if types and k["type"] not in types:
                continue
            if k["level"] > depth + 3:
                continue
            w = 100.0 / k["rarity"]
            if k["level"] < depth - 25:
                w *= 0.3
            pool.append((w, k["id"]))
        if not pool:
            return None
        total = sum(w for w, _ in pool)
        r = rng.random() * total
        for w, kid in pool:
            r -= w
            if r <= 0:
                return kid
        return pool[-1][1]

    def random_item(self, depth, types=None, good=False):
        rng = self.g.rng
        art_chance = 0.012 + depth / 2500.0 + (0.05 if good else 0)
        if types is None and rng.random() < art_chance:
            arts = [a for a in self.c.artifacts.values()
                    if a["level"] <= depth + 5 and not a.get("quest")
                    and a["id"] not in self.g.artifacts_made]
            if arts:
                return self.make_artifact(rng.choice(arts)["id"])
        kid = self.random_kind(depth + (5 if good else 0), types)
        if kid is None:
            return None
        return self.make(kid, depth + (8 if good else 0))

    def gold(self, depth):
        it = self.make("gold", magic=False)
        it.qty = self.g.rng.randint(8, 25) + depth * self.g.rng.randint(3, 9)
        return it

    # ------------------------------------------------------------------
    def name(self, it, article=True):
        c = self.c
        kind = c.kinds[it.kind]
        t = kind["type"]
        if it.artifact:
            art = c.artifacts[it.artifact]
            base = art["name"]
            s = base
            if t == "weapon":
                s += f" ({kind['dice']}) ({it.to_h:+d},{it.to_d:+d})"
            elif t == "armor":
                s += f" [{kind.get('ac', 0)},{it.to_a:+d}]"
            elif t == "bow":
                s += f" (x{kind['mult']}) ({it.to_h:+d},{it.to_d:+d})"
            return s
        if t == "gold":
            return f"{it.qty} gold pieces"
        aware = it.kind in self.g.aware or t not in FLAVORED
        if t in FLAVORED and not aware:
            flav = self.g.flavor_map.get(it.kind, "Strange")
            noun = {"potion": "Potion", "scroll": "Scroll", "wand": "Wand",
                    "ring": "Ring", "amulet": "Amulet"}[t]
            if t == "scroll":
                base = f"{noun}{'s' if it.qty > 1 else ''} titled \"{flav}\""
            else:
                base = f"{flav} {noun}{'s' if it.qty > 1 else ''}"
        else:
            base = kind["name"] if it.qty == 1 else kind.get("plural", kind["name"] + "s")
        if it.ego and it.identified:
            base += " " + c.egos[it.ego]["name"]
        extra = ""
        if t == "weapon":
            extra = f" ({kind['dice']})"
            if it.identified:
                extra += f" ({it.to_h:+d},{it.to_d:+d})"
        elif t == "bow":
            extra = f" (x{kind['mult']})"
            if it.identified:
                extra += f" ({it.to_h:+d},{it.to_d:+d})"
        elif t == "ammo":
            extra = f" ({kind['dice']})"
            if it.to_h or it.to_d:
                extra += f" ({it.to_h:+d},{it.to_d:+d})"
        elif t == "armor":
            extra = f" [{kind.get('ac', 0)}" + (f",{it.to_a:+d}]" if it.identified else "]")
        elif t in ("ring", "amulet") and aware and it.identified:
            if kind.get("pval_field") == "to_a":
                extra = f" [{it.to_a:+d}]"
            elif kind.get("pval_field") == "to_d":
                extra = f" ({it.to_h:+d},{it.to_d:+d})"
        elif t == "wand" and aware:
            extra = f" ({it.charges} charges)"
        elif t == "light":
            extra = f" (radius {kind.get('radius', 1)})"
        if it.identified and it.cursed:
            extra += " {cursed}"
        elif not it.identified and t in WEARABLE and t not in ("light",):
            extra += " {unknown}"
        s = base + extra
        if not article:
            return s
        if it.qty > 1:
            return f"{it.qty} {s}"
        if kind.get("unique_name"):
            return s
        return ("an " if s[0].lower() in "aeiou" else "a ") + s

    def value(self, it):
        c = self.c
        kind = c.kinds[it.kind]
        v = kind.get("cost", 0)
        if it.identified:
            v += (it.to_h + it.to_d + it.to_a) * 60
            if it.ego:
                v += c.egos[it.ego].get("cost", 0)
            if it.artifact:
                v += c.artifacts[it.artifact].get("cost", 2000)
            if it.cursed:
                v = 0
        if kind["type"] == "wand":
            v = v * (1 + it.charges) // 5
        return max(0, v)
