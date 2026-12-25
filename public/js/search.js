// Screen 1: Search. Left column: query, options, rank strip, result list. Right column: reader.
import { api, failureText } from "./api.js";
import { h, clear, announce, link, isNarrow, fmt } from "./dom.js";
import { renderStrip, stripSize, yMaxFor } from "./strip.js";
import { flagLabels, metaText, renderReader } from "./reader.js";
import {
  EXAMPLES, MODES, ROLES, ROLE_LABELS, SCENARIO_QUERY, buildHash, navigate, parseHash,
} from "./state.js";

let current = null; // the live view: {key, root, columns, ctx}
let resizeTimer = null;

function searchKey(route) {
  const p = route.params;
  return [p.get("q") ?? "\u0000default", route.role, p.get("r2") || "", p.get("m") || "", p.get("s") || ""].join("|");
}

function baseParams(route) {
  const p = route.params;
  return {
    q: p.get("q") ?? SCENARIO_QUERY,
    r: route.role,
    r2: p.get("r2") || "",
    m: p.get("m") || "",
    s: p.get("s") || "",
  };
}

function hashWith(route, extra) {
  return buildHash(["search"], { ...baseParams(route), ...extra });
}

// ---------------------------------------------------------------- one role's results column
function groupCount(hits) {
  const byDoc = new Map();
  for (const hit of hits) byDoc.set(hit.doc_id, (byDoc.get(hit.doc_id) || 0) + 1);
  return [...byDoc].map(([doc, n]) => `${doc} (${n} ${n === 1 ? "passage" : "passages"})`);
}

function hitItem(hit, role, route, selected) {
  const href = hashWith(route, { p: hit.passage_id, pr: role });
  const flags = flagLabels(hit.flags);
  return h(
    "li",
    { class: "hit", "data-passage-id": hit.passage_id, "data-role": role, "data-selected": selected ? "true" : "false" },
    h("div", { class: "hit-head" },
      link(href, h("span", { class: "hit-title" }, hit.title), " ", h("span", { class: "hit-id" }, hit.doc_id)),
      h("span", { class: "muted small" }, hit.version ? "v" + hit.version : "")),
    h("p", { class: "hit-meta" }, metaText({ page: hit.page, section: hit.section }) || "No page or section"),
    h("p", { class: "hit-snippet" }, hit.snippet),
    h("div", { class: "hit-foot" }, flags, h("span", { class: "score", title: "Ranking score in this mode" }, "score " + fmt(hit.score, 4))),
  );
}

function columnShell(role, compare) {
  const loading = h("p", { class: "status-line", role: "status" }, `Searching as ${ROLE_LABELS[role]}...`);
  const body = h("div", { class: "role-body" }, loading);
  const el = h(
    "section",
    { class: "role-results", "data-role": role, "aria-label": `Results as ${ROLE_LABELS[role]}` },
    compare ? h("h2", {}, ROLE_LABELS[role]) : null,
    body,
  );
  return { role, el, body, resp: null, error: null };
}

function drawColumn(col, route, yMax, selected) {
  clear(col.body);
  if (col.error) {
    const retry = h("button", { type: "button", class: "btn-secondary" }, "Retry");
    retry.addEventListener("click", () => rerun(route, [col.role]));
    col.body.append(h("div", { class: "error-box", role: "alert" }, h("p", {}, failureText(col.error)), retry));
    return;
  }
  const { result } = col.resp;
  const { width, height } = stripSize(col.el);
  col.body.append(renderStrip(result, { width, height, yMax, label: ROLE_LABELS[col.role] }));
  if (result.not_found || result.hits.length === 0) {
    col.body.append(
      h("p", { class: "count-line", "data-count": "0" }, `0 passages shown to ${ROLE_LABELS[col.role]}`),
      h("p", { "data-state": "no-results" }, "Not found in the documents searched. Try other words."),
    );
    return;
  }
  col.body.append(
    h("p", { class: "count-line", "data-count": String(result.hits.length) },
      `${result.hits.length} ${result.hits.length === 1 ? "passage" : "passages"} shown to ${ROLE_LABELS[col.role]}`
      + (result.include_superseded ? ", superseded documents included" : "")),
    h("ol", { class: "hits" }, result.hits.map((hit) => hitItem(hit, col.role, route, selected && selected.id === hit.passage_id && selected.role === col.role))),
  );
}

function diffLine(a, b) {
  const idsA = new Set(a.resp.result.hits.map((x) => x.passage_id));
  const idsB = new Set(b.resp.result.hits.map((x) => x.passage_id));
  const onlyA = a.resp.result.hits.filter((x) => !idsB.has(x.passage_id));
  const onlyB = b.resp.result.hits.filter((x) => !idsA.has(x.passage_id));
  const both = a.resp.result.hits.length - onlyA.length;
  const nameA = ROLE_LABELS[a.role];
  const nameB = ROLE_LABELS[b.role];
  const list = (hits) => (hits.length ? groupCount(hits).join(", ") : "none");
  if (onlyA.length === 0 && onlyB.length === 0) {
    return `Both roles are shown the same ${both} ${both === 1 ? "passage" : "passages"}.`;
  }
  return `Shown to ${nameA} but not to ${nameB}: ${list(onlyA)}. Shown to ${nameB} but not to ${nameA}: ${list(onlyB)}. Shown to both: ${both}.`;
}

