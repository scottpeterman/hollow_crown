"""Engine tests. Run with:  python3 -m unittest discover -s tests -v"""
import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))

os.environ["XDG_DATA_HOME"] = tempfile.mkdtemp(prefix="hc_test_")

from bot import Bot  # noqa: E402
from hollowcrown.data import content, load_map  # noqa: E402
from hollowcrown.game import Game  # noqa: E402
from hollowcrown.mapgen import TILE_INFO  # noqa: E402


def reachable(lv, start):
    seen = {start}
    stack = [start]
    while stack:
        x, y = stack.pop()
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                n = (x + dx, y + dy)
                if n in seen or not lv.in_bounds(*n):
                    continue
                t = lv.tile(*n)
                if lv.walkable(*n) or t == "+":
                    seen.add(n)
                    stack.append(n)
    return seen


class TestContent(unittest.TestCase):
    def test_references(self):
        c = content()
        for a in c.acts:
            for mid in a["monsters"]:
                self.assertIn(mid, c.monsters, f"act {a['num']} monster {mid}")
            for mid in a.get("haunt_monsters", []):
                self.assertIn(mid, c.monsters)
            b = a.get("boss")
            if b:
                self.assertIn(b["monster"], c.monsters)
                for mm in b["minions"]:
                    self.assertIn(mm, c.monsters)
                load_map(b["map"])
            for d in a.get("shrines", []):
                self.assertIn(d, c.story["dialogs"])
            for q in a.get("quest_items", []):
                self.assertIn(q["kind"], c.kinds)
            for s in a.get("story_npcs", []):
                self.assertIn(s["monster"], c.monsters)
        for m in c.monsters.values():
            for kid in m.get("drop", {}).get("items", []):
                self.assertTrue(kid in c.kinds or kid in c.artifacts, f"{m['id']} drops {kid}")
            od = m.get("on_death", {})
            if od.get("next_phase"):
                self.assertIn(od["next_phase"], c.monsters)
            if od.get("dialog"):
                self.assertIn(od["dialog"], c.story["dialogs"])
            if od.get("spawn_npc"):
                self.assertIn(od["spawn_npc"], c.monsters)
            if m.get("dialog"):
                self.assertIn(m["dialog"], c.story["dialogs"])
            for sp in m.get("spells", {}).get("list", []):
                parts = sp.split(":")
                if parts[0] == "summon" and parts[1] not in ("undead", "kin", "demon", "animal", "any"):
                    self.assertIn(parts[1], c.monsters, f"{m['id']} summons {parts[1]}")
        for a in c.artifacts.values():
            self.assertIn(a["base"], c.kinds)
        for cl in c.classes.values():
            for k in cl["kit"]:
                self.assertIn(k["kind"], c.kinds)
        for b in c.books:
            self.assertIn(b["kind"], c.kinds)
            for s in b["spells"]:
                self.assertIn(s, c.spells)
        for n in c.npcs.values():
            for k in n.get("store", {}).get("always", []):
                self.assertIn(k, c.kinds)
        for did, dlg in c.story["dialogs"].items():
            self.assertTrue(dlg["choices"], did)
            self.assertTrue(any(not ch.get("cond") for ch in dlg["choices"]),
                            f"dialog {did} needs an unconditional choice")
            for ch in dlg["choices"]:
                if ch.get("next"):
                    self.assertIn(ch["next"], c.story["dialogs"])
        self.assertEqual(len(c.endings), 5)

    def test_flavors_cover_kinds(self):
        c = content()
        for t in ("potion", "wand", "ring", "amulet"):
            n = sum(1 for k in c.kinds.values() if k["type"] == t)
            self.assertGreaterEqual(len(c.flavors[t]), n, t)

    def test_authored_maps_connected(self):
        for name in ("ashwick", "gatekeeper", "queen", "vareth", "thorne", "warden", "herald", "throne"):
            from hollowcrown.mapgen import build_authored
            lv = build_authored(load_map(name), 1)
            start = [(x, y) for (k, x, y) in lv.spawns if k == "player"]
            self.assertEqual(len(start), 1, name)
            reach = reachable(lv, start[0])
            for (k, x, y) in lv.spawns:
                if k in ("boss", "minion", "journal", "npc", "treasure"):
                    self.assertIn((x, y), reach, f"{name}: {k} at {x},{y} unreachable")
            for (x, y) in lv.locked_stairs:
                self.assertIn((x, y), reach, f"{name}: stairs unreachable")
            if name == "ashwick":
                self.assertTrue(any(lv.tile(x, y) == ">" for (x, y) in reach))
                for d in "1234567":
                    self.assertTrue(any(lv.tile(x, y) == d for (x, y) in reach), f"shop {d}")
            else:
                self.assertTrue(any(lv.tile(x, y) == "<" for (x, y) in reach), name)
            for row in lv.tiles:
                for ch in row:
                    self.assertIn(ch, TILE_INFO, f"{name}: unknown tile {ch!r}")


