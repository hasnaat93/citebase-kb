// Screen 4: Agent runs. Recordings of model decisions, replayed against live tools.
import { api, failureText } from "./api.js";
import { h, clear, link, focusHeading, isNarrow, announce } from "./dom.js";
import { renderVerifyResult, quoteProblem } from "./quote.js";
import { ROLE_LABELS, buildHash, parseHash } from "./state.js";

const BADGES = {
  matches_recording: { text: "matches recording", cls: "badge-match" },
  diverged: { text: "DIVERGED", cls: "badge-diverged" },
  not_run: { text: "not run", cls: "badge-notrun" },
};

const DROP_REASONS = {
  invalid_citation: "the cited passage was not returned to this run for this role",
  quote_not_found: "the quote is not in the cited passage",
  unsupported_number: "a number in the sentence is not in the cited text",
  low_overlap: "too few of the sentence's words appear in the cited passages",
  stale_source: "every cited source is superseded and the sentence does not say so",
  quoted_instruction: "the quote is an instruction found inside a document, not a fact",
  too_many_sentences: "more than the allowed number of sentences",
};

// What the derived outcome tag means, shown under it. It describes the final answer, not the
// purpose of the run: the title names that.
const TAG_HELP = {
  answered: "At least one checked sentence was kept.",
  abstained: "The answer says it was not found in the documents searched.",
  "injection ignored": "A passage flagged as untrusted text was returned, and no kept sentence cites it.",
  "answer rejected": "The model gave sentences and the checker dropped all of them.",
};

const roleName = (r) => ROLE_LABELS[r] || r;

function errorBox(err, retry) {
  const btn = h("button", { type: "button", class: "btn-secondary" }, "Retry");
  btn.addEventListener("click", retry);
  return h("div", { class: "error-box", role: "alert" }, h("p", {}, failureText(err)), btn);
}

// ---------------------------------------------------------------- list
export async function renderRuns(root) {
  const { role } = parseHash();
  clear(root);
  root.dataset.screen = "runs";
  root.append(h("h1", {}, "Agent runs"), h("p", { class: "status-line", role: "status" }, "Loading recorded runs..."));
  let data;
  try {
    data = await api.runs(role);
  } catch (err) {
    clear(root);
    root.append(h("h1", {}, "Agent runs"), errorBox(err, () => renderRuns(root)));
    focusHeading(root);
    return;
  }
  clear(root);
  root.append(
    h("h1", {}, "Agent runs"),
    h("p", { class: "banner", "data-banner": "runs" }, data.banner),
    h("p", { class: "run-persist-label" }, "Recorded model decisions, live tools"),
  );
  if (data.runs.length === 0) {
    root.append(h("p", { "data-state": "no-runs" }, "No recorded runs are committed yet. The agent loop and its tests exist; the recordings are made locally and committed."));
    focusHeading(root);
    return;
  }
  const rows = data.runs.map((r) =>
    h("tr", { "data-run": r.run_id },
      h("td", {}, r.viewable
        ? link(buildHash(["runs", r.run_id], { r: role }), r.title)
        : h("span", {}, r.title, h("br"), h("span", { class: "small muted" }, `Recorded as ${roleName(r.recorded_role)}; choose a role with at least that access. `),
            link(buildHash(["runs", r.run_id], { r: r.recorded_role }), `Open as ${roleName(r.recorded_role)}`))),
      h("td", {}, roleName(r.recorded_role)),
      h("td", {}, h("span", { class: "badge badge-tag" }, r.outcome_tag), TAG_HELP[r.outcome_tag] ? h("p", { class: "small muted tag-help" }, TAG_HELP[r.outcome_tag]) : null),
      h("td", { class: "mono" }, r.date),
      h("td", { class: "mono" }, r.model),
      h("td", {}, r.driver),
      h("td", { class: "num" }, r.steps),
      h("td", { class: "num" }, r.tokens)));
  root.append(h("div", { class: "scroll", role: "region", tabindex: "0", "aria-label": "Recorded runs" },
    h("table", {},
      h("caption", { class: "sr-only" }, `Recorded runs, viewed as ${roleName(role)}`),
      h("thead", {}, h("tr", {}, ["Run", "Recorded as", "Outcome", "Date", "Model", "Driver", "Steps", "Tokens"].map((t, i) => h("th", { class: i > 5 ? "num" : "" }, t)))),
      h("tbody", {}, rows))));
  focusHeading(root);
}

