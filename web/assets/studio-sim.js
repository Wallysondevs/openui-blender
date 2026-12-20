// Interactive 60 FPS WebGL + OpenUI Lang 1.0 Streaming Simulator (Yellow / Blue / White Edition)
import * as THREE from "https://cdn.jsdelivr.net/npm/three@0.160.0/build/three.module.js";

const PRESETS = {
  cyberpunk_studio: `$primitive_kind = "torusknot"
$lighting_preset = "blender_studio"
$base_color = "#facc15"
$metallic = 0.84
$roughness = 0.18
$coat = 0.55
$emission_color = "#3b82f6"
$emission_strength = 0.35
$scale = 1.05
$twist = 0
$array_count = 1
$wireframe = false
$sun_energy = 6.4
$rim_energy = 7.5
$active_tab = "shader"

stats = Query("scene_inspector", {})

root = Stack([heroHdr, badgeRow, kpiRow, mainTabs, actionCard])
heroHdr = Header("Blender LookDev Studio", "OpenUI Lang 1.0 -> Native Blender bpy")
badgeRow = Stack([
  Badge("OpenUI 1.0 Live", "yellow"),
  Badge($metallic > 0.5 ? "Principled Metallic" : "Porcelain Dielectric", "info")
], "row")
kpiRow = Stack([
  Metric("Metallic", @Round($metallic * 100), "%"),
  Metric("Roughness", @Round($roughness * 100), "%"),
  Metric("Clones", $array_count, "x")
], "row")
mainTabs = Tabs("studio", [shaderTab, meshTab, lightTab, sceneTab], $active_tab)
shaderTab = TabItem("shader", "Shader", [
  Card("Principled BSDF Surface", [
    ColorPicker("Base Albedo", $base_color),
    Slider("Metallic", $metallic, 0.0, 1.0, 0.01),
    Slider("Roughness", $roughness, 0.0, 1.0, 0.01),
    Slider("Clearcoat", $coat, 0.0, 1.0, 0.01),
    ColorPicker("Sheen / Emission", $emission_color),
    Slider("Emission Strength", $emission_strength, 0.0, 5.0, 0.05),
    Progress("Specular Crispness", (1.0 - $roughness) * 100, 100)
  ])
])
meshTab = TabItem("mesh", "Mesh", [
  Card("Procedural Modifiers", [
    Select("Base Mesh", [
      SelectItem("torusknot", "SculptKnot"),
      SelectItem("torus", "Torus"),
      SelectItem("crystal", "Icosphere"),
      SelectItem("sphere", "UV Sphere")
    ], $primitive_kind),
    Slider("Uniform Scale", $scale, 0.4, 1.8, 0.02),
    Slider("SimpleDeform Twist", $twist, -180, 180, 2),
    Slider("Array Clones", $array_count, 1, 5, 1),
    Toggle("Show Wireframe Overlay", $wireframe)
  ])
])
lightTab = TabItem("light", "Light", [
  Card("3-Point Area Rig", [
    Select("Studio Rig", [
      SelectItem("blender_studio", "Gold/Blue"),
      SelectItem("clean_studio", "Pure White"),
      SelectItem("cobalt_stage", "Cobalt"),
      SelectItem("solar_key", "Solar")
    ], $lighting_preset),
    Slider("Key Light Energy", $sun_energy, 0.0, 10.0, 0.1),
    Slider("Rim Light Energy", $rim_energy, 0.0, 10.0, 0.1)
  ])
])
sceneTab = TabItem("scene", "Scene", [
  Card("Live Scene Outliner Query", [
    Table([
      Col("Object", ["HeroMesh", "StudioGround", "KeyLight", "RimLight"]),
      Col("Type", ["MESH", "MESH", "LIGHT", "LIGHT"]),
      Col("Faces", [2304, 1, 0, 0])
    ])
  ])
])
actionCard = Card("Studio Presets & Live Patch", [
  Stack([
    Button("Porcelain White", "preset_white", "primary"),
    Button("Satin Gold", "preset_gold", "secondary")
  ], "row"),
  Button("AI Patch: Cobalt Array x3", "patch_crystal", "secondary")
])`,

  architectural_array: `$primitive_kind = "crystal"
$lighting_preset = "clean_studio"
$base_color = "#ffffff"
$metallic = 0.35
$roughness = 0.20
$coat = 0.65
$emission_color = "#3b82f6"
$emission_strength = 0.35
$scale = 0.82
$twist = 65
$array_count = 3
$wireframe = true
$sun_energy = 6.5
$rim_energy = 7.8
$active_tab = "mesh"

root = Stack([
  Header("Parametric Array Sculptor", "Live Modifier Stack via OpenUI 1.0"),
  Stack([
    Metric("Array Count", $array_count, "units"),
    Metric("Twist", $twist, "deg"),
    Metric("Roughness", @Round($roughness * 100), "%")
  ], "row"),
  Card("Parametric Modifier Controls", [
    Select("Base Module", [
      SelectItem("crystal", "Icosphere"),
      SelectItem("torus", "Torus"),
      SelectItem("torusknot", "Knot"),
      SelectItem("sphere", "Sphere")
    ], $primitive_kind),
    Slider("Array Clones", $array_count, 1, 5, 1),
    Slider("Helix Twist", $twist, -180, 180, 2),
    Slider("Module Scale", $scale, 0.4, 1.6, 0.02),
    ColorPicker("Surface Albedo", $base_color),
    Toggle("Viewport Wireframe", $wireframe)
  ]),
  Stack([
    Button("Reset Modifiers", "reset_mods", "secondary"),
    Button("Satin Gold", "preset_gold", "primary")
  ], "row")
])`,
};

const PATCH_CRYSTAL = `$primitive_kind = "crystal"
$array_count = 3
$twist = 54
$base_color = "#3b82f6"
$emission_color = "#facc15"
$emission_strength = 0.75
$scale = 0.78
heroHdr = Header("Cobalt & Gold Array (Patched)", "Incremental mergeStatements() Live Edit")`;

// ── HSV <-> HEX Helpers for Custom Viewport-Clamped Color Popover ──

function hexToRgb(hex) {
  const clean = String(hex || "#facc15").replace("#", "").trim();
  const full = clean.length === 3 ? clean.split("").map((c) => c + c).join("") : clean.padEnd(6, "0");
  const n = parseInt(full.slice(0, 6), 16);
  if (Number.isNaN(n)) return [250, 204, 21];
  return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
}

function rgbToHex(r, g, b) {
  const clamp = (v) => Math.max(0, Math.min(255, Math.round(v)));
  return "#" + [clamp(r), clamp(g), clamp(b)].map((x) => x.toString(16).padStart(2, "0")).join("");
}

