"use strict";

const state = { calcs: [], current: null, solveFor: null, values: {}, result: null, user: null, signupOpen: false,
  subs: null, fluid: { kind: "fluid", substance: "Water", mode: "tp", phase: "liquid", T: { value: "25", unit: "degC" },
    P: { value: "1", unit: "atm" }, solute: "NaOH", conc: { value: "32", unit: "percent" }, gas2: "Water", y1: "90" }, helper: null, propUnits: {}, propPick: null, sendTo: null, fluidSource: null,
  compare: null, sendFrom: "A", view: "calc" };  // view: "calc" or "info" (definitions)  // compare = second fluid state (B) when comparing
const STATE_PROPS = new Set(["temperature", "pressure"]);
const $ = (sel, root = document) => root.querySelector(sel);

function el(tag, attrs = {}, ...children) {
  const n = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k.startsWith("on")) n.addEventListener(k.slice(2), v);
    else if (v !== false && v != null) n.setAttribute(k, v === true ? "" : v);
  }
  n.append(...children);
  return n;
}

// Tons are ambiguous: pint's "t" is the metric tonne, "short_ton" the US 2,000 lb ton.
const TON_LABELS = { "t": "t (metric)", "t/day": "t/day (metric)", "kWh/t": "kWh/t (metric)",
  "short_ton": "short ton", "short_ton/day": "short ton/day", "kWh/short_ton": "kWh/short ton" };
const unitLabel = (u) => TON_LABELS[u] || (u === "dimensionless" ? "—" : u === "percent" ? "%" : u === "g_0" ? "g (g₀)"
  : u === "s_Isp" ? "s (Isp)"
  : u === "ton_of_refrigeration" ? "TR (ton refrig.)" : u === "um" ? "µm"
  : u.replace(/delta_deg([CFR])/, "Δ°$1").replace(/deg([CFR])/, "°$1").replaceAll("**3", "³").replaceAll("**2", "²").replaceAll("*", "·").replace("lb_mol", "lbmol")
    .replace("USD", "$").replace(/^cent/, "¢").replace(/\bhr\b/, "h").replace("short_ton", "short ton"));

function fmt(x) {
  if (!isFinite(x)) return String(x);
  const a = Math.abs(x);
  return a !== 0 && (a >= 1e6 || a < 1e-3) ? x.toExponential(5) : String(Number(x.toPrecision(6)));
}

async function api(path, { method = "GET", body } = {}) {
  let res;
  try {
    res = await fetch(path, {
      method, credentials: "same-origin",
      headers: body ? { "Content-Type": "application/json" } : {},
      body: body ? JSON.stringify(body) : undefined,
    });
  } catch {
    throw new Error("Offline: this needs a connection.");
  }
  if (res.status === 204) return null;
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const d = data.detail;
    throw new Error(typeof d === "string" ? d : Array.isArray(d) ? d.map((x) => x.msg).join("; ") : `Error ${res.status}`);
  }
  return data;
}

async function init() {
  try {
    state.calcs = await api("/api/calculators");
  } catch {
    $("#calc").innerHTML = '<p class="status error">Can\'t reach the server. Calculations need a connection.</p>';
    return;
  }
  await refreshUser();
  const tabs = $("#tabs");
  tabs.append(el("button", { role: "tab", "data-id": "calc", onclick: () => select(state.current?.id || state.calcs[0].id) },
    "Calculators"));
  tabs.append(el("button", { role: "tab", "data-id": "table", onclick: () => showTable() }, "Table"));
  tabs.append(el("button", { role: "tab", "data-id": "properties", onclick: () => showProperties() }, "Properties"));
  tabs.append(el("button", { role: "tab", "data-id": "saved", onclick: () => showSaved() }, "Saved"));
  $("#account-btn").addEventListener("click", () => showAccount());
  const h = location.hash.slice(1);
  if (h === "saved") showSaved();
  else if (h === "table") showTable();
  else if (h === "properties") showProperties();
  else if (h === "account") showAccount();
  else select(h || state.calcs[0].id);
}

async function refreshUser() {
  try {
    const me = await api("/api/auth/me");
    state.user = me.user;
    state.signupOpen = me.signup_open;
  } catch { state.user = null; }
  $("#account-btn").textContent = state.user ? state.user.username : "Sign in";
}

function setTab(id) {
  history.replaceState(null, "", "#" + id);
  const tab = state.calcs.some((c) => c.id === id) ? "calc" : id;
  for (const b of document.querySelectorAll("#tabs button")) b.setAttribute("aria-selected", b.dataset.id === tab);
}

// Values of a calculator's product preset, in the shape state.values uses.
const presetValues = (p) => Object.fromEntries(Object.entries(p.values).map(([k, x]) => [k, { value: String(x.value), unit: x.unit }]));
const presetMatches = (p) => Object.entries(p.values).every(([k, x]) =>
  Number(state.values[k]?.value) === x.value && (state.values[k]?.unit || x.unit) === x.unit);

// Prefilled optional conditions (e.g. atmospheric pressure 14.696 psia, dry gas) and variable defaults (Z = 1).
const conditionDefaults = (c) => Object.fromEntries([...(c.conditions || []), ...c.variables].filter((x) => x.default)
  .map((x) => [x.key, { value: x.kind === "choice" ? "" : String(x.default.value), unit: x.default.unit }]));

function select(id, preset) {
  const calc = state.calcs.find((c) => c.id === id) || state.calcs[0];
  state.current = calc;
  state.solveFor = preset?.solveFor || calc.variables[0].key;
  // A calculator with product presets (e.g. Faraday's law) starts with its first one filled in.
  state.values = { ...conditionDefaults(calc), ...(calc.presets?.length ? presetValues(calc.presets[0]) : {}),
    ...(preset?.values || {}) };
  state.fluidSource = preset?.fluid || null;
  state.result = null;
  state.helper = null;
  setTab(calc.id);
  render();
}

// Labels for compound units the generic rule renders poorly (heat-transfer coefficients, tons).
const UNIT_LABELS = { "Btu/(hour*ft**2*delta_degF)": "Btu/(h·ft²·°F)", "W/(m**2*K)": "W/(m²·K)",
  "gal/min": "gpm (US)", "ft**3/min": "ft³/min (cfm)", "oil_barrel/day": "bbl/day (oil, 42 gal)", "oil_barrel": "bbl (oil, 42 gal)", "lb/h": "lb/h",
  "kW/(m**2*K)": "kW/(m²·K)", "Btu/(hr*ft*delta_degF)": "Btu/(h·ft·°F)", "Btu*in/(hr*ft**2*delta_degF)": "Btu·in/(h·ft²·°F)",
  "imperial_gallon": "gal (imperial)", "gal": "gal (US)", "USD/klb": "$/klb (1,000 lb)", "USD/t": "$/t (metric)",
  "inH2O": "inH₂O", "lb/lb_mol": "lb/lbmol", "hr": "h" };
const unitText = (u) => UNIT_LABELS[u] || unitLabel(u);

function render() {
  const c = state.current;
  state.helper = null;  // a redraw closes any open input helper
  if (state.view === "info") {
    $("#calc").replaceChildren(el("div", { class: "card" }, calcPicker(c), viewSwitch(render), calcInfo(c)));
    return;
  }
  const solveSelect = el("select", { id: "solve-for", onchange: (e) => { state.solveFor = e.target.value; state.helper = null; render(); } },
    ...c.variables.filter((v) => !c.solvable || c.solvable.includes(v.key))
      .map((v) => el("option", { value: v.key, selected: v.key === state.solveFor }, `${v.symbol} — ${v.name}`)));

  const rows = c.variables.map((v) => {
    const target = v.key === state.solveFor;
    const saved = state.values[v.key] || {};
    const input = el("input", {
      id: `in-${v.key}`, type: target ? "text" : "number", inputmode: "decimal", step: "any",
      readonly: target, placeholder: target ? "result" : "enter value", "aria-label": v.name,
      value: target ? "" : saved.value ?? "",
      oninput: (e) => { (state.values[v.key] ||= {}).value = e.target.value; markEdited(v.key); compute(); },
    });
    const unit = el("select", {
      id: `unit-${v.key}`, "aria-label": `${v.name} unit`,
      onchange: (e) => { (state.values[v.key] ||= {}).unit = e.target.value; markEdited(v.key); compute(); },
    }, ...v.units.map((u) => el("option", { value: u, selected: u === (saved.unit || v.default_unit) }, unitText(u))));
    const name = el("span", { class: "name" }, `${v.symbol} · ${v.name}${target ? " (solving)" : ""}`, helperButtons(c, v));
    const mode = flowMode(v);
    if (mode === "v") {
      return el("div", { class: "var", id: `var-${v.key}` },
        el("div", { class: "row" + (target ? " target" : "") }, name, flowSwitch(v), input, unit),
        el("div", { class: "helper-slot", id: `help-${v.key}` }));
    }
    // Flow mode: the flow rate is what you type (or the result's flow when solving for v); the
    // velocity the formula uses sits below it, worked out from D (and ρ for a mass flow).
    const fi = flowInputs(v, mode, target);
    const dSym = c.variables.find((x) => x.key === v.flow.D)?.symbol || "D";
    input.readOnly = true;
    input.placeholder = target ? "result" : "from the flow";
    input.type = "text";
    const flowRow = el("div", { class: "row" + (target ? " target" : "") },
      el("span", { class: "name" }, `${mode === "mass" ? "ṁ · Mass flow" : "Q · Volume flow"}${target ? " (from the result)" : ""}`,
        el("span", { class: "muted" }, ` → ${v.symbol}`)), flowSwitch(v), ...fi);
    const velRow = el("div", { class: "row derived" },
      el("span", { class: "name" }, `${v.symbol} · ${v.name} = ${mode === "mass" ? "ṁ/(ρ·π" : "Q/(π"}${dSym}²/4)`,
        el("span", { class: "flow-note error", id: `fnote-${v.key}` })), input, unit);
    return el("div", { class: "var", id: `var-${v.key}` }, target ? velRow : flowRow, target ? flowRow : velRow,
      el("div", { class: "helper-slot", id: `help-${v.key}` }));
  });

  $("#calc").replaceChildren(el("div", { class: "card" },
    calcPicker(c),
    viewSwitch(render),
    el("p", { class: "equation" }, c.equation),
    el("p", { class: "muted" }, c.description),
    // Phones stack these; wide screens put inputs left and the result panel right (styles.css).
    el("div", { class: "split" },
      el("div", { class: "split-main" },
        el("label", { class: "solve", for: "solve-for" }, "Solve for"), solveSelect,
        presetPicker(c),
        el("div", { id: "fluid-src" }, fluidBanner()),
        el("div", { class: "vars" }, ...rows),
        conditionsBox(c)),
      el("div", { class: "split-side" },
        el("p", { id: "result-line", class: "result-line" }),
        el("div", { id: "status", class: "status" }),
        saveBox(),
        el("ul", { class: "notes" }, ...c.notes.map((n) => el("li", {}, n))))),
  ));
  compute();
}

