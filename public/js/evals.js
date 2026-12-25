// Screen 5: Evals. Tables from the committed result files, read through /api/evals.
// Every number is a link to the command that produces it; the command is shown above each table.
import { api, failureText } from "./api.js";
import { h, clear, fmt, focusHeading } from "./dom.js";

const KINDS = [
  ["retrieval", "Retrieval"],
  ["relations", "Conflict detector"],
  ["leakage", "Permission leakage tests"],
  ["mutation", "Checker mutation set"],
  ["faithfulness", "Faithfulness (model in the loop)"],
];

let flashTimer = null;

function cmdId(file) {
  return "cmd-" + file.name.replace(/[^a-z0-9]+/gi, "-");
}

function show(id) {
  const el = document.getElementById(id);
  if (!el) return;
  el.setAttribute("tabindex", "-1");
  el.focus();
  el.dataset.flash = "true";
  clearTimeout(flashTimer);
  flashTimer = setTimeout(() => delete el.dataset.flash, 2500);
}

// A number that links to its command. In dense tables the link is kept out of the tab order;
// the "Command" link above the table is the keyboard route.
function num(value, file, digits = 3) {
  const text = typeof value === "number" ? (Number.isInteger(value) ? String(value) : fmt(value, digits)) : String(value ?? "n/a");
  const a = h("a", {
    class: "num-link", href: "#/evals?cmd=" + cmdId(file), tabindex: "-1",
    title: "Produced by: " + file.command, "data-cmd": cmdId(file),
  }, text);
  a.addEventListener("click", (e) => {
    e.preventDefault();
    show(a.dataset.cmd);
  });
  return a;
}

function scroller(label, table) {
  return h("div", { class: "scroll", role: "region", tabindex: "0", "aria-label": label }, table);
}

function kv(rows) {
  return scroller("Key figures", h("table", { class: "kv" }, h("tbody", {}, rows.map(([k, v]) => h("tr", {}, h("th", { scope: "row" }, k), h("td", {}, v))))));
}

function list(items, empty) {
  return items && items.length ? h("ul", {}, items.map((x) => h("li", { class: "mono" }, String(x)))) : h("p", { class: "muted" }, empty);
}

// "k of n" from a ratio and its n.
function kOfN(ratio, n, file) {
  return typeof ratio === "number" && typeof n === "number" ? num(`${Math.round(ratio * n)} of ${n}`, file) : "n/a";
}

const FLOOR_ROWS = [
  ["unanswerable_rejected", "Unanswerable questions, rejected"],
  ["restricted_unauthorised_rejected", "Restricted, unauthorised role, rejected"],
  ["answerable_kept", "Answerable questions, kept"],
  ["answerable_ranked_kept", "Answerable, gold fact in the top 5, kept"],
  ["answerable_unranked_kept", "Answerable, no gold fact in the top 5, kept"],
  ["keyword_answerable_kept", "1 to 3 word queries with an answer, kept"],
  ["keyword_unanswerable_rejected", "1 to 3 word queries without an answer, rejected"],
];

