// The Hollow Crown - browser front end.
// Boots Pyodide, runs the unchanged engine plus the generated async UI, and
// draws its cell grid two ways: a CRT (WebGL post-pass) or square icon tiles.
"use strict";

const PYODIDE_CDN = "https://cdn.jsdelivr.net/npm/pyodide@314.0.8/";
const params = new URLSearchParams(location.search);
// touch devices get the 80x24 grid (the smallest the UI supports) and the touch controls in touch.js
const TOUCH = params.get("touch") === "1" ||
  (params.get("touch") !== "0" && window.matchMedia && matchMedia("(pointer: coarse)").matches);
const ROWS = TOUCH ? 24 : 32, COLS = TOUCH ? 80 : 100;
const SIDEBAR = 14;
const STRIP = TOUCH ? 92 : 0;   // css px reserved on the right for the touch command strip

// ---------------------------------------------------------------- settings
const settings = (() => {
  const def = { mode: "icons", phosphor: "color", fx: true };
  try { return Object.assign(def, JSON.parse(localStorage.getItem("hc_settings") || "{}")); }
  catch (e) { return def; }
})();
function saveSettings() {
  try { localStorage.setItem("hc_settings", JSON.stringify(settings)); } catch (e) { /* private mode */ }
}

// ---------------------------------------------------------------- palettes
const PAL_CRT = ["#000000", "#c8402f", "#3fb54a", "#c9a227", "#4468e0", "#b04fc8", "#2fb0bd", "#c9c9c0",
  "#5e5e5e", "#ff6150", "#74ff6e", "#ffe468", "#7092ff", "#ff74f2", "#6cffff", "#ffffff"];
const PAL_ICON = ["#000000", "#d0473a", "#4cbc55", "#d4ab35", "#5a7cf0", "#b75ad0", "#3cb8c4", "#cfd2d6",
  "#5f646e", "#ff6b5c", "#7cf576", "#ffe06e", "#7f9dff", "#ff80f0", "#79f6f6", "#ffffff"];
const PHOSPHOR = { color: null, amber: [1.0, 0.66, 0.22], green: [0.33, 1.0, 0.42] };
const PHOSPHOR_ORDER = ["color", "amber", "green"];

// ---------------------------------------------------------------- DOM
const stage = document.getElementById("stage");
const crt = document.getElementById("crt");
const flat = document.getElementById("flat");
const bootEl = document.getElementById("boot");
const bootMsg = document.getElementById("bootmsg");
const hint = document.getElementById("hint");
const toastEl = document.getElementById("toast");
const textCanvas = document.createElement("canvas");
const tctx = textCanvas.getContext("2d");
const fctx = flat.getContext("2d");

let frame = null;          // last grid from Python
let dirty = false;
let cellW = 10, cellH = 20, dpr = 1;
let toastTimer = null;

function toast(msg) {
  toastEl.textContent = msg;
  toastEl.style.opacity = 1;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { toastEl.style.opacity = 0; }, 1600);
}

// ---------------------------------------------------------------- layout
function layout() {
  dpr = Math.min(window.devicePixelRatio || 1, TOUCH ? 2 : 4);
  if (TOUCH) {
    // use all the room there is: cells needn't be exactly 1:2 on a phone
    const availW = window.innerWidth - STRIP - 4, availH = window.innerHeight - 2;
    cellW = Math.max(3, Math.floor(availW * dpr / COLS));
    cellH = Math.max(6, Math.floor(availH * dpr / ROWS));
    cellW = Math.min(cellW, Math.floor(cellH / 1.2));
    cellH = Math.min(cellH, cellW * 2);
  } else {
    const availW = window.innerWidth - 16, availH = window.innerHeight - 16;
    const aspect = COLS / (ROWS * 2);
    let w = Math.min(availW, availH * aspect);
    cellW = Math.max(4, Math.floor(w * dpr / COLS));
    cellH = cellW * 2;
  }
  const pw = COLS * cellW, ph = ROWS * cellH;
  for (const c of [textCanvas, flat, crt]) { c.width = pw; c.height = ph; }
  const cssW = pw / dpr, cssH = ph / dpr;
  for (const c of [flat, crt]) { c.style.width = cssW + "px"; c.style.height = cssH + "px"; }
  stage.style.width = cssW + "px";
  stage.style.height = cssH + "px";
  if (gl) gl.resize(pw, ph);
  dirty = true;
  draw();
}

