// Interactive 60 FPS WebGL + OpenUI Lang 1.0 Streaming Simulator for openui-blender
import * as THREE from "https://cdn.jsdelivr.net/npm/three@0.160.0/build/three.module.js";

const PRESETS = {
  cyberpunk_studio: `$primitive_kind = "torusknot"
$lighting_preset = "blender_studio"
$base_color = "#e87d0d"
$metallic = 0.82
$roughness = 0.20
$coat = 0.50
$emission_color = "#4772b3"
$emission_strength = 0.25
$scale = 1.05
$twist = 0
$array_count = 1
$wireframe = false
$sun_energy = 6.2
$rim_energy = 7.0
$active_tab = "shader"

stats = Query("scene_inspector", {})

root = Stack([heroHdr, badgeRow, kpiRow, mainTabs, actionCard])
heroHdr = Header("Blender LookDev Studio", "OpenUI Lang 1.0 -> Native Blender bpy")
badgeRow = Stack([
  Badge("OpenUI 1.0 Live", "success"),
  Badge($metallic > 0.5 ? "Principled Metallic" : "Dielectric PBR", "info")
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
      SelectItem("blender_studio", "Studio"),
      SelectItem("warm_product", "Amber"),
      SelectItem("dramatic_rim", "Rim"),
      SelectItem("clean_studio", "Clay")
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
    Button("Titanium Clay", "preset_clay", "primary"),
    Button("Blender Amber", "preset_amber", "secondary")
  ], "row"),
  Button("AI Patch: Array Modifier x3", "patch_crystal", "secondary")
])`,

  architectural_array: `$primitive_kind = "crystal"
$lighting_preset = "clean_studio"
$base_color = "#cfd6df"
$metallic = 0.65
$roughness = 0.24
$coat = 0.40
$emission_color = "#4772b3"
$emission_strength = 0.2
$scale = 0.82
$twist = 65
$array_count = 3
$wireframe = true
$sun_energy = 6.2
$rim_energy = 7.4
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
    Button("Blender Amber", "preset_amber", "primary")
  ], "row")
])`,
};

