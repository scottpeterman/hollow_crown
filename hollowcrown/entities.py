"""Items, monsters and the player. Plain data + (de)serialisation."""
import re

_DICE = re.compile(r"^\s*(\d+)d(\d+)\s*(?:([+-])\s*(\d+))?\s*$")


def parse_dice(s):
    if isinstance(s, int):
        return 0, 0, s
    m = _DICE.match(s)
    if not m:
        return 0, 0, int(s)
    n, sides = int(m.group(1)), int(m.group(2))
    bonus = int(m.group(4) or 0) * (-1 if m.group(3) == "-" else 1)
    return n, sides, bonus


def roll(rng, s):
    n, sides, bonus = parse_dice(s)
    return sum(rng.randint(1, sides) for _ in range(n)) + bonus


def dice_max(s):
    n, sides, bonus = parse_dice(s)
    return n * sides + bonus


def dice_avg(s):
    n, sides, bonus = parse_dice(s)
    return n * (sides + 1) / 2 + bonus


EQUIP_SLOTS = ["weapon", "bow", "body", "shield", "head", "hands", "feet",
               "cloak", "light", "ring1", "ring2", "amulet"]
SLOT_NAMES = {"weapon": "Wielding", "bow": "Shooting", "body": "On body",
              "shield": "On arm", "head": "On head", "hands": "On hands",
              "feet": "On feet", "cloak": "About body", "light": "Light",
              "ring1": "Left hand", "ring2": "Right hand", "amulet": "Neck"}

INV_MAX = 23
LETTERS = "abcdefghijklmnopqrstuvwxyzABCDEFGH"


class Item:
    _next_uid = 1

    def __init__(self, kind, qty=1):
        self.kind = kind
        self.qty = qty
        self.to_h = 0
        self.to_d = 0
        self.to_a = 0
        self.ego = None
        self.artifact = None
        self.identified = False
        self.cursed = False
        self.charges = 0
        self.lore = None
        self.uid = Item._next_uid
        Item._next_uid += 1

    def to_dict(self):
        return dict(self.__dict__)

    @classmethod
    def from_dict(cls, d):
        it = cls.__new__(cls)
        it.__dict__.update(d)
        it.__dict__.setdefault("lore", None)
        Item._next_uid = max(Item._next_uid, it.uid + 1)
        return it

    def stack_key(self):
        return (self.kind, self.to_h, self.to_d, self.to_a, self.ego,
                self.artifact, self.identified, self.cursed, self.lore)


class Monster:
    _next_uid = 1

    def __init__(self, mid, x, y, hp):
        self.mid = mid
        self.x = x
        self.y = y
        self.hp = hp
        self.mhp = hp
        self.energy = 0
        self.sleep = 0
        self.hostile = True
        self.status = {}      # name -> turns
        self.seen = False     # player has seen it (for messages)
        self.uid = Monster._next_uid
        Monster._next_uid += 1

    def to_dict(self):
        return dict(self.__dict__)

    @classmethod
    def from_dict(cls, d):
        m = cls.__new__(cls)
        m.__dict__.update(d)
        Monster._next_uid = max(Monster._next_uid, m.uid + 1)
        return m


class Player:
    def __init__(self, name, cls_id):
        self.name = name
        self.cls = cls_id
        self.level = 1
        self.xp = 0
        self.max_level = 1
        self.stats = {}
        self.hp = 1
        self.mhp = 1
        self.mp = 0
        self.mmp = 0
        self.gold = 0
        self.x = 0
        self.y = 0
        self.energy = 0
        self.inv = []
        self.equip = {s: None for s in EQUIP_SLOTS}
        self.effects = {}        # name -> turns remaining
        self.corruption = 0.0
        self.depth = 0
        self.max_depth = 0
        self.kills = 0
        self.trained = 0         # times trained with Osric
        self.hp_rolls = []       # per-level hit-die rolls (for recompute)
        self.recall = 0          # turns until Word of Recall fires
        self.known_spells = []   # spell ids already learned (for messages)

    def to_dict(self):
        d = dict(self.__dict__)
        d["inv"] = [i.to_dict() for i in self.inv]
        d["equip"] = {k: (v.to_dict() if v else None) for k, v in self.equip.items()}
        return d

    @classmethod
    def from_dict(cls, d):
        p = cls(d["name"], d["cls"])
        dd = dict(d)
        inv = dd.pop("inv")
        eq = dd.pop("equip")
        p.__dict__.update(dd)
        p.inv = [Item.from_dict(i) for i in inv]
        p.equip = {k: (Item.from_dict(v) if v else None) for k, v in eq.items()}
        return p
