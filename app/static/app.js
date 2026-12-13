"use strict";

const state = { calcs: [], current: null, solveFor: null, values: {}, result: null, user: null, signupOpen: false,
  subs: null, fluid: { substance: "Water", mode: "tp", phase: "liquid", T: { value: "25", unit: "degC" },
    P: { value: "1", unit: "atm" } }, propUnits: {}, propPick: null, sendTo: null };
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

const unitLabel = (u) => u === "dimensionless" ? "—"
  : u.replace(/deg([CFR])/, "°$1").replaceAll("**3", "³").replaceAll("**2", "²").replaceAll("*", "·").replace("lb_mol", "lbmol");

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
  for (const c of state.calcs) {
    tabs.append(el("button", { role: "tab", "data-id": c.id, onclick: () => select(c.id) }, c.name));
  }
  tabs.append(el("button", { role: "tab", "data-id": "properties", onclick: () => showProperties() }, "Properties"));
  tabs.append(el("button", { role: "tab", "data-id": "saved", onclick: () => showSaved() }, "Saved"));
  $("#account-btn").addEventListener("click", () => showAccount());
  const h = location.hash.slice(1);
  if (h === "saved") showSaved();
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
  for (const b of document.querySelectorAll("#tabs button")) b.setAttribute("aria-selected", b.dataset.id === id);
}

function select(id, preset) {
  const calc = state.calcs.find((c) => c.id === id) || state.calcs[0];
  state.current = calc;
  state.solveFor = preset?.solveFor || calc.variables[0].key;
  state.values = preset?.values || {};
  state.result = null;
  setTab(calc.id);
  render();
}