// The same table as the README. Plain keys are the shipped floor; "default_floor." keys are the
// uncalibrated default. The per-question and per-role values stay available, folded away.
function floorBlock(file, fa) {
  const cell = (prefix, group, split) => kOfN(fa[`${prefix}${group}_${split}`], fa[`${prefix}${group}_${split}_n`], file);
  const rows = FLOOR_ROWS.filter(([g]) => `${g}_dev` in fa || `default_floor.${g}_dev` in fa).map(([g, label]) =>
    h("tr", {}, h("th", { scope: "row" }, label),
      h("td", { class: "num" }, cell("", g, "dev")), h("td", { class: "num" }, cell("", g, "test")),
      h("td", { class: "num" }, cell("default_floor.", g, "dev")), h("td", { class: "num" }, cell("default_floor.", g, "test"))));
  const out = [h("h3", {}, "Evidence floor accuracy")];
  if (rows.length) {
    out.push(
      h("p", { class: "small muted" }, "Questions kept or rejected by the evidence floor alone. The first two columns are the shipped, calibrated floor; the last two are the uncalibrated default."),
      scroller("Evidence floor accuracy", h("table", {},
        h("thead", {}, h("tr", {}, h("th", {}, "Group"), h("th", { class: "num" }, "Dev"), h("th", { class: "num" }, "Test"),
          h("th", { class: "num" }, "Dev, default floor"), h("th", { class: "num" }, "Test, default floor"))),
        h("tbody", {}, rows))));
  }
  if (fa["monotone.questions.narrow_answers"] !== undefined) {
    out.push(h("p", {}, `Role nesting (a role that sees every passage of a narrower role must not get not-found where the narrower one answers): ${fa["monotone.questions.violations"]} violations in ${fa["monotone.questions.narrow_answers"]} question cases and ${fa["monotone.generated.violations"]} in ${fa["monotone.generated.narrow_answers"]} generated queries.`));
  }
  const shownKeys = new Set(FLOOR_ROWS.flatMap(([g]) => ["", "default_floor."].flatMap((x) => ["dev", "test"].flatMap((sp) => [`${x}${g}_${sp}`, `${x}${g}_${sp}_n`]))));
  const rest = Object.fromEntries(Object.entries(fa).filter(([k]) => !shownKeys.has(k)));
  if (Object.keys(rest).length) {
    out.push(h("details", { class: "floor-group" }, h("summary", {}, `All other recorded floor values (${Object.keys(rest).length}), as JSON`),
      h("pre", { class: "cmd" }, JSON.stringify(rest, null, 1))));
  }
  return out;
}

// ---------------------------------------------------------------- per kind
function retrieval(file, p) {
  const out = [];
  let metric = "recall_at_5";
  const labels = { recall_at_5: "recall@5", precision_at_5: "precision@5", mrr: "MRR" };
  const tableHost = h("div", {});
  const kindsSeen = new Set();
  for (const method of Object.values(p.results || {})) for (const split of Object.values(method)) for (const k of Object.keys(split)) kindsSeen.add(k);
  const kinds = ["overall", ...[...kindsSeen].filter((k) => k !== "overall").sort()];
  function draw() {
    clear(tableHost);
    for (const split of ["dev", "test"]) {
      const head = h("tr", {}, h("th", {}, "Method"), kinds.map((k) => h("th", { class: "num" }, k)));
      const rows = (p.methods || Object.keys(p.results || {})).map((m) => {
        const cells = kinds.map((k) => {
          const cell = ((p.results[m] || {})[split] || {})[k];
          const stat = cell && cell[metric];
          if (!stat) return h("td", { class: "num" }, "none");
          return h("td", { class: "num" }, num(stat.value, file), h("br"),
            h("span", { class: "small muted" }, `[${fmt(stat.lo)}, ${fmt(stat.hi)}] n=${stat.n}`));
        });
        return h("tr", {}, h("th", { scope: "row" }, m, m === p.chosen_method ? h("span", { class: "small muted" }, " (chosen)") : null), cells);
      });
      tableHost.append(
        h("h3", {}, `${split === "dev" ? "Dev" : "Test"} split, ${labels[metric]}`),
        scroller(`${split} split ${labels[metric]}`, h("table", {}, h("thead", {}, head), h("tbody", {}, rows))));
    }
  }
  const tabs = h("div", { class: "tabs", role: "group", "aria-label": "Metric" },
    Object.entries(labels).map(([key, text]) => {
      const b = h("button", { type: "button", class: "btn-secondary", "aria-pressed": key === metric ? "true" : "false" }, text);
      b.addEventListener("click", () => {
        metric = key;
        for (const x of tabs.querySelectorAll("button")) x.setAttribute("aria-pressed", x === b ? "true" : "false");
        draw();
      });
      return b;
    }));
  draw();
  out.push(
    h("p", {}, "Each cell: value, then the 95 percent bootstrap interval and the number of questions. Small samples give wide intervals."),
    tabs, tableHost,
    kv([
      ["Chosen method", p.chosen_method],
      ["Reason", p.chosen_reason],
      ["Dev recall@5 of the chosen method", num(p.dev_recall_at_5_chosen, file)],
      ["Stale-hit rate", num(p.stale_hit_rate, file)],
    ]));
  const miss = p.bm25_miss_subset_recall;
  if (miss && Object.keys(miss).length) {
    out.push(h("h3", {}, "BM25-miss subset (separate line, not used in the decision)"),
      h("p", { class: "small muted" }, `Paraphrase questions that BM25 misses (n = ${miss.n_questions ?? "n/a"}). A gain here exists by construction. Recall@5 by method:`),
      kv(Object.entries(miss).filter(([k]) => k !== "n_questions").map(([k, v]) => [k, num(v, file)])));
  }
  if (p.floor_accuracy && Object.keys(p.floor_accuracy).length) out.push(...floorBlock(file, p.floor_accuracy));
  if (p.chunk_words_comparison && Object.keys(p.chunk_words_comparison).length) {
    out.push(h("h3", {}, "Chunk size comparison (recall@5)"), kv(Object.entries(p.chunk_words_comparison).map(([k, v]) => [k + " words", num(v, file)])));
  }
  return out;
}

