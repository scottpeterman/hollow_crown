# The Hollow Crown

A traditional terminal roguelike in the Angband tradition. It has a seven-act, 70-level authored campaign and five endings, and it runs on Python 3 and curses with no other dependencies.

> Beneath the ruins of a kingdom, something still remembers how to be king.

## Run it

```
python3 -m hollowcrown
```

Options:

```
python3 -m hollowcrown --seed 1234                 # reproducible dungeon
python3 -m hollowcrown --name Tess --class rogue   # skip character prompts
python3 -m hollowcrown --no-anim                   # no projectile animation
```

There is also a browser version you can share. It has a CRT view and an icon view. See [README-web.md](README-web.md).

To install as a command, run `pip install .`. That gives you `hollowcrown`.

The terminal must be at least 80x24. Use 256-colour (`TERM=xterm-256color`) for proper bright colours. 8-colour terminals fall back to bold.

Saves go to `~/.local/share/hollow_crown/save.json` (or `$XDG_DATA_HOME`). The game autosaves on every level change, and `S` saves and quits. A record of every death and victory is appended to `chronicle.txt` in the same folder.

## Playing

Press `?` in game for the full command list. The essentials:

| Keys | |
|---|---|
| `hjkl yubn`, arrows, numpad | move / attack. Shift+direction runs |
| `A` + dir | attack anything (including the peaceful) |
| `R` / `.` | rest until healed / wait a turn |
| `g` `i` `e` `w` `t` `d` | pick up, inventory, equipment, wear, take off, drop |
| `q` `r` `a` `m` `f` | quaff, read, aim wand, cast, fire |
| `>` `<` | stairs |
| `x` `I` `M` | look, inspect item, level map |
| `C` | character sheet, including quest progress and "the road to the Dawn" |
| `z` `P` | lore journal, message history |
| `S` `Q` | save and quit, abandon character |

When a spell, wand or bow asks for a direction, `t`, `'` or Enter targets the nearest visible enemy.

Ashwick is the persistent town. Walk onto a numbered doorway to enter a shop:

1. Garrick (smith). He can also reforge one particular sword.
2. Fenwick (alchemist)
3. Sister Elara (healing, corruption purification)
4. Mira (books, identification, translation of manuscripts)
5. Osric (stat training)
6. The Wanderer (rare stock, cryptic hints that track your progress)
7. The Gravedigger

The village changes as you descend: graves open, shopkeepers leave, and from Act VI the sky goes wrong and hollowed villagers walk the streets.

## Classes

Warrior, Ranger, Rogue, Mage, Cleric, Paladin, Druid, Spellblade, Warlock. They use four spell realms (arcane, divine, nature, forbidden), with three books each. Spells are cast from books you carry. Hybrid classes learn spells later and have less mana. Rogues triple-damage sleeping targets. Clerics and Paladins strike undead and evil harder. Druids can take bear form. Warlocks start with 5% corruption, and every forbidden spell adds more.

## Corruption

Corruption runs from 0 to 100 and is both a power source and a cost. Forbidden spells, certain artifacts (which accumulate it while worn), Black Ichor, shrines and story choices all raise it. The higher stages increase spell damage, let you sense spirits, make your blows leech life, make the lesser dead treat you as kin, and make you fearless. They also make dark magic hurt more, bring visions and confusion, raise prices, and cost you Elara's healing. At 100 you are consumed. Elara (for a growing fee), Potions of Purity, mercy and some choices bring it down.

## Endings

The ending is decided by what you did on the way down, not by a menu at the end. They are checked in this order:

| Ending | Condition at the moment the Hollow falls |
|---|---|
| II - The New King | corruption 75+ |
| IV - The Broken Seal | Blade of Severance not reforged, or Ritual of Unbinding not learned |
| III - The Last Guardian | corruption 25+ |
| V - The Forgotten Names | Book of Names never translated by Mira |
| I - The Dawn of Eldrath | all of the above done, corruption below 25 |