function rgbToHsv(r, g, b) {
  r /= 255; g /= 255; b /= 255;
  const max = Math.max(r, g, b), min = Math.min(r, g, b);
  const d = max - min;
  let h = 0;
  const s = max === 0 ? 0 : d / max;
  const v = max;
  if (max !== min) {
    switch (max) {
      case r: h = (g - b) / d + (g < b ? 6 : 0); break;
      case g: h = (b - r) / d + 2; break;
      case b: h = (r - g) / d + 4; break;
    }
    h /= 6;
  }
  return [h * 360, s, v];
}

function hsvToHex(h, s, v) {
  h = ((h % 360) + 360) % 360;
  const c = v * s;
  const x = c * (1 - Math.abs(((h / 60) % 2) - 1));
  const m = v - c;
  let r = 0, g = 0, b = 0;
  if (h < 60) [r, g, b] = [c, x, 0];
  else if (h < 120) [r, g, b] = [x, c, 0];
  else if (h < 180) [r, g, b] = [0, c, x];
  else if (h < 240) [r, g, b] = [0, x, c];
  else if (h < 300) [r, g, b] = [x, 0, c];
  else [r, g, b] = [c, 0, x];
  return rgbToHex((r + m) * 255, (g + m) * 255, (b + m) * 255);
}

// ── Custom Viewport-Safe Blender Color Picker Popover (Never Clips Off-Screen!) ──

let activeColorPopover = null;

function closeColorPopover() {
  if (activeColorPopover) {
    activeColorPopover.remove();
    activeColorPopover = null;
  }
}

function openBlenderColorPopover(anchorBtn, labelText, initialHex, onChangeHex) {
  closeColorPopover();

  const host = document.fullscreenElement || document.body;
  const pop = document.createElement("div");
  pop.className = "b-color-popover";
  pop.addEventListener("pointerdown", (e) => e.stopPropagation());
  pop.addEventListener("click", (e) => e.stopPropagation());

  let [h, s, v] = rgbToHsv(...hexToRgb(initialHex));
  let curHex = /^#[0-9a-fA-F]{6}$/.test(initialHex) ? initialHex.toLowerCase() : "#facc15";

  pop.innerHTML = `
    <div class="b-cpop-hdr">
      <span>${labelText}</span>
      <button type="button" class="b-cpop-close" aria-label="Close">✕</button>
    </div>
    <div class="b-cpop-sv-wrap">
      <canvas class="b-cpop-sv" width="220" height="136"></canvas>
      <div class="b-cpop-cursor"></div>
    </div>
    <div class="b-cpop-hue-wrap">
      <input type="range" class="b-cpop-hue" min="0" max="360" step="1" value="${Math.round(h)}" />
    </div>
    <div class="b-cpop-swatches"></div>
    <div class="b-cpop-hex-row">
      <span>HEX</span>
      <input type="text" class="b-cpop-hex" maxlength="7" value="${curHex}" spellcheck="false" />
      <span class="b-cpop-preview"></span>
    </div>
  `;

  host.appendChild(pop);
  activeColorPopover = pop;

  function positionPopover() {
    const rect = anchorBtn.getBoundingClientRect();
    const popRect = pop.getBoundingClientRect();
    const popW = popRect.width || 248;
    const popH = popRect.height || 326;
    const vw = document.documentElement.clientWidth || window.innerWidth;
    const vh = document.documentElement.clientHeight || window.innerHeight;

    let left = rect.left - popW - 14;
    if (left < 14) {
      left = Math.min(vw - popW - 14, Math.max(14, rect.right - popW));
    }
    // Center vertically near the swatch, strictly clamped [74px .. vh - popH - 16px]
    let top = rect.top - popH * 0.45;
    top = Math.max(74, Math.min(vh - popH - 16, top));
    top = Math.max(12, top);

    pop.style.left = `${Math.round(left)}px`;
    pop.style.top = `${Math.round(top)}px`;
  }

  const svCanvas = pop.querySelector(".b-cpop-sv");
  const svCtx = svCanvas.getContext("2d");
  const cursorEl = pop.querySelector(".b-cpop-cursor");
  const hueInp = pop.querySelector(".b-cpop-hue");
  const hexInp = pop.querySelector(".b-cpop-hex");
  const prevBox = pop.querySelector(".b-cpop-preview");
  const swatchWrap = pop.querySelector(".b-cpop-swatches");

  const PALETTE = [
    "#facc15", "#fde047", "#eab308", "#fef08a",
    "#3b82f6", "#60a5fa", "#2563eb", "#93c5fd",
    "#ffffff", "#e2e8f0", "#94a3b8", "#1e293b",
  ];
  PALETTE.forEach((sw) => {
    const b = document.createElement("button");
    b.type = "button";
    b.className = "b-cpop-sw";
    b.style.background = sw;
    b.title = sw;
    b.onclick = () => {
      curHex = sw;
      [h, s, v] = rgbToHsv(...hexToRgb(sw));
      hueInp.value = String(Math.round(h));
      drawSV();
      syncUI(true);
    };
    swatchWrap.appendChild(b);
  });

  function drawSV() {
    const w = svCanvas.width, ht = svCanvas.height;
    svCtx.clearRect(0, 0, w, ht);
    svCtx.fillStyle = hsvToHex(h, 1, 1);
    svCtx.fillRect(0, 0, w, ht);

    const gradW = svCtx.createLinearGradient(0, 0, w, 0);
    gradW.addColorStop(0, "rgba(255,255,255,1)");
    gradW.addColorStop(1, "rgba(255,255,255,0)");
    svCtx.fillStyle = gradW;
    svCtx.fillRect(0, 0, w, ht);

    const gradB = svCtx.createLinearGradient(0, 0, 0, ht);
    gradB.addColorStop(0, "rgba(0,0,0,0)");
    gradB.addColorStop(1, "rgba(0,0,0,1)");
    svCtx.fillStyle = gradB;
    svCtx.fillRect(0, 0, w, ht);
  }

  function syncUI(emit = true) {
    cursorEl.style.left = `${Math.round(s * svCanvas.width)}px`;
    cursorEl.style.top = `${Math.round((1 - v) * svCanvas.height)}px`;
    prevBox.style.background = curHex;
    if (document.activeElement !== hexInp) hexInp.value = curHex;
    if (emit) onChangeHex(curHex);
  }

  function pickSV(ev) {
    const r = svCanvas.getBoundingClientRect();
    s = Math.max(0, Math.min(1, (ev.clientX - r.left) / r.width));
    v = Math.max(0, Math.min(1, 1 - (ev.clientY - r.top) / r.height));
    curHex = hsvToHex(h, s, v);
    syncUI(true);
  }

  let draggingSV = false;
  svCanvas.addEventListener("pointerdown", (ev) => {
    draggingSV = true;
    svCanvas.setPointerCapture(ev.pointerId);
    pickSV(ev);
  });
  svCanvas.addEventListener("pointermove", (ev) => { if (draggingSV) pickSV(ev); });
  svCanvas.addEventListener("pointerup", () => { draggingSV = false; });

  hueInp.addEventListener("input", () => {
    h = Number(hueInp.value);
    curHex = hsvToHex(h, s, v);
    drawSV();
    syncUI(true);
  });

  hexInp.addEventListener("input", () => {
    const val = hexInp.value.trim();
    if (/^#[0-9a-fA-F]{6}$/.test(val)) {
      curHex = val.toLowerCase();
      [h, s, v] = rgbToHsv(...hexToRgb(curHex));
      hueInp.value = String(Math.round(h));
      drawSV();
      syncUI(true);
    }
  });

  pop.querySelector(".b-cpop-close").onclick = closeColorPopover;
  drawSV();
  syncUI(false);
  positionPopover();
  requestAnimationFrame(positionPopover);
}

