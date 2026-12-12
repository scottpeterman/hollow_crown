#!/usr/bin/env python3
"""Build web/icons.js from a checkout of https://github.com/game-icons/icons

    git clone --depth 1 https://github.com/game-icons/icons.git /tmp/game-icons
    python3 tools/make_icons.py /tmp/game-icons

Icons are by the game-icons.net contributors, CC BY 3.0 (see web/CREDITS.md).
Each entry lists candidates in order; the first one found is used. Anything
with no icon falls back to its ASCII glyph in the icon renderer.
"""
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

MAP = {
    # player, by class
    "p:warrior": ["cathelineau/swordman", "lorc/visored-helm"],
    "p:ranger": ["delapouite/archer"],
    "p:rogue": ["darkzaitzev/hooded-assassin", "lorc/hood"],
    "p:mage": ["delapouite/wizard-face", "lorc/wizard-staff"],
    "p:cleric": ["delapouite/sun-priest"],
    "p:paladin": ["delapouite/black-knight-helm"],
    "p:druid": ["lorc/oak", "delapouite/fern"],
    "p:spellblade": ["lorc/rune-sword"],
    "p:warlock": ["delapouite/warlock-hood"],
    # monsters
    "m:giant_rat": ["delapouite/rat"], "m:grave_rat": ["delapouite/rat"], "m:old_vosk": ["delapouite/rat"],
    "m:cave_spider": ["lorc/hanging-spider", "lorc/angular-spider"],
    "m:kobold": ["delapouite/goblin-head"], "m:kobold_shaman": ["delapouite/goblin-head"],
    "m:large_kobold": ["delapouite/orc-head"], "m:kobold_archer": ["delapouite/goblin-head"],
    "m:giant_centipede": ["lorc/centipede"], "m:carrion_crawler": ["lorc/worm-mouth"],
    "m:cutpurse": ["delapouite/bandit"], "m:bram_cutthroat": ["delapouite/robber-mask", "delapouite/bandit"],
    "m:skeleton": ["skoll/skeleton"], "m:skeleton_archer": ["skoll/skeleton"],
    "m:carrion_hound": ["lorc/direwolf"], "m:grave_hound": ["lorc/hound"],
    "m:hellhound": ["lorc/hound"], "m:kings_hound": ["lorc/wolf-head"],
    "m:barrow_wight": ["darkzaitzev/hooded-figure"], "m:wraith": ["lorc/grim-reaper"],
    "m:the_crown": ["lorc/crowned-skull"],
    "m:gatekeeper": ["delapouite/black-knight-helm"], "m:sir_bertram": ["lorc/visored-helm"],
    "m:death_knight": ["delapouite/black-knight-helm"], "m:legion_captain": ["delapouite/centurion-helmet"],
    "m:marshal_thorne": ["lorc/visored-helm"], "m:royal_guard": ["lorc/visored-helm"],
    "m:aldren_king": ["cathelineau/old-king", "lorc/crowned-skull"],
    "m:weeping_ghost": ["lorc/ghost"], "m:shade": ["delapouite/floating-ghost"],
    "m:spectral_jailer": ["delapouite/floating-ghost"], "m:eternal_warden": ["lorc/ghost"],
    "m:memory_shade": ["delapouite/floating-ghost"], "m:dread": ["lorc/grim-reaper"],
    "m:ghoul": ["delapouite/shambling-zombie"], "m:revenant": ["skoll/raise-zombie"],
    "m:plague_zombie": ["delapouite/shambling-zombie"], "m:entombed_noble": ["delapouite/mummy-head"],
    "m:corrupted_priest": ["lorc/cultist"], "m:drowned_priest": ["lorc/cultist"],
    "m:mother_ysmay": ["lorc/cowled"], "m:corrupted_mage": ["delapouite/wizard-face"],
    "m:ashen_legionnaire": ["delapouite/centurion-helmet"], "m:ysolde": ["delapouite/woman-elf-face"],
    "m:lady_seraphine": ["delapouite/woman-elf-face"], "m:undying_prisoner": ["delapouite/prisoner"],
    "m:thousandth_prisoner": ["delapouite/prisoner"], "m:torturer": ["delapouite/executioner-hood"],
    "m:hollow_courtier": ["delapouite/carnival-mask"], "m:hollowed_villager": ["delapouite/farmer"],
    "m:corvin_hale": ["delapouite/person"],
    "m:mourning_queen": ["lorc/queen-crown"],
    "m:shrieker": ["lorc/mushroom"], "m:pale_gardener": ["delapouite/mushrooms"],
    "m:grave_mold": ["delapouite/slime"],
    "m:cave_serpent": ["lorc/snake"], "m:blackwater_eel": ["delapouite/eel"], "m:vareth": ["lorc/sea-serpent"],
    "m:cave_troll": ["skoll/troll"], "m:stone_troll": ["skoll/troll"], "m:grukk": ["delapouite/ogre", "skoll/troll"],
    "m:water_elemental": ["lorc/water-splash", "lorc/wave-crest", "lorc/droplets"],
    "m:basilisk": ["delapouite/horned-reptile", "lorc/lizardman"],
    "m:imp": ["lorc/imp"], "m:hellwing": ["sbed/evil-wings"], "m:crown_horror": ["delapouite/devil-mask"],
    "m:drake": ["lorc/wyvern"], "m:morhaun": ["lorc/dragon-head"], "m:white_wyrm": ["lorc/wyvern"],
    "m:ancient_dragon": ["lorc/dragon-head"], "m:void_wyrm": ["lorc/dragon-breath", "lorc/dragon-head"],
    "m:flesh_construct": ["lorc/frankenstein-creature"], "m:nightmare": ["lorc/horse-head"],
    "m:lich": ["delapouite/skull-staff"], "m:ilvane": ["delapouite/skull-staff"],
    "m:gibbering_mass": ["delapouite/brain-tentacle"], "m:void_vortex": ["lorc/vortex"],
    "m:ithrak": ["lorc/vortex"], "m:abyssal_fragment": ["lorc/vortex"],
    "m:deep_eye": ["delapouite/all-seeing-eye"], "m:star_spawn": ["lorc/alien-stare"],
    "m:the_hollow": ["lorc/interlaced-tentacles", "lorc/curled-tentacle"],
    "m:fallen_seraph": ["sbed/evil-wings"], "m:morrow": ["lorc/angel-outfit"],
    "m:nameless_herald": ["lorc/angel-outfit"],
    # items: flavoured types never show their kind (that would leak identity)
    "f:potion": ["lorc/standing-potion"], "f:scroll": ["lorc/scroll-unfurled"],
    "f:wand": ["lorc/fairy-wand", "lorc/wizard-staff"], "f:ring": ["delapouite/diamond-ring"],
    "f:amulet": ["lorc/gem-necklace"],
    "k:gold": ["delapouite/coins-pile", "delapouite/coins"],
    "k:dagger": ["lorc/plain-dagger"], "k:rapier": ["lorc/rapier", "lorc/plain-dagger"],
    "k:short_sword": ["skoll/gladius", "delapouite/ancient-sword"], "k:long_sword": ["lorc/broadsword", "delapouite/ancient-sword"],
    "k:bastard_sword": ["lorc/broadsword"], "k:zweihander": ["lorc/relic-blade", "lorc/broadsword"],
    "k:executioners_sword": ["lorc/relic-blade", "lorc/broadsword"], "k:blade_of_ruin": ["lorc/blade-drag", "lorc/broadsword"],
    "k:quarterstaff": ["lorc/bo", "lorc/wizard-staff"], "k:mace": ["lorc/spiked-mace"],
    "k:war_hammer": ["delapouite/warhammer"], "k:morning_star": ["delapouite/flail", "lorc/spiked-mace"],
    "k:great_hammer": ["delapouite/warhammer"], "k:spear": ["lorc/spears", "lorc/barbed-spear"],
    "k:battle_axe": ["lorc/battle-axe"], "k:glaive": ["lorc/halberd"], "k:halberd": ["lorc/halberd"],
    "k:great_axe": ["lorc/battered-axe", "lorc/battle-axe"], "k:lochaber_axe": ["delapouite/sharp-halberd", "lorc/halberd"],
    "k:sling": ["delapouite/sling"], "k:short_bow": ["delapouite/bow-arrow", "lorc/high-shot"],
    "k:long_bow": ["delapouite/bow-arrow"], "k:war_bow": ["delapouite/bow-arrow"],
    "k:arrow": ["delapouite/quiver"], "k:seeker_arrow": ["delapouite/quiver"],
    "k:robe": ["lorc/robe"], "k:soft_leather": ["delapouite/leather-armor", "delapouite/chest-armor"],
    "k:hard_leather": ["delapouite/leather-armor", "delapouite/chest-armor"],
    "k:leather_scale": ["delapouite/scale-mail", "delapouite/chest-armor"],
    "k:chain_mail": ["willdabeast/chain-mail", "delapouite/chest-armor"], "k:augmented_chain": ["willdabeast/chain-mail", "delapouite/chest-armor"],
    "k:plate_armour": ["lorc/breastplate", "delapouite/chest-armor"], "k:mithril_chain": ["willdabeast/chain-mail", "delapouite/chest-armor"],
    "k:dragon_scale": ["delapouite/dragon-shield", "delapouite/scale-mail"],
    "k:wicker_shield": ["willdabeast/round-shield", "badges/shield"], "k:leather_shield": ["willdabeast/round-shield", "badges/shield"],
    "k:kite_shield": ["lorc/checked-shield", "badges/shield"], "k:tower_shield": ["badges/shield"],
    "k:leather_cap": ["lorc/pointy-hat", "lorc/visored-helm"], "k:iron_helm": ["lorc/visored-helm"],
    "k:steel_helm": ["lorc/visored-helm"], "k:great_helm": ["delapouite/black-knight-helm"],
    "k:leather_gloves": ["delapouite/gloves", "delapouite/gauntlet"], "k:gauntlets": ["delapouite/gauntlet"],
    "k:soft_boots": ["lorc/boots"], "k:hard_boots": ["lorc/boots"], "k:iron_boots": ["lorc/steeltoe-boots", "lorc/boots"],
    "k:cloak": ["lucasms/cloak"], "k:fur_cloak": ["lucasms/cloak"], "k:shadow_cloak": ["lucasms/cloak"],
    "k:torch": ["delapouite/torch"], "k:lantern": ["delapouite/old-lantern", "lorc/lantern"],
    "k:magic_book_1": ["delapouite/spell-book"], "k:magic_book_2": ["delapouite/spell-book"],
    "k:magic_book_3": ["delapouite/spell-book"], "k:divine_book_1": ["lorc/book-aura"],
    "k:divine_book_2": ["lorc/book-aura"], "k:divine_book_3": ["lorc/book-aura"],
    "k:nature_book_1": ["delapouite/book-cover"], "k:nature_book_2": ["delapouite/book-cover"],
    "k:nature_book_3": ["delapouite/book-cover"], "k:forbidden_book_1": ["delapouite/secret-book"],
    "k:forbidden_book_2": ["delapouite/secret-book"], "k:forbidden_book_3": ["delapouite/secret-book"],
    "k:journal": ["delapouite/notebook"], "k:manuscript": ["lorc/tied-scroll"],
    "k:royal_seal_1": ["lorc/wax-seal"], "k:book_of_names": ["lorc/book-aura"],
    "k:drowned_tablet": ["lorc/stone-tablet"], "k:broken_blade": ["lorc/broken-blade", "delapouite/rusty-sword"],
    "k:seal_fragment_1": ["lorc/broken-tablet"], "k:seal_fragment_2": ["lorc/broken-tablet"],
    "k:seal_fragment_3": ["lorc/broken-tablet"], "k:codex_unbinding": ["lorc/book-cover"],
    # terrain (walls and floors are drawn, not iconned)
    "t:<": ["delapouite/stairs"], "t:>": ["delapouite/stairs"],
    "t:&": ["lorc/crossed-bones"], "t:;": ["delapouite/mushrooms"], "t:%": ["lorc/rune-stone"],
    "t:`": ["lorc/magic-swirl"], "t::": ["delapouite/brick-pile"], "t:T": ["lorc/dead-wood", "delapouite/dead-wood", "caro-asercion/willow-tree"],
    "t:0": ["lorc/tombstone"], "t:o": ["skoll/hasty-grave", "lorc/tombstone"], "t:w": ["delapouite/well"],
    "t:1": ["lorc/anvil"], "t:2": ["lorc/cauldron"], "t:3": ["lorc/ankh"], "t:4": ["delapouite/book-pile"],
    "t:5": ["delapouite/weight-lifting-up"], "t:6": ["lorc/beer-stein"], "t:7": ["lorc/coffin"],
    "trap": ["lorc/wolf-trap"],
}

PATH_RE = re.compile(r'<path[^>]*\sd="([^"]+)"')


def main(src):
    out, missing = {}, []
    for key, cands in MAP.items():
        for c in cands:
            f = os.path.join(src, c + ".svg")
            if not os.path.exists(f):
                continue
            with open(f, encoding="utf-8") as fh:
                ds = [d for d in PATH_RE.findall(fh.read()) if d != "M0 0h512v512H0z"]
            if ds:
                out[key] = " ".join(ds)
                break
        else:
            missing.append(key)
    dest = os.path.join(ROOT, "web", "icons.js")
    with open(dest, "w", encoding="utf-8") as f:
        f.write("// GENERATED by tools/make_icons.py. Icons from game-icons.net, CC BY 3.0.\n")
        f.write("window.HC_ICONS = " + json.dumps(out, separators=(",", ":")) + ";\n")
    print(f"{len(out)} icons -> {os.path.relpath(dest, ROOT)} ({os.path.getsize(dest) // 1024} KB)")
    if missing:
        print("no icon (glyph fallback):", " ".join(missing))


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "/tmp/game-icons")
