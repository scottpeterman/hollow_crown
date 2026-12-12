"""Builds a populated level for a given depth from the act definitions."""
import random

from .data import load_map
from .entities import Monster, roll
from .mapgen import (build_authored, gen_cave, gen_rooms, place_bridges,
                     place_hazard_patches)

TRAP_TYPES = [("pit", 1), ("dart", 3), ("teleport", 5), ("alarm", 2), ("fire", 12),
              ("summon", 15), ("trapdoor", 4)]


def spawn_monster(game, mid, x, y, asleep=True, force=False):
    mdef = game.c.monsters.get(mid)
    if not mdef:
        return None
    lv = game.level
    if not force and ("unique" in mdef["flags"]) and mid in game.uniques_killed:
        return None
    if not force and "unique" in mdef["flags"] and any(m.mid == mid for m in lv.monsters):
        return None
    if lv.monster_at(x, y):
        return None
    hp = roll(game.rng, mdef["hp"]) if "unique" not in mdef["flags"] else \
        _max_hp(mdef["hp"])
    m = Monster(mid, x, y, max(1, hp))
    if asleep and mdef.get("sleep", 0) > 0:
        m.sleep = game.rng.randint(mdef["sleep"] // 2, mdef["sleep"])
    m.energy = game.rng.randint(0, 99)
    if "neutral" in mdef["flags"]:
        m.hostile = False
    if "legion" in mdef["flags"] and game.flags.get("legion_truce"):
        m.hostile = False
    # the dead recognise one of their own (corruption stage III+)
    if game.player and "undead" in mdef["flags"] and "boss" not in mdef["flags"] and \
            "unique" not in mdef["flags"]:
        st = game.c.corruption_stage(game.player.corruption)
        if st.get("undead_kinship") and mdef["level"] < game.player.level and \
                game.rng.random() < st["undead_kinship"]:
            m.hostile = False
    lv.monsters.append(m)
    return m


def _max_hp(d):
    from .entities import dice_max
    return dice_max(d)


def _pick_monster(game, act, depth, rng):
    c = game.c
    pool = []
    prev = None
    for a in c.acts:
        if a["num"] == act["num"] - 1:
            prev = a
    for mid in act["monsters"]:
        pool.append((mid, 1.0))
    if prev:
        for mid in prev["monsters"]:
            pool.append((mid, act.get("prev_weight", 0.25)))
    weighted = []
    for mid, w in pool:
        md = c.monsters[mid]
        if "unique" in md["flags"] or "boss" in md["flags"] or "neutral" in md["flags"] and \
                "legion" not in md["flags"]:
            continue
        if md["level"] > depth + (1 if depth < 10 else 2):
            continue
        gap = depth - md["level"]
        w2 = w * (1.0 if gap <= 6 else 0.5 if gap <= 12 else 0.15)
        w2 /= md.get("rarity", 1)
        weighted.append((w2, mid))
    if not weighted:
        return None
    total = sum(w for w, _ in weighted)
    r = rng.random() * total
    for w, mid in weighted:
        r -= w
        if r <= 0:
            return mid
    return weighted[-1][1]


def generate_level(game, depth):
    if depth == 0:
        return _town(game)
    c = game.c
    act = c.act_for_depth(depth)
    # level layout uses its own RNG so a seed reproduces the same dungeon
    lrng = random.Random(f"{game.seed}:{depth}:{game.gen_count}")
    boss = act.get("boss")
    if boss and boss["depth"] == depth:
        return _boss_level(game, act, boss, depth, lrng)
    if lrng.random() < act.get("cave_chance", 0.1):
        lv = gen_cave(lrng, depth, act["lit_chance"] * 0.5)
    else:
        lv = gen_rooms(lrng, depth, act["lit_chance"])
    game.level = lv
    for hz in act.get("hazards", []):
        place_hazard_patches(lv, lrng, hz["tile"], roll(lrng, hz["patches"]), hz["size"])
    if act.get("bridges"):
        place_bridges(lv, lrng, lrng.randint(*act["bridges"]))
    lv.storms = lrng.random() < act.get("storm_chance", 0)
    # stairs
    for _ in range(lrng.randint(1, 2)):
        pos = lv.free_floor(lrng)
        if pos:
            lv.set(pos[0], pos[1], "<")
    for _ in range(lrng.randint(2, 3)):
        pos = lv.free_floor(lrng)
        if pos:
            lv.set(pos[0], pos[1], ">")
    _populate(game, lv, act, depth, lrng)
    return lv


def _populate(game, lv, act, depth, lrng):
    rng = game.rng
    c = game.c
    # haunted rooms
    if act.get("haunted_chance") and lv.rooms:
        for r in lv.rooms:
            if lrng.random() < act["haunted_chance"]:
                lv.haunted.append({"room": r, "triggered": False})
    # traps
    for _ in range(lrng.randint(2, 4) + depth // 8):
        pos = lv.free_floor(lrng)
        if not pos:
            break
        opts = [t for t, mind in TRAP_TYPES if mind <= depth]
        lv.traps[f"{pos[0]},{pos[1]}"] = {"type": lrng.choice(opts), "found": False}
    # monsters
    n = rng.randint(12, 17) + depth // 6
    made = 0
    while made < n:
        mid = _pick_monster(game, act, depth, rng)
        if not mid:
            break
        pos = lv.free_floor(rng)
        if not pos:
            break
        m = spawn_monster(game, mid, pos[0], pos[1])
        made += 1
        md = c.monsters[mid]
        if m and "group" in md["flags"]:
            for _ in range(rng.randint(1, 2 + min(3, depth // 4))):
                for _ in range(10):
                    x = pos[0] + rng.randint(-2, 2)
                    y = pos[1] + rng.randint(-2, 2)
                    if lv.walkable(x, y) and not lv.monster_at(x, y) and lv.tile(x, y) == ".":
                        spawn_monster(game, mid, x, y)
                        made += 1
                        break
    # uniques
    for mid in act["monsters"]:
        md = c.monsters[mid]
        if "unique" in md["flags"] and md["level"] <= depth + 1 and mid not in game.uniques_killed:
            if rng.random() < md.get("appear", 0.2):
                pos = lv.free_floor(rng)
                if pos:
                    spawn_monster(game, mid, pos[0], pos[1])
    # items and gold
    for _ in range(rng.randint(7, 11) + depth // 10):
        pos = lv.free_floor(rng)
        if not pos:
            break
        it = game.items.random_item(depth)
        if it:
            lv.add_item(pos[0], pos[1], it)
    for _ in range(rng.randint(4, 8)):
        pos = lv.free_floor(rng)
        if pos:
            lv.add_item(pos[0], pos[1], game.items.gold(depth))
    # journals (environmental story)
    if rng.random() < act.get("journal_chance", 0.5):
        j = next_journal(game, act["num"])
        if j:
            pos = lv.free_floor(rng)
            if pos:
                kind = "manuscript" if j.get("manuscript") else "journal"
                it = game.items.make(kind, depth, magic=False)
                it.lore = j["id"]
                lv.add_item(pos[0], pos[1], it)
    # vignettes and shrines
    vigs = list(act.get("vignettes", []))
    lrng.shuffle(vigs)
    for text in vigs[:lrng.randint(1, 3)]:
        pos = lv.free_floor(lrng)
        if pos:
            lv.set(pos[0], pos[1], "&")
            lv.features[f"{pos[0]},{pos[1]}"] = {"kind": "vignette", "text": text}
    if act.get("shrines") and rng.random() < act.get("shrine_chance", 0.0):
        pos = lv.free_floor(rng)
        if pos:
            did = rng.choice(act["shrines"])
            lv.set(pos[0], pos[1], "&")
            lv.features[f"{pos[0]},{pos[1]}"] = {"kind": "shrine", "dialog": did}
    # quest items for this depth
    for q in act.get("quest_items", []):
        if q["depth"] == depth and not game.flags.get(q["flag"]) and \
                not any(i.kind == q["kind"] for i in game.player.inv):
            pos = lv.free_floor(rng)
            if pos:
                lv.add_item(pos[0], pos[1], game.items.make(q["kind"], depth, magic=False))
                if q.get("guard"):
                    for _ in range(q.get("guard_count", 3)):
                        spot = _near_free(lv, pos, rng)
                        if spot:
                            spawn_monster(game, q["guard"], spot[0], spot[1])
    # story NPCs
    for s in act.get("story_npcs", []):
        if s["depth"] == depth and game.check_cond(s.get("cond")):
            pos = lv.free_floor(rng)
            if pos:
                m = spawn_monster(game, s["monster"], pos[0], pos[1], asleep=False, force=True)
                if m and s.get("escort"):
                    for _ in range(s.get("escort_count", 3)):
                        spot = _near_free(lv, pos, rng)
                        if spot:
                            spawn_monster(game, s["escort"], spot[0], spot[1], asleep=False)


def _near_free(lv, pos, rng):
    for _ in range(30):
        x = pos[0] + rng.randint(-3, 3)
        y = pos[1] + rng.randint(-3, 3)
        if lv.tile(x, y) == "." and not lv.monster_at(x, y):
            return (x, y)
    return None


def next_journal(game, act_num):
    carried = {i.lore for i in game.player.inv if i.lore}
    for j in sorted((j for j in game.c.journals.values() if j["act"] == act_num),
                    key=lambda j: j["order"]):
        if j["id"] not in game.lore_read and j["id"] not in carried:
            return j
    return None


def _boss_level(game, act, boss, depth, lrng):
    rows = load_map(boss["map"])
    lv = build_authored(rows, depth, lit=not boss.get("dark", False))
    lv.name = boss.get("location")
    game.level = lv
    dead = game.flags.get(boss["flag"])
    for (kind, x, y) in lv.spawns:
        if kind == "boss" and not dead:
            spawn_monster(game, boss["monster"], x, y, asleep=False, force=True)
        elif kind == "minion" and not dead:
            spawn_monster(game, game.rng.choice(boss["minions"]), x, y,
                          asleep=boss.get("minions_asleep", False))
        elif kind == "journal":
            j = next_journal(game, act["num"])
            if j:
                it = game.items.make("manuscript" if j.get("manuscript") else "journal", depth, magic=False)
                it.lore = j["id"]
                lv.add_item(x, y, it)
        elif kind == "treasure":
            it = game.items.random_item(depth, good=True)
            if it:
                lv.add_item(x, y, it)
        elif kind == "vignette":
            texts = boss.get("vignettes") or act.get("vignettes", ["Bones."])
            idx = sum(1 for f in lv.features.values() if f["kind"] == "vignette")
            lv.features[f"{x},{y}"] = {"kind": "vignette", "text": texts[idx % len(texts)]}
        elif kind == "npc":
            lv.features[f"{x},{y}"] = {"kind": "npc_spot"}
            npc = boss.get("npc")
            if npc and dead and game.check_cond(npc.get("cond")):
                spawn_monster(game, npc["monster"], x, y, asleep=False, force=True)
        elif kind == "neutral":
            if boss.get("neutral"):
                spawn_monster(game, boss["neutral"], x, y, asleep=False)
    if dead:
        for (x, y) in lv.locked_stairs:
            lv.set(x, y, ">")
    # keep the transient player spawn for change_level
    lv.spawns = [s for s in lv.spawns if s[0] == "player"]
    return lv


def _town(game):
    rows = load_map("ashwick")
    act_n = game.max_act() if game.player else 0
    dark = act_n >= 6
    lv = build_authored(rows, 0, lit=not dark)
    lv.name = "Ashwick"
    game.level = lv
    for row in lv.seen:
        for x in range(len(row)):
            row[x] = True
    if act_n >= 2:
        for y in range(lv.height):
            for x in range(lv.width):
                if lv.tiles[y][x] == "0":
                    lv.tiles[y][x] = "o"
    if dark:
        rng = game.rng
        for _ in range(rng.randint(3, 6)):
            pos = lv.free_floor(rng)
            if pos:
                spawn_monster(game, "hollowed_villager", pos[0], pos[1], asleep=False)
    lv.spawns = [s for s in lv.spawns if s[0] == "player"]
    return lv