let timer;
function compute() {
  clearTimeout(timer);
  timer = setTimeout(doCompute, 150);
}

async function doCompute() {
  if (!$("#solve-for")) return; // user moved to another tab before the debounce fired
  const c = state.current;
  await flowsToVelocity(c);
  if (!$("#solve-for") || state.current !== c) return;
  const status = $("#status");
  const out = $(`#in-${state.solveFor}`);
  const inputs = {};
  for (const v of c.variables) {
    if (v.key === state.solveFor) continue;
    const raw = $(`#in-${v.key}`).value;
    if (raw === "" && v.default) continue;  // e.g. Z left blank = 1 (the server uses the default)
    if (raw === "") { out.value = ""; $("#result-line").textContent = ""; status.className = "status"; status.textContent = ""; setResult(null); return; }
    inputs[v.key] = { value: Number(raw), unit: $(`#unit-${v.key}`).value };
  }
  for (const x of c.conditions || []) {  // optional: send only the ones filled in
    if (x.kind === "choice") { inputs[x.key] = { value: 0, unit: $(`#cond-${x.key}`).value }; continue; }
    const raw = $(`#cond-${x.key}`).value;
    if (raw !== "") inputs[x.key] = { value: Number(raw), unit: $(`#cunit-${x.key}`).value };
  }
  try {
    const res = await fetch(`/api/calculators/${c.id}/solve`, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ solve_for: state.solveFor, inputs, output_unit: $(`#unit-${state.solveFor}`).value }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(typeof data.detail === "string" ? data.detail : "Invalid input");
    out.value = fmt(data.value);
    velocityToFlow(c, data.value);
    const v = c.variables.find((x) => x.key === state.solveFor);
    $("#result-line").textContent = `${v.symbol} = ${fmt(data.value)} ${unitText($(`#unit-${state.solveFor}`).value)}`;
    setResult({ inputs, output_unit: data.unit });
    status.className = "status";
    status.replaceChildren();
    const { regime, ...more } = data.extras;
    if (regime) status.append("Flow regime: ", el("span", { class: "regime" }, regime));
    if (Object.keys(more).length) {
      status.append(el("dl", { class: "extras" }, ...Object.entries(more).flatMap(([k, v]) => [el("dt", {}, k), el("dd", {}, v)])));
    }
  } catch (err) {
    out.value = "";
    $("#result-line").textContent = "";
    setResult(null);
    status.className = "status error";
    status.textContent = err.message === "Failed to fetch" ? "Offline: calculations need a connection." : err.message;
  }
}

// Optional conditions (e.g. operating T and P for actual gas volume). Never solved for.
function conditionsBox(c) {
  if (!c.conditions?.length) return "";
  const rows = c.conditions.map((x) => {
    const saved = state.values[x.key] || {};
    if (x.kind === "choice") {
      return el("div", { class: "row" }, el("span", { class: "name" }, x.name),
        el("select", { id: `cond-${x.key}`, class: "wide", "aria-label": x.name,
          onchange: (e) => { (state.values[x.key] ||= {}).unit = e.target.value; compute(); } },
        ...x.units.map((u) => el("option", { value: u, selected: u === (saved.unit || x.units[0]) }, x.labels[u] || u))));
    }
    const input = el("input", { id: `cond-${x.key}`, type: "number", inputmode: "decimal", step: "any",
      placeholder: "optional", "aria-label": x.name, value: saved.value ?? "",
      oninput: (e) => { (state.values[x.key] ||= {}).value = e.target.value; compute(); } });
    const unit = el("select", { id: `cunit-${x.key}`, "aria-label": `${x.name} unit`,
      onchange: (e) => { (state.values[x.key] ||= {}).unit = e.target.value; compute(); } },
    ...x.units.map((u) => el("option", { value: u, selected: u === (saved.unit || x.units[0]) }, unitText(u))));
    return el("div", { class: "row" }, el("span", { class: "name" }, `${x.symbol} · ${x.name}`), input, unit);
  });
  return el("fieldset", { class: "conditions" }, el("legend", {}, c.conditions_label || "Operating conditions"), ...rows);
}

// --- Fluid properties ---------------------------------------------------------------

async function loadSubstances() {
  if (!state.subs) state.subs = await api("/api/substances");
  return state.subs;
}

function substanceSelect(onchange, f = state.fluid) {
  const opt = (s) => el("option", { value: s.id, selected: s.id === f.substance }, s.name);
  return el("select", { "aria-label": "Substance", onchange: (e) => { f.substance = e.target.value; onchange(); } },
    el("optgroup", { label: "Common" }, ...state.subs.substances.filter((s) => s.common).map(opt)),
    el("optgroup", { label: "All fluids" }, ...state.subs.substances.filter((s) => !s.common).map(opt)));
}

// State inputs (mode, phase, T, P) shared by the Properties tab and the calculator loader.
function stateInputs(onchange, f = state.fluid) {
  const field = (key, label, units) => {
    const show = f.mode === "tp" || (key === "T" ? f.mode === "sat_t" : f.mode === "sat_p");
    if (!show) return "";
    return el("div", { class: "row" },
      el("span", { class: "name" }, label),
      el("input", { type: "number", inputmode: "decimal", step: "any", value: f[key].value, "aria-label": label,
        oninput: (e) => { f[key].value = e.target.value; onchange(); } }),
      el("select", { "aria-label": `${label} unit`, onchange: (e) => { f[key].unit = e.target.value; onchange(); } },
        ...units.map((u) => el("option", { value: u, selected: u === f[key].unit }, unitLabel(u)))));
  };
  const rerender = (fn) => (e) => { fn(e.target.value); onchange(true); };
  return [
    el("div", { class: "row" },
      el("span", { class: "name" }, "State"),
      el("select", { "aria-label": "State", class: f.mode === "tp" ? "wide" : false, onchange: rerender((v) => { f.mode = v; }) },
        ...[["tp", "Temperature + pressure"], ["sat_t", "Saturated, at temperature"], ["sat_p", "Saturated, at pressure"]]
          .map(([v, t]) => el("option", { value: v, selected: f.mode === v }, t))),
      f.mode === "tp" ? "" : el("select", { "aria-label": "Phase", onchange: rerender((v) => { f.phase = v; }) },
        el("option", { value: "liquid", selected: f.phase === "liquid" }, "liquid"),
        el("option", { value: "vapor", selected: f.phase === "vapor" }, "vapor"))),
    field("T", "Temperature", state.subs.t_units),
    field("P", "Pressure (absolute)", state.subs.p_units),
  ];
}

function fluidRequest(units, f = state.fluid) {
  const num = (x) => x.value === "" ? null : { value: Number(x.value), unit: x.unit };
  return { substance: f.substance, mode: f.mode, phase: f.phase, T: num(f.T), P: num(f.P), units };
}

async function loadSolutions() {
  if (!state.sols) state.sols = await api("/api/solutions");
  return state.sols;
}

// Properties of a pure fluid (CoolProp) or an aqueous solution (caustic, brine, acids), same shape.
async function fetchFluid(units, f = state.fluid) {
  if (f.kind === "mixture") {
    if (f.y1 === "" || f.T.value === "" || f.P.value === "") throw new Error("Enter the mole %, temperature and pressure");
    return api("/api/gas-mixture", { method: "POST", body: { gas1: f.substance, gas2: f.gas2, y1: Number(f.y1),
      T: { value: Number(f.T.value), unit: f.T.unit }, P: { value: Number(f.P.value), unit: f.P.unit } } });
  }
  if (f.kind !== "solution") return api("/api/properties", { method: "POST", body: fluidRequest(units, f) });
  const num = (x) => x.value === "" ? null : { value: Number(x.value), unit: x.unit };
  if (f.conc.value === "") throw new Error("Enter the concentration");
  if (f.T.value === "") throw new Error("Enter the temperature");
  return api("/api/solution", { method: "POST", body: { solute: f.solute, conc: num(f.conc), T: num(f.T),
    P: num(f.P), units } });
}