// ---------------------------------------------------------------- selection
function selectedFromRoute(route) {
  const id = route.params.get("p");
  const role = ROLES.includes(route.params.get("pr")) ? route.params.get("pr") : route.role;
  return id ? { id, role } : null;
}

function findHit(view, sel) {
  for (const col of view.columns) {
    if (col.role === sel.role && col.resp) {
      const hit = col.resp.result.hits.find((x) => x.passage_id === sel.id);
      if (hit) return { hit, floor: col.resp.result.floor };
    }
  }
  return { hit: null, floor: null };
}

function openSelection(view, route, { focusReader }) {
  let sel = selectedFromRoute(route);
  if (!sel && !isNarrow()) {
    const first = view.columns.find((c) => c.resp && c.resp.result.hits.length);
    if (first) sel = { id: first.resp.result.hits[0].passage_id, role: first.role };
  }
  view.grid.dataset.reading = sel && selectedFromRoute(route) ? "true" : "false";
  for (const li of view.root.querySelectorAll(".hit")) {
    const on = !!sel && li.dataset.passageId === sel.id && li.dataset.role === sel.role;
    li.dataset.selected = on ? "true" : "false";
    const a = li.querySelector("a");
    if (on) a.setAttribute("aria-current", "true");
    else a.removeAttribute("aria-current");
  }
  if (!sel) {
    renderReader(view.reader, {});
    return;
  }
  const { hit, floor } = findHit(view, sel);
  renderReader(view.reader, {
    role: sel.role,
    passageId: sel.id,
    hit,
    floor,
    onBack: () => {
      // The router's hashchange handler runs first, so the list is visible when this one runs.
      window.addEventListener(
        "hashchange",
        () => {
          const a = view.root.querySelector(`.hit[data-passage-id="${CSS.escape(sel.id)}"] a`);
          if (a) a.focus();
        },
        { once: true },
      );
      window.location.hash = hashWith(route, {});
    },
  }).then(() => {
    if (focusReader) {
      const title = view.reader.querySelector("#reader-title");
      if (title) title.focus();
    }
  });
}

// ---------------------------------------------------------------- searching
function paramsFor(route, role) {
  const p = baseParams(route);
  return {
    q: p.q,
    role,
    mode: MODES.includes(p.m) ? p.m : "",
    include_superseded: p.s === "1" ? "true" : "false",
    k: 10,
  };
}

async function runColumns(view, route, only) {
  const cols = only ? view.columns.filter((c) => only.includes(c.role)) : view.columns;
  const token = ++view.token;
  for (const col of cols) {
    clear(col.body);
    col.body.append(h("p", { class: "status-line", role: "status" }, `Searching as ${ROLE_LABELS[col.role]}...`));
    col.resp = null;
    col.error = null;
  }
  view.diff.hidden = true;
  announce("Searching as " + cols.map((c) => ROLE_LABELS[c.role]).join(" and ") + "...");
  view.controller?.abort();
  view.controller = new AbortController();
  await Promise.all(
    cols.map(async (col) => {
      try {
        col.resp = await api.search(paramsFor(route, col.role), view.controller.signal);
      } catch (err) {
        if (err && err.name === "AbortError") return;
        col.error = err;
      }
    }),
  );
  if (token !== view.token || current !== view) return;
  drawAll(view, route);
  const done = view.columns.map((c) => (c.resp ? `${c.resp.result.hits.length} passages shown to ${ROLE_LABELS[c.role]}` : "search failed")).join("; ");
  announce(done);
  openSelection(view, route, { focusReader: false });
}

function drawAll(view, route) {
  const sel = selectedFromRoute(route);
  const yMax = yMaxFor(view.columns.map((c) => c.resp && c.resp.result));
  for (const col of view.columns) drawColumn(col, route, yMax, sel);
  const [a, b] = view.columns;
  if (b && a.resp && b.resp) {
    view.diff.hidden = false;
    view.diff.textContent = diffLine(a, b);
  } else {
    view.diff.hidden = true;
  }
}

function rerun(route, only) {
  if (current) runColumns(current, route, only);
}

