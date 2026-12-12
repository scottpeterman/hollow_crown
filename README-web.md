# The Hollow Crown in a browser

The browser version runs the real engine under Pyodide (CPython compiled to WebAssembly). `ui.py` remains the only UI source. `tools/build_web.py` converts it to an async module at build time, so a change to the game or the curses UI reaches the web version on the next build.

## Build and run locally

```
python3 tools/build_web.py
python3 -m http.server 8000 --directory web
```

Open http://localhost:8000. Opening the file directly (`file://`) won't work, because the page has to fetch `hollowcrown.zip`.

## Share it (GitHub Pages)

`.github/workflows/pages.yml` builds the bundle and publishes `web/` on every push to `main`. To turn it on, go to the repo's Settings, then Pages, and set Source to **GitHub Actions**. You then get a link like `https://<user>.github.io/hollow_crown/`.

Each player's saves stay in their own browser (IndexedDB), and so do their view settings.

## Splash screen

While Python loads, the page shows `web/splash.jpg`. It then waits for a key or tap, which isn't passed to the game, and goes to the title screen. To change the art, replace `splash.jpg`. The image is drawn whole and centred on black, so any aspect ratio works. Icon view is the default the first time someone plays. After that the browser remembers whichever view they last picked with F2.

## Controls

Game keys are the same as in the terminal. The browser adds:

| Key | |
|---|---|
| `F2` | switch between CRT view and icon view (if a menu is open, the switch happens when it closes) |
| `F3` | phosphor colour in CRT view: colour, amber or green |
| `F4` | CRT effects on or off |
| `Shift`+arrow | run (`Ctrl`+arrow works too, except on a Mac) |

### Phones and tablets

On a touch screen the game switches to an 80x24 grid and touch controls (`web/touch.js`), and starts in icon view:

| Gesture | |
|---|---|
| tap the map | step toward where you tapped. Tap yourself to wait a turn |
| hold on the map | run in that direction |
| tap a `a)`, `1)` or `(n)` entry | pick it (menus, inventory, shops, dialogue, title screen) |
| tap a text page | next page / close |
| side strip | Esc, `abc` keyboard, the full command grid, and the most-used commands. Yes/No, Target, Next, Buy/Sell and similar buttons appear when they apply |

The keyboard opens by itself when the game asks for text, such as your name. Play is landscape only, and portrait shows a "turn your phone sideways" message. To get rid of the browser bars, add the game to the home screen (iPhone: Share, then Add to Home Screen; Android: the browser menu, then Install app or Add to Home screen). It then opens full screen, with the crowned-skull icon. `?touch=1` turns the touch layout on in a desktop browser for testing, and `?touch=0` turns it off on a touch device.

URL options: `?seed=1234`, `?name=Tess&class=rogue`, `?noanim=1`, and `?level=N`, which starts a new character on depth N (1-70) to make checking a level's screens quick. Combine them, for example `?name=Tess&class=warrior&level=70`. Like name and class, `level` applies only to the first new game after the page loads, and Continue ignores it.

## How it fits together

| File | |
|---|---|
| `tools/build_web.py` | Generates `hollowcrown/webui_gen.py` from `ui.py`. Every UI method that waits for a key (directly or through another method) becomes `async`, and every call to one gets an `await`. The script then zips the engine, the generated UI and `web/py/*.py` into `web/hollowcrown.zip`. |
| `web/py/webcurses.py` | A curses stand-in with a cell buffer. On each `refresh()` it sends the grid to JavaScript as JSON, and keys come back through `push_key()`. |
| `web/py/webapp.py` | A subclass of the generated UI. In icon mode it labels each map cell with what's there (`m:<monster>`, `k:<item kind>`, `f:<potion/scroll/...>`, `t:<tile>`, `p:<class>`) and uses double-width square tiles. |
| `web/hc.js` | Starts Pyodide, maps keys and draws the grid. CRT view draws the grid in VT323 and runs it through a WebGL pass: phosphor afterglow, bloom, scanlines, shadow mask, barrel distortion and a rolling band. Icon view draws game-icons.net silhouettes in each cell's own game colour, so colour still tells monster kinds apart. |
| `tools/make_icons.py` | Rebuilds `web/icons.js` from a game-icons checkout. To change which icon a monster or item uses, edit its `MAP` entry. Anything without an icon is drawn as its ASCII glyph. |

Unidentified potions, scrolls, wands, rings and amulets show by type only (`f:potion`), so an icon never gives away what an item is.

Pyodide loads from jsDelivr by default, about 12 MB on first load and cached after that. To host it yourself, copy the `pyodide` npm package files to `web/pyodide/` and open `?pyodide=./pyodide/`.

`tests/test_web.py` builds the bundle and plays a short scripted session through the async UI headlessly.