What each requirement involves:

- **Blade of Severance**: Marshal Thorne (depth 40) drops the broken blade, and Garrick reforges it. Without it, the Crown (phase two of the final fight) takes a quarter damage and regenerates.
- **Ritual of Unbinding**: you need the three Final Seal fragments (depths 43, 46 and 49), the Drowned Tablet from Vareth (depth 30) translated by Mira, and the Codex from the Nameless Herald (depth 60), read with `r`.
- **Book of Names**: the Mourning Queen (depth 20) drops it, and Mira translates it.

The bosses gate each act: the stairs down stay sealed until the boss falls. They are the Gatekeeper (10), the Mourning Queen (20), Vareth (30), Thorne (40), the Eternal Warden (50, where you find the missing scholar), the Nameless Herald (60), and King Aldren in three phases (70).

## Layout

```
hollowcrown/
  game.py        engine core: state, turn/energy loop, movement, inventory, levels, save/load
  combat.py      melee, missiles, projectiles, damage, death, loot
  ai.py          monster wake/move/flee/melee/spells
  magic.py       spells + the shared effect engine (potions, scrolls, wands, spells, shrines)
  narrative.py   flags, conditions, dialogs, corruption, traps/hazards, lore, endings
  town.py        shops, services, NPC dialogue
  populate.py    builds a populated level for a depth from the act data
  mapgen.py      Level class, rooms-and-corridors + cellular caves, authored map loader
  itemgen.py     item creation, magic/egos/artifacts, flavours, naming, value
  fov.py         recursive shadowcasting, Bresenham lines
  ui.py          curses front end (no game rules live here)
  data/          ALL campaign content (JSON) and authored maps (txt)
tests/
  test_game.py   content validation, generation, systems, endings, full 70-level campaign
  bot.py         headless autoplayer used by the tests
  ptydrive.py    drives the real curses UI in a pty, renders with pyte (manual UI checks)
```

The engine never names a monster, item, spell or story beat. Everything lives in `data/`:

| File | Holds |
|---|---|
| `classes.json` | stats, skills, kits, spell realm |
| `monsters.json` | 85 monsters incl. uniques, bosses, phases, `on_death` story hooks |
| `items.json` | item kinds, egos, unidentified flavours |
| `artifacts.json` | artifacts with their histories |
| `spells.json` | books and spells (effects use the shared effect engine) |
| `acts.json` | per-act depth range, monster pools, hazards, vignettes, shrines, boss, quest items, story NPCs |
| `story.json` | intro, depth events, town changes, every dialog and its choices/effects |
| `lore.json` | journals and manuscripts |
| `npcs.json` | Ashwick's people: stock, services, progress-conditioned dialogue |
| `corruption.json` | stages, visions, messages |
| `endings.json` | the five endings, their conditions and texts |
| `keys.json` | default key bindings (override in `~/.config/hollow_crown/keys.json`) |
| `maps/*.txt` | Ashwick and the seven boss arenas |

Conditions are the same everywhere (NPC lines, dialog choices, endings, story NPCs): `flag`, `not_flag`, `flags`, `not_flags`, `any_not_flags`, `min_corruption`, `max_corruption`, `class`, `min_act`, `max_act`, `has_item`, `min_gold`, `min_level`.

## Tests

```
python3 -m unittest discover -s tests -v
```

The suite covers:

- content cross-references
- connectivity of every authored map and of all 70 generated depths
- seed reproducibility
- save and reload with identical continued play
- spells, corruption stages, identification, shops and services
- the endings decision table, the ritual requirements, and the Crown's dependence on the Blade
- a full campaign walk from depth 1 to 70: real AI turns on every level, all boss and story hooks, town errands, and the Dawn ending

`python3 tests/bot.py SEED CLASS` runs the autoplayer on its own. Add `--god` to keep it alive.