document.addEventListener("pointerdown", () => closeColorPopover());
window.addEventListener("keydown", (e) => { if (e.key === "Escape") closeColorPopover(); });
window.addEventListener("scroll", () => closeColorPopover(), { passive: true });

// ── Lightweight In-Browser OpenUI Lang 1.0 Streaming Parser & Evaluator ──

function autoCloseOpenUI(src) {
  let inStr = false;
  let esc = false;
  const stack = [];
  for (let i = 0; i < src.length; i++) {
    const ch = src[i];
    if (inStr) {
      if (esc) esc = false;
      else if (ch === "\\") esc = true;
      else if (ch === '"') inStr = false;
      continue;
    }
    if (ch === '"') inStr = true;
    else if (ch === "(") stack.push(")");
    else if (ch === "[") stack.push("]");
    else if (ch === "{") stack.push("}");
    else if ((ch === ")" || ch === "]" || ch === "}") && stack.length && stack[stack.length - 1] === ch) {
      stack.pop();
    }
  }
  let out = src;
  if (inStr) {
    if (esc) out = out.slice(0, -1);
    out += '"';
  }
  while (stack.length) out += stack.pop();
  return { text: out, incomplete: inStr || stack.length > 0 };
}

function splitStatements(text) {
  const stmts = [];
  let depth = 0;
  let inStr = false;
  let esc = false;
  let start = 0;
  for (let i = 0; i <= text.length; i++) {
    const ch = i < text.length ? text[i] : "\n";
    if (inStr) {
      if (esc) esc = false;
      else if (ch === "\\") esc = true;
      else if (ch === '"') inStr = false;
      continue;
    }
    if (ch === '"') inStr = true;
    else if (ch === "(" || ch === "[" || ch === "{") depth++;
    else if (ch === ")" || ch === "]" || ch === "}") depth = Math.max(0, depth - 1);
    else if (ch === "\n" && depth === 0) {
      const line = text.slice(start, i).trim();
      start = i + 1;
      if (!line || line.startsWith("//") || line.startsWith("#")) continue;
      const eqIdx = line.indexOf("=");
      if (eqIdx > 0 && line[eqIdx + 1] !== "=") {
        const lhs = line.slice(0, eqIdx).trim();
        const rhs = line.slice(eqIdx + 1).trim();
        if (/^(\$?[A-Za-z_][A-Za-z0-9_]*)$/.test(lhs) && rhs) {
          stmts.push({ id: lhs, rhs, raw: `${lhs} = ${rhs}` });
        }
      }
    }
  }
  return stmts;
}

export function mergeOpenUIStatements(existing, patch) {
  const base = splitStatements(existing);
  const delta = splitStatements(patch);
  const map = new Map();
  const order = [];
  for (const s of base) {
    if (!map.has(s.id)) order.push(s.id);
    map.set(s.id, s.raw);
  }
  for (const s of delta) {
    if (s.rhs === "null") {
      map.delete(s.id);
      continue;
    }
    if (!map.has(s.id)) order.push(s.id);
    map.set(s.id, s.raw);
  }
  return order.filter((k) => map.has(k)).map((k) => map.get(k)).join("\n");
}

function splitTopArgs(argStr) {
  const args = [];
  let depth = 0;
  let inStr = false;
  let esc = false;
  let start = 0;
  for (let i = 0; i < argStr.length; i++) {
    const ch = argStr[i];
    if (inStr) {
      if (esc) esc = false;
      else if (ch === "\\") esc = true;
      else if (ch === '"') inStr = false;
      continue;
    }
    if (ch === '"') inStr = true;
    else if (ch === "(" || ch === "[" || ch === "{") depth++;
    else if (ch === ")" || ch === "]" || ch === "}") depth = Math.max(0, depth - 1);
    else if (ch === "," && depth === 0) {
      const piece = argStr.slice(start, i).trim();
      if (piece) args.push(piece);
      start = i + 1;
    }
  }
  const tail = argStr.slice(start).trim();
  if (tail) args.push(tail);
  return args;
}