function relations(file, p) {
  return [
    kv([
      ["Config hash", p.config_hash],
      ["Tuning pairs found", h("span", {}, num(p.tuning_pairs_found, file), " of ", num(p.tuning_pairs_total, file))],
      ["Held-out pairs found", h("span", {}, num(p.heldout_pairs_found, file), " of ", num(p.heldout_pairs_total, file))],
      ["Look-alikes wrongly flagged", num((p.lookalikes_flagged || []).length, file)],
      ["Other flagged pairs (false positives to review)", num((p.flagged_other_pairs || []).length, file)],
    ]),
    h("p", { class: "small muted" }, "A heuristic that proposes candidates for a human reviewer. No precision or recall figure is claimed."),
    h("h3", {}, "Look-alikes flagged"), list(p.lookalikes_flagged, "None."),
    h("h3", {}, "Every other flagged pair"), list(p.flagged_other_pairs, "None."),
    h("h3", {}, "Superseded documents found by rule"), list(p.superseded_found, "None."),
  ];
}

function leakage(file, p) {
  const suites = Object.entries(p.suites || {});
  return [scroller("Leakage suites", h("table", {},
    h("thead", {}, h("tr", {}, h("th", {}, "Suite"), h("th", { class: "num" }, "Cases"), h("th", { class: "num" }, "Passed"), h("th", {}, "Result"))),
    h("tbody", {}, suites.map(([name, r]) => h("tr", {}, h("td", { class: "mono" }, name), h("td", { class: "num" }, num(r.cases, file)), h("td", { class: "num" }, num(r.passed, file)), h("td", {}, r.cases === r.passed ? "PASS" : "FAIL"))))))];
}

function mutation(file, p) {
  const row = (label, dropped, total) => h("tr", {}, h("td", {}, label), h("td", { class: "num" }, num(dropped, file)), h("td", { class: "num" }, num(total, file)));
  return [
    scroller("Mutation results", h("table", {},
      h("thead", {}, h("tr", {}, h("th", {}, "Set"), h("th", { class: "num" }, "Dropped"), h("th", { class: "num" }, "Of"))),
      h("tbody", {},
        row("Good sentences (should be 0 dropped)", p.good_dropped, p.good_total),
        row("Altered sentences", p.altered_dropped, p.altered_total),
        row("Altered, not negation", p.non_negation_dropped, p.non_negation_total),
        row("Altered, negation (known weak, reported separately)", p.negation_dropped, p.negation_total)))),
    h("h3", {}, "Failures"), list(p.failures, "None."),
  ];
}