const PATCH_CRYSTAL = `$primitive_kind = "crystal"
$array_count = 3
$twist = 54
$base_color = "#5680c2"
$emission_color = "#ea7600"
$emission_strength = 0.65
$scale = 0.78
heroHdr = Header("Procedural Array Rig (Patched)", "Incremental mergeStatements() Live Edit")`;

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

  // Ternary a ? b : c at depth 0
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

  // Outer parens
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

  // Comparisons & simple binary math (+, -, *)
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

  // @Builtins
  const fnMatch = s.match(/^@([A-Za-z_][A-Za-z0-9_]*)\(([\s\S]*)\)$/);
  if (fnMatch) {
    const fnName = fnMatch[1];
    const args = splitTopArgs(fnMatch[2]).map((a) => evalExpr(a, env, store, depth + 1));
    if (fnName === "Round") return Math.round(Number(args[0] || 0));
    if (fnName === "Clamp") return Math.max(Number(args[1] ?? 0), Math.min(Number(args[2] ?? 1), Number(args[0] ?? 0)));
    return args[0] ?? null;
  }

  // Component call: TypeName(...)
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

  // Three.js Scene — Authentic Blender 4.x Dark Viewport (#1d1d1d)
  const scene = new THREE.Scene();
  scene.background = new THREE.Color(0x1d1d1d);
  scene.fog = new THREE.FogExp2(0x1d1d1d, 0.045);

  const camera = new THREE.PerspectiveCamera(42, canvasWrap.clientWidth / Math.max(1, canvasWrap.clientHeight), 0.1, 100);
  camera.position.set(0, 0.75, 4.15);
  camera.lookAt(0, 0.0, 0);

  const renderer = new THREE.WebGLRenderer({ antialias: true, powerPreference: "high-performance" });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
  renderer.setSize(canvasWrap.clientWidth, canvasWrap.clientHeight);
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.15;
  canvasWrap.appendChild(renderer.domElement);

  // Authentic Blender Viewport Grid + Red X / Green Y Axis Lines
  const grid = new THREE.GridHelper(16, 24, 0x3b3b3b, 0x2a2a2a);
  grid.position.y = -1.25;
  scene.add(grid);

  const xAxisGeo = new THREE.BufferGeometry().setFromPoints([new THREE.Vector3(-8, -1.248, 0), new THREE.Vector3(8, -1.248, 0)]);
  const zAxisGeo = new THREE.BufferGeometry().setFromPoints([new THREE.Vector3(0, -1.248, -8), new THREE.Vector3(0, -1.248, 8)]);
  scene.add(new THREE.Line(xAxisGeo, new THREE.LineBasicMaterial({ color: 0x9e3b42 })));
  scene.add(new THREE.Line(zAxisGeo, new THREE.LineBasicMaterial({ color: 0x5c8e2d })));

  const floorGeo = new THREE.CircleGeometry(7, 64);
  const floorMat = new THREE.MeshStandardMaterial({ color: 0x1a1a1a, roughness: 0.42, metalness: 0.25 });
  const floor = new THREE.Mesh(floorGeo, floorMat);
  floor.rotation.x = -Math.PI / 2;
  floor.position.y = -1.26;
  scene.add(floor);

  // Studio 3-Point Lights (Warm Key + Blender Steel-Blue Rim + Neutral Fill)
  const ambient = new THREE.AmbientLight(0x525866, 1.15);
  scene.add(ambient);

  const keyLight = new THREE.PointLight(0xfff1e0, 32, 24, 1.4);
  keyLight.position.set(3.6, 3.5, 3.6);
  scene.add(keyLight);

  const rimLight = new THREE.PointLight(0x5680c2, 30, 24, 1.4);
  rimLight.position.set(-3.5, 2.5, -2.8);
  scene.add(rimLight);

  const fillLight = new THREE.DirectionalLight(0xdbe4f0, 1.35);
  fillLight.position.set(-1.5, 4, 5);
  scene.add(fillLight);

  // Geometries Cache
  const geos = {
    torusknot: new THREE.TorusKnotGeometry(0.82, 0.27, 160, 28),
    torus: new THREE.TorusGeometry(0.95, 0.34, 36, 96),
    crystal: new THREE.IcosahedronGeometry(1.02, 1),
    sphere: new THREE.SphereGeometry(1.0, 48, 36),
  };

  const heroMat = new THREE.MeshPhysicalMaterial({
    color: 0x00e5ff,
    metalness: 0.88,
    roughness: 0.16,
    clearcoat: 0.55,
    clearcoatRoughness: 0.12,
    emissive: 0xff2a85,
    emissiveIntensity: 0.35,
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

    try { heroMat.color.set(store.$base_color || "#00e5ff"); } catch {}
    try { heroMat.emissive.set(store.$emission_color || "#ff2a85"); } catch {}
    heroMat.metalness = Math.max(0, Math.min(1, Number(store.$metallic ?? 0.85)));
    heroMat.roughness = Math.max(0.02, Math.min(1, Number(store.$roughness ?? 0.18)));
    heroMat.clearcoat = Math.max(0, Math.min(1, Number(store.$coat ?? 0.4)));
    heroMat.emissiveIntensity = Math.max(0, Number(store.$emission_strength ?? 1.2)) * 0.22;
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
      blender_studio: [0xfff2e2, 0x5680c2, 0x1d1d1d],
      warm_product: [0xffb86b, 0x4772b3, 0x1a1816],
      dramatic_rim: [0xf1f5f9, 0xea7600, 0x141414],
      clean_studio: [0xffffff, 0x8da9d4, 0x222222],
      cyberpunk: [0x5680c2, 0xea7600, 0x181818],
    };
    const pal = moods[mood] || moods.cyberpunk;
    keyLight.color.setHex(pal[0]);
    rimLight.color.setHex(pal[1]);
    scene.background.setHex(pal[2]);
    keyLight.intensity = Math.max(0, Number(store.$sun_energy ?? 5.5)) * 5.2;
    rimLight.intensity = Math.max(0, Number(store.$rim_energy ?? 7.5)) * 4.8;
  }

  // Interactive Pointer Drag Orbit
  let isDragging = false;
  let prevX = 0, prevY = 0;
  let yaw = 0.35, pitch = 0.18;
  let autoSpin = true;

  renderer.domElement.addEventListener("pointerdown", (e) => {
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

  // Render Native Blender-Styled N-Panel DOM from OpenUI AST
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
        btn.onclick = () => {
          if (bindKey) store[bindKey] = tid;
          else localTabs[groupName] = tid;
          rerenderAll(false);
        };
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
      const cur = Number(unwrapVal(a[1], min));
      const pct = Math.max(0, Math.min(100, ((cur - min) / Math.max(1e-6, max - min)) * 100));

      const row = document.createElement("label");
      row.className = "b-slider";
      row.style.setProperty("--fill", `${pct}%`);

      const txt = document.createElement("span");
      txt.className = "b-slider-lbl";
      txt.textContent = label;

      const valSpan = document.createElement("span");
      valSpan.className = "b-slider-val";
      valSpan.textContent = step >= 1 ? String(Math.round(cur)) : cur.toFixed(2);

      const inp = document.createElement("input");
      inp.type = "range";
      inp.min = String(min);
      inp.max = String(max);
      inp.step = String(step);
      inp.value = String(cur);
      inp.oninput = (ev) => {
        const nv = Number(ev.target.value);
        if (bkey) store[bkey] = nv;
        const p2 = Math.max(0, Math.min(100, ((nv - min) / Math.max(1e-6, max - min)) * 100));
        row.style.setProperty("--fill", `${p2}%`);
        valSpan.textContent = step >= 1 ? String(Math.round(nv)) : nv.toFixed(2);
        syncSceneFromStore();
        rerenderKPIsOnly();
      };
      inp.onchange = () => rerenderAll(false);
      row.append(txt, valSpan, inp);
      return row;
    }

    if (t === "ColorPicker") {
      const row = document.createElement("div");
      row.className = "b-color-row";
      const lbl = document.createElement("span");
      lbl.textContent = String(unwrapVal(a[0], "Color"));
      const bkey = a[1] && a[1].$binding ? a[1].$binding : null;
      const cur = String(unwrapVal(a[1], "#00e5ff"));
      const inp = document.createElement("input");
      inp.type = "color";
      inp.value = /^#[0-9a-fA-F]{6}$/.test(cur) ? cur : "#00e5ff";
      inp.oninput = (ev) => {
        if (bkey) store[bkey] = ev.target.value;
        syncSceneFromStore();
      };
      row.append(lbl, inp);
      return row;
    }

    if (t === "Toggle") {
      const bkey = a[1] && a[1].$binding ? a[1].$binding : null;
      const cur = Boolean(unwrapVal(a[1], false));
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "b-toggle" + (cur ? " active" : "");
      btn.textContent = `${cur ? "☑" : "☐"} ${unwrapVal(a[0], "Toggle")}`;
      btn.onclick = () => {
        if (bkey) store[bkey] = !cur;
        rerenderAll(false);
      };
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
        b.onclick = () => {
          if (bkey) store[bkey] = ov;
          rerenderAll(false);
        };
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
      btn.disabled = isStreaming;
      btn.onclick = () => runNamedAction(act);
      return btn;
    }

    return null;
  }

  function runNamedAction(act) {
    if (act === "preset_clay" || act === "preset_gold") {
      Object.assign(store, {
        $lighting_preset: "clean_studio",
        $base_color: "#d8dee6",
        $metallic: 0.25,
        $roughness: 0.28,
        $emission_strength: 0.0,
      });
      rerenderAll(false);
    } else if (act === "preset_amber" || act === "preset_cyber") {
      Object.assign(store, {
        $lighting_preset: "blender_studio",
        $base_color: "#e87d0d",
        $metallic: 0.85,
        $roughness: 0.18,
        $emission_strength: 0.25,
      });
      rerenderAll(false);
    } else if (act === "reset_mods") {
      Object.assign(store, { $twist: 0, $array_count: 1, $wireframe: false, $scale: 1.0 });
      rerenderAll(false);
    } else if (act === "patch_crystal") {
      streamPatch(PATCH_CRYSTAL);
    }
  }

  function rerenderKPIsOnly() {
    // Update KPI readouts & progress bars in place without unmounting active range input!
    panelRoot.querySelectorAll(".b-metric").forEach((m) => {
      const lbl = m.querySelector(".b-metric-lbl")?.textContent || "";
      const valEl = m.querySelector(".b-metric-val");
      if (!valEl) return;
      if (lbl === "Metallic") valEl.textContent = `${Math.round(Number(store.$metallic ?? 0) * 100)} %`;
      else if (lbl === "Roughness") valEl.textContent = `${Math.round(Number(store.$roughness ?? 0) * 100)} %`;
      else if (lbl === "Clones" || lbl === "Array Count") valEl.textContent = `${Math.round(Number(store.$array_count ?? 1))} ${lbl === "Clones" ? "x" : "units"}`;
      else if (lbl === "Twist") valEl.textContent = `${Math.round(Number(store.$twist ?? 0))} deg`;
    });
    panelRoot.querySelectorAll(".b-progress").forEach((p) => {
      const pct = Math.max(0, Math.min(100, Math.round((1.0 - Number(store.$roughness ?? 0.16)) * 100)));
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
    if (streamTimer) clearInterval(streamTimer);
    if (resetStore) {
      for (const k of Object.keys(store)) delete store[k];
    }
    isStreaming = true;
    let idx = 0;
    const step = 34;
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
    }, 26);
  }

  function streamPatch(patchText) {
    if (streamTimer) clearInterval(streamTimer);
    const baseSource = currentSource;
    isStreaming = true;
    let idx = 0;
    const step = 18;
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

  // Wire External Toolbar Buttons
  document.querySelectorAll("[data-stream-preset]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const key = btn.getAttribute("data-stream-preset");
      if (key === "patch_crystal") streamPatch(PATCH_CRYSTAL);
      else if (PRESETS[key]) startStream(PRESETS[key], true);
    });
  });

  const spinBtn = document.getElementById("sim-toggle-spin");
  if (spinBtn) {
    spinBtn.addEventListener("click", () => {
      autoSpin = !autoSpin;
      spinBtn.classList.toggle("active", autoSpin);
    });
  }

  // Live Editable OpenUI Lang Source Textarea!
  codeView.addEventListener("input", () => {
    if (streamTimer) {
      clearInterval(streamTimer);
      streamTimer = null;
      isStreaming = false;
    }
    currentSource = codeView.value;
    rerenderAll(true);
  });

  // Start initial live stream when visible!
  startStream(PRESETS.cyberpunk_studio, true);

  // 60 FPS Animation Loop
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