function evalExpr(expr, env, store, depth = 0) {
  if (depth > 16 || !expr) return null;
  const s = expr.trim();
  if (!s) return null;

  let d = 0, inS = false, esc = false, qIdx = -1, cIdx = -1;
  for (let i = 0; i < s.length; i++) {
    const ch = s[i];
    if (inS) {
      if (esc) esc = false;
      else if (ch === "\\") esc = true;
      else if (ch === '"') inS = false;
      continue;
    }
    if (ch === '"') inS = true;
    else if (ch === "(" || ch === "[" || ch === "{") d++;
    else if (ch === ")" || ch === "]" || ch === "}") d--;
    else if (d === 0 && ch === "?" && qIdx === -1) qIdx = i;
    else if (d === 0 && ch === ":" && qIdx !== -1 && cIdx === -1) {
      cIdx = i;
      break;
    }
  }
  if (qIdx !== -1 && cIdx !== -1) {
    const cond = evalExpr(s.slice(0, qIdx), env, store, depth + 1);
    return cond
      ? evalExpr(s.slice(qIdx + 1, cIdx), env, store, depth + 1)
      : evalExpr(s.slice(cIdx + 1), env, store, depth + 1);
  }

  if (s.startsWith("(") && s.endsWith(")")) {
    let ok = true, pd = 0, ps = false;
    for (let i = 0; i < s.length - 1; i++) {
      if (s[i] === '"') ps = !ps;
      else if (!ps && s[i] === "(") pd++;
      else if (!ps && s[i] === ")") {
        pd--;
        if (pd === 0) { ok = false; break; }
      }
    }
    if (ok) return evalExpr(s.slice(1, -1), env, store, depth + 1);
  }

  if (s === "true") return true;
  if (s === "false") return false;
  if (s === "null") return null;
  if (/^-?\d+(\.\d+)?$/.test(s)) return Number(s);
  if (s.startsWith('"') && s.endsWith('"') && s.length >= 2) {
    try { return JSON.parse(s); } catch { return s.slice(1, -1); }
  }

  if (s.startsWith("[") && s.endsWith("]")) {
    return splitTopArgs(s.slice(1, -1)).map((a) => evalExpr(a, env, store, depth + 1));
  }

  for (const op of [">=", "<=", "==", "!=", ">", "<", "-", "+", "*"]) {
    let bd = 0, bs = false;
    for (let i = s.length - op.length; i > 0; i--) {
      const ch = s[i];
      if (ch === '"') bs = !bs;
      else if (!bs && (ch === ")" || ch === "]" || ch === "}")) bd++;
      else if (!bs && (ch === "(" || ch === "[" || ch === "{")) bd--;
      else if (!bs && bd === 0 && s.slice(i, i + op.length) === op) {
        const left = evalExpr(s.slice(0, i), env, store, depth + 1);
        const right = evalExpr(s.slice(i + op.length), env, store, depth + 1);
        if (op === ">") return Number(left) > Number(right);
        if (op === "<") return Number(left) < Number(right);
        if (op === ">=") return Number(left) >= Number(right);
        if (op === "<=") return Number(left) <= Number(right);
        if (op === "==") return left == right;
        if (op === "!=") return left != right;
        if (op === "+") return typeof left === "string" || typeof right === "string" ? `${left ?? ""}${right ?? ""}` : Number(left) + Number(right);
        if (op === "-") return Number(left) - Number(right);
        if (op === "*") return Number(left) * Number(right);
      }
    }
  }

  const fnMatch = s.match(/^@([A-Za-z_][A-Za-z0-9_]*)\(([\s\S]*)\)$/);
  if (fnMatch) {
    const fnName = fnMatch[1];
    const args = splitTopArgs(fnMatch[2]).map((a) => evalExpr(a, env, store, depth + 1));
    if (fnName === "Round") return Math.round(Number(args[0] || 0));
    if (fnName === "Clamp") return Math.max(Number(args[1] ?? 0), Math.min(Number(args[2] ?? 1), Number(args[0] ?? 0)));
    return args[0] ?? null;
  }

  const compMatch = s.match(/^([A-Z][A-Za-z0-9_]*)\(([\s\S]*)\)$/);
  if (compMatch) {
    const typeName = compMatch[1];
    const rawArgs = splitTopArgs(compMatch[2]);
    const evalArgs = rawArgs.map((ra) => {
      const rt = ra.trim();
      if (/^\$[A-Za-z_][A-Za-z0-9_]*$/.test(rt)) {
        return { $binding: rt, value: store[rt] };
      }
      return evalExpr(rt, env, store, depth + 1);
    });
    return { type: "element", typeName, args: evalArgs };
  }

  if (s.startsWith("$")) {
    return Object.prototype.hasOwnProperty.call(store, s) ? store[s] : null;
  }

  if (Object.prototype.hasOwnProperty.call(env, s)) {
    return evalExpr(env[s], env, store, depth + 1);
  }

  return s;
}

function parseOpenUIProgram(rawText, store, seedDefaults = false) {
  const { text, incomplete } = autoCloseOpenUI(rawText);
  const stmts = splitStatements(text);
  const env = {};
  for (const st of stmts) {
    if (st.id.startsWith("$")) {
      const val = evalExpr(st.rhs, env, store);
      if (seedDefaults || !Object.prototype.hasOwnProperty.call(store, st.id)) {
        store[st.id] = val;
      }
    } else {
      env[st.id] = st.rhs;
    }
  }
  const rootExpr = env.root || (stmts.find((x) => !x.id.startsWith("$")) || {}).rhs || null;
  const root = rootExpr ? evalExpr(rootExpr, env, store) : null;
  return { root, statementCount: stmts.length, incomplete };
}

// ── Initialize 60 FPS Three.js Studio + Native Blender N-Panel DOM ──