// Pure fluid or solution (or, for Z, a two-gas mixture): the inputs for each. Used by the Properties tab and
// the per-input lookup.
function fluidPanel(f, onchange, { mixture = false } = {}) {
  if (f.kind === "mixture" && !mixture) f.kind = "fluid";
  const kind = (k, label) => el("button", { type: "button", role: "tab", "aria-selected": String((f.kind || "fluid") === k),
    onclick: () => { if ((f.kind || "fluid") !== k) { f.kind = k; onchange(true); } } }, label);
  const head = el("div", { class: "view-switch kind-switch", role: "tablist" }, kind("fluid", "Pure fluid"),
    mixture ? kind("mixture", "Gas mixture") : kind("solution", "Solution in water"));
  if (f.kind === "mixture") {
    const gas2 = { substance: f.gas2 };
    return [head,
      el("div", { class: "row" }, el("span", { class: "name" }, "Gas 1 and its mol %"), substanceSelect(() => onchange(), f),
        el("input", { type: "number", inputmode: "decimal", step: "any", min: 0, max: 100, value: f.y1, "aria-label": "Gas 1 mol %",
          oninput: (e) => { f.y1 = e.target.value; onchange(); } })),
      el("div", { class: "row" }, el("span", { class: "name" }, "Gas 2 (the rest)"),
        substanceSelect(() => { f.gas2 = gas2.substance; onchange(); }, gas2)),
      ...stateInputs(onchange, Object.assign(f, { mode: "tp" })).slice(1)];
  }
  if (f.kind !== "solution") return [head, substanceSelect(() => onchange(), f), ...stateInputs(onchange, f)];
  const sols = state.sols;
  const row = (label, x, units, labels = {}) => el("div", { class: "row" }, el("span", { class: "name" }, label),
    el("input", { type: "number", inputmode: "decimal", step: "any", value: x.value, "aria-label": label,
      oninput: (e) => { x.value = e.target.value; onchange(); } }),
    el("select", { "aria-label": `${label} unit`, onchange: (e) => { x.unit = e.target.value; onchange(); } },
      ...units.map((u) => el("option", { value: u, selected: u === x.unit }, labels[u] || unitLabel(u)))));
  return [head,
    el("select", { "aria-label": "Solution", onchange: (e) => { f.solute = e.target.value; onchange(); } },
      ...sols.solutes.map((x) => el("option", { value: x.id, selected: x.id === f.solute }, `${x.formula} · ${x.name}`))),
    row("Concentration", f.conc, sols.conc_units, { percent: "wt %", "mol/kg": "mol/kg water" }),
    row("Temperature", f.T, state.subs.t_units),
    row("Pressure (absolute; for the boiling point)", f.P, state.subs.p_units)];
}

async function showProperties() {
  setTab("properties");
  const main = $("#calc");
  try { await Promise.all([loadSubstances(), loadSolutions()]); } catch (err) {
    main.replaceChildren(el("p", { class: "status error" }, err.message)); return;
  }
  const out = el("div", { id: "props-out" });
  const onState = (structural) => { if (structural) draw(); update(); };
  const panel = (f, label) => el("div", { class: label ? "state-panel" : "" },
    label ? el("p", { class: "panel-label" }, label) : "",
    ...fluidPanel(f, onState));
  const draw = () => state.view === "info"
    ? main.replaceChildren(el("div", { class: "card" }, viewSwitch(() => { draw(); update(); }), propsInfo()))
    : main.replaceChildren(el("div", { class: "card" },
    viewSwitch(() => { draw(); update(); }),
    el("p", { class: "equation" }, "Fluid properties"),
    el("p", { class: "muted" }, "Water/steam (IAPWS-95) and 130+ other fluids from CoolProp, or solutions in water " +
      "(caustic soda, brine, acids, salts). Pressures are absolute."),
    el("div", { class: "split props-split" },
      el("div", { class: "split-main" },
        panel(state.fluid, state.compare ? "A" : ""),
        state.compare ? panel(state.compare, "B") : "",
        el("button", { type: "button", class: "compare-btn", onclick: () => {
          state.compare = state.compare ? null : structuredClone(state.fluid);
          state.sendFrom = "A";
          draw(); update();
        } }, state.compare ? "Stop comparing" : "Compare with another fluid or state")),
      el("div", { class: "split-side" }, out))));
  let t;
  function update() { clearTimeout(t); t = setTimeout(fetchProps, 150); }
  async function fetchProps() {
    if (state.view === "info") return;
    const get = (f) => fetchFluid(state.propUnits, f).then((r) => ({ r }), (err) => ({ err }));
    const [a, b] = await Promise.all([get(state.fluid), state.compare ? get(state.compare) : null]);
    const errors = [a, b].filter((x) => x?.err).map((x, i) => (state.compare ? `${x === a ? "A" : "B"}: ` : "") + x.err.message);
    if (errors.length) { out.replaceChildren(...errors.map((m) => el("p", { class: "status error" }, m))); return; }
    out.replaceChildren(propsTable(a.r, b?.r, fetchProps));
  }
  draw();
  fetchProps();
}

function phaseText(r) {
  if (r.solute) return r.phase;
  if (r.mixture) return `${r.phase} · ${r.source}`;
  return r.mode === "tp" ? r.phase
    : `${r.phase} at ${fmt(r.mode === "sat_t" ? r.P.value / 1000 : r.T.value - 273.15)} ${r.mode === "sat_t" ? "kPa" : "°C"}`;
}

function propsTable(r, rB, refresh) {
  propsRefresh = refresh;
  // Properties some calculator can use get a checkbox; checked ones can be sent to an equation.
  const linkable = new Set(state.calcs.flatMap((c) => c.variables.map((v) => v.property).filter(Boolean)));
  state.propPick ||= new Set(linkable);
  const send = sendBox({ A: r, B: rB }, linkable);
  const show = (x) => rB ? fmt(Number(x.toPrecision(5))) : fmt(x); // 5 significant figures when comparing (narrow phones)
  const num = (res, key) => el("td", { class: "num" }, res.properties[key]?.value == null ? "—" : show(res.properties[key].value));
  // When comparing a fluid with a solution, list every property either one has.
  const all = { ...(rB?.properties || {}), ...r.properties };
  const rows = Object.entries(all).map(([key, p]) => el("tr", {},
    el("td", { class: "pick" }, linkable.has(key)
      ? el("input", { type: "checkbox", "aria-label": `Send ${p.name}`, checked: state.propPick.has(key),
          onchange: (e) => { e.target.checked ? state.propPick.add(key) : state.propPick.delete(key); send.refresh(); } })
      : ""),
    // When comparing, the unit sits under the name so A and B fit side by side on a phone.
    el("th", { scope: "row" }, p.name, " ", el("span", { class: "muted" }, p.symbol), rB ? unitCell(key, p) : ""),
    num(r, key),
    rB ? num(rB, key) : el("td", {}, unitCell(key, p))));
  const label = (res, x) => el("p", { class: "status" }, x ? `${x}: ` : res.solute ? "" : "Phase: ",
    el("span", { class: "regime" }, (x || res.solute ? `${subName(x === "B" ? state.compare : state.fluid)} · ` : "") + phaseText(res)));
  return el("div", {},
    label(r, rB ? "A" : ""), rB ? label(rB, "B") : "",
    ...r.warnings.map((w) => el("p", { class: "status error" }, (rB ? "A: " : "") + w)),
    ...(rB?.warnings || []).map((w) => el("p", { class: "status error" }, "B: " + w)),
    send,
    el("div", { class: "table-wrap" }, el("table", { class: "props" + (rB ? " compare" : "") },
      rB ? el("thead", {}, el("tr", {}, el("td"), el("td"), el("th", { class: "num" }, "A"), el("th", { class: "num" }, "B"))) : "",
      el("tbody", {}, ...rows))),
    ...[["", r], ["B: ", rB]].filter(([, x]) => x?.composition).map(([pre, x]) => el("div", {},
      el("p", { class: "panel-label comp-label" }, `${rB ? pre || "A: " : ""}Concentration`),
      el("dl", { class: "extras" }, ...Object.entries(x.composition).flatMap(([k, v]) => [el("dt", {}, k), el("dd", {}, v)])))),
    el("p", { class: "muted" }, `Source: ${r.source}${rB && rB.source !== r.source ? `; B: ${rB.source}` : ""}. “—” means no model for this fluid or state.`));
}

function unitCell(key, p) {
  return p.units.length > 1
    ? el("select", { "aria-label": `${p.name} unit`, onchange: (e) => { state.propUnits[key] = e.target.value; propsRefresh(); } },
        ...p.units.map((u) => el("option", { value: u, selected: u === p.unit }, unitLabel(u))))
    : el("span", { class: "unit" }, unitLabel(p.unit));
}
let propsRefresh = () => {};

const subName = (f) => f.kind === "mixture"
  ? `${f.y1} mol % ${state.subs?.substances.find((s) => s.id === f.substance)?.name || f.substance} + ${state.subs?.substances.find((s) => s.id === f.gas2)?.name || f.gas2}`
  : f.kind === "solution"
  ? `${f.conc.value} ${{ percent: "wt %", "mol/kg": "mol/kg" }[f.conc.unit] || f.conc.unit} ${state.sols?.solutes.find((x) => x.id === f.solute)?.formula || f.solute}`
  : state.subs?.substances.find((s) => s.id === f.substance)?.name || f.substance;

// --- Fluid source: which fluid state loaded inputs came from ------------------------

function fluidSourceFrom(r, inputs, f = state.fluid) {
  const name = subName(f);
  const entered = (x) => ({ value: Number(x.value), unit: x.unit });
  if (f.kind === "mixture") {
    return { substance: `mixture:${f.substance}+${f.gas2}`.slice(0, 64), name, mode: "tp", phase: "gas mixture",
      T: entered(f.T), P: entered(f.P), inputs, edited: false };
  }
  if (f.kind === "solution") {
    return { substance: `solution:${f.solute}`, name, mode: "solution", phase: "solution", T: entered(f.T),
      P: f.P.value === "" ? null : entered(f.P), inputs, edited: false };
  }
  const computed = (key) => ({ value: Number(r.properties[key].value.toPrecision(6)), unit: r.properties[key].unit });
  return {
    substance: f.substance, name, mode: f.mode, phase: r.phase,
    T: f.mode === "sat_p" ? computed("temperature") : entered(f.T),
    P: f.mode === "sat_t" ? computed("pressure") : entered(f.P),
    inputs, edited: false,
  };
}

function fluidText(src, calc = state.current) {
  const q = (x) => x ? `${fmt(x.value)} ${unitLabel(x.unit)}` : "";
  const syms = src.inputs.map((k) => calc?.variables.find((v) => v.key === k)?.symbol || k).join(", ");
  const solution = src.mode === "solution";
  return `${src.name}${solution ? "" : " · " + src.phase} · ${[q(src.T), solution ? "" : q(src.P)].filter(Boolean).join(", ")} → ${syms}` +
    (src.edited ? " (edited after loading)" : "");
}

function fluidBanner() {
  const src = state.fluidSource;
  if (!src) return "";
  return el("div", { class: "fluid-src" + (src.edited ? " edited" : "") },
    el("span", {}, fluidText(src)),
    el("button", { type: "button", class: "x", "aria-label": "Clear fluid label", onclick: () => {
      state.fluidSource = null; $("#fluid-src").replaceChildren(); } }, "×"));
}

