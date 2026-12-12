"""Entry point: python3 -m hollowcrown [--seed N] [--no-anim]"""
import argparse
import os
import sys


def main(argv=None):
    ap = argparse.ArgumentParser(prog="hollowcrown", description="The Hollow Crown - a terminal roguelike.")
    ap.add_argument("--seed", type=int, help="seed for a reproducible new game")
    ap.add_argument("--no-anim", action="store_true", help="disable projectile animations")
    ap.add_argument("--name", help="character name for a new game (skips the prompt)")
    ap.add_argument("--class", dest="cls", help="class id for a new game (warrior, ranger, rogue, mage, "
                                                 "cleric, paladin, druid, spellblade, warlock)")
    ap.add_argument("--version", action="store_true")
    args = ap.parse_args(argv)
    from . import __version__
    if args.version:
        print(f"The Hollow Crown {__version__}")
        return 0
    os.environ.setdefault("ESCDELAY", "25")
    import curses
    from .ui import UI

    def run(scr):
        UI(scr, seed=args.seed, no_anim=args.no_anim, name=args.name, cls=args.cls).run()

    try:
        curses.wrapper(run)
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