// ---------------------------------------------------------------- text drawing
const fontCache = {};
function fitFont(ctx, family, weight) {
  const key = family + weight + cellW;
  if (fontCache[key]) return fontCache[key];
  ctx.font = `${weight} 100px "${family}"`;
  const adv = ctx.measureText("M").width / 100;
  const size = Math.floor(Math.min(cellH * (family === "VT323" ? 1.0 : 0.82), (cellW * (TOUCH ? 1.12 : 1.0)) / adv));
  return (fontCache[key] = `${weight} ${size}px "${family}"`);
}

function cellColor(code, pal) {
  return pal[code & 15];
}

function drawText(ctx, f, pal, family, skip) {
  const font = fitFont(ctx, family, 400), bold = fitFont(ctx, family, 700);
  ctx.textBaseline = "middle";
  ctx.textAlign = "center";
  const t = f.text, a = f.attr;
  for (let y = 0; y < f.rows; y++) {
    for (let x = 0; x < f.cols; x++) {
      const i = y * f.cols + x;
      if (skip && skip.has(i)) continue;
      const code = a.charCodeAt(i) - 48;
      const ch = t[i];
      const px = x * cellW, py = y * cellH;
      let fg = cellColor(code, pal);
      if (code & 16) {  // reverse video
        ctx.fillStyle = fg;
        ctx.fillRect(px, py, cellW, cellH);
        fg = "#000";
      }
      if (ch === " ") continue;
      ctx.font = (code & 32) ? bold : font;
      ctx.fillStyle = fg;
      ctx.fillText(ch, px + cellW / 2, py + cellH / 2 + (family === "VT323" ? 0 : 1));
      if ((code & 32) && family === "VT323") ctx.fillText(ch, px + cellW / 2 + 1, py + cellH / 2);
    }
  }
  if (f.cursor && (Date.now() / 530 | 0) % 2 === 0) {
    const [cy, cx] = f.cursor;
    ctx.fillStyle = pal[15];
    ctx.fillRect(cx * cellW, cy * cellH + cellH * 0.78, cellW, Math.max(2, cellH * 0.1));
  }
}

// ---------------------------------------------------------------- CRT grid
function drawCRTSource(f) {
  tctx.fillStyle = "#000";
  tctx.fillRect(0, 0, textCanvas.width, textCanvas.height);
  drawText(tctx, f, PAL_CRT, "VT323", null);
}

// ---------------------------------------------------------------- icon tiles
const pathCache = {};
function iconPath(key) {
  if (!(key in pathCache)) {
    const d = window.HC_ICONS && window.HC_ICONS[key];
    pathCache[key] = d ? new Path2D(d) : null;
  }
  return pathCache[key];
}

function shade(hex, k) {
  const n = parseInt(hex.slice(1), 16);
  const r = Math.min(255, ((n >> 16) & 255) * k) | 0, g = Math.min(255, ((n >> 8) & 255) * k) | 0,
    b = Math.min(255, (n & 255) * k) | 0;
  return `rgb(${r},${g},${b})`;
}

function floorTile(ctx, x, y, w, h, remembered) {
  ctx.fillStyle = remembered ? "#111318" : "#1b1f26";
  ctx.fillRect(x, y, w, h);
  ctx.strokeStyle = remembered ? "#15181d" : "#232831";
  ctx.lineWidth = 1;
  ctx.strokeRect(x + 0.5, y + 0.5, w - 1, h - 1);
}