// ---------------------------------------------------------------- the screen
export function renderSearch(root, route) {
  const key = searchKey(route);
  if (current && current.root === root && current.key === key && root.dataset.screen === "search") {
    current.route = route;
    for (const col of current.columns) {
      if (col.resp) for (const li of col.el.querySelectorAll(".hit")) li.querySelector("a").href = hashWith(route, { p: li.dataset.passageId, pr: li.dataset.role });
    }
    openSelection(current, route, { focusReader: isNarrow() });
    return;
  }
  current?.controller?.abort();
  clear(root);
  root.dataset.screen = "search";

  const p = baseParams(route);
  const r2 = ROLES.includes(p.r2) && p.r2 !== route.role ? p.r2 : "";
  const compare = !!r2;

  const qInput = h("input", { type: "search", id: "q", name: "q", maxlength: 300, autocomplete: "off", spellcheck: "false", "aria-describedby": "q-hint" });
  qInput.value = p.q;
  const modeSel = h("select", { id: "mode", name: "m" },
    h("option", { value: "" }, "Default for the role"),
    MODES.map((m) => h("option", { value: m }, m)));
  modeSel.value = MODES.includes(p.m) ? p.m : "";
  const sup = h("input", { type: "checkbox", id: "sup", name: "s" });
  sup.checked = p.s === "1";
  const second = h("select", { id: "role2", name: "r2" },
    h("option", { value: "" }, "None"),
    ROLES.filter((r) => r !== route.role).map((r) => h("option", { value: r }, ROLE_LABELS[r])));
  second.value = r2;

  const chips = h("ul", { class: "chips", "aria-label": "Example questions from the evaluation set" },
    EXAMPLES.map((text) => {
      const b = h("button", { type: "button", class: "chip", "data-example": "1" }, text);
      b.addEventListener("click", () => {
        qInput.value = text;
        submit();
      });
      return h("li", {}, b);
    }));

  const form = h("form", { class: "form-grid", role: "search", "aria-label": "Search the documents" },
    h("div", {}, h("label", { for: "q" }, "Question or words"), qInput,
      h("p", { id: "q-hint", class: "small muted" }, "Up to 300 characters. Searched as " + ROLE_LABELS[route.role] + " only.")),
    h("div", { class: "options" },
      h("div", {}, h("label", { for: "mode" }, "Mode"), modeSel),
      h("div", {}, h("label", { for: "role2" }, "Show a second role"), second),
      h("div", { class: "check-row" }, h("label", { for: "sup", class: "inline" }, sup, "Include superseded documents"))),
    h("div", {}, h("button", { type: "submit", class: "btn-primary" }, "Search")));

  const diff = h("p", { class: "diff-line", "data-diff": "1", hidden: true });
  const columns = [columnShell(route.role, compare), ...(compare ? [columnShell(r2, true)] : [])];
  const resultsRegion = h("div", { class: "results-region", id: "results" },
    diff,
    h("div", { class: compare ? "compare-cols" : "" }, columns.map((c) => c.el)));
  const reader = h("div", { id: "reader", "data-reader": "1" });
  const left = h("section", { class: "col-left", "aria-labelledby": "search-title" },
    h("h1", { id: "search-title" }, "Search the documents"),
    h("p", { class: "lede" }, "Ask a question about an invented cold-chain company's documents as one of four roles. Each result shows why it ranked, which documents conflict, and a quote can be checked without a model."),
    form,
    h("p", { class: "small muted" }, "Examples taken from the evaluation questions:"),
    chips,
    resultsRegion);
  const right = h("section", { class: "col-right", "aria-label": "Passage reader" }, reader);
  const grid = h("div", { class: "search-grid" + (compare ? " compare" : ""), "data-reading": "false" }, left, right);
  root.append(grid);

  const view = { key, root, columns, grid, reader, diff, route, token: 0, controller: null };
  current = view;
  renderReader(reader, {});

  function submit() {
    const q = qInput.value.trim();
    const next = {
      q,
      r: route.role,
      r2: second.value,
      m: modeSel.value,
      s: sup.checked ? "1" : "",
    };
    const target = buildHash(["search"], next);
    if (window.location.hash === target) {
      current = null;
      renderSearch(root, parseHash());
    } else {
      window.location.hash = target;
    }
  }
  form.addEventListener("submit", (e) => {
    e.preventDefault();
    submit();
  });
  second.addEventListener("change", submit);
  sup.addEventListener("change", submit);
  modeSel.addEventListener("change", submit);

  if (p.q.trim() === "") {
    clear(resultsRegion);
    resultsRegion.append(
      h("div", { "data-state": "empty" },
        h("p", {}, "Type a question or some words above, or choose one of the examples."),
        h("p", { class: "muted small" }, "Results show which passages a role can see, why they ranked, and whether the documents agree."),
      ));
    return;
  }
  runColumns(view, route);
}

export function redrawStrips() {
  clearTimeout(resizeTimer);
  resizeTimer = setTimeout(() => {
    if (current && current.root.dataset.screen === "search" && current.columns.every((c) => c.resp || c.error)) {
      drawAll(current, current.route);
    }
  }, 150);
}

export function leaveSearch() {
  current?.controller?.abort();
  current = null;
}