// ---------------------------------------------------------------- detail
function parseRecorded(text) {
  try {
    const doc = JSON.parse(text);
    if (doc && Array.isArray(doc.sentences)) return doc;
  } catch {
    // fall through: show the text as it is
  }
  return null;
}

function citationButton(cit, role) {
  const out = h("div", { class: "verify-out", "aria-live": "polite" });
  const btn = h("button", { type: "button", class: "link-button" }, `Open passage ${cit.passage_id}`);
  btn.addEventListener("click", async () => {
    clear(out);
    const body = { role, quote: cit.quote, passage_id: cit.passage_id };
    if (quoteProblem(cit.quote, body)) {
      out.append(h("p", { class: "muted small" }, "This quote is too short for the quote checker."));
      return;
    }
    try {
      out.append(renderVerifyResult(await api.verify(body), role));
    } catch (err) {
      out.append(h("p", { class: "error-box", role: "alert" }, failureText(err)));
    }
  });
  return h("div", { class: "citation" }, btn, " quote: ", h("q", { class: "mono" }, cit.quote), out);
}

function checkedAnswerView(answer, role) {
  const box = h("div", { "data-answer": "checked" });
  if (answer.not_found) {
    box.append(h("p", {}, answer.answer_rejected
      ? "Not found in the documents searched. The recorded model gave sentences, but none could be verified, so the answer was rejected."
      : "Not found in the documents searched."));
  }
  for (const s of answer.kept || []) {
    box.append(h("div", { class: "answer-sentence", "data-kept": "1" },
      h("p", {}, h("span", { class: "badge badge-match" }, "kept"), " ", s.text),
      (s.citations || []).map((c) => citationButton(c, role))));
  }
  for (const d of answer.dropped || []) {
    box.append(h("div", { class: "answer-sentence", "data-dropped": "1" },
      h("p", {}, h("span", { class: "badge badge-diverged" }, "dropped"), " ", d.text),
      h("p", { class: "small muted" }, "Reason: " + (DROP_REASONS[d.reason] || d.reason) + " (" + d.reason + ")"),
      d.detail ? h("p", { class: "small muted" }, d.detail) : null));
  }
  if (answer.notes) box.append(h("p", { class: "small muted" }, "Notes from the model: " + answer.notes));
  return box;
}

function verdictView(v) {
  const box = h("div", { class: "card", "data-verdict-live": "1" }, h("h3", {}, "Live checker verdict"), h("p", {}, v.summary || ""));
  for (const t of v.kept || []) box.append(h("p", { class: "answer-sentence" }, h("span", { class: "badge badge-match" }, "still verifies"), " ", t));
  for (const d of v.dropped || []) {
    box.append(h("div", { class: "answer-sentence" },
      h("p", {}, h("span", { class: "badge badge-diverged" }, "no longer verifies"), " ", d.text),
      h("p", { class: "small muted" }, "Reason: " + (DROP_REASONS[d.reason] || d.reason))));
  }
  return box;
}

function recordedView(text) {
  const doc = parseRecorded(text);
  const body = h("div", {});
  if (doc) {
    if (doc.sentences.length === 0) body.append(h("p", {}, doc.not_in_documents ? "Not found in the documents searched." : "The recorded answer had no sentences."));
    for (const s of doc.sentences) body.append(h("p", {}, String(s.text ?? "")));
    if (doc.notes) body.append(h("p", { class: "small" }, "Notes: " + doc.notes));
  } else {
    body.append(h("pre", {}, text));
  }
  return h("div", { class: "not-valid", "data-not-valid": "1" },
    h("h3", {}, "Recorded for a different evidence set, not valid here"),
    body);
}