// Draws one map cell. (x, y, w, h) is the whole two-column cell pair; ground fills all of it,
// while doors and icons sit in a centred square (s) so they never stretch.
function drawTile(ctx, key, ch, code, x, y, w, h) {
  const fg = PAL_ICON[code & 15];
  const dim = (code & 15) === 8 || (code & 15) === 0;
  const kind = key.slice(0, 2);
  const s = Math.min(w, h), sx = x + (w - s) / 2, sy = y + (h - s) / 2;
  if (key === "t:#") {
    const base = dim ? "#2b2f36" : "#59606b";
    ctx.fillStyle = base;
    ctx.fillRect(x, y, w, h);
    ctx.fillStyle = shade(base, 1.25);
    ctx.fillRect(x, y, w, Math.max(1, h * 0.12));
    ctx.fillStyle = "rgba(0,0,0,0.35)";
    ctx.fillRect(x, y + h * 0.5, w, 1);
    ctx.fillRect(x + w * (((x / w) | 0) % 2 ? 0.3 : 0.7), y, 1, h * 0.5);
    ctx.fillRect(x + w * 0.5, y + h * 0.5, 1, h * 0.5);
    return;
  }
  floorTile(ctx, x, y, w, h, dim);
  if (key === "t:." || key === "t: ") {
    ctx.fillStyle = dim ? "#2a2e36" : shade(fg, 0.45);
    ctx.fillRect(x + w / 2 - 1, y + h / 2 - 1, 2, 2);
    return;
  }
  if (key === "t:~") {
    ctx.fillStyle = dim ? "#121c33" : "#16305e";
    ctx.fillRect(x, y, w, h);
    ctx.strokeStyle = dim ? "#22345a" : "#4d7ad8";
    ctx.lineWidth = Math.max(1, s / 16);
    for (const fy of [0.35, 0.7]) {
      ctx.beginPath();
      ctx.moveTo(x + w * 0.1, y + h * fy);
      ctx.quadraticCurveTo(x + w * 0.3, y + h * (fy - 0.12), x + w * 0.5, y + h * fy);
      ctx.quadraticCurveTo(x + w * 0.7, y + h * (fy + 0.12), x + w * 0.9, y + h * fy);
      ctx.stroke();
    }
    return;
  }
  if (key === "t:+" || key === "t:'") {
    ctx.fillStyle = key === "t:+" ? (dim ? "#3b2b17" : "#6b4a22") : "transparent";
    ctx.fillRect(sx + s * 0.15, sy + s * 0.08, s * 0.7, s * 0.84);
    ctx.strokeStyle = dim ? "#5a4526" : "#c39443";
    ctx.lineWidth = Math.max(1, s / 14);
    ctx.strokeRect(sx + s * 0.15, sy + s * 0.08, s * 0.7, s * 0.84);
    if (key === "t:+") {
      ctx.fillStyle = "#e6c26a";
      ctx.fillRect(sx + s * 0.66, sy + s * 0.5, s * 0.08, s * 0.08);
    }
    return;
  }
  if (key === "t:=" || key === "t:,") {
    ctx.fillStyle = key === "t:=" ? (dim ? "#3b2f1c" : "#6e5530") : (dim ? "#24162a" : "#3d1f48");
    ctx.fillRect(x, y, w, h);
    ctx.fillStyle = "rgba(0,0,0,0.4)";
    if (key === "t:=") for (let i = 1; i < 4; i++) ctx.fillRect(x, y + (h * i) / 4, w, 1);
    else for (let i = 0; i < 5; i++) ctx.fillRect(x + ((i * 37) % w), y + ((i * 53) % h), 2, 2);
    return;
  }
  const path = iconPath(key);
  const pad = s * 0.1;
  if (path) {
    ctx.save();
    if (kind === "p:") {
      ctx.fillStyle = "rgba(255,240,190,0.10)";
      ctx.beginPath();
      ctx.arc(sx + s / 2, sy + s / 2, s * 0.48, 0, Math.PI * 2);
      ctx.fill();
    }
    ctx.translate(sx + pad, sy + pad);
    ctx.scale((s - 2 * pad) / 512, (s - 2 * pad) / 512);
    if (key === "t:>") { ctx.translate(512, 0); ctx.scale(-1, 1); }  // down stairs face the other way
    ctx.shadowColor = "rgba(0,0,0,0.9)";
    ctx.shadowBlur = 6;
    ctx.fillStyle = fg;
    ctx.fill(path);
    ctx.restore();
    if (key === "t:<" || key === "t:>") {
      ctx.fillStyle = "#fff";
      ctx.font = `700 ${Math.floor(s * 0.42)}px "Plex Mono"`;
      ctx.textAlign = "right";
      ctx.textBaseline = "top";
      ctx.fillText(key === "t:<" ? "\u25b2" : "\u25bc", sx + s - 1, sy + 1);
    }
  } else {
    ctx.fillStyle = fg;
    ctx.font = `700 ${Math.floor(s * 0.7)}px "Plex Mono"`;
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    ctx.fillText(ch, sx + s / 2, sy + s / 2 + 1);
  }
}