function markEdited(key) {
  const src = state.fluidSource;
  if (!src || src.edited || !src.inputs.includes(key)) return;
  src.edited = true;
  $("#fluid-src").replaceChildren(fluidBanner());
}

// "Send to an equation": fill the checked properties into a calculator's matching inputs.
function sendBox(results, linkable) {
  const box = el("div", { class: "send" });
  box.refresh = () => {
    const from = results.B && state.sendFrom === "B" ? "B" : "A";
    const r = results[from];
    const f = from === "B" ? state.compare : state.fluid;
    const avail = (key) => state.propPick.has(key) && r.properties[key]?.value != null;
    const targets = state.calcs.map((c) => ({ c, vars: c.variables.filter((v) => v.property && avail(v.property)) }))
      .filter((t) => t.vars.length);
    const fromPick = results.B ? el("select", { "aria-label": "Send from", class: "from",
      onchange: (e) => { state.sendFrom = e.target.value; box.refresh(); } },
      el("option", { value: "A", selected: from === "A" }, "from A"),
      el("option", { value: "B", selected: from === "B" }, "from B")) : "";
    if (!targets.length) {
      box.replaceChildren(fromPick, el("p", { class: "muted" },
        linkable.size ? "Tick a property below (☑) to send it to an equation." : ""));
      return;
    }
    if (!targets.some((t) => t.c.id === state.sendTo)) state.sendTo = targets[0].c.id;
    const pick = targets.find((t) => t.c.id === state.sendTo);
    box.replaceChildren(
      el("label", { class: "solve" }, "Send ticked values to"),
      el("div", { class: "send-row" + (results.B ? " with-from" : "") },
        fromPick,
        el("select", { "aria-label": "Equation", onchange: (e) => { state.sendTo = e.target.value; box.refresh(); } },
          ...targets.map((t) => el("option", { value: t.c.id, selected: t.c.id === state.sendTo }, t.c.name))),
        el("button", { type: "button", class: "primary", onclick: () => sendTo(r, pick, f).catch((err) => {
          box.append(el("p", { class: "status error" }, err.message)); }) }, "Send")),
      el("p", { class: "muted" }, `Fills ${pick.vars.map((v) => v.symbol).join(", ")} in ${pick.c.equation}` +
        ` with ${subName(f)} (${r.phase})`));
  };
  box.refresh();
  return box;
}

async function sendTo(r, { c, vars }, f = state.fluid) {
  // Use each input's default unit unless the table already shows one the calculator offers.
  const units = {};
  for (const v of vars) {
    const p = r.properties[v.property];
    units[v.property] = v.units.includes(p.unit) ? p.unit : v.default_unit;
  }
  let res = r;
  if (vars.some((v) => units[v.property] !== r.properties[v.property].unit)) {
    res = await fetchFluid(units, f);
  }
  const values = {};
  for (const v of vars) {
    const p = res.properties[v.property];
    values[v.key] = { value: String(Number(p.value.toPrecision(6))), unit: p.unit };
  }
  // Solve for the first input that wasn't filled (keeps e.g. "solve for V" when sending P and T).
  const filled = new Set(vars.map((v) => v.key));
  const solveFor = c.variables.find((v) => !filled.has(v.key))?.key || c.variables[0].key;
  select(c.id, { solveFor, values, fluid: fluidSourceFrom(r, vars.map((v) => v.key), f) });
}

// --- Input helpers in a calculator --------------------------------------------------
// Beside an input: "Look up" (a property from a fluid or solution), "Typical values" (e.g. pipe
// roughness) and "From flow rate" (velocity from Q or ṁ and the pipe diameter). One open at a time.

function helperButtons(c, v) {
  if (v.key === state.solveFor) return "";
  const btn = (type, label) => el("button", { type: "button", class: "help-btn", "data-type": type,
    "aria-expanded": String(state.helper?.key === v.key && state.helper?.type === type),
    onclick: () => toggleHelper(c, v, type) }, label);
  return el("span", { class: "help-btns" },
    v.property && !STATE_PROPS.has(v.property) ? btn("lookup", "Look up") : "",
    v.choices?.length ? btn("choices", "Typical values") : "");
}

function toggleHelper(c, v, type) {
  const same = state.helper?.key === v.key && state.helper?.type === type;
  state.helper = same ? null : { key: v.key, type };
  for (const slot of document.querySelectorAll(".helper-slot")) slot.replaceChildren();
  for (const b of document.querySelectorAll(".help-btn")) b.setAttribute("aria-expanded", "false");
  if (same) return;
  $(`#var-${v.key} .help-btn[data-type="${type}"]`)?.setAttribute("aria-expanded", "true");
  const slot = $(`#help-${v.key}`);
  if (type === "choices") slot.replaceChildren(choicesPanel(v));
  else lookupPanel(c, v).then((p) => slot.replaceChildren(p));
}

// --- Velocity or flow rate ----------------------------------------------------------
// A velocity with `flow` (e.g. Reynolds v) can be entered as a volume or mass flow instead. The
// choice is remembered on this device for every such input.
const FLOW_UNITS = { vol: ["m**3/h", "L/min", "L/s", "gal/min", "ft**3/min", "oil_barrel/day", "m**3/s"],
  mass: ["kg/h", "kg/s", "t/day", "lb/h", "short_ton/day"] };
let flowPref = localStorage.getItem("cheme-flow-mode") || "v";
const flowMode = (v) => (v.flow ? flowPref : "v");
state.flowIn = {};

function flowSwitch(v) {
  if (!v.flow) return "";
  const btn = (m, label) => el("button", { type: "button", role: "tab", "aria-selected": String(flowPref === m),
    onclick: () => { if (flowPref === m) return; flowPref = m; try { localStorage.setItem("cheme-flow-mode", m); } catch { /* private mode */ }
      render(); } }, label);
  return el("div", { class: "view-switch flow-switch", role: "tablist", "aria-label": `Enter ${v.symbol} as` },
    btn("v", "Velocity"), btn("vol", "Volume flow"), btn("mass", "Mass flow"));
}

function flowInputs(v, mode, target) {
  const st = state.flowIn[`${v.key}:${mode}`] ||= { value: "", unit: FLOW_UNITS[mode][0] };
  return [
    el("input", { id: `flow-${v.key}`, type: target ? "text" : "number", inputmode: "decimal", step: "any", readonly: target,
      placeholder: target ? "result" : "enter flow", "aria-label": mode === "mass" ? "Mass flow" : "Volume flow",
      value: target ? "" : st.value, oninput: (e) => { st.value = e.target.value; compute(); } }),
    el("select", { id: `funit-${v.key}`, "aria-label": "Flow unit", onchange: (e) => { st.unit = e.target.value; compute(); } },
      ...FLOW_UNITS[mode].map((u) => el("option", { value: u, selected: u === st.unit }, unitText(u))))];
}

const domQty = (key) => ({ value: Number($(`#in-${key}`)?.value), unit: $(`#unit-${key}`)?.value });

// Before solving: turn each entered flow into the velocity input. False if a velocity is missing.
async function flowsToVelocity(c) {
  for (const v of c.variables) {
    const mode = flowMode(v);
    if (mode === "v" || v.key === state.solveFor || !$(`#flow-${v.key}`)) continue;
    const note = $(`#fnote-${v.key}`);
    note.textContent = "";
    const raw = $(`#flow-${v.key}`).value;
    const need = [v.flow.D, ...(mode === "mass" ? [v.flow.rho] : [])];
    const solving = need.find((k) => k === state.solveFor);
    const missing = need.find((k) => !$(`#in-${k}`)?.value);
    let ok = raw !== "" && !solving && !missing;
    if (raw !== "" && (solving || missing)) {
      const sym = c.variables.find((x) => x.key === (solving || missing)).symbol;
      note.textContent = solving ? ` Can't solve for ${sym} from a flow rate here: switch to Velocity.` : ` Enter ${sym} too.`;
    }
    if (ok) {
      try {
        const r = await api("/api/velocity", { method: "POST", body: { flow: { value: Number(raw), unit: $(`#funit-${v.key}`).value },
          D: domQty(v.flow.D), rho: mode === "mass" ? domQty(v.flow.rho) : null, unit: $(`#unit-${v.key}`).value } });
        const val = String(Number(r.value.toPrecision(6)));
        $(`#in-${v.key}`).value = val;
        (state.values[v.key] ||= {}).value = val;
      } catch (err) { note.textContent = " " + err.message; ok = false; }
    }
    if (!ok) $(`#in-${v.key}`).value = "";
  }
}

// After solving for a velocity shown as a flow: fill in the flow too.
async function velocityToFlow(c, value) {
  const v = c.variables.find((x) => x.key === state.solveFor);
  const mode = flowMode(v);
  if (mode === "v" || !$(`#flow-${v.key}`)) return;
  try {
    const r = await api("/api/flow", { method: "POST", body: { v: { value, unit: $(`#unit-${v.key}`).value },
      D: domQty(v.flow.D), rho: mode === "mass" ? domQty(v.flow.rho) : null, unit: $(`#funit-${v.key}`).value } });
    $(`#flow-${v.key}`).value = fmt(r.value);
  } catch (err) { $(`#flow-${v.key}`).value = ""; $(`#fnote-${v.key}`).textContent = " " + err.message; }
}

function setInput(v, value, unit) {
  const val = String(Number(Number(value).toPrecision(6)));
  (state.values[v.key] ||= {}).value = val;
  $(`#in-${v.key}`).value = val;
  if (unit && v.units.includes(unit)) { state.values[v.key].unit = unit; $(`#unit-${v.key}`).value = unit; }
  markEdited(v.key);
}

function choicesPanel(v) {
  return el("div", { class: "helper" },
    el("p", { class: "muted" }, `Typical ${v.name.toLowerCase()} (tap to use):`),
    el("div", { class: "choices" }, ...v.choices.map((ch) => el("button", { type: "button", onclick: () => {
      setInput(v, ch.value, ch.unit); state.helper = null;
      // The preset picker (e.g. pipe material) may name this value: redraw so it shows the match or Custom.
      if (state.current.presets?.some((p) => v.key in p.values)) render();
      else { $(`#help-${v.key}`).replaceChildren(); compute(); }
    } }, el("span", {}, ch.label), el("b", {}, `${fmt(ch.value)} ${unitText(ch.unit)}`)))));
}