export function initBlenderOpenUIStudio() {
  const canvasWrap = document.getElementById("webgl-viewport");
  const panelRoot = document.getElementById("blender-npanel-body");
  const codeView = document.getElementById("oui-live-editor");
  const statusEl = document.getElementById("sim-stream-status");
  const fpsEl = document.getElementById("sim-fps-readout");
  const polyEl = document.getElementById("sim-poly-readout");

  if (!canvasWrap || !panelRoot || !codeView) return;

  const store = {};
  let currentSource = "";
  let streamTimer = null;
  let isStreaming = false;
  const localTabs = {};

  const scene = new THREE.Scene();
  scene.background = new THREE.Color(0x141821);
  scene.fog = new THREE.FogExp2(0x141821, 0.045);

  const camera = new THREE.PerspectiveCamera(42, canvasWrap.clientWidth / Math.max(1, canvasWrap.clientHeight), 0.1, 100);
  camera.position.set(0, 0.75, 4.15);
  camera.lookAt(0, 0.0, 0);

  const renderer = new THREE.WebGLRenderer({ antialias: true, powerPreference: "high-performance" });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
  renderer.setSize(canvasWrap.clientWidth, canvasWrap.clientHeight);
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.15;
  canvasWrap.appendChild(renderer.domElement);

  // Clean Yellow / Blue / White Viewport Grid
  const grid = new THREE.GridHelper(16, 24, 0x2f4368, 0x1e2533);
  grid.position.y = -1.25;
  scene.add(grid);

  const xAxisGeo = new THREE.BufferGeometry().setFromPoints([new THREE.Vector3(-8, -1.248, 0), new THREE.Vector3(8, -1.248, 0)]);
  const zAxisGeo = new THREE.BufferGeometry().setFromPoints([new THREE.Vector3(0, -1.248, -8), new THREE.Vector3(0, -1.248, 8)]);
  scene.add(new THREE.Line(xAxisGeo, new THREE.LineBasicMaterial({ color: 0x3b82f6 })));
  scene.add(new THREE.Line(zAxisGeo, new THREE.LineBasicMaterial({ color: 0xeab308 })));

  const floorGeo = new THREE.CircleGeometry(7, 64);
  const floorMat = new THREE.MeshStandardMaterial({ color: 0x12161f, roughness: 0.4, metalness: 0.3 });
  const floor = new THREE.Mesh(floorGeo, floorMat);
  floor.rotation.x = -Math.PI / 2;
  floor.position.y = -1.26;
  scene.add(floor);

  // Studio 3-Point Lights (Pure White Key + Royal Blue Rim + Soft Gold Fill)
  const ambient = new THREE.AmbientLight(0x64748b, 1.15);
  scene.add(ambient);

  const keyLight = new THREE.PointLight(0xffffff, 34, 24, 1.4);
  keyLight.position.set(3.6, 3.5, 3.6);
  scene.add(keyLight);

  const rimLight = new THREE.PointLight(0x3b82f6, 34, 24, 1.4);
  rimLight.position.set(-3.5, 2.5, -2.8);
  scene.add(rimLight);

  const fillLight = new THREE.DirectionalLight(0xfef9c3, 1.25);
  fillLight.position.set(-1.5, 4, 5);
  scene.add(fillLight);

  const geos = {
    torusknot: new THREE.TorusKnotGeometry(0.82, 0.27, 160, 28),
    torus: new THREE.TorusGeometry(0.95, 0.34, 36, 96),
    crystal: new THREE.IcosahedronGeometry(1.02, 1),
    sphere: new THREE.SphereGeometry(1.0, 48, 36),
  };

  const heroMat = new THREE.MeshPhysicalMaterial({
    color: 0xfacc15,
    metalness: 0.84,
    roughness: 0.18,
    clearcoat: 0.55,
    clearcoatRoughness: 0.12,
    emissive: 0x3b82f6,
    emissiveIntensity: 0.08,
  });

  const heroGroup = new THREE.Group();
  scene.add(heroGroup);

  let builtSignature = "";

  function syncSceneFromStore() {
    const kind = String(store.$primitive_kind || "torusknot").toLowerCase();
    const arrCount = Math.max(1, Math.min(5, Math.round(Number(store.$array_count ?? 1))));
    const sig = `${kind}:${arrCount}`;

    if (sig !== builtSignature) {
      builtSignature = sig;
      while (heroGroup.children.length) heroGroup.remove(heroGroup.children[0]);
      const baseGeo = geos[kind] || geos.torusknot;
      const spacing = 1.65;
      const offset = ((arrCount - 1) * spacing) / 2;
      for (let i = 0; i < arrCount; i++) {
        const m = new THREE.Mesh(baseGeo, heroMat);
        m.position.x = i * spacing - offset;
        heroGroup.add(m);
      }
      if (polyEl) {
        const tri = Math.round((baseGeo.index ? baseGeo.index.count / 3 : baseGeo.attributes.position.count / 3) * arrCount);
        polyEl.textContent = `${tri.toLocaleString()} tris`;
      }
    }

    try { heroMat.color.set(store.$base_color || "#facc15"); } catch {}
    try { heroMat.emissive.set(store.$emission_color || "#3b82f6"); } catch {}
    heroMat.metalness = Math.max(0, Math.min(1, Number(store.$metallic ?? 0.84)));
    heroMat.roughness = Math.max(0.02, Math.min(1, Number(store.$roughness ?? 0.18)));
    heroMat.clearcoat = Math.max(0, Math.min(1, Number(store.$coat ?? 0.55)));
    heroMat.emissiveIntensity = Math.max(0, Number(store.$emission_strength ?? 0.35)) * 0.22;
    heroMat.wireframe = Boolean(store.$wireframe);

    const sc = Math.max(0.25, Math.min(2.2, Number(store.$scale ?? 1.0))) * (arrCount > 1 ? 0.72 : 1.0);
    const twistRad = ((Number(store.$twist ?? 0) * Math.PI) / 180) * 0.35;
    heroGroup.children.forEach((mesh, idx) => {
      mesh.scale.setScalar(sc);
      mesh.rotation.z = twistRad * (idx + 1);
      mesh.rotation.x = twistRad * 0.5;
    });

    const mood = String(store.$lighting_preset || "blender_studio");
    const moods = {
      blender_studio: [0xffffff, 0x3b82f6, 0x141821],
      clean_studio: [0xffffff, 0x93c5fd, 0x1a202c],
      cobalt_stage: [0x60a5fa, 0xfacc15, 0x101624],
      solar_key: [0xfef08a, 0x3b82f6, 0x151820],
    };
    const pal = moods[mood] || moods.blender_studio;
    keyLight.color.setHex(pal[0]);
    rimLight.color.setHex(pal[1]);
    scene.background.setHex(pal[2]);
    keyLight.intensity = Math.max(0, Number(store.$sun_energy ?? 6.4)) * 5.2;
    rimLight.intensity = Math.max(0, Number(store.$rim_energy ?? 7.5)) * 4.8;
  }

  let isDragging = false;
  let prevX = 0, prevY = 0;
  let yaw = 0.35, pitch = 0.18;
  let autoSpin = true;

  renderer.domElement.addEventListener("pointerdown", (e) => {
    closeColorPopover();
    isDragging = true;
    prevX = e.clientX;
    prevY = e.clientY;
    renderer.domElement.setPointerCapture(e.pointerId);
  });
  renderer.domElement.addEventListener("pointermove", (e) => {
    if (!isDragging) return;
    yaw += (e.clientX - prevX) * 0.008;
    pitch = Math.max(-0.8, Math.min(0.9, pitch + (e.clientY - prevY) * 0.006));
    prevX = e.clientX;
    prevY = e.clientY;
  });
  renderer.domElement.addEventListener("pointerup", () => { isDragging = false; });

  function syncViewportSize() {
    const w = canvasWrap.clientWidth;
    const h = canvasWrap.clientHeight;
    if (w > 0 && h > 0) {
      camera.aspect = w / h;
      camera.updateProjectionMatrix();
      camera.lookAt(0, 0.0, 0);
      renderer.setSize(w, h);
    }
  }
  window.addEventListener("resize", syncViewportSize);
  if (typeof ResizeObserver !== "undefined") {
    new ResizeObserver(syncViewportSize).observe(canvasWrap);
  }

  function unwrapVal(arg, fallback = null) {
    if (arg && typeof arg === "object" && "$binding" in arg) {
      const k = arg.$binding;
      return store[k] !== undefined ? store[k] : fallback;
    }
    return arg !== undefined && arg !== null ? arg : fallback;
  }

  function renderNode(node) {
    if (!node || typeof node !== "object" || node.type !== "element") return null;
    const a = node.args || [];
    const t = node.typeName;

    if (t === "Stack") {
      const div = document.createElement("div");
      const dir = unwrapVal(a[1], "column");
      div.className = dir === "row" ? "b-stack-row" : "b-stack-col";
      const kids = Array.isArray(a[0]) ? a[0] : [];
      kids.forEach((k) => { const el = renderNode(k); if (el) div.appendChild(el); });
      return div;
    }

    if (t === "Header") {
      const wrap = document.createElement("div");
      wrap.className = "b-header";
      const h = document.createElement("div");
      h.className = "b-header-title";
      h.textContent = `✦ ${unwrapVal(a[0], "")}`;
      wrap.appendChild(h);
      if (a[1]) {
        const sub = document.createElement("div");
        sub.className = "b-header-sub";
        sub.textContent = String(unwrapVal(a[1], ""));
        wrap.appendChild(sub);
      }
      return wrap;
    }

    if (t === "Badge") {
      const span = document.createElement("span");
      const tone = String(unwrapVal(a[1], "info"));
      span.className = `b-badge b-badge-${tone}`;
      span.textContent = String(unwrapVal(a[0], ""));
      return span;
    }

    if (t === "Metric") {
      const box = document.createElement("div");
      box.className = "b-metric";
      const lbl = document.createElement("div");
      lbl.className = "b-metric-lbl";
      lbl.textContent = String(unwrapVal(a[0], ""));
      const val = document.createElement("div");
      val.className = "b-metric-val";
      const unit = unwrapVal(a[2], "");
      val.textContent = `${unwrapVal(a[1], 0)}${unit ? " " + unit : ""}`;
      box.append(lbl, val);
      return box;
    }

    if (t === "Card") {
      const card = document.createElement("div");
      card.className = "b-card";
      const title = document.createElement("div");
      title.className = "b-card-title";
      title.textContent = `▾ ${unwrapVal(a[0], "Panel")}`;
      card.appendChild(title);
      const body = document.createElement("div");
      body.className = "b-stack-col";
      (Array.isArray(a[1]) ? a[1] : []).forEach((k) => {
        const el = renderNode(k);
        if (el) body.appendChild(el);
      });
      card.appendChild(body);
      return card;
    }

    if (t === "Tabs") {
      const wrap = document.createElement("div");
      wrap.className = "b-tabs-wrap";
      const groupName = String(unwrapVal(a[0], "tabs"));
      const items = (Array.isArray(a[1]) ? a[1] : []).filter((x) => x && x.typeName === "TabItem");
      if (!items.length) return wrap;
      const bindKey = a[2] && a[2].$binding ? a[2].$binding : null;
      const firstId = String(unwrapVal(items[0].args[0], "0"));
      const activeId = String(bindKey ? (store[bindKey] || firstId) : (localTabs[groupName] || firstId));

      const bar = document.createElement("div");
      bar.className = "b-tab-bar";
      let activeItem = items[0];
      items.forEach((it) => {
        const tid = String(unwrapVal(it.args[0], ""));
        const tlbl = String(unwrapVal(it.args[1], tid));
        if (tid === activeId) activeItem = it;
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = "b-tab-btn" + (tid === activeId ? " active" : "");
        btn.textContent = tlbl;
        const activateTab = () => {
          closeColorPopover();
          finishStreamInPlaceIfActive();
          if (bindKey) store[bindKey] = tid;
          else localTabs[groupName] = tid;
          rerenderAll(false);
        };
        btn.addEventListener("pointerdown", (e) => {
          if (e.button !== 0 && e.pointerType === "mouse") return;
          e.preventDefault();
          e.stopPropagation();
          activateTab();
        });
        btn.addEventListener("click", (e) => { if (e.detail === 0) activateTab(); });
        bar.appendChild(btn);
      });
      wrap.appendChild(bar);
      const pane = document.createElement("div");
      pane.className = "b-stack-col";
      (Array.isArray(activeItem.args[2]) ? activeItem.args[2] : []).forEach((k) => {
        const el = renderNode(k);
        if (el) pane.appendChild(el);
      });
      wrap.appendChild(pane);
      return wrap;
    }

    if (t === "Slider") {
      const label = String(unwrapVal(a[0], "Value"));
      const bkey = a[1] && a[1].$binding ? a[1].$binding : null;
      const min = Number(unwrapVal(a[2], 0));
      const max = Number(unwrapVal(a[3], 1));
      const step = Number(unwrapVal(a[4], 0.01));
      let cur = Number(unwrapVal(a[1], min));
      const pct = Math.max(0, Math.min(100, ((cur - min) / Math.max(1e-6, max - min)) * 100));

      const row = document.createElement("div");
      row.className = "b-slider";
      row.setAttribute("role", "slider");
      row.setAttribute("aria-valuemin", String(min));
      row.setAttribute("aria-valuemax", String(max));
      row.setAttribute("aria-valuenow", String(cur));
      row.style.setProperty("--fill", `${pct}%`);

      const txt = document.createElement("span");
      txt.className = "b-slider-lbl";
      txt.textContent = label;

      const valSpan = document.createElement("span");
      valSpan.className = "b-slider-val";
      valSpan.textContent = step >= 1 ? String(Math.round(cur)) : cur.toFixed(2);

      function applyFromClientX(clientX) {
        const rect = row.getBoundingClientRect();
        const ratio = Math.max(0, Math.min(1, (clientX - rect.left) / Math.max(1, rect.width)));
        let raw = min + ratio * (max - min);
        if (step > 0) {
          raw = min + Math.round((raw - min) / step) * step;
        }
        const nv = Math.max(min, Math.min(max, Number(raw.toFixed(4))));
        cur = nv;
        if (bkey) store[bkey] = step >= 1 ? Math.round(nv) : nv;
        const p2 = Math.max(0, Math.min(100, ((nv - min) / Math.max(1e-6, max - min)) * 100));
        row.style.setProperty("--fill", `${p2}%`);
        row.setAttribute("aria-valuenow", String(nv));
        valSpan.textContent = step >= 1 ? String(Math.round(nv)) : nv.toFixed(2);
        syncSceneFromStore();
        rerenderKPIsOnly();
      }

      let draggingSlider = false;
      row.addEventListener("pointerdown", (ev) => {
        if (ev.button !== 0 && ev.pointerType === "mouse") return;
        ev.preventDefault();
        ev.stopPropagation();
        closeColorPopover();
        finishStreamInPlaceIfActive();
        draggingSlider = true;
        row.classList.add("dragging");
        row.setPointerCapture(ev.pointerId);
        applyFromClientX(ev.clientX);
      });
      row.addEventListener("pointermove", (ev) => {
        if (!draggingSlider) return;
        applyFromClientX(ev.clientX);
      });
      const endDrag = () => {
        if (!draggingSlider) return;
        draggingSlider = false;
        row.classList.remove("dragging");
      };
      row.addEventListener("pointerup", endDrag);
      row.addEventListener("pointercancel", endDrag);

      row.append(txt, valSpan);
      return row;
    }

    if (t === "ColorPicker") {
      const row = document.createElement("div");
      row.className = "b-color-row";
      const labelStr = String(unwrapVal(a[0], "Color"));
      const lbl = document.createElement("span");
      lbl.textContent = labelStr;
      const bkey = a[1] && a[1].$binding ? a[1].$binding : null;
      const cur = String(unwrapVal(a[1], "#facc15"));
      const cleanHex = /^#[0-9a-fA-F]{6}$/.test(cur) ? cur : "#facc15";

      const swatchBtn = document.createElement("button");
      swatchBtn.type = "button";
      swatchBtn.className = "b-color-swatch-btn";
      swatchBtn.style.background = cleanHex;
      swatchBtn.title = `${labelStr}: ${cleanHex}`;
      swatchBtn.addEventListener("pointerdown", (e) => e.stopPropagation());
      swatchBtn.addEventListener("click", (e) => {
        e.stopPropagation();
        const latestHex = bkey && /^#[0-9a-fA-F]{6}$/.test(String(store[bkey] || "")) ? String(store[bkey]) : cleanHex;
        openBlenderColorPopover(swatchBtn, labelStr, latestHex, (newHex) => {
          swatchBtn.style.background = newHex;
          swatchBtn.title = `${labelStr}: ${newHex}`;
          if (bkey) store[bkey] = newHex;
          syncSceneFromStore();
        });
      });

      row.append(lbl, swatchBtn);
      return row;
    }

    if (t === "Toggle") {
      const bkey = a[1] && a[1].$binding ? a[1].$binding : null;
      const cur = Boolean(unwrapVal(a[1], false));
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "b-toggle" + (cur ? " active" : "");
      btn.textContent = `${cur ? "☑" : "☐"} ${unwrapVal(a[0], "Toggle")}`;
      const activateToggle = () => {
        closeColorPopover();
        finishStreamInPlaceIfActive();
        if (bkey) store[bkey] = !cur;
        rerenderAll(false);
      };
      btn.addEventListener("pointerdown", (e) => {
        if (e.button !== 0 && e.pointerType === "mouse") return;
        e.preventDefault();
        e.stopPropagation();
        activateToggle();
      });
      btn.addEventListener("click", (e) => { if (e.detail === 0) activateToggle(); });
      return btn;
    }

    if (t === "Select") {
      const wrap = document.createElement("div");
      wrap.className = "b-select-wrap";
      const lbl = document.createElement("div");
      lbl.className = "b-select-lbl";
      lbl.textContent = String(unwrapVal(a[0], ""));
      const bar = document.createElement("div");
      bar.className = "b-tab-bar";
      const items = (Array.isArray(a[1]) ? a[1] : []).filter((x) => x && x.typeName === "SelectItem");
      const bkey = a[2] && a[2].$binding ? a[2].$binding : null;
      const cur = String(unwrapVal(a[2], ""));
      items.forEach((it) => {
        const ov = String(unwrapVal(it.args[0], ""));
        const ol = String(unwrapVal(it.args[1], ov));
        const b = document.createElement("button");
        b.type = "button";
        b.className = "b-tab-btn" + (ov === cur ? " active" : "");
        b.textContent = ol;
        const activateOpt = () => {
          closeColorPopover();
          finishStreamInPlaceIfActive();
          if (bkey) store[bkey] = ov;
          rerenderAll(false);
        };
        b.addEventListener("pointerdown", (e) => {
          if (e.button !== 0 && e.pointerType === "mouse") return;
          e.preventDefault();
          e.stopPropagation();
          activateOpt();
        });
        b.addEventListener("click", (e) => { if (e.detail === 0) activateOpt(); });
        bar.appendChild(b);
      });
      wrap.append(lbl, bar);
      return wrap;
    }

    if (t === "Progress") {
      const label = String(unwrapVal(a[0], "Progress"));
      const val = Number(unwrapVal(a[1], 0));
      const max = Math.max(1, Number(unwrapVal(a[2], 100)));
      const pct = Math.max(0, Math.min(100, Math.round((val / max) * 100)));
      const bar = document.createElement("div");
      bar.className = "b-progress";
      bar.style.setProperty("--fill", `${pct}%`);
      bar.innerHTML = `<span>${label}</span><span>${pct}%</span>`;
      return bar;
    }

    if (t === "Table") {
      const cols = (Array.isArray(a[0]) ? a[0] : []).filter((x) => x && x.typeName === "Col");
      if (!cols.length) return null;
      const tbl = document.createElement("table");
      tbl.className = "b-table";
      const thead = document.createElement("thead");
      const hr = document.createElement("tr");
      cols.forEach((c) => {
        const th = document.createElement("th");
        th.textContent = String(unwrapVal(c.args[0], ""));
        hr.appendChild(th);
      });
      thead.appendChild(hr);
      tbl.appendChild(thead);
      const tbody = document.createElement("tbody");
      const rowsLen = Math.max(...cols.map((c) => (Array.isArray(c.args[1]) ? c.args[1].length : 0)));
      for (let r = 0; r < rowsLen; r++) {
        const tr = document.createElement("tr");
        cols.forEach((c) => {
          const td = document.createElement("td");
          const arr = Array.isArray(c.args[1]) ? c.args[1] : [];
          td.textContent = arr[r] !== undefined ? String(arr[r]) : "";
          tr.appendChild(td);
        });
        tbody.appendChild(tr);
      }
      tbl.appendChild(tbody);
      return tbl;
    }

    if (t === "Button") {
      const btn = document.createElement("button");
      btn.type = "button";
      const act = String(unwrapVal(a[1], ""));
      const variant = String(unwrapVal(a[2], "secondary"));
      btn.className = `b-btn b-btn-${variant}`;
      btn.textContent = String(unwrapVal(a[0], "Run"));
      const activateBtn = () => {
        finishStreamInPlaceIfActive();
        runNamedAction(act);
      };
      btn.addEventListener("pointerdown", (e) => {
        if (e.button !== 0 && e.pointerType === "mouse") return;
        e.preventDefault();
        e.stopPropagation();
        activateBtn();
      });
      btn.addEventListener("click", (e) => { if (e.detail === 0) activateBtn(); });
      return btn;
    }

    return null;
  }

  function runNamedAction(act) {
    closeColorPopover();
    if (act === "preset_white") {
      Object.assign(store, {
        $lighting_preset: "clean_studio",
        $base_color: "#ffffff",
        $metallic: 0.25,
        $roughness: 0.16,
        $emission_color: "#3b82f6",
        $emission_strength: 0.20,
      });
      rerenderAll(false);
    } else if (act === "preset_gold") {
      Object.assign(store, {
        $lighting_preset: "blender_studio",
        $base_color: "#facc15",
        $metallic: 0.86,
        $roughness: 0.18,
        $emission_color: "#3b82f6",
        $emission_strength: 0.35,
      });
      rerenderAll(false);
    } else if (act === "reset_mods") {
      Object.assign(store, { $twist: 0, $array_count: 1, $wireframe: false, $scale: 1.0 });
      rerenderAll(false);
    } else if (act === "patch_crystal") {
      streamPatch(PATCH_CRYSTAL);
    }
  }

  let pendingFullProgram = "";

  function finishStreamInPlaceIfActive() {
    if (!isStreaming) return;
    if (streamTimer) {
      clearInterval(streamTimer);
      streamTimer = null;
    }
    isStreaming = false;
    if (pendingFullProgram) {
      currentSource = pendingFullProgram;
      codeView.value = currentSource;
      parseOpenUIProgram(currentSource, store, false);
    }
    if (statusEl) {
      const stCnt = splitStatements(currentSource).length;
      statusEl.textContent = `✓ Rendered (${stCnt} statements · Live $state Sync)`;
      statusEl.dataset.streaming = "0";
    }
  }

  function rerenderKPIsOnly() {
    panelRoot.querySelectorAll(".b-metric").forEach((m) => {
      const lbl = m.querySelector(".b-metric-lbl")?.textContent || "";
      const valEl = m.querySelector(".b-metric-val");
      if (!valEl) return;
      if (lbl === "Metallic") valEl.textContent = `${Math.round(Number(store.$metallic ?? 0) * 100)} %`;
      else if (lbl === "Roughness") valEl.textContent = `${Math.round(Number(store.$roughness ?? 0) * 100)} %`;
      else if (lbl === "Clones" || lbl === "Array Count") valEl.textContent = `${Math.round(Number(store.$array_count ?? 1))} ${lbl === "Clones" ? "x" : "units"}`;
      else if (lbl === "Twist") valEl.textContent = `${Math.round(Number(store.$twist ?? 0))} deg`;
    });
    panelRoot.querySelectorAll(".b-badge-info").forEach((b) => {
      if (b.textContent === "Principled Metallic" || b.textContent === "Porcelain Dielectric") {
        b.textContent = Number(store.$metallic ?? 0.84) > 0.5 ? "Principled Metallic" : "Porcelain Dielectric";
      }
    });
    panelRoot.querySelectorAll(".b-progress").forEach((p) => {
      const pct = Math.max(0, Math.min(100, Math.round((1.0 - Number(store.$roughness ?? 0.18)) * 100)));
      p.style.setProperty("--fill", `${pct}%`);
      const spans = p.querySelectorAll("span");
      if (spans[1]) spans[1].textContent = `${pct}%`;
    });
  }

  function rerenderAll(seedDefaults = false) {
    const parsed = parseOpenUIProgram(currentSource, store, seedDefaults);
    syncSceneFromStore();
    panelRoot.innerHTML = "";
    if (parsed.root) {
      const dom = renderNode(parsed.root);
      if (dom) panelRoot.appendChild(dom);
    }
    if (statusEl) {
      statusEl.textContent = isStreaming
        ? `● Streaming OpenUI Lang... (${currentSource.length} chars · ${parsed.statementCount} stmts)`
        : `✓ Rendered (${parsed.statementCount} statements · Live $state Sync)`;
      statusEl.dataset.streaming = isStreaming ? "1" : "0";
    }
  }

  function startStream(programText, resetStore = true) {
    closeColorPopover();
    if (streamTimer) clearInterval(streamTimer);
    if (resetStore) {
      for (const k of Object.keys(store)) delete store[k];
    }
    pendingFullProgram = programText;
    isStreaming = true;
    let idx = 0;
    const step = 64;
    streamTimer = setInterval(() => {
      idx = Math.min(programText.length, idx + step);
      currentSource = programText.slice(0, idx);
      codeView.value = currentSource;
      if (document.activeElement !== codeView) {
        codeView.scrollTop = codeView.scrollHeight;
      }
      if (idx >= programText.length) {
        clearInterval(streamTimer);
        streamTimer = null;
        isStreaming = false;
      }
      rerenderAll(true);
    }, 22);
  }

  function streamPatch(patchText) {
    closeColorPopover();
    if (streamTimer) clearInterval(streamTimer);
    const baseSource = currentSource;
    pendingFullProgram = mergeOpenUIStatements(baseSource, patchText);
    isStreaming = true;
    let idx = 0;
    const step = 28;
    streamTimer = setInterval(() => {
      idx = Math.min(patchText.length, idx + step);
      const partialPatch = patchText.slice(0, idx);
      currentSource = mergeOpenUIStatements(baseSource, partialPatch);
      codeView.value = currentSource;
      if (idx >= patchText.length) {
        clearInterval(streamTimer);
        streamTimer = null;
        isStreaming = false;
      }
      rerenderAll(true);
    }, 28);
  }

  document.querySelectorAll("[data-stream-preset]").forEach((btn) => {
    const triggerPreset = () => {
      const key = btn.getAttribute("data-stream-preset");
      if (key === "patch_crystal") streamPatch(PATCH_CRYSTAL);
      else if (PRESETS[key]) startStream(PRESETS[key], true);
    };
    btn.addEventListener("pointerdown", (e) => {
      if (e.button !== 0 && e.pointerType === "mouse") return;
      e.preventDefault();
      triggerPreset();
    });
    btn.addEventListener("click", (e) => { if (e.detail === 0) triggerPreset(); });
  });

  const spinBtn = document.getElementById("sim-toggle-spin");
  if (spinBtn) {
    const triggerSpin = () => {
      autoSpin = !autoSpin;
      spinBtn.classList.toggle("active", autoSpin);
    };
    spinBtn.addEventListener("pointerdown", (e) => {
      if (e.button !== 0 && e.pointerType === "mouse") return;
      e.preventDefault();
      triggerSpin();
    });
    spinBtn.addEventListener("click", (e) => { if (e.detail === 0) triggerSpin(); });
  }

  codeView.addEventListener("input", () => {
    if (streamTimer) {
      clearInterval(streamTimer);
      streamTimer = null;
      isStreaming = false;
    }
    currentSource = codeView.value;
    rerenderAll(true);
  });

  const nPanelScroll = document.querySelector(".blender-npanel-scroll");
  if (nPanelScroll) {
    nPanelScroll.addEventListener("scroll", () => closeColorPopover(), { passive: true });
  }

  startStream(PRESETS.cyberpunk_studio, true);

  let frames = 0;
  let lastFpsTime = performance.now();
  function animate(now) {
    requestAnimationFrame(animate);
    frames++;
    if (now - lastFpsTime >= 600) {
      const fps = Math.min(120, Math.round((frames * 1000) / (now - lastFpsTime)));
      if (fpsEl) fpsEl.textContent = `${fps} FPS`;
      frames = 0;
      lastFpsTime = now;
    }
    if (!isDragging && autoSpin) {
      yaw += 0.0085;
    }
    heroGroup.rotation.y = yaw;
    heroGroup.rotation.x = pitch;
    renderer.render(scene, camera);
  }
  requestAnimationFrame(animate);
}