function drawIcons(f) {
  const ctx = fctx;
  ctx.fillStyle = "#0b0d11";
  ctx.fillRect(0, 0, flat.width, flat.height);
  // map panel backdrop (only while the map is on screen)
  const mapUp = f.tags.some(([i]) => i % f.cols > SIDEBAR && i >= f.cols && i < (f.rows - 1) * f.cols);
  ctx.fillStyle = mapUp ? "#07080b" : "#0b0d11";
  ctx.fillRect((SIDEBAR + 1) * cellW, cellH, (f.cols - SIDEBAR - 1) * cellW, (f.rows - 2) * cellH);
  const skip = new Set();
  const tiles = [];
  for (const [i, key, wide] of f.tags) {
    skip.add(i);
    if (wide) skip.add(i + 1);
    tiles.push([i, key]);
  }
  const w = 2 * cellW, h = cellH;   // a tile covers a two-column cell pair
  for (const [i, key] of tiles) {
    const x = (i % f.cols) * cellW, y = ((i / f.cols) | 0) * cellH;
    const code = f.attr.charCodeAt(i) - 48;
    drawTile(ctx, key, f.text[i], code, x, y, w, h);
    if (code & 16) {  // look/target highlight
      ctx.strokeStyle = "#ffe06e";
      ctx.lineWidth = Math.max(2, Math.min(w, h) / 10);
      ctx.strokeRect(x + 1, y + 1, w - 2, h - 2);
    }
  }
  drawText(ctx, f, PAL_ICON, "Plex Mono", skip);
}

// ---------------------------------------------------------------- WebGL CRT
const VS = `attribute vec2 p; varying vec2 uv; void main(){ uv = p*0.5+0.5; gl_Position = vec4(p,0.,1.); }`;
const FS_PERSIST = `precision mediump float; varying vec2 uv; uniform sampler2D src, prev; uniform float decay;
void main(){ vec3 s = texture2D(src, uv).rgb; vec3 q = texture2D(prev, uv).rgb * decay;
  gl_FragColor = vec4(max(s, q), 1.); }`;
