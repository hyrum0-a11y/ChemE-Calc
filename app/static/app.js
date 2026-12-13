"use strict";

const state = { calcs: [], current: null, solveFor: null, values: {}, result: null, user: null, signupOpen: false };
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
  tabs.append(el("button", { role: "tab", "data-id": "saved", onclick: () => showSaved() }, "Saved"));
  $("#account-btn").addEventListener("click", () => showAccount());
  const h = location.hash.slice(1);
  if (h === "saved") showSaved();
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