function render() {
  const c = state.current;
  const solveSelect = el("select", { id: "solve-for", onchange: (e) => { state.solveFor = e.target.value; render(); } },
    ...c.variables.map((v) => el("option", { value: v.key, selected: v.key === state.solveFor }, `${v.symbol} — ${v.name}`)));

  const rows = c.variables.map((v) => {
    const target = v.key === state.solveFor;
    const saved = state.values[v.key] || {};
    const input = el("input", {
      id: `in-${v.key}`, type: target ? "text" : "number", inputmode: "decimal", step: "any",
      readonly: target, placeholder: target ? "result" : "enter value", "aria-label": v.name,
      value: target ? "" : saved.value ?? "",
      oninput: (e) => { (state.values[v.key] ||= {}).value = e.target.value; compute(); },
    });
    const unit = el("select", {
      id: `unit-${v.key}`, "aria-label": `${v.name} unit`,
      onchange: (e) => { (state.values[v.key] ||= {}).unit = e.target.value; compute(); },
    }, ...v.units.map((u) => el("option", { value: u, selected: u === (saved.unit || v.default_unit) }, unitLabel(u))));
    return el("div", { class: "row" + (target ? " target" : "") },
      el("span", { class: "name" }, `${v.symbol} · ${v.name}${target ? " (solving)" : ""}`), input, unit);
  });

  $("#calc").replaceChildren(el("div", { class: "card" },
    el("p", { class: "equation" }, c.equation),
    el("p", { class: "muted" }, c.description),
    el("label", { class: "solve", for: "solve-for" }, "Solve for"), solveSelect,
    loadPropsBox(c),
    ...rows,
    el("div", { id: "status", class: "status" }),
    saveBox(),
    el("ul", { class: "notes" }, ...c.notes.map((n) => el("li", {}, n))),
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
  const status = $("#status");
  const out = $(`#in-${state.solveFor}`);
  const inputs = {};
  for (const v of c.variables) {
    if (v.key === state.solveFor) continue;
    const raw = $(`#in-${v.key}`).value;
    if (raw === "") { out.value = ""; status.className = "status"; status.textContent = ""; setResult(null); return; }
    inputs[v.key] = { value: Number(raw), unit: $(`#unit-${v.key}`).value };
  }
  try {
    const res = await fetch(`/api/calculators/${c.id}/solve`, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ solve_for: state.solveFor, inputs, output_unit: $(`#unit-${state.solveFor}`).value }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(typeof data.detail === "string" ? data.detail : "Invalid input");
    out.value = fmt(data.value);
    setResult({ inputs, output_unit: data.unit });
    status.className = "status";
    status.replaceChildren();
    if (data.extras.regime) status.append("Flow regime: ", el("span", { class: "regime" }, data.extras.regime));
  } catch (err) {
    out.value = "";
    setResult(null);
    status.className = "status error";
    status.textContent = err.message === "Failed to fetch" ? "Offline: calculations need a connection." : err.message;
  }
}

// --- Fluid properties ---------------------------------------------------------------

async function loadSubstances() {
  if (!state.subs) state.subs = await api("/api/substances");
  return state.subs;
}

function substanceSelect(onchange) {
  const f = state.fluid;
  const opt = (s) => el("option", { value: s.id, selected: s.id === f.substance }, s.name);
  return el("select", { "aria-label": "Substance", onchange: (e) => { f.substance = e.target.value; onchange(); } },
    el("optgroup", { label: "Common" }, ...state.subs.substances.filter((s) => s.common).map(opt)),
    el("optgroup", { label: "All fluids" }, ...state.subs.substances.filter((s) => !s.common).map(opt)));
}

// State inputs (mode, phase, T, P) shared by the Properties tab and the calculator loader.
function stateInputs(onchange) {
  const f = state.fluid;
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

function fluidRequest(units) {
  const f = state.fluid;
  const num = (x) => x.value === "" ? null : { value: Number(x.value), unit: x.unit };
  return { substance: f.substance, mode: f.mode, phase: f.phase, T: num(f.T), P: num(f.P), units };
}

async function showProperties() {
  setTab("properties");
  const main = $("#calc");
  try { await loadSubstances(); } catch (err) {
    main.replaceChildren(el("p", { class: "status error" }, err.message)); return;
  }
  const out = el("div", { id: "props-out" });
  const draw = () => main.replaceChildren(el("div", { class: "card" },
    el("p", { class: "equation" }, "Fluid properties"),
    el("p", { class: "muted" }, "Water/steam (IAPWS-95) and 130+ other fluids, from CoolProp. Pressures are absolute."),
    substanceSelect(update), ...stateInputs((structural) => { if (structural) draw(); update(); }), out));
  let t;
  function update() { clearTimeout(t); t = setTimeout(fetchProps, 150); }
  async function fetchProps() {
    try {
      const r = await api("/api/properties", { method: "POST", body: fluidRequest(state.propUnits) });
      out.replaceChildren(propsTable(r, fetchProps));
    } catch (err) {
      out.replaceChildren(el("p", { class: "status error" }, err.message));
    }
  }
  draw();
  fetchProps();
}

function propsTable(r, refresh) {
  const state_ = r.mode === "tp" ? r.phase
    : `${r.phase} at ${fmt(r.mode === "sat_t" ? r.P.value / 1000 : r.T.value - 273.15)} ${r.mode === "sat_t" ? "kPa" : "°C"}`;
  // Properties some calculator can use get a checkbox; checked ones can be sent to an equation.
  const linkable = new Set(state.calcs.flatMap((c) => c.variables.map((v) => v.property).filter(Boolean)));
  state.propPick ||= new Set(linkable);
  const send = sendBox(r, linkable);
  const rows = Object.entries(r.properties).map(([key, p]) => el("tr", {},
    el("td", { class: "pick" }, linkable.has(key) && p.value != null
      ? el("input", { type: "checkbox", "aria-label": `Send ${p.name}`, checked: state.propPick.has(key),
          onchange: (e) => { e.target.checked ? state.propPick.add(key) : state.propPick.delete(key); send.refresh(); } })
      : ""),
    el("th", { scope: "row" }, p.name, " ", el("span", { class: "muted" }, p.symbol)),
    el("td", { class: "num" }, p.value == null ? "—" : fmt(p.value)),
    el("td", {}, p.units.length > 1
      ? el("select", { "aria-label": `${p.name} unit`, onchange: (e) => { state.propUnits[key] = e.target.value; refresh(); } },
          ...p.units.map((u) => el("option", { value: u, selected: u === p.unit }, unitLabel(u))))
      : unitLabel(p.unit))));
  return el("div", {},
    el("p", { class: "status" }, "Phase: ", el("span", { class: "regime" }, state_)),
    ...r.warnings.map((w) => el("p", { class: "status error" }, w)),
    send,
    el("table", { class: "props" }, el("tbody", {}, ...rows)),
    el("p", { class: "muted" }, `Source: ${r.source}. “—” means no model for this fluid or state.`));
}

// "Send to an equation": fill the checked properties into a calculator's matching inputs.
function sendBox(r, linkable) {
  const box = el("div", { class: "send" });
  const avail = (key) => state.propPick.has(key) && r.properties[key]?.value != null;
  box.refresh = () => {
    const targets = state.calcs.map((c) => ({ c, vars: c.variables.filter((v) => v.property && avail(v.property)) }))
      .filter((t) => t.vars.length);
    if (!targets.length) {
      box.replaceChildren(el("p", { class: "muted" },
        linkable.size ? "Tick a property above (☑) to send it to an equation." : ""));
      return;
    }
    if (!targets.some((t) => t.c.id === state.sendTo)) state.sendTo = targets[0].c.id;
    const pick = targets.find((t) => t.c.id === state.sendTo);
    box.replaceChildren(
      el("label", { class: "solve" }, "Send ticked values to"),
      el("div", { class: "send-row" },
        el("select", { "aria-label": "Equation", onchange: (e) => { state.sendTo = e.target.value; box.refresh(); } },
          ...targets.map((t) => el("option", { value: t.c.id, selected: t.c.id === state.sendTo }, t.c.name))),
        el("button", { type: "button", class: "primary", onclick: () => sendTo(r, pick).catch((err) => {
          box.append(el("p", { class: "status error" }, err.message)); }) }, "Send")),
      el("p", { class: "muted" }, `Fills ${pick.vars.map((v) => v.symbol).join(", ")} in ${pick.c.equation}`));
  };
  box.refresh();
  return box;
}

async function sendTo(r, { c, vars }) {
  // Use each input's default unit unless the table already shows one the calculator offers.
  const units = {};
  for (const v of vars) {
    const p = r.properties[v.property];
    units[v.property] = v.units.includes(p.unit) ? p.unit : v.default_unit;
  }
  let res = r;
  if (vars.some((v) => units[v.property] !== r.properties[v.property].unit)) {
    res = await api("/api/properties", { method: "POST", body: fluidRequest(units) });
  }
  const values = {};
  for (const v of vars) {
    const p = res.properties[v.property];
    values[v.key] = { value: String(Number(p.value.toPrecision(6))), unit: p.unit };
  }
  // Solve for the first input that wasn't filled (keeps e.g. "solve for V" when sending P and T).
  const filled = new Set(vars.map((v) => v.key));
  const solveFor = c.variables.find((v) => !filled.has(v.key))?.key || c.variables[0].key;
  select(c.id, { solveFor, values });
}

// In a calculator: load linked variables (e.g. ρ and μ for Reynolds) from a fluid state.
function loadPropsBox(c) {
  const linked = c.variables.filter((v) => v.property && !STATE_PROPS.has(v.property));
  if (!linked.length) return "";
  const box = el("details", { class: "load-props", open: state.loadOpen || false,
    ontoggle: (e) => { state.loadOpen = e.target.open; if (e.target.open) fill(); } },
    el("summary", {}, `Load ${linked.map((v) => v.symbol).join(", ")} from a fluid`));
  const body = el("div", {});
  const msg = el("p", { class: "status" });
  async function fill() {
    try { await loadSubstances(); } catch (err) { msg.textContent = err.message; return; }
    body.replaceChildren(substanceSelect(() => {}), ...stateInputs((s) => s && fill()),
      el("button", { type: "button", class: "primary", onclick: load }, "Load values"), msg);
  }
  async function load() {
    const targets = linked.filter((v) => v.key !== state.solveFor);
    const units = Object.fromEntries(targets.map((v) => [v.property, $(`#unit-${v.key}`).value]));
    try {
      const r = await api("/api/properties", { method: "POST", body: fluidRequest(units) });
      const missing = [];
      for (const v of targets) {
        const p = r.properties[v.property];
        if (p.value == null) { missing.push(v.name); continue; }
        const val = String(Number(p.value.toPrecision(6)));
        (state.values[v.key] ||= {}).value = val;
        state.values[v.key].unit = p.unit;
        $(`#in-${v.key}`).value = val;
      }
      msg.className = missing.length ? "status error" : "status";
      msg.textContent = missing.length ? `No model for: ${missing.join(", ")}` : `Loaded (${r.phase}).`;
      compute();
    } catch (err) { msg.className = "status error"; msg.textContent = err.message; }
  }
  box.append(body);
  if (state.loadOpen) fill();
  return box;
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
  const name = el("input", { id: "save-name", type: "text", placeholder: "Name this calculation", maxlength: 200,
    "aria-label": "Calculation name" });
  const msg = el("span", { class: "muted", id: "save-msg" });
  const btn = el("button", { id: "save-btn", class: "primary", disabled: !state.result, onclick: async () => {
    if (!state.result) return;
    btn.disabled = true;
    try {
      const c = state.current;
      await api("/api/calculations", { method: "POST", body: {
        calculator: c.id, solve_for: state.solveFor, inputs: state.result.inputs,
        output_unit: state.result.output_unit,
        name: name.value.trim() || `${c.name}: ${c.variables.find((v) => v.key === state.solveFor).symbol}`,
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
  main.replaceChildren(el("ul", { class: "saved" }, ...items.map(savedItem)));
}

function savedItem(item) {
  const calc = state.calcs.find((c) => c.id === item.calculator);
  const v = calc?.variables.find((x) => x.key === item.solve_for);
  const when = new Date(item.updated_at).toLocaleString([], { dateStyle: "medium", timeStyle: "short" });
  const li = el("li", { class: "card" },
    el("div", { class: "saved-head" },
      el("strong", {}, item.name),
      el("span", { class: "muted" }, when)),
    el("p", { class: "saved-result" }, `${v ? v.symbol : item.solve_for} = ${fmt(item.result.value)} ${unitLabel(item.result.unit)}`,
      item.result.extras?.regime ? el("span", { class: "regime" }, item.result.extras.regime) : ""),
    el("p", { class: "muted" }, (calc?.name || item.calculator) + " · " +
      Object.entries(item.inputs).map(([k, x]) => {
        const iv = calc?.variables.find((y) => y.key === k);
        return `${iv ? iv.symbol : k} = ${fmt(x.value)} ${unitLabel(x.unit || iv?.default_unit || "")}`;
      }).join(", ")),
    item.notes ? el("p", { class: "notes-text" }, item.notes) : "",
    el("div", { class: "actions" },
      calc ? el("button", { onclick: () => openSaved(item) }, "Open") : "",
      el("button", { onclick: async () => {
        const name = prompt("Rename", item.name);
        if (!name || !name.trim()) return;
        await api(`/api/calculations/${item.id}`, { method: "PATCH", body: { name } }).catch((e) => alert(e.message));
        showSaved();
      } }, "Rename"),
      el("button", { class: "danger", onclick: async () => {
        if (!confirm(`Delete “${item.name}”?`)) return;
        await api(`/api/calculations/${item.id}`, { method: "DELETE" }).catch((e) => alert(e.message));
        showSaved();
      } }, "Delete")));
  return li;
}

function openSaved(item) {
  const values = {};
  for (const [k, x] of Object.entries(item.inputs)) values[k] = { value: String(x.value), unit: x.unit };
  values[item.solve_for] = { unit: item.output_unit };
  select(item.calculator, { solveFor: item.solve_for, values });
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

if ("serviceWorker" in navigator) navigator.serviceWorker.register("/sw.js");
init();