const FS_CRT = `precision mediump float; varying vec2 uv;
uniform sampler2D tex; uniform vec2 res; uniform float time, lines, mono, fx; uniform vec3 tint;
float hash(vec2 p){ return fract(sin(dot(p, vec2(12.9898,78.233))) * 43758.5453); }
vec3 samp(vec2 q){ return texture2D(tex, q).rgb; }
void main(){
  vec2 c = uv*2.0-1.0;
  float K = 0.055*fx;
  vec2 q = c*(1.0 + K*dot(c,c))*(1.0+0.012*fx);
  vec2 o = q*0.5+0.5;
  if (o.x<0.0||o.x>1.0||o.y<0.0||o.y>1.0){ gl_FragColor = vec4(0.,0.,0.,1.); return; }
  vec2 t = (o-0.5)*(1.0+0.05*fx)+0.5;
  vec3 col = (t.x<0.0||t.x>1.0||t.y<0.0||t.y>1.0) ? vec3(0.0) : samp(t);
  vec2 px = 1.0/res;
  vec3 glow = vec3(0.0);
  for (int i=0;i<8;i++){
    float a = float(i)*0.785398;
    vec2 d = vec2(cos(a),sin(a));
    glow += samp(t + d*px*2.2) + samp(t + d*px*5.0)*0.6;
  }
  glow /= 12.8;
  col = col + glow*0.75*fx;
  if (mono > 0.5){ float l = dot(col, vec3(0.30,0.59,0.11)); col = tint * pow(l*1.25, 0.85); }
  float scan = mix(1.0, 0.72 + 0.28*cos(6.28318*t.y*lines), fx);
  col *= scan;
  float m = mod(gl_FragCoord.x, 3.0);
  vec3 mask = m<1.0 ? vec3(1.0,0.88,0.88) : (m<2.0 ? vec3(0.88,1.0,0.88) : vec3(0.88,0.88,1.0));
  col *= mix(vec3(1.0), mask, fx) * (1.0 + 0.3*fx);
  float band = exp(-pow((fract(1.0 - t.y + time*0.07) - 0.5)*18.0, 2.0));
  col += fx*(0.018*band + 0.035*(hash(gl_FragCoord.xy + fract(time)*91.0) - 0.5));
  col *= 1.0 + fx*0.012*sin(time*57.0);
  float edge = smoothstep(0.0, 0.012, o.x)*smoothstep(0.0, 0.012, 1.0-o.x)*smoothstep(0.0, 0.016, o.y)*smoothstep(0.0, 0.016, 1.0-o.y);
  float vig = mix(1.0, pow(16.0*o.x*o.y*(1.0-o.x)*(1.0-o.y), 0.12), fx);
  col = col*edge*vig + fx*vec3(0.010,0.013,0.012)*edge;
  gl_FragColor = vec4(col, 1.0);
}`;