async function lookupPanel(c, v) {
  try { await Promise.all([loadSubstances(), loadSolutions()]); } catch (err) { return el("p", { class: "status error" }, err.message); }
  const f = state.fluid;  // shared: the last fluid used is offered again for the next input
  // Start from this calculator's own T and P when it has them (e.g. Z for the gas law at the gas's T, P).
  let took = 0;
  for (const x of c.variables) {
    if (!STATE_PROPS.has(x.property)) continue;  // the solved one holds the last result: look up again to iterate
    const raw = $(`#in-${x.key}`)?.value, unit = $(`#unit-${x.key}`)?.value;
    const k = x.property === "temperature" ? "T" : "P";
    const allowed = k === "T" ? state.subs.t_units : state.subs.p_units;
    if (raw && allowed.includes(unit)) { f[k] = { value: raw, unit }; took++; }
  }
  if (took === 2) f.mode = "tp";
  const linked = c.variables.filter((x) => x.property && !STATE_PROPS.has(x.property) && x.key !== state.solveFor);
  // Others to fill at the same time: ticked unless they're the same property (e.g. hot and cold cp).
  const also = (state.alsoFill ||= {});
  for (const x of linked) if (!(x.key in also)) also[x.key] = x.property !== v.property;
  const box = el("div", { class: "helper" });
  const preview = el("div", { class: "lookup-out" });
  let last = null, t;
  // Solution warnings name their property; show only those for the inputs being filled.
  const NAMES = { density: "Density", viscosity: "Viscosity", cp: "Heat capacity", conductivity: "Thermal conductivity" };
  const relevant = (w) => { const k = Object.entries(NAMES).find(([, n]) => w.startsWith(n + ":"))?.[0];
    return !k || linked.some((x) => x.property === k); };
  const update = () => { clearTimeout(t); t = setTimeout(fetchIt, 200); };
  async function fetchIt() {
    const units = Object.fromEntries(linked.map((x) => [x.property, $(`#unit-${x.key}`).value]));
    try { last = await fetchFluid(units, f); } catch (err) { last = null; preview.replaceChildren(el("p", { class: "status error" }, err.message)); return; }
    const line = (x) => {
      const p = last.properties[x.property];
      const val = p?.value == null ? "no value"
        : `${fmt(Number(p.value.toPrecision(6)))}${p.unit === "dimensionless" ? "" : " " + unitText(p.unit)}`;
      if (x.key === v.key) return el("p", { class: "lookup-main" }, `${x.symbol} = ${val}`);
      return el("label", { class: "check" }, el("input", { type: "checkbox", checked: also[x.key],
        onchange: (e) => { also[x.key] = e.target.checked; } }), ` also ${x.symbol} = ${val}`);
    };
    preview.replaceChildren(el("p", { class: "muted" }, `${subName(f)} · ${phaseText(last)}`), line(v),
      ...linked.filter((x) => x.key !== v.key).map(line),
      ...last.warnings.filter(relevant).map((w) => el("p", { class: "status error small" }, w)));
  }
  const use = () => {
    if (!last) return;
    const filled = [];
    for (const x of linked) {
      if (x.key !== v.key && !also[x.key]) continue;
      const p = last.properties[x.property];
      if (p?.value == null) continue;
      setInput(x, p.value, p.unit);
      filled.push(x.key);
    }
    if (!filled.length) return;
    state.fluidSource = fluidSourceFrom(last, filled, f);
    $("#fluid-src").replaceChildren(fluidBanner());
    state.helper = null;
    $(`#help-${v.key}`).replaceChildren();
    compute();
  };
  const draw = () => box.replaceChildren(...fluidPanel(f, (structural) => { if (structural) draw(); update(); },
    { mixture: v.property === "z" }), preview,
    el("button", { type: "button", class: "primary", onclick: use }, "Use"));
  draw();
  fetchIt();
  return box;
}

// --- Definitions & assumptions ------------------------------------------------------

function viewSwitch(redraw) {
  const tab = (id, label) => el("button", { type: "button", role: "tab", "aria-selected": String(state.view === id),
    onclick: () => { if (state.view !== id) { state.view = id; redraw(); } } }, label);
  return el("div", { class: "view-switch", role: "tablist" }, tab("calc", "Calculate"), tab("info", "Definitions & assumptions"));
}

function infoSection(title, ...children) {
  return el("section", { class: "info" }, el("h2", {}, title), ...children);
}

function calcInfo(c) {
  const vars = c.variables.map((v) => [`${v.symbol} — ${v.name}`, c.definitions[v.key] || "",
    v.units.length === 1 && v.units[0] === "dimensionless" ? "Dimensionless" : `Units: ${v.units.map(unitLabel).join(", ")}`]);
  const conds = (c.conditions || []).map((x) => [`${x.symbol ? x.symbol + " — " : ""}${x.name} (optional)`,
    c.definitions[x.key] || "", x.kind === "choice" ? `Options: ${x.units.map((u) => x.labels[u] || u).join("; ")}`
      : `Units: ${x.units.map(unitLabel).join(", ")}`]);
  const consts = Object.entries(c.definitions)
    .filter(([k]) => !c.variables.some((v) => v.key === k) && !(c.conditions || []).some((x) => x.key === k))
    .map(([k, d]) => [k, d, ""]);
  return el("div", {},
    el("p", { class: "equation" }, c.equation),
    el("p", { class: "muted" }, c.description),
    infoSection("Definitions", el("dl", { class: "defs" }, ...[...vars, ...conds, ...consts].flatMap(([t, d, u]) =>
      [el("dt", {}, t), el("dd", {}, d, u ? el("span", { class: "muted units" }, u) : "")]))),
    infoSection("Assumptions and validity", el("ul", {}, ...c.assumptions.map((a) => el("li", {}, a)))),
    c.notes.length ? infoSection("Notes", el("ul", {}, ...c.notes.map((n) => el("li", {}, n)))) : "",
    c.references.length ? infoSection("References", el("ul", { class: "refs" }, ...c.references.map((r) => el("li", {}, r)))) : "");
}

function propsInfo() {
  const s = state.subs;
  return el("div", {},
    el("p", { class: "equation" }, "Fluid properties"),
    infoSection("Definitions", el("dl", { class: "defs" }, ...s.properties.flatMap((p) =>
      [el("dt", {}, `${p.symbol} — ${p.name}`), el("dd", {}, p.definition,
        el("span", { class: "muted units" }, p.units[0] === "dimensionless" ? "Dimensionless" : `Units: ${p.units.map(unitLabel).join(", ")}`))]))),
    infoSection("Assumptions and validity", el("ul", {}, ...s.assumptions.map((a) => el("li", {}, a)))),
    infoSection("References", el("ul", { class: "refs" }, ...s.references.map((r) => el("li", {}, r)))),
    state.sols ? infoSection("Solutions in water: assumptions", el("ul", {}, ...state.sols.assumptions.map((a) => el("li", {}, a)))) : "",
    state.sols ? infoSection("Solutions in water: references", el("ul", { class: "refs" }, ...state.sols.references.map((r) => el("li", {}, r)))) : "");
}

// --- Calculator and product pickers ----------------------------------------------

function calcPicker(c, onpick = select) {
  const groups = [...new Set(state.calcs.map((x) => x.category))];
  return el("select", { class: "calc-picker", "aria-label": "Calculator", onchange: (e) => onpick(e.target.value) },
    ...groups.map((g) => el("optgroup", { label: g },
      ...state.calcs.filter((x) => x.category === g).map((x) => el("option", { value: x.id, selected: x.id === c.id }, x.name)))));
}

function presetPicker(c) {
  if (!c.presets?.length) return "";
  const current = c.presets.find(presetMatches);
  return el("div", {},
    el("label", { class: "solve", for: "preset" }, c.preset_label || "Product"),
    el("select", { id: "preset", onchange: (e) => {
      const p = c.presets.find((x) => x.id === e.target.value);
      if (!p) return;
      Object.assign(state.values, presetValues(p));
      if (state.solveFor in p.values) state.solveFor = c.variables.find((v) => !(v.key in p.values)).key;
      render();
    } },
      ...c.presets.map((p) => el("option", { value: p.id, selected: p === current }, p.name)),
      el("option", { value: "", selected: !current }, c.preset_custom || "Custom")));
}

// --- Table (spreadsheet) --------------------------------------------------------------
// One calculator, one unknown, a row per case. Columns are its inputs (a unit per column;
// a cell may also carry its own unit, e.g. "25 psig"), the result, and every calculated
// extra. Paste from Excel/Sheets, fill a series, load saved runs, download CSV.

const GRID_MAX = 500;
const gridStore = (id) => `cheme-grid:${id}`;
const isChoice = (x) => x.kind === "choice";

function gridColumns(c) {
  return [...c.variables.map((v) => ({ key: v.key, label: v.symbol, name: v.name, units: v.units, variable: true })),
    ...(c.conditions || []).map((x) => ({ key: x.key, label: x.symbol || x.name, name: x.name, units: x.units,
      choice: isChoice(x), labels: x.labels, optional: true }))];
}

function newGrid(c, solveFor) {
  const vals = { ...conditionDefaults(c), ...(c.presets?.length ? presetValues(c.presets[0]) : {}) };
  const units = {};
  const row = {};
  for (const col of gridColumns(c)) {
    units[col.key] = col.choice ? "" : (vals[col.key]?.unit || (col.variable ? c.variables.find((v) => v.key === col.key).default_unit : col.units[0]));
    if (col.choice) row[col.key] = vals[col.key]?.unit || col.units[0];
    else if (vals[col.key]?.value) row[col.key] = vals[col.key].value;
  }
  return { calc: c.id, solveFor: solveFor || (c.solvable?.[0] ?? c.variables[0].key), units, rows: [row], extras: true };
}

function loadGrid(c) {
  try {
    const g = JSON.parse(localStorage.getItem(gridStore(c.id)));
    if (g && Array.isArray(g.rows) && c.variables.some((v) => v.key === g.solveFor)) {
      g.units = { ...newGrid(c).units, ...g.units };
      return g;
    }
  } catch { /* fall through */ }
  return newGrid(c);
}

