// Touch controls for phones and tablets. Loaded on every device, active only when HC.TOUCH.
//
//   map          tap = step toward the tap, hold = run, tap yourself = wait a turn
//   menus        tap any "a)", "1)" or "(n)" entry to pick it
//   text pages   tap anywhere for the next page
//   strip        Esc, keyboard, command grid, situation buttons, common commands
"use strict";

(function () {
  const HC = window.HC;
  if (!HC || !HC.TOUCH) return;

  const DIRS = ["l", "n", "j", "b", "h", "y", "k", "u"];   // E, SE, S, SW, W, NW, N, NE
  const PAGE_CALLERS = new Set(["pager", "show_messages", "level_map", "ending", "death_screen"]);
  const TEXT_CALLERS = new Set(["text_input", "text_input_inline", "dispatch"]);
  const COMMANDS = [
    ["Inventory", "i"], ["Equipment", "e"], ["Wear", "w"], ["Take off", "t"], ["Drop", "d"],
    ["Pick up", "g"], ["Quaff", "q"], ["Read", "r"], ["Aim wand", "a"], ["Cast", "m"],
    ["Fire", "f"], ["Rest", "R"], ["Wait", "."], ["Search", "s"], ["Close door", "c"],
    ["Disarm", "D"], ["Attack", "A"], ["Go down", ">"], ["Go up", "<"], ["Look", "x"],
    ["Inspect", "I"], ["Level map", "M"], ["Character", "C"], ["Lore", "Z"], ["Messages", "P"],
    ["Symbol", "/"], ["Help", "?"], ["Save", "\x13"], ["Save & quit", "S"], ["View: CRT/icons", "VIEW"],
    ["Full screen", "FULL"],
  ];
  const STRIP_COMMON = [["Inv", "i"], ["Get", "g"], ["Cast", "m"], ["Fire", "f"], ["Quaff", "q"],
    ["Read", "r"], ["Rest", "R"], ["Look", "x"], ["Down", ">"], ["Up", "<"], ["Map", "M"], ["Char", "C"]];

  let caller = "";
  let frame = null;
  let kbdAuto = false;

  // ------------------------------------------------------------------ DOM
  const el = (tag, cls, text) => {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text !== undefined) e.textContent = text;
    return e;
  };
  const strip = el("div", "t-strip");
  const ctxBox = el("div", "t-ctx");
  const fixed = el("div", "t-row");
  const common = el("div", "t-grid2");
  strip.append(fixed, ctxBox, common);
  const kbd = el("div", "t-kbd");
  const cmds = el("div", "t-cmds");
  const rotate = el("div", "t-rotate", "Turn your phone sideways to play.");
  document.body.append(strip, kbd, cmds, rotate);
  document.body.classList.add("touch");

  function button(label, onTap, cls) {
    const b = el("button", "t-btn" + (cls ? " " + cls : ""), label);
    b.addEventListener("pointerdown", e => { e.preventDefault(); e.stopPropagation(); onTap(); });
    return b;
  }
  const send = k => HC.sendKey(k);

  fixed.append(button("Esc", () => { hideAll(); send("\x1b"); }, "t-esc"),
    button("abc", () => toggle(kbd)),
    button("☰", () => toggle(cmds)));
  for (const [label, k] of STRIP_COMMON) common.append(button(label, () => send(k)));

  // command grid
  for (const [label, k] of COMMANDS) {
    cmds.append(button(label, () => {
      hideAll();
      if (k === "VIEW") HC.toggleMode();
      else if (k === "FULL") fullScreen();
      else send(k);
    }));
  }

  // keyboard
  let shift = false;
  const KB_ROWS = ["1234567890", "qwertyuiop", "asdfghjkl'", "zxcvbnm,.?", "<>/*-=\"!$+"];
  const letterBtns = [];
  for (const row of KB_ROWS) {
    const r = el("div", "t-kbrow");
    for (const ch of row) {
      const b = button(ch, () => {
        const out = shift ? ch.toUpperCase() : ch;
        send(out);
        if (shift) setShift(false);
      }, "t-key");
      if (/[a-z]/.test(ch)) letterBtns.push([b, ch]);
      r.append(b);
    }
    kbd.append(r);
  }
  const last = el("div", "t-kbrow");
  const shiftBtn = button("⇧", () => setShift(!shift), "t-key t-wide");
  last.append(shiftBtn, button("space", () => send(" "), "t-key t-space"),
    button("⌫", () => send("\x7f"), "t-key t-wide"), button("Enter", () => send("\n"), "t-key t-wide"),
    button("Esc", () => send("\x1b"), "t-key t-wide"), button("✕", () => hide(kbd), "t-key t-wide"));
  kbd.append(last);
  function setShift(v) {
    shift = v;
    shiftBtn.classList.toggle("on", v);
    for (const [b, ch] of letterBtns) b.textContent = v ? ch.toUpperCase() : ch;
  }

  function show(p) { p.classList.add("open"); }
  function hide(p) { p.classList.remove("open"); }
  function toggle(p) {
    const open = p.classList.contains("open");
    hideAll();
    if (!open) show(p);
  }
  function hideAll() { hide(kbd); hide(cmds); kbdAuto = false; }

  function fullScreen() {
    const d = document.documentElement;
    const req = d.requestFullscreen || d.webkitRequestFullscreen;
    if (!req) { HC.toast("Use Share → Add to Home Screen for full screen"); return; }
    Promise.resolve(req.call(d)).then(() => {
      if (screen.orientation && screen.orientation.lock) screen.orientation.lock("landscape").catch(() => {});
    }).catch(() => {});
  }

  // ------------------------------------------------------------------ situation buttons
  function setContext(c) {
    ctxBox.textContent = "";
    const add = (label, k, cls) => ctxBox.append(button(label, () => send(k), "t-ctxbtn " + (cls || "")));
    const prompt = frame ? frame.text.slice(0, frame.cols) : "";
    if (c === "confirm" || /\(y\/n\)/.test(prompt)) { add("Yes", "y", "t-yes"); add("No", "n", "t-no"); }
    else if (c === "direction_prompt") add("Target", "t", "t-yes");
    else if (c === "look") { add("Next", " "); add("Recall", "r"); }
    else if (PAGE_CALLERS.has(c)) add("Next", " ");
    else if (c === "shop") { add("Buy", "p"); add("Sell", "s"); }
    else if (c === "title_screen" && frame && frame.text.includes("(c) Continue")) { add("New", "n"); add("Continue", "c", "t-yes"); }
    else if (c === "title_screen") add("New", "n", "t-yes");
  }

  // ------------------------------------------------------------------ taps on the screen
  function cellAt(ev) {
    const r = HC.canvasRect();
    const { cellW, cellH } = HC.cells();
    return { col: Math.floor((ev.clientX - r.left) / cellW), row: Math.floor((ev.clientY - r.top) / cellH),
      x: ev.clientX - r.left, y: ev.clientY - r.top, cellW, cellH };
  }

  function rowEntry(row, col) {
    // the "a)" / "1)" / "(n)" entry on this row nearest the tap
    if (!frame || row < 0 || row >= frame.rows) return null;
    const text = frame.text.slice(row * frame.cols, (row + 1) * frame.cols);
    const re = /(^|[^A-Za-z0-9])\(?([a-zA-Z0-9])\)/g;
    let best = null, m;
    while ((m = re.exec(text))) {
      const at = m.index + m[1].length;
      const d = Math.abs(at - col) + (col < at ? 3 : 0);   // prefer the entry the tap is on or after
      if (!best || d < best.d) best = { k: m[2], d };
    }
    return best && best.d < 60 ? best.k : null;
  }

  function direction(c) {
    if (!frame || !frame.player) return null;
    const [py, px] = frame.player;
    const wide = frame.mode === "icons";
    const cx = (px + (wide ? 1 : 0.5)) * c.cellW, cy = (py + 0.5) * c.cellH;
    const dx = c.x - cx, dy = c.y - cy;
    const tile = Math.max(c.cellH, wide ? 2 * c.cellW : c.cellW);
    if (Math.hypot(dx, dy) < tile * 0.6) return "self";
    const sector = Math.round(Math.atan2(dy, dx) / (Math.PI / 4));
    return DIRS[(sector + 8) % 8];
  }

  function onMap(c) {
    return frame && c.row >= 1 && c.row < frame.rows - 1 && c.col > HC.SIDEBAR;
  }

  function tap(c) {
    if (kbd.classList.contains("open") || cmds.classList.contains("open")) { hideAll(); return; }
    if (PAGE_CALLERS.has(caller) || caller === "look") { send(" "); return; }
    if (TEXT_CALLERS.has(caller)) { show(kbd); kbdAuto = true; return; }
    if (caller === "main_loop") {
      if (onMap(c)) {
        const d = direction(c);
        if (d) send(d === "self" ? "." : d);
      }
      return;
    }
    if (caller === "direction_prompt") {
      if (onMap(c)) {
        const d = direction(c);
        if (d) send(d === "self" ? "t" : d);
      }
      return;
    }
    const k = rowEntry(c.row, c.col);
    if (k) send(k);
  }

  // hold on the map = run
  let downAt = null, holdTimer = null, held = false;
  function pointerDown(ev) {
    if (ev.button > 0) return;
    ev.preventDefault();
    downAt = cellAt(ev);
    held = false;
    clearTimeout(holdTimer);
    if (caller === "main_loop" && onMap(downAt)) {
      holdTimer = setTimeout(() => {
        const d = direction(downAt);
        if (d && d !== "self") { held = true; send(d.toUpperCase()); if (navigator.vibrate) navigator.vibrate(15); }
      }, 380);
    }
  }
  function pointerUp(ev) {
    clearTimeout(holdTimer);
    if (!downAt) return;
    const c = downAt;
    downAt = null;
    if (!held) tap(c);
  }

  // ------------------------------------------------------------------ hooks from hc.js
  window.hcTouch = {
    start() {
      const stage = document.getElementById("stage");
      stage.addEventListener("pointerdown", pointerDown);
      stage.addEventListener("pointerup", pointerUp);
      stage.addEventListener("pointercancel", () => { clearTimeout(holdTimer); downAt = null; });
      document.getElementById("hint").textContent = "tap to move · hold to run · tap a) entries to pick";
      setContext(caller);
    },
    onFrame(f) { frame = f; },
    state: () => ({ caller, frame }),
    onWait(c) {
      caller = c;
      setContext(c);
      if (TEXT_CALLERS.has(c) && !kbd.classList.contains("open")) { show(kbd); kbdAuto = true; }
      else if (!TEXT_CALLERS.has(c) && kbdAuto) { hide(kbd); kbdAuto = false; }
    },
  };
})();