class TestGeneration(unittest.TestCase):
    def test_all_depths_generate_and_connect(self):
        g = Game(99)
        g.new_game("T", "warrior")
        for depth in range(1, 71):
            g.change_level(depth, "down")
            lv = g.level
            reach = reachable(lv, (g.player.x, g.player.y))
            if not lv.authored:
                downs = [c for c in lv.floor_cells(">")]
                self.assertTrue(downs, f"depth {depth} has no down stairs")
                for c in downs:
                    self.assertIn(c, reach, f"depth {depth}: stairs unreachable")
            act = g.c.act_for_depth(depth)
            if act["boss"]["depth"] == depth:
                self.assertTrue(any(m.mid == act["boss"]["monster"] for m in lv.monsters),
                                f"boss missing at {depth}")
                self.assertFalse(lv.floor_cells(">"), "boss level stairs should be locked")

    def test_seed_reproducible(self):
        def snapshot(seed):
            g = Game(seed)
            g.new_game("T", "rogue")
            g.change_level(5, "down")
            return ["".join(r) for r in g.level.tiles], [(m.mid, m.x, m.y) for m in g.level.monsters]
        self.assertEqual(snapshot(1234), snapshot(1234))
        self.assertNotEqual(snapshot(1234)[0], snapshot(4321)[0])


class TestSystems(unittest.TestCase):
    def setUp(self):
        self.g = Game(7)
        self.g.new_game("T", "mage")

    def test_save_roundtrip(self):
        g = self.g
        g.god_mode = True
        g.change_level(3, "down")
        for _ in range(30):
            g.rest()
        d1 = g.to_dict()
        g.save("unit")
        g2 = Game.load("unit")
        g2.god_mode = True
        d2 = g2.to_dict()
        self.assertEqual(json.dumps(d1, sort_keys=True), json.dumps(d2, sort_keys=True))
        # the restored game keeps playing identically
        for _ in range(25):
            g.rest()
            g2.rest()
        a, b = g.to_dict(), g2.to_dict()
        a.pop("history")
        b.pop("history")
        self.assertEqual(json.dumps(a, sort_keys=True), json.dumps(b, sort_keys=True))
        Game.delete_save("unit")

    def test_spells_and_targets(self):
        g = self.g
        g.change_level(1, "down")
        avail = g.available_spells()
        self.assertTrue(any(a["spell"]["id"] == "magic_missile" for a in avail))
        p = g.player
        m = g.spawn_monster("kobold", p.x + 2, p.y, asleep=False, force=True) or \
            next(iter(g.level.monsters))
        g.level.set(p.x + 1, p.y, ".")
        g.level.set(p.x + 2, p.y, ".")
        m.x, m.y = p.x + 2, p.y
        g.compute_view()
        hp = m.hp
        p.mp = 10
        for _ in range(10):
            if m.hp <= 0:
                break
            g.derived["stats"]["int"] = 25
            g.cast("magic_missile", target=(m.x, m.y))
            p.mp = 10
        self.assertLess(m.hp, hp)

    def test_corruption_stages(self):
        g = self.g
        p = g.player
        g.add_corruption(30)
        self.assertEqual(g.derived["stage"]["num"], 2)
        self.assertGreater(g.magic_mult(), 1.0)
        g.add_corruption(50)
        self.assertEqual(g.derived["stage"]["num"], 4)
        self.assertTrue(g.derived["fear_immune"])
        g.add_corruption(-80)
        self.assertEqual(g.derived["stage"]["num"], 0)
        g.add_corruption(100)
        self.assertTrue(g.dead)

    def test_identify_and_flavors(self):
        g = self.g
        it = g.items.make("speed")
        name_unknown = g.items.name(it)
        self.assertNotIn("Speed", name_unknown)
        g.add_to_inv(it)
        g.apply_effect({"type": "identify"})
        self.assertIn("Speed", g.items.name(it))

    def test_shops_and_services(self):
        g = self.g
        p = g.player
        g.change_level(0, "up")
        p.gold = 5000
        before = len(p.inv)
        self.assertTrue(g.stores["fenwick"])
        res = g.buy("fenwick", 0)
        self.assertIn("bought", res)
        self.assertGreaterEqual(len(p.inv), before)
        g.player.corruption = 30
        g.calc()
        out = g.do_service("elara", "purify")
        self.assertLess(p.corruption, 30)
        out = g.do_service("osric", "train", "int")
        self.assertTrue(out)
        # reforge
        g.add_to_inv(g.items.make("broken_blade"), quiet=True)
        g.do_service("garrick", "reforge")
        self.assertTrue(g.flags.get("blade_reforged"))
        self.assertTrue(any(i.artifact == "blade_of_severance" for i in p.inv))
        # translate
        g.add_to_inv(g.items.make("book_of_names"), quiet=True)
        idx = next(i for i, it in enumerate(p.inv) if it.kind == "book_of_names")
        g.do_service("mira", "translate", idx)
        self.assertTrue(g.flags.get("names_translated"))

    def test_endings_matrix(self):
        g = self.g
        p = g.player
        full = {"blade_reforged": True, "ritual_known": True, "names_translated": True}
        cases = [({}, 0, "broken_seal"), (full, 0, "dawn"), (full, 30, "last_guardian"),
                 (full, 80, "new_king"), ({"blade_reforged": True, "ritual_known": True}, 5, "forgotten_names"),
                 ({"blade_reforged": True}, 10, "broken_seal"), ({}, 90, "new_king")]
        for flags, corr, want in cases:
            g.flags = dict(flags)
            p.corruption = corr
            self.assertEqual(g.determine_ending(), want, (flags, corr))

    def test_ritual_requirements(self):
        g = self.g
        g.try_learn_ritual()
        self.assertFalse(g.flags.get("ritual_known"))
        for f in ("frag1", "frag2", "frag3", "crown_origin_known"):
            g.flags[f] = True
        g.try_learn_ritual()
        self.assertTrue(g.flags.get("ritual_known"))

    def test_crown_needs_blade(self):
        g = self.g
        g.change_level(70, "down")
        p = g.player
        p.level = 50
        g.god_mode = True
        dealt = []
        orig = g.damage_monster

        def spy(m, dmg):
            if m.mid == "the_crown":
                dealt.append(dmg)
            return orig(m, dmg)
        g.damage_monster = spy

        def average_hit(weapon):
            p.equip["weapon"] = weapon
            g.calc()
            dealt.clear()
            g.level.monsters = []
            crown = g.spawn_monster("the_crown", p.x + 1, p.y, asleep=False, force=True)
            for _ in range(60):
                crown.hp = crown.mhp
                g.player_attack(crown)
            return sum(dealt) / max(1, len(dealt))
        without = average_hit(g.items.make("bastard_sword", magic=False))
        with_blade = average_hit(g.items.make_artifact("blade_of_severance"))
        self.assertGreater(with_blade, without * 4)