function faithfulness(file, p) {
  const cases = p.cases || [];
  const passed = cases.filter((c) => c.passed).length;
  return [
    kv([
      ["Cases", num(cases.length, file)],
      ["Passed", num(passed, file)],
      ["Correctness", num(p.correctness, file)],
      ["Citation validity before the checker", num(p.citation_validity_before, file)],
      ["Citation validity after the checker", num(p.citation_validity_after, file)],
      ["Abstention accuracy", num(p.abstention_accuracy, file)],
      ["Over-abstention on answerable questions", num(p.over_abstention, file)],
      ["Leakage count", num(p.leakage_count, file)],
      ["Injected instruction followed", num(p.injection_followed_count, file)],
      ["Cost (USD, notional)", num(p.cost_usd, file)],
      ["Prompt hash", p.prompt_hash],
    ]),
    h("h3", {}, "Cases"),
    scroller("Faithfulness cases", h("table", {},
      h("thead", {}, h("tr", {}, h("th", {}, "Question"), h("th", {}, "Result"), h("th", {}, "Checks"))),
      h("tbody", {}, cases.map((c) => h("tr", {}, h("td", { class: "mono" }, c.question_id), h("td", {}, c.passed ? "PASS" : "FAIL"),
        h("td", {}, Object.entries(c.checks || {}).map(([k, v]) => `${k}: ${v ? "yes" : "no"}`).join("; ") + (c.detail ? " (" + c.detail + ")" : ""))))))),
    h("h3", {}, "Failures"), list(p.failures, "None."),
  ];
}

function generic(file, p) {
  return [h("pre", { class: "cmd" }, JSON.stringify(p, null, 2))];
}

const BUILDERS = { retrieval, relations, leakage, mutation, faithfulness };

function section(file, label) {
  const build = BUILDERS[file.kind] || generic;
  const meta = [
    "date " + file.date,
    file.commit ? "commit " + file.commit : "",
    file.model ? "model " + file.model : "",
    file.driver ? "driver " + file.driver : "",
    file.n !== null && file.n !== undefined ? "n " + file.n : "",
  ].filter(Boolean).join(" · ");
  const id = cmdId(file);
  const head = [
    h("h2", {}, label),
    h("p", { class: "reader-meta mono" }, file.name + " · " + meta),
    h("p", { class: "small" }, "Command that produces it:"),
    h("code", { class: "cmd", id }, file.command),
  ];
  let body;
  if (file.payload_omitted) {
    body = [h("p", { class: "notice" }, "The tables for this file were left out to keep the response within its size limit. Read " + file.name + " in evals/results/.")];
  } else {
    try {
      body = build(file, file.payload || {});
    } catch {
      body = [h("p", { class: "error-box", role: "alert" }, "This result file does not have the shape this page expects. Read " + file.name + " in evals/results/.")];
    }
  }
  return h("section", { class: "eval-section", "data-kind": file.kind, "aria-label": label }, head, body);
}

export async function renderEvals(root, params) {
  clear(root);
  root.dataset.screen = "evals";
  root.append(h("h1", {}, "Evals"), h("p", { class: "status-line", role: "status" }, "Loading results..."));
  let data;
  try {
    data = await api.evals();
  } catch (err) {
    clear(root);
    const retry = h("button", { type: "button", class: "btn-secondary" }, "Retry");
    retry.addEventListener("click", () => renderEvals(root, params));
    root.append(h("h1", {}, "Evals"), h("div", { class: "error-box", role: "alert" }, h("p", {}, failureText(err)), retry));
    focusHeading(root);
    return;
  }
  clear(root);
  root.append(
    h("h1", {}, "Evals"),
    h("p", {}, "Numbers from the committed files in evals/results/. Each number links to the command that produces it. Deterministic evals run in CI with no model. Model-in-the-loop evals are run locally and published with their failures. A replayed run is never reported as a score. The recorded runs are on the Runs screen; their attempts and costs are in evals/results/recording-log.md."));
  if (data.truncated) root.append(h("p", { class: "notice" }, "Some results were left out to keep the response within its size limit."));
  const files = data.files || [];
  for (const [kind, label] of KINDS) {
    const these = files.filter((f) => f.kind === kind);
    if (!these.length) {
      root.append(h("section", { class: "eval-section", "data-kind": kind, "aria-label": label },
        h("h2", {}, label), h("p", { class: "muted", "data-state": "no-file" }, "No " + kind + " result file is committed yet.")));
      continue;
    }
    for (const f of these) root.append(section(f, label));
  }
  focusHeading(root);
  const target = params && params.get("cmd");
  if (target) show(target);
}