function makeGL(canvas) {
  const g = canvas.getContext("webgl", { antialias: false, premultipliedAlpha: false });
  if (!g) return null;
  function prog(fs) {
    const p = g.createProgram();
    for (const [type, src] of [[g.VERTEX_SHADER, VS], [g.FRAGMENT_SHADER, fs]]) {
      const s = g.createShader(type);
      g.shaderSource(s, src);
      g.compileShader(s);
      if (!g.getShaderParameter(s, g.COMPILE_STATUS)) throw new Error(g.getShaderInfoLog(s));
      g.attachShader(p, s);
    }
    g.linkProgram(p);
    return p;
  }
  const persist = prog(FS_PERSIST), screen = prog(FS_CRT);
  const buf = g.createBuffer();
  g.bindBuffer(g.ARRAY_BUFFER, buf);
  g.bufferData(g.ARRAY_BUFFER, new Float32Array([-1, -1, 3, -1, -1, 3]), g.STATIC_DRAW);
  function tex() {
    const t = g.createTexture();
    g.bindTexture(g.TEXTURE_2D, t);
    for (const [k, v] of [[g.TEXTURE_MIN_FILTER, g.LINEAR], [g.TEXTURE_MAG_FILTER, g.LINEAR],
      [g.TEXTURE_WRAP_S, g.CLAMP_TO_EDGE], [g.TEXTURE_WRAP_T, g.CLAMP_TO_EDGE]]) g.texParameteri(g.TEXTURE_2D, k, v);
    return t;
  }
  const src = tex();
  let acc = [], fbo = [], w = 0, h = 0, cur = 0;
  function resize(W, H) {
    w = W; h = H;
    acc = [tex(), tex()];
    fbo = acc.map(t => {
      g.bindTexture(g.TEXTURE_2D, t);
      g.texImage2D(g.TEXTURE_2D, 0, g.RGBA, w, h, 0, g.RGBA, g.UNSIGNED_BYTE, null);
      const f = g.createFramebuffer();
      g.bindFramebuffer(g.FRAMEBUFFER, f);
      g.framebufferTexture2D(g.FRAMEBUFFER, g.COLOR_ATTACHMENT0, g.TEXTURE_2D, t, 0);
      return f;
    });
    g.bindFramebuffer(g.FRAMEBUFFER, null);
  }
  function upload(c) {
    g.bindTexture(g.TEXTURE_2D, src);
    g.pixelStorei(g.UNPACK_FLIP_Y_WEBGL, true);
    g.texImage2D(g.TEXTURE_2D, 0, g.RGBA, g.RGBA, g.UNSIGNED_BYTE, c);
  }
  function bindQuad(p) {
    g.useProgram(p);
    const loc = g.getAttribLocation(p, "p");
    g.bindBuffer(g.ARRAY_BUFFER, buf);
    g.enableVertexAttribArray(loc);
    g.vertexAttribPointer(loc, 2, g.FLOAT, false, 0, 0);
  }
  function render(time, opts) {
    const nxt = 1 - cur;
    // phosphor persistence
    g.bindFramebuffer(g.FRAMEBUFFER, fbo[nxt]);
    g.viewport(0, 0, w, h);
    bindQuad(persist);
    g.activeTexture(g.TEXTURE0); g.bindTexture(g.TEXTURE_2D, src);
    g.activeTexture(g.TEXTURE1); g.bindTexture(g.TEXTURE_2D, acc[cur]);
    g.uniform1i(g.getUniformLocation(persist, "src"), 0);
    g.uniform1i(g.getUniformLocation(persist, "prev"), 1);
    g.uniform1f(g.getUniformLocation(persist, "decay"), opts.fx ? Math.pow(0.78, Math.min(opts.dt, 0.25) * 60) : 0.0);
    g.drawArrays(g.TRIANGLES, 0, 3);
    cur = nxt;
    // screen
    g.bindFramebuffer(g.FRAMEBUFFER, null);
    g.viewport(0, 0, w, h);
    bindQuad(screen);
    g.activeTexture(g.TEXTURE0); g.bindTexture(g.TEXTURE_2D, acc[cur]);
    const u = n => g.getUniformLocation(screen, n);
    g.uniform1i(u("tex"), 0);
    g.uniform2f(u("res"), w, h);
    g.uniform1f(u("time"), time);
    g.uniform1f(u("lines"), ROWS * (TOUCH ? 6.0 : 8.0));
    g.uniform1f(u("fx"), opts.fx ? 1.0 : 0.0);
    g.uniform1f(u("mono"), opts.tint ? 1.0 : 0.0);
    g.uniform3fv(u("tint"), opts.tint || [1, 1, 1]);
    g.drawArrays(g.TRIANGLES, 0, 3);
  }
  return { resize, upload, render };
}

let gl = null;
try { gl = makeGL(crt); } catch (e) { console.warn("WebGL unavailable, CRT falls back to flat", e); gl = null; }

// ---------------------------------------------------------------- draw loop
function currentMode() { return frame ? frame.mode : settings.mode; }

function draw() {
  if (!frame) return;
  const mode = currentMode();
  const useCRT = mode === "crt" && gl;
  crt.style.display = useCRT ? "block" : "none";
  flat.style.display = useCRT ? "none" : "block";
  if (!dirty && !(frame.cursor)) return;
  dirty = false;
  if (mode === "icons") drawIcons(frame);
  else {
    drawCRTSource(frame);
    if (useCRT) gl.upload(textCanvas);
    else { fctx.drawImage(textCanvas, 0, 0); }
  }
}