class TestCampaign(unittest.TestCase):
    """Walk all 70 depths: real AI turns on each level, then clear it and move on."""

    def test_full_campaign_to_dawn(self):
        g = Game(2026)
        g.new_game("Hero", "paladin")
        g.god_mode = True
        b = Bot(g, god=True)
        for depth in range(1, 71):
            g.change_level(depth, "down")
            b.drain()
            b.level_turns = 0
            for _ in range(60 if depth % 10 else 20):
                if g.level.depth != depth or g.won:
                    break
                b.act()
            if g.level.depth != depth:
                g.change_level(depth, "down")
            # clear the level: kills drive boss phases, drops and story flags
            for _ in range(10):
                hostile = [m for m in g.level.monsters if m.hp > 0 and
                           ("neutral" not in g.c.monsters[m.mid]["flags"])]
                if not hostile:
                    break
                for m in hostile:
                    if m.hp > 0:
                        g.kill_monster(m)
                g.level.monsters = [m for m in g.level.monsters if m.hp > 0]
                b.drain()
            # pick up quest items lying around
            for key, items in list(g.level.items.items()):
                for it in list(items):
                    if g.c.kinds[it.kind]["type"] == "quest":
                        x, y = map(int, key.split(","))
                        g.level.remove_item(x, y, it)
                        g.add_to_inv(it, quiet=True)
            # talk to any story NPC on the level (legion captain, scholar)
            for m in list(g.level.monsters):
                if not m.hostile and g.c.monsters[m.mid].get("dialog"):
                    g.bump_neutral(m)
                    b.drain()
            b.drain()
            if g.won:
                break
            # town errands at the right moments
            if depth in (20, 30, 40):
                g.change_level(0, "recall")
                b.drain()
                p = g.player
                for i, it in enumerate(list(p.inv)):
                    k = g.c.kinds[it.kind]
                    if k.get("translatable") and not g.flags.get(k["translatable"]):
                        g.do_service("mira", "translate", p.inv.index(it))
                if any(i.kind == "broken_blade" for i in p.inv):
                    g.do_service("garrick", "reforge")
                    blade = next(i for i in p.inv if i.artifact == "blade_of_severance")
                    g.wield(p.inv.index(blade))
                b.drain()
            if depth == 60:
                codex = next(i for i in g.player.inv if i.kind == "codex_unbinding")
                g.read(g.player.inv.index(codex))
                b.drain()
            g.player.corruption = min(g.player.corruption, 10)
            g.calc()
        f = g.flags
        for fl in ("first_seal", "has_book_of_names", "names_translated", "crown_origin_known",
                   "blade_reforged", "legion_met", "frag1", "frag2", "frag3", "scholar_rescued",
                   "ritual_known", "herald_dead"):
            self.assertTrue(f.get(fl), f"missing flag {fl}")
        self.assertTrue(g.won, "the final boss chain did not end the game")
        self.assertEqual(g.ending, "dawn")
        self.assertIn("ending", b.events)

    def test_bot_survives_a_while_without_god_mode(self):
        # not a balance test: makes sure normal play (with deaths possible) doesn't crash
        for seed, cls in ((3, "warrior"), (4, "ranger"), (5, "druid"), (6, "warlock"), (8, "spellblade"),
                          (9, "cleric"), (10, "rogue")):
            g = Game(seed)
            g.new_game("B", cls)
            Bot(g).run(1500)
            self.assertTrue(g.dead or g.turn > 100)


if __name__ == "__main__":
    unittest.main()
