# Claude sandbox notes - The Hollow Crown

- Pure stdlib: Python 3.8+ and `curses`. Nothing to install for the game or the tests.
- Headless sandbox: never launch the UI directly. Use the engine (`hollowcrown.game.Game`) or the bot.
- Full test suite (~25 s): `python3 -m unittest discover -s tests -v`
- Tests write saves to a temp `XDG_DATA_HOME`. When poking at the engine by hand, set `XDG_DATA_HOME=/tmp/hcx` so nothing lands in `~/.local/share`.
- Autoplayer: `python3 tests/bot.py 7 warrior` (add `--god` for a no-death traversal). `TURNS=5000` caps run length.
- UI checks in a pty: `pip install pyte --break-system-packages`, then use `tests/ptydrive.py` (`Term(args, cols, rows, env_home)`, `.send(keys)`, `.show()`; `path_keys(level, start, goal_fn)` builds vi-key walks).
- To jump to a scene, build a save with the engine and continue it in the pty: `Game(seed)`, `new_game()`, `change_level(n, "down")`, edit state, `save()`, then `Term([...])` and send `c`.
- Content changes go in `hollowcrown/data/*.json`. `TestContent` cross-checks every reference, and `test_authored_maps_connected` checks map edits.

## Web version

- `python3 tools/build_web.py` generates `hollowcrown/webui_gen.py` (inside `web/hollowcrown.zip` only) from `ui.py`. Never edit generated code. Change `ui.py`, or `web/py/webapp.py` for web-only behaviour.
- If `ui.py` adds an async call inside a lambda, or changes the `SIDEBAR + 1 + sx` / `SIDEBAR + 1 + x - cx` map-column expressions, the build stops with a message.
- `python3 -m unittest tests.test_web` drives the async UI headlessly. To run the browser locally, serve `web/` with `python3 -m http.server`. Pyodide comes from jsDelivr, which the sandbox can't reach: `npm install pyodide` and open `?pyodide=/pyodide/` with `node_modules/pyodide` copied into the served folder.
- Headless Chrome screenshots need `--enable-unsafe-swiftshader --use-gl=angle --use-angle=swiftshader` for the WebGL CRT pass. `?debug=1` exposes `window.hcDebug.pyodide` for building test saves in the page.
- Touch layer: `web/touch.js`. Test it with Playwright `new_context(viewport={'width': 844, 'height': 390}, is_mobile=True, has_touch=True)` and `page.touchscreen.tap`. `hcTouch.state().caller` names the UI method that is waiting for a key (`main_loop`, `menu`, `item_prompt`, `confirm`, `pager`, and so on). In town the camera keeps the player centred, so check movement by diffing `HC.frame().text`, not `frame.player`.
