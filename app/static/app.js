"use strict";

const state = { calcs: [], current: null, solveFor: null, values: {} };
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

async function init() {
  try {
    const res = await fetch("/api/calculators");
    state.calcs = await res.json();
  } catch {
    $("#calc").innerHTML = '<p class="status error">Can\'t reach the server. Calculations need a connection.</p>';
    return;
  }
  const tabs = $("#tabs");
  for (const c of state.calcs) {
    tabs.append(el("button", { role: "tab", "data-id": c.id, onclick: () => select(c.id) }, c.name));
  }
  select(location.hash.slice(1) || state.calcs[0].id);
}

function select(id) {
  const calc = state.calcs.find((c) => c.id === id) || state.calcs[0];
  state.current = calc;
  state.solveFor = calc.variables[0].key;
  state.values = {};
  history.replaceState(null, "", "#" + calc.id);
  for (const b of document.querySelectorAll("#tabs button")) b.setAttribute("aria-selected", b.dataset.id === calc.id);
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
    if (raw === "") { out.value = ""; status.className = "status"; status.textContent = ""; return; }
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
    status.className = "status";
    status.replaceChildren();
    if (data.extras.regime) status.append("Flow regime: ", el("span", { class: "regime" }, data.extras.regime));
  } catch (err) {
    out.value = "";
    status.className = "status error";
    status.textContent = err.message === "Failed to fetch" ? "Offline: calculations need a connection." : err.message;
  }
}

if ("serviceWorker" in navigator) navigator.serviceWorker.register("/sw.js");
init();
