"""Web build: generate the async UI from ui.py and drive it headlessly (no browser)."""
import asyncio
import json
import os
import shutil
import sys
import tempfile
import unittest
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))


class TestWebBuild(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import build_web
        build_web.build()
        cls.tmp = tempfile.mkdtemp()
        with zipfile.ZipFile(os.path.join(ROOT, "web", "hollowcrown.zip")) as z:
            z.extractall(os.path.join(cls.tmp, "pkg"))
        os.environ["XDG_DATA_HOME"] = os.path.join(cls.tmp, "data")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_session(self):
        code = r'''
import asyncio, json, sys
sys.path.insert(0, sys.argv[1])
from hollowcrown import webapp, webcurses
from hollowcrown.game import Game

async def nap(ms):
    await asyncio.sleep(0)
webcurses.napms = nap
frames = []

async def main():
    g = Game(5); g.new_game("Web", "mage", permadeath=False); g.change_level(3, "down"); g.save()
    task = asyncio.ensure_future(webapp.start(frames.append, rows=32, cols=100))
    keys = ["c", "\x1b", "\x1b", "m", "\x1b", "i", "\x1b", "C", "\x1b", "x", "\x1b", "M", " ",
            "h", "j", "k", "l", "R", "?", "\x1b"]
    for i, k in enumerate(keys):
        if i == 6:
            webapp.set_mode("icons")
        webapp.push_key(k)
        for _ in range(5):
            await asyncio.sleep(0)
    last = json.loads(frames[-1])
    assert not any("hit an error" in json.loads(f)["text"] for f in frames), "UI raised"
    assert last["mode"] == "icons" and last["tags"], "icon mode did not tag map cells"
    assert webapp._current.g.player.depth == 3
    task.cancel()
    print("OK", len(frames))

asyncio.run(main())
'''
        import subprocess
        r = subprocess.run([sys.executable, "-I", "-c", code, os.path.join(self.tmp, "pkg")],
                           capture_output=True, text=True, timeout=120, env=os.environ.copy())
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("OK", r.stdout)


if __name__ == "__main__":
    unittest.main()