function storeGrid() {
  const g = state.grid;
  try { localStorage.setItem(gridStore(g.calc), JSON.stringify({ ...g, results: undefined, shownExtras: undefined })); localStorage.setItem("cheme-grid-last", g.calc); }
  catch { /* storage full or private mode: the table still works this visit */ }
}

// "25", "1.2e3", "1,000", "25 psig", "300 °C" -> { value, unit }; "" -> null; else { bad }.
function parseCell(text, unit) {
  const s = String(text ?? "").trim();
  if (!s) return null;
  const m = s.match(/^([-+]?(?:\d[\d,]*\.?\d*|\.\d+)(?:[eE][-+]?\d+)?)\s*(.*)$/);
  if (!m) return { bad: `“${s}” is not a number` };
  const u = m[2].trim().replace(/^°([CFR])$/, "deg$1").replace(/^%$/, "percent").replaceAll("²", "**2").replaceAll("³", "**3");
  return { value: Number(m[1].replaceAll(",", "")), unit: u || unit };
}

// loadSaved: start a fresh table of this calculator's saved runs, solved for `solveFor`.
async function showTable(id, { loadSaved = false, solveFor } = {}) {
  setTab("table");
  const c = state.calcs.find((x) => x.id === (id || state.grid?.calc || localStorage.getItem("cheme-grid-last"))) || state.calcs[0];
  if (loadSaved) state.grid = newGrid(c, solveFor);
  else if (state.grid?.calc !== c.id) state.grid = loadGrid(c);
  renderGrid();
  if (loadSaved) await gridLoadSaved();
  gridSolve();
}

function renderGrid() {
  const g = state.grid;
  const c = state.calcs.find((x) => x.id === g.calc);
  const cols = gridColumns(c);
  const editable = cols.filter((col) => col.key !== g.solveFor);
  const focus = document.activeElement?.dataset?.r != null
    ? { r: document.activeElement.dataset.r, c: document.activeElement.dataset.c, pos: document.activeElement.selectionStart } : null;

  const changed = () => { storeGrid(); gridSolve(); };
  const extrasKeys = gridExtrasKeys(g);
  g.shownExtras = extrasKeys.join("\n");

  const head = el("tr", {}, el("th", { class: "rn" }, "#"), ...cols.map((col) => {
    const solved = col.key === g.solveFor;
    const unit = col.choice ? "" : el("select", { "aria-label": `${col.name} unit`, onchange: (e) => { g.units[col.key] = e.target.value; renderGrid(); changed(); } },
      ...col.units.map((u) => el("option", { value: u, selected: u === g.units[col.key] }, unitText(u))));
    return el("th", { class: solved ? "solved" : col.optional ? "opt" : false, title: col.name },
      el("b", {}, col.label), el("span", { class: "row-name" }, " " + col.name + (solved ? " (result)" : col.optional ? " (optional)" : "")), unit);
  }), ...extrasKeys.map((k) => el("th", { class: "calc" }, k === "regime" ? "Regime" : k)));

  const move = (r, ci, dr) => { const n = $(`[data-r="${r + dr}"][data-c="${ci}"]`); if (n) { n.focus(); n.select?.(); } };
  const body = g.rows.map((row, r) => {
    const res = g.results?.[r];
    const cells = cols.map((col) => {
      if (col.key === g.solveFor) {
        const text = !res ? "" : res.error ? res.error : fmt(res.value);
        return el("td", { id: `gr-${r}`, class: res?.error ? "solved err" : "solved", title: res?.error || false }, text);
      }
      const ci = editable.indexOf(col);
      if (col.choice) {
        return el("td", {}, el("select", { "data-r": r, "data-c": ci, "aria-label": `${col.name}, row ${r + 1}`,
          onchange: (e) => { row[col.key] = e.target.value; changed(); } },
        ...col.units.map((u) => el("option", { value: u, selected: u === row[col.key] }, col.labels[u] || u))));
      }
      const p = parseCell(row[col.key], g.units[col.key]);
      return el("td", {}, el("input", { type: "text", inputmode: "decimal", value: row[col.key] ?? "", "data-r": r, "data-c": ci,
        class: p?.bad ? "bad" : false, "aria-label": `${col.name}, row ${r + 1}`,
        oninput: (e) => { row[col.key] = e.target.value; e.target.classList.toggle("bad", !!parseCell(e.target.value)?.bad); changed(); },
        onkeydown: (e) => {
          if (e.key === "Enter" || e.key === "ArrowDown") { e.preventDefault(); if (r === g.rows.length - 1 && e.key === "Enter") gridAddRow(); move(r, ci, 1); }
          else if (e.key === "ArrowUp") { e.preventDefault(); move(r, ci, -1); }
        },
        onpaste: (e) => gridPaste(e, r, ci, editable) }));
    });
    return el("tr", { class: res?.error ? "err" : false },
      el("th", { class: "rn" }, el("span", {}, r + 1),
        el("div", { class: "acts" },
          el("button", { type: "button", title: "Open in calculator", "aria-label": `Open row ${r + 1} in the calculator`,
            onclick: () => gridOpenRow(row) }, "↗"),
          el("button", { type: "button", class: "danger", title: "Delete row", "aria-label": `Delete row ${r + 1}`,
            onclick: () => { g.rows.splice(r, 1); if (!g.rows.length) g.rows.push({}); g.results = null; renderGrid(); changed(); } }, "✕"))),
      ...cells, ...extrasKeys.map((k, j) => el("td", { id: `ge-${r}-${j}`, class: "calc" }, res?.extras?.[k] ?? "")));
  });

  const solveSelect = el("select", { id: "grid-solve", onchange: (e) => {
    // Keep the old results as inputs, so switching the unknown back-solves the same cases.
    g.rows.forEach((row, r) => { const x = g.results?.[r]; if (x && !x.error) row[g.solveFor] = String(Number(x.value.toPrecision(10))); });
    g.solveFor = e.target.value; g.results = null; renderGrid(); changed();
  } },
    ...c.variables.filter((v) => !c.solvable || c.solvable.includes(v.key))
      .map((v) => el("option", { value: v.key, selected: v.key === g.solveFor }, `${v.symbol} — ${v.name}`)));
  const presets = c.presets?.length ? el("select", { "aria-label": "Apply preset to every row", onchange: (e) => {
    const p = c.presets.find((x) => x.id === e.target.value);
    if (!p) return;
    for (const row of g.rows) for (const [k, x] of Object.entries(p.values)) if (k !== g.solveFor) row[k] = x.unit === g.units[k] ? String(x.value) : `${x.value} ${x.unit}`;
    renderGrid(); changed();
  } }, el("option", { value: "" }, `${c.preset_label || "Preset"}: apply to every row…`), ...c.presets.map((p) => el("option", { value: p.id }, p.name))) : "";

  const msg = el("span", { id: "grid-msg", class: "muted" });
  $("#calc").replaceChildren(el("div", { class: "card grid-card" },
    calcPicker(c, (id) => showTable(id)),
    el("p", { class: "equation" }, c.equation),
    el("p", { class: "muted" }, "A row per case. Type or paste numbers (from Excel or Sheets too); a cell can carry its own unit, e.g. “25 psig”. Enter moves down."),
    el("div", { class: "grid-tools" },
      el("label", { class: "solve", for: "grid-solve" }, "Solve for"), solveSelect, presets),
    el("div", { class: "table-wrap" }, el("table", { class: "grid" }, el("thead", {}, head), el("tbody", {}, ...body))),
    el("div", { class: "actions grid-actions" },
      el("button", { type: "button", onclick: () => { gridAddRow(); renderGrid(); changed(); move(g.rows.length - 2, 0, 1); } }, "+ Row"),
      el("button", { type: "button", onclick: () => gridFillForm(editable) }, "Fill series…"),
      state.user ? el("button", { type: "button", onclick: async () => { await gridLoadSaved(); gridSolve(); } }, "Load saved") : "",
      el("button", { type: "button", class: "primary", onclick: () => gridDownload(c, cols, extrasKeys) }, "Download CSV"),
      el("button", { type: "button", class: "danger", onclick: () => {
        if (!confirm("Clear the table?")) return;
        state.grid = newGrid(c, g.solveFor); renderGrid(); storeGrid(); gridSolve();
      } }, "Clear"),
      el("label", { class: "check" }, el("input", { type: "checkbox", checked: g.extras,
        onchange: (e) => { g.extras = e.target.checked; renderGrid(); storeGrid(); } }), " Show calculated values")),
    el("div", { id: "grid-fill" }), msg));
  if (focus) { const n = $(`[data-r="${focus.r}"][data-c="${focus.c}"]`); if (n) { n.focus(); try { n.setSelectionRange(focus.pos, focus.pos); } catch { /* select */ } } }
}

function gridAddRow() {
  const g = state.grid;
  if (g.rows.length >= GRID_MAX) return;
  g.rows.push({ ...g.rows[g.rows.length - 1] });  // a new row starts as a copy of the last, like filling down
}

function gridPaste(e, r, ci, editable) {
  const text = e.clipboardData?.getData("text/plain") ?? "";
  if (!/[\t\n]/.test(text.trim())) return;  // a single value: let the input take it
  e.preventDefault();
  const g = state.grid;
  const lines = text.replace(/\r/g, "").replace(/\n+$/, "").split("\n").map((l) => l.split("\t"));
  lines.forEach((cells, i) => {
    const row = r + i;
    if (row >= GRID_MAX) return;
    while (g.rows.length <= row) g.rows.push({ ...g.rows[g.rows.length - 1] });
    cells.forEach((val, j) => {
      const col = editable[ci + j];
      if (!col) return;
      const v = val.trim();
      if (col.choice) {
        const id = col.units.find((u) => u === v || (col.labels[u] || "").toLowerCase() === v.toLowerCase());
        if (id) g.rows[row][col.key] = id;
      } else g.rows[row][col.key] = v;
    });
  });
  renderGrid(); storeGrid(); gridSolve();
}