let lastTick = 0;
function tick(ms) {
  draw();
  const dt = lastTick ? (ms - lastTick) / 1000 : 1 / 60;
  lastTick = ms;
  if (frame && currentMode() === "crt" && gl) {
    gl.render(ms / 1000, { fx: settings.fx, tint: PHOSPHOR[settings.phosphor], dt });
  }
  requestAnimationFrame(tick);
}

// called from Python on every refresh()
window.hcPresent = function (json) {
  frame = JSON.parse(json);
  dirty = true;
  if (window.hcTouch) window.hcTouch.onFrame(frame);
};

// called from Python each time the UI starts waiting for a key, with the waiting method's name
window.hcWait = function (caller) {
  if (window.hcTouch) window.hcTouch.onWait(String(caller));
};

// ---------------------------------------------------------------- input
const KEYS = {
  Escape: "\x1b", Enter: "\n", Backspace: "\x7f", Home: "KEY_HOME", End: "KEY_END",
  PageUp: "KEY_PPAGE", PageDown: "KEY_NPAGE", Clear: "KEY_B2", Delete: "KEY_DC",
};
const ARROWS = { ArrowUp: ["KEY_UP", "kUP5"], ArrowDown: ["KEY_DOWN", "kDN5"],
  ArrowLeft: ["KEY_LEFT", "kLFT5"], ArrowRight: ["KEY_RIGHT", "kRIT5"] };

let py = null;      // { push, mode }
let syncTimer = null;

function sendKey(k) {
  if (!py) return;
  py.push(k);
  clearTimeout(syncTimer);
  syncTimer = setTimeout(syncSaves, 800);
}

function onKey(e) {
  if (e.metaKey) return;  // leave Cmd shortcuts to the browser
  if (e.key === "F2") {
    settings.mode = currentMode() === "crt" ? "icons" : "crt";
    saveSettings();
    if (py) py.mode(settings.mode);
    toast(settings.mode === "crt" ? "CRT view" : "Icon view");
    e.preventDefault();
    return;
  }
  if (e.key === "F3") {
    settings.phosphor = PHOSPHOR_ORDER[(PHOSPHOR_ORDER.indexOf(settings.phosphor) + 1) % PHOSPHOR_ORDER.length];
    saveSettings();
    toast("Phosphor: " + settings.phosphor + (currentMode() === "crt" ? "" : " (CRT view)"));
    e.preventDefault();
    return;
  }
  if (e.key === "F4") {
    settings.fx = !settings.fx;
    saveSettings();
    dirty = true;
    toast("CRT effects " + (settings.fx ? "on" : "off"));
    e.preventDefault();
    return;
  }
  if (/^F\d+$/.test(e.key)) return;
  let k = null;
  if (ARROWS[e.key]) k = ARROWS[e.key][(e.shiftKey || e.ctrlKey) ? 1 : 0];
  else if (KEYS[e.key]) k = KEYS[e.key];
  else if (e.ctrlKey && !e.altKey && /^[a-z]$/i.test(e.key)) k = String.fromCharCode(e.key.toUpperCase().charCodeAt(0) - 64);
  else if (e.key.length === 1 && !e.ctrlKey && !e.altKey) k = e.key;
  if (k === null) return;
  e.preventDefault();
  sendKey(k);
}

// ---------------------------------------------------------------- saves
let pyodide = null;
function syncSaves() {
  if (!pyodide) return;
  pyodide.FS.syncfs(false, err => { if (err) console.warn("save sync failed", err); });
}

// ---------------------------------------------------------------- API for touch.js
window.HC = {
  TOUCH, ROWS, COLS, SIDEBAR, STRIP,
  sendKey: k => sendKey(k),
  frame: () => frame,
  cells: () => ({ cellW: cellW / dpr, cellH: cellH / dpr }),
  canvasRect: () => (currentMode() === "crt" && gl ? crt : flat).getBoundingClientRect(),
  toggleMode: () => onKey({ key: "F2", preventDefault() {} }),
  toast,
};

