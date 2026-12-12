"""Campaign content loader.

All campaign content lives in hollowcrown/data/*.json and data/maps/*.txt.
The engine never hard-codes monsters, items, spells, lore or endings.
"""
import json
import os

DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")


def _load(name):
    with open(os.path.join(DATA_DIR, name), encoding="utf-8") as f:
        return json.load(f)


def load_map(name):
    path = os.path.join(DATA_DIR, "maps", name + ".txt")
    with open(path, encoding="utf-8") as f:
        lines = [ln.rstrip("\n") for ln in f]
    # drop trailing blank lines, pad to rectangle
    while lines and not lines[-1].strip():
        lines.pop()
    width = max(len(ln) for ln in lines)
    return [ln.ljust(width) for ln in lines]


class Content:
    """Indexed view of every JSON content file."""

    def __init__(self):
        self.classes = {c["id"]: c for c in _load("classes.json")}
        self.class_order = [c["id"] for c in _load("classes.json")]
        self.monsters = {m["id"]: m for m in _load("monsters.json")}
        items = _load("items.json")
        self.kinds = {k["id"]: k for k in items["kinds"]}
        self.egos = {e["id"]: e for e in items["egos"]}
        self.flavors = items["flavors"]
        self.artifacts = {a["id"]: a for a in _load("artifacts.json")}
        spells = _load("spells.json")
        self.spells = {s["id"]: s for s in spells["spells"]}
        self.books = spells["books"]
        self.acts = _load("acts.json")
        self.npcs = {n["id"]: n for n in _load("npcs.json")}
        self.npc_order = [n["id"] for n in _load("npcs.json")]
        self.lore = _load("lore.json")
        self.journals = {j["id"]: j for j in self.lore["journals"]}
        self.endings = {e["id"]: e for e in _load("endings.json")}
        self.corruption = _load("corruption.json")
        self.story = _load("story.json")

    def act_for_depth(self, depth):
        if depth <= 0:
            return None
        for act in self.acts:
            if act["min_depth"] <= depth <= act["max_depth"]:
                return act
        return self.acts[-1]

    def corruption_stage(self, value):
        stage = self.corruption["stages"][0]
        for s in self.corruption["stages"]:
            if value >= s["min"]:
                stage = s
        return stage


_CONTENT = None


def content():
    global _CONTENT
    if _CONTENT is None:
        _CONTENT = Content()
    return _CONTENT