function gridFillForm(editable) {
  const g = state.grid;
  const box = $("#grid-fill");
  if (box.childElementCount) { box.replaceChildren(); return; }
  const cols = editable.filter((x) => !x.choice);
  const col = el("select", { "aria-label": "Column" }, ...cols.map((x) => el("option", { value: x.key }, `${x.label} · ${x.name}`)));
  const num = (ph, v) => el("input", { type: "number", inputmode: "decimal", step: "any", placeholder: ph, "aria-label": ph, value: v });
  const from = num("From", ""), to = num("To", ""), n = num("Rows", "11");
  const err = el("span", { class: "error" });
  box.replaceChildren(el("div", { class: "fill" },
    el("p", { class: "muted" }, "Evenly spaced values down one column, starting at row 1. Other columns keep their values (new rows copy the last)."),
    col, from, to, n,
    el("button", { type: "button", class: "primary", onclick: () => {
      const a = Number(from.value), b = Number(to.value), k = Math.round(Number(n.value));
      if (from.value === "" || to.value === "" || !(k >= 2 && k <= GRID_MAX)) { err.textContent = `Give From, To and 2–${GRID_MAX} rows.`; return; }
      while (g.rows.length < k) g.rows.push({ ...g.rows[g.rows.length - 1] });
      g.rows.length = k;
      for (let i = 0; i < k; i++) g.rows[i][col.value] = String(Number((a + (b - a) * i / (k - 1)).toPrecision(10)));
      g.results = null;
      renderGrid(); storeGrid(); gridSolve();
    } }, "Fill"), err));
}

async function gridLoadSaved() {
  const g = state.grid;
  const msg = $("#grid-msg");
  let items;
  try { items = await api(`/api/calculations?calculator=${encodeURIComponent(g.calc)}`); } catch (err) { msg.textContent = err.message; return; }
  if (!items.length) { msg.textContent = "Nothing saved for this calculator yet."; return; }
  const rows = items.slice().reverse().map((it) => {  // oldest first, like rows added over time
    const row = {};
    const c = state.calcs.find((x) => x.id === g.calc);
    for (const [k, x] of Object.entries({ ...it.inputs, [it.solve_for]: it.result })) {
      if ((c.conditions || []).some((y) => y.key === k && isChoice(y))) row[k] = x.unit;
      else row[k] = x.unit === g.units[k] || !x.unit ? String(x.value) : `${x.value} ${x.unit}`;
    }
    return row;
  });
  const blank = g.rows.length === 1 && g.results?.[0]?.value == null;  // only the starting row, unsolved
  g.rows = (blank ? rows : [...g.rows, ...rows]).slice(0, GRID_MAX);
  g.results = null;
  renderGrid(); storeGrid();
  $("#grid-msg").textContent = `Loaded ${rows.length} saved calculation${rows.length === 1 ? "" : "s"}.`;
}

function gridOpenRow(row) {
  const g = state.grid;
  const c = state.calcs.find((x) => x.id === g.calc);
  const values = { [g.solveFor]: { unit: g.units[g.solveFor] } };
  for (const col of gridColumns(c)) {
    if (col.key === g.solveFor) continue;
    if (col.choice) { values[col.key] = { value: "", unit: row[col.key] }; continue; }
    const p = parseCell(row[col.key], g.units[col.key]);
    if (p && !p.bad) values[col.key] = { value: String(p.value), unit: p.unit };
  }
  state.view = "calc";
  select(c.id, { solveFor: g.solveFor, values });
}

let gridTimer, gridSeq = 0;
function gridSolve() {
  clearTimeout(gridTimer);
  gridTimer = setTimeout(doGridSolve, 250);
}

async function doGridSolve() {
  const g = state.grid;
  if (!g || !$("table.grid")) return;
  const c = state.calcs.find((x) => x.id === g.calc);
  const cols = gridColumns(c).filter((col) => col.key !== g.solveFor);
  const results = g.rows.map(() => null);
  const send = [], at = [];
  g.rows.forEach((row, i) => {
    if (cols.every((col) => col.choice || !String(row[col.key] ?? "").trim())) return;  // empty row
    const inputs = {};
    for (const col of cols) {
      if (col.choice) { inputs[col.key] = { value: 0, unit: row[col.key] || col.units[0] }; continue; }
      const p = parseCell(row[col.key], g.units[col.key]);
      if (p?.bad) { results[i] = { error: `${col.label}: ${p.bad}` }; return; }
      if (!p) { if (!col.optional) { results[i] = { error: `Missing ${col.name.toLowerCase()}` }; return; } continue; }
      inputs[col.key] = p;
    }
    send.push(inputs); at.push(i);
  });
  const seq = ++gridSeq;
  if (send.length) {
    try {
      const r = await api(`/api/calculators/${g.calc}/table`, { method: "POST",
        body: { solve_for: g.solveFor, rows: send, output_unit: g.units[g.solveFor] } });
      r.results.forEach((x, j) => { results[at[j]] = x; });
    } catch (err) {
      if (seq !== gridSeq) return;
      const m = $("#grid-msg");
      if (m) { m.className = "error"; m.textContent = err.message; }
      return;
    }
  }
  if (seq !== gridSeq || state.grid !== g) return;  // a newer edit is already solving
  g.results = results;
  const m = $("#grid-msg");
  if (m?.className === "error") { m.className = "muted"; m.textContent = ""; }
  // Same columns: update the result cells in place, so the cell being typed in keeps focus
  // (re-creating inputs can close a phone's keyboard). New extra columns: redraw the table.
  const keys = gridExtrasKeys(g);
  if (keys.join("\n") !== g.shownExtras || g.rows.some((_, r) => !$(`#gr-${r}`))) { renderGrid(); return; }
  results.forEach((res, r) => {
    const td = $(`#gr-${r}`);
    td.textContent = !res ? "" : res.error ? res.error : fmt(res.value);
    td.className = res?.error ? "solved err" : "solved";
    if (res?.error) td.title = res.error; else td.removeAttribute("title");
    td.parentElement.classList.toggle("err", !!res?.error);
    keys.forEach((k, j) => { $(`#ge-${r}-${j}`).textContent = res?.extras?.[k] ?? ""; });
  });
}

const gridExtrasKeys = (g) => g.extras ? [...new Set((g.results || []).flatMap((r) => Object.keys(r?.extras || {})))] : [];