// ---------------------------------------------------------------- boot
function loadScript(src) {
  return new Promise((res, rej) => {
    const s = document.createElement("script");
    s.src = src; s.onload = res; s.onerror = () => rej(new Error("could not load " + src));
    document.head.appendChild(s);
  });
}

async function boot() {
  document.getElementById("build").textContent = window.HC_BUILD;
  try {
    await Promise.all([document.fonts.load('20px "VT323"'), document.fonts.load('20px "Plex Mono"'),
      document.fonts.load('700 20px "Plex Mono"')]);
  } catch (e) { /* fall back to system mono */ }
  layout();
  window.addEventListener("resize", layout);
  window.addEventListener("keydown", onKey);
  window.addEventListener("pagehide", syncSaves);
  document.addEventListener("visibilitychange", () => { if (document.hidden) syncSaves(); });
  stage.addEventListener("mousedown", () => stage.focus());
  requestAnimationFrame(tick);

  let base = params.get("pyodide") || window.HC_PYODIDE || PYODIDE_CDN;
  if (!base.endsWith("/")) base += "/";
  bootMsg.textContent = "loading Python...";
  await loadScript(base + "pyodide.js");
  pyodide = await loadPyodide({ indexURL: base });
  if (params.get("debug") === "1") window.hcDebug = { pyodide };

  bootMsg.textContent = "unpacking the dungeon...";
  const FS = pyodide.FS;
  FS.mkdirTree("/hcdata");
  FS.mount(pyodide.FS.filesystems.IDBFS, {}, "/hcdata");
  await new Promise(res => FS.syncfs(true, err => { if (err) console.warn(err); res(); }));
  const zip = await (await fetch("hollowcrown.zip?v=" + window.HC_BUILD, { cache: "no-cache" })).arrayBuffer();
  pyodide.unpackArchive(zip, "zip", { extractDir: "/app" });

  // only pass options that are set: Pyodide turns a JS null into jsnull, not None
  const opts = { rows: ROWS, cols: COLS, mode: settings.mode, no_anim: params.get("noanim") === "1" };
  const seed = parseInt(params.get("seed"), 10);
  if (Number.isFinite(seed)) opts.seed = seed;
  if (params.get("name")) opts.name = params.get("name");
  if (params.get("class")) opts.cls = params.get("class");
  const level = parseInt(params.get("level"), 10);
  if (Number.isFinite(level) && level > 0) opts.level = level;
  pyodide.globals.set("hc_opts", pyodide.toPy(opts));
  pyodide.globals.set("hc_present", window.hcPresent);
  pyodide.globals.set("hc_wait", window.hcWait);
  await pyodide.runPythonAsync(`
import os, sys
os.environ["XDG_DATA_HOME"] = "/hcdata"
sys.path.insert(0, "/app")
from hollowcrown import webapp
`);
  const webapp = pyodide.globals.get("webapp");
  // splash: wait for a key or tap (it isn't passed to the game)
  bootMsg.textContent = TOUCH ? "tap to begin" : "press any key to begin";
  bootMsg.classList.add("ready");
  await new Promise(res => {
    const go = e => {
      if (e.type === "keydown" && /^F\d+$/.test(e.key)) return;
      e.preventDefault();
      e.stopImmediatePropagation();
      window.removeEventListener("keydown", go, true);
      bootEl.removeEventListener("pointerdown", go);
      res();
    };
    window.addEventListener("keydown", go, true);
    bootEl.addEventListener("pointerdown", go);
  });
  py = { push: k => webapp.push_key(k), mode: m => webapp.set_mode(m) };
  bootEl.style.display = "none";
  stage.focus();
  if (TOUCH && window.hcTouch) window.hcTouch.start();
  setTimeout(() => { hint.style.opacity = 0; }, 6000);
  await pyodide.runPythonAsync(`await webapp.start(hc_present, on_wait=hc_wait, **hc_opts)`);
}

boot().catch(err => {
  console.error(err);
  bootEl.classList.add("err");
  bootMsg.textContent = "failed to start: " + err.message;
});