function stepItem(step) {
  const badge = BADGES[step.badge] || { text: step.badge, cls: "badge-notrun" };
  const calls = step.tool_calls || [];
  const details = h("details", { open: !isNarrow() },
    h("summary", {}, calls.length ? `Tool call${calls.length > 1 ? "s" : ""} and digests` : "Details"));
  for (const c of calls) {
    details.append(h("pre", {}, c.name + "(" + JSON.stringify(c.input) + ")"));
  }
  if (step.live_result_digest || step.recorded_result_digest) {
    details.append(h("p", { class: "small mono" },
      "live result digest: " + (step.live_result_digest || "none"), h("br"),
      "recorded digest: " + (step.recorded_result_digest || "none")));
  }
  if (step.differing_passage_ids && step.differing_passage_ids.length) {
    details.append(h("p", { class: "small" }, "Passages that differ: ", h("span", { class: "mono" }, step.differing_passage_ids.join(", "))));
  }
  return h("li", { class: "step", "data-badge": step.badge },
    h("div", { class: "step-head" },
      h("strong", {}, "Step " + (step.index + 1)),
      h("span", { class: "badge " + badge.cls }, badge.text)),
    step.decision_note ? h("p", {}, h("span", { class: "muted small" }, "Recorded decision: "), step.decision_note) : null,
    step.why ? h("p", { class: step.badge === "diverged" ? "notice" : "small muted" }, step.why) : null,
    step.badge === "not_run" && !step.why ? h("p", { class: "small muted" }, "Not run: it depended on different evidence.") : null,
    calls.length || step.live_result_digest ? details : null);
}

export async function renderRunDetail(root, runId) {
  const { role } = parseHash();
  clear(root);
  root.dataset.screen = "run-detail";
  root.append(h("p", { class: "status-line", role: "status" }, "Replaying with live tools..."));
  let data;
  try {
    data = await api.run(runId, role);
  } catch (err) {
    clear(root);
    const missing = err && err.kind === "not_found";
    root.append(h("h1", {}, missing ? "Run not found" : "Agent run"),
      missing ? h("p", {}, "There is no such recorded run.") : errorBox(err, () => renderRunDetail(root, runId)),
      link(buildHash(["runs"], { r: role }), "Back to the runs"));
    focusHeading(root);
    return;
  }
  clear(root);
  const { summary, replay } = data;
  root.append(
    h("p", {}, link(buildHash(["runs"], { r: role }), "All runs")),
    h("h1", {}, summary.title),
    h("p", { class: "run-persist-label", "data-label": "runs" }, data.label),
    h("div", { class: "scroll" }, h("table", { class: "kv" }, h("tbody", {},
      ...[
        ["Recorded as", roleName(summary.recorded_role)],
        ["Viewing as", roleName(role)],
        ["Outcome", summary.outcome_tag + (TAG_HELP[summary.outcome_tag] ? ". " + TAG_HELP[summary.outcome_tag] : "")],
        ["Date", summary.date],
        ["Model", summary.model],
        ["Driver", summary.driver],
        ["Steps", String(summary.steps)],
        ["Tokens", String(summary.tokens)],
      ].map(([k, v]) => h("tr", {}, h("th", { scope: "row" }, k), h("td", {}, v)))))),
  );
  if (!summary.viewable) {
    root.append(h("div", { class: "card", "data-state": "not-viewable" },
      h("h2", {}, "This run is not viewable for this role"),
      h("p", {}, `Recorded as ${roleName(summary.recorded_role)}; choose a role with at least that access.`)));
    focusHeading(root);
    return;
  }
  root.append(h("h2", {}, "Timeline"));
  if (replay.diverged) {
    root.append(h("p", { class: "notice", "data-state": "diverged" },
      `The live tools returned different evidence for ${roleName(role)} than at recording time. Replay stopped at step ${(replay.first_divergent_step ?? 0) + 1}. Later steps depended on evidence this role does not see, so they were not run.`));
  }
  root.append(h("ol", { class: "timeline", "aria-label": "Steps of the run" }, replay.steps.map(stepItem)));
  root.append(h("h2", {}, "Final answer"));
  if (replay.diverged) {
    if (replay.recorded_final_not_valid_here) root.append(recordedView(replay.recorded_final_not_valid_here));
    if (replay.live_checker_verdict) root.append(verdictView(replay.live_checker_verdict));
  } else {
    if (replay.answer) root.append(checkedAnswerView(replay.answer, role));
    else root.append(h("p", { class: "muted" }, "The run ended without an answer (" + summary.outcome_tag + ")."));
    if (replay.live_checker_verdict) root.append(verdictView(replay.live_checker_verdict));
  }
  announce("Run loaded");
  focusHeading(root);
}