const csvCell = (v) => { const s = String(v ?? ""); return /[",\r\n]/.test(s) ? `"${s.replaceAll('"', '""')}"` : s; };

function gridDownload(c, cols, extrasKeys) {
  const g = state.grid;
  const head = ["Row", ...cols.flatMap((col) => col.choice ? [col.name] : [`${col.label} · ${col.name}`, `${col.label} unit`]),
    ...extrasKeys.map((k) => k === "regime" ? "Regime" : k), "Error"];
  const lines = [head];
  g.rows.forEach((row, i) => {
    const res = g.results?.[i];
    lines.push([i + 1, ...cols.flatMap((col) => {
      if (col.choice) return [col.labels[row[col.key]] || row[col.key] || ""];
      if (col.key === g.solveFor) return res && !res.error ? [Number(res.value.toPrecision(12)), res.unit] : ["", g.units[col.key]];
      const p = parseCell(row[col.key], g.units[col.key]);
      return p && !p.bad ? [p.value, p.unit] : [row[col.key] ?? "", ""];
    }), ...extrasKeys.map((k) => res?.extras?.[k] ?? ""), res?.error || ""]);
  });
  const blob = new Blob(["\ufeff" + lines.map((l) => l.map(csvCell).join(",")).join("\r\n") + "\r\n"], { type: "text/csv;charset=utf-8" });
  const a = el("a", { href: URL.createObjectURL(blob), download: `cheme-table-${c.id}-${new Date().toISOString().slice(0, 10)}.csv` });
  document.body.append(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(a.href), 10000);
}

// --- Saving ---------------------------------------------------------------------

function setResult(r) {
  state.result = r;
  const btn = $("#save-btn");
  if (btn) btn.disabled = !r;
}

function saveBox() {
  if (!state.user) {
    return el("p", { class: "muted save-hint" },
      el("a", { href: "#account", onclick: (e) => { e.preventDefault(); showAccount(); } }, "Sign in"),
      " to save calculations.");
  }
  const name = el("input", { id: "save-name", type: "text", placeholder: "Name (optional; default: date and time)", maxlength: 200,
    "aria-label": "Calculation name" });
  const msg = el("span", { class: "muted", id: "save-msg" });
  const btn = el("button", { id: "save-btn", class: "primary", disabled: !state.result, onclick: async () => {
    if (!state.result) return;
    btn.disabled = true;
    try {
      const c = state.current;
      await api("/api/calculations", { method: "POST", body: {
        calculator: c.id, solve_for: state.solveFor, inputs: state.result.inputs,
        output_unit: state.result.output_unit, fluid: state.fluidSource,
        name: name.value.trim() || new Date().toLocaleString([], { dateStyle: "medium", timeStyle: "short" }),
      } });
      name.value = "";
      msg.className = "muted"; msg.textContent = "Saved.";
    } catch (err) {
      msg.className = "error"; msg.textContent = err.message;
    } finally { btn.disabled = !state.result; }
  } }, "Save");
  return el("div", { class: "save" }, name, btn, msg);
}

async function showSaved() {
  setTab("saved");
  const main = $("#calc");
  if (!state.user) {
    main.replaceChildren(el("div", { class: "card" }, el("p", {}, "Sign in to see your saved calculations."),
      el("button", { class: "primary", onclick: () => showAccount() }, "Sign in")));
    return;
  }
  main.replaceChildren(el("p", { class: "muted" }, "Loading…"));
  let items;
  try { items = await api("/api/calculations"); } catch (err) {
    main.replaceChildren(el("p", { class: "status error" }, err.message)); return;
  }
  if (!items.length) {
    main.replaceChildren(el("div", { class: "card" }, el("p", { class: "muted" },
      "Nothing saved yet. Run a calculation and tap Save.")));
    return;
  }
  main.replaceChildren(el("div", { class: "saved-top" },
    el("a", { class: "button", href: "/api/calculations.csv", download: "" }, "Download all as CSV")), savedTable(items));
}

const savedOpen = new Set();  // calculator ids whose saved group is expanded (this visit only)

// Saved calculations: one comparison table per calculator. Each saved calculation is a column
// (newest on the left); rows are every variable, so runs line up side by side. Scrolls sideways.
function savedTable(items) {
  const order = (id) => { const i = state.calcs.findIndex((c) => c.id === id); return i < 0 ? 1e9 : i; };
  const groups = new Map();
  for (const it of [...items].sort((a, b) => order(a.calculator) - order(b.calculator))) {
    if (!groups.has(it.calculator)) groups.set(it.calculator, []);
    groups.get(it.calculator).push(it);
  }
  return el("div", { class: "saved-groups" }, ...[...groups].map(([id, cols]) => {
    const calc = state.calcs.find((c) => c.id === id);
    // Collapsed until tapped; stays open across Rename/Delete refreshes.
    return el("details", { class: "card saved-group", open: savedOpen.has(id),
      ontoggle: (e) => { e.target.open ? savedOpen.add(id) : savedOpen.delete(id); } },
      el("summary", {}, el("span", { class: "saved-title" }, calc?.name || id),
        el("span", { class: "muted" }, `${calc?.category ? calc.category + " · " : ""}${cols.length} saved`)),
      calc ? el("p", { class: "muted saved-eq" }, calc.equation) : "",
      el("div", { class: "table-wrap" }, compareTable(cols, calc)),
      el("p", { class: "muted saved-legend" }, "Shaded = the value solved for. ● = differs between saves. ✎ rename, ✕ delete."),
      el("div", { class: "actions saved-export" },
        calc ? el("button", { type: "button", onclick: () => showTable(id, { loadSaved: true, solveFor: cols[0].solve_for }) }, "Open in Table") : "",
        el("a", { class: "button", href: `/api/calculations.csv?calculator=${encodeURIComponent(id)}`, download: "" }, "Download CSV")));
  }));
}

const noUnit = (u) => !u || u === "dimensionless";
const qty = (x, unit) => `${fmt(x)}${noUnit(unit) ? "" : " " + unitText(unit)}`;

function compareTable(cols, calc) {
  // Each column's value for a row key: the solved-for result, an input, or a condition.
  const cell = (it, key) => {
    if (key === it.solve_for) return { text: qty(it.result.value, it.result.unit), solved: true };
    const x = it.inputs[key];
    if (!x) return { text: "" };
    const cond = calc?.conditions?.find((y) => y.key === key);
    if (cond?.kind === "choice") return { text: cond.labels[x.unit] || x.unit, wrap: true };
    return { text: qty(x.value, x.unit) };
  };
  const varRows = (calc?.variables || []).map((v) => ({ key: v.key, label: v.symbol, title: v.name }));
  const used = (key) => cols.some((it) => it.inputs[key] || it.solve_for === key);
  const condRows = (calc?.conditions || []).filter((x) => used(x.key))
    .map((x) => ({ key: x.key, label: x.symbol || x.name, title: x.name }));
  // Inputs from a calculator that no longer lists them still show, by key.
  const known = new Set([...varRows, ...condRows].map((r) => r.key));
  const extra = [...new Set(cols.flatMap((it) => [it.solve_for, ...Object.keys(it.inputs)]))]
    .filter((k) => !known.has(k)).map((k) => ({ key: k, label: k, title: k }));

  const row = (r, cells, cls = "") => {
    const differs = new Set(cells.map((c) => c.text)).size > 1;  // highlight what changes between runs
    return el("tr", { class: [cls, differs && cols.length > 1 ? "differs" : ""].join(" ").trim() || false },
      el("th", { scope: "row", title: r.title }, el("b", {}, r.label), r.title ? el("span", { class: "row-name" }, " " + r.title) : ""),
      ...cells.map((c) => el("td", { class: [c.solved ? "solved" : "", c.wrap ? "wrap" : ""].join(" ").trim() || false }, c.text)));
  };
  const valueRows = [...varRows, ...condRows, ...extra].map((r) => row(r, cols.map((it) => cell(it, r.key))));
  const opt = (label, fn) => cols.some(fn)
    ? row({ label, title: "" }, cols.map((it) => ({ text: fn(it) || "" })), "meta") : "";

  // Everything else the calculator computed (co-products, gas volumes, per-effect results, regime…).
  const extraKeys = [...new Set(cols.flatMap((it) => Object.keys(it.result.extras || {})))];
  const extrasRows = extraKeys.map((k) => row({ label: k === "regime" ? "Regime" : k, title: "" },
    cols.map((it) => ({ text: it.result.extras?.[k] ?? "", wrap: true })), "calc"));
  const section = (label) => el("tr", { class: "section" }, el("th", { scope: "rowgroup" }, label),
    el("td", { colspan: cols.length }));

  return el("table", { class: "saved-cmp" },
    el("thead", {},
      el("tr", {}, el("th", { class: "corner" }),
        ...cols.map((it) => el("th", { scope: "col" },
          el("div", { class: "col-title" }, it.name),
          el("div", { class: "muted small" }, savedWhen(it))))),
      el("tr", { class: "acts" }, el("th", { class: "corner" }), ...cols.map((it) => el("td", {}, actions(it, calc))))),
    el("tbody", {}, ...valueRows,
      extrasRows.length ? section("Calculated") : "", ...extrasRows,
      opt("Fluid", (it) => it.fluid && fluidText(it.fluid, calc)),
      opt("Notes", (it) => it.notes)));
}

function savedWhen(item) {
  const d = new Date(item.updated_at);
  return d.toLocaleString([], { month: "short", day: "numeric", hour: "numeric", minute: "2-digit",
    year: d.getFullYear() === new Date().getFullYear() ? undefined : "numeric" });
}

function actions(item, calc) {
  // Compact: Open spelled out, Rename and Delete as symbols (names in the tooltip and for screen readers).
  const btn = (label, cls, onclick, text = label) => el("button", { type: "button", class: cls || false,
    title: label, "aria-label": `${label} “${item.name}”`, onclick }, text);
  return el("div", { class: "acts" },
    calc ? btn("Open", "primary", () => openSaved(item)) : "",
    btn("Rename", "", async () => {
      const name = prompt("Rename", item.name);
      if (!name || !name.trim()) return;
      await api(`/api/calculations/${item.id}`, { method: "PATCH", body: { name } }).catch((e) => alert(e.message));
      showSaved();
    }, "✎"),
    btn("Delete", "danger", async () => {
      if (!confirm(`Delete “${item.name}”?`)) return;
      await api(`/api/calculations/${item.id}`, { method: "DELETE" }).catch((e) => alert(e.message));
      showSaved();
    }, "✕"));
}

function openSaved(item) {
  const values = {};
  for (const [k, x] of Object.entries(item.inputs)) values[k] = { value: String(x.value), unit: x.unit };
  values[item.solve_for] = { unit: item.output_unit };
  state.view = "calc";
  select(item.calculator, { solveFor: item.solve_for, values, fluid: item.fluid });
}

// --- Account ----------------------------------------------------------------------

function showAccount() {
  setTab("account");
  const main = $("#calc");
  const msg = el("p", { class: "status" });
  const fail = (err) => { msg.className = "status error"; msg.textContent = err.message; };

  if (state.user) {
    const cur = el("input", { type: "password", autocomplete: "current-password", placeholder: "Current password" });
    const nw = el("input", { type: "password", autocomplete: "new-password", placeholder: "New password (8+ characters)" });
    main.replaceChildren(el("div", { class: "card form" },
      el("p", {}, "Signed in as ", el("strong", {}, state.user.username), state.user.is_admin ? " (admin)" : ""),
      el("button", { class: "primary", onclick: async () => {
        await api("/api/auth/logout", { method: "POST" }).catch(() => {});
        await refreshUser(); showAccount();
      } }, "Sign out"),
      el("h2", {}, "Change password"), cur, nw,
      el("button", { onclick: async () => {
        try {
          await api("/api/auth/password", { method: "POST", body: { current_password: cur.value, new_password: nw.value } });
          cur.value = nw.value = ""; msg.className = "status"; msg.textContent = "Password changed.";
        } catch (err) { fail(err); }
      } }, "Change password"),
      msg));
    return;
  }

  const user = el("input", { type: "text", autocomplete: "username", autocapitalize: "none", placeholder: "Username",
    "aria-label": "Username" });
  const pw = el("input", { type: "password", autocomplete: "current-password", placeholder: "Password",
    "aria-label": "Password" });
  const go = (path) => async (e) => {
    e?.preventDefault();
    try {
      await api(path, { method: "POST", body: { username: user.value.trim(), password: pw.value } });
      await refreshUser();
      select(state.current?.id || state.calcs[0].id, state.current && { solveFor: state.solveFor, values: state.values });
    } catch (err) { fail(err); }
  };
  main.replaceChildren(el("form", { class: "card form", onsubmit: go("/api/auth/login") },
    el("h2", {}, "Sign in"),
    el("p", { class: "muted" }, "Sign in to save calculations and see them on any device."),
    user, pw,
    el("button", { class: "primary", type: "submit" }, "Sign in"),
    state.signupOpen ? el("button", { type: "button", onclick: go("/api/auth/signup") }, "Create account") : "",
    state.signupOpen ? el("p", { class: "muted" }, "New here? Enter a username and a password (8+ characters), then tap Create account.") : "",
    msg));
}

// A new version takes over as soon as its service worker installs (skipWaiting + claim). Reload
// right away if the page has just opened; later, offer a reload instead of interrupting typing.
const OPENED = Date.now();
if ("serviceWorker" in navigator) {
  const hadController = !!navigator.serviceWorker.controller;
  navigator.serviceWorker.register("/sw.js").then((reg) => reg.update()).catch(() => {});
  navigator.serviceWorker.addEventListener("controllerchange", () => {
    if (!hadController) return;  // first visit: nothing old to replace
    if (Date.now() - OPENED < 8000) { location.reload(); return; }
    if ($("#update-bar")) return;
    document.body.append(el("div", { id: "update-bar", class: "update-bar" }, "A new version of ChemE-Calc is ready. ",
      el("button", { type: "button", onclick: () => location.reload() }, "Reload")));
  });
}
init();
