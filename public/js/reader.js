// Passage reader, flags and the "Why this ranked" panel.
import { api, failureText } from "./api.js";
import { h, clear, fmt, link, isNarrow } from "./dom.js";
import { matchedRanges, segments } from "./stem.js";
import { quoteForm } from "./quote.js";
import { ROLE_LABELS, buildHash } from "./state.js";

let selectionWatch = null; // one selectionchange listener at a time

// Flags are text labels, never colour alone. `flags` is models.index.Flags.
export function flagLabels(flags) {
  const out = [];
  if (!flags) return out;
  const supers = flags.superseded_by || [];
  if (supers.length) out.push(h("span", { class: "flag flag-superseded" }, "SUPERSEDED" + " by " + supers.join(", ")));
  const conflicts = flags.conflicts_with || [];
  if (conflicts.length) out.push(h("span", { class: "flag flag-conflict" }, "CONFLICT with " + conflicts.join(", ")));
  if (flags.outdated) out.push(h("span", { class: "flag flag-outdated" }, "OUTDATED"));
  if (flags.untrusted_text) out.push(h("span", { class: "flag flag-untrusted" }, "UNTRUSTED TEXT"));
  if (flags.owner_missing) out.push(h("span", { class: "flag flag-noowner" }, "NO OWNER"));
  return out;
}

export function metaText(item) {
  return [item.version ? "v" + item.version : "", item.page ? "page " + item.page : "", item.section].filter(Boolean).join(" · ");
}

export function readable(text) {
  return text.replace(/(?<=[a-z])-\n(?=[a-z])/g, "-").replace(/(?<!\n)\n(?!\n)/g, " ");
}

// Text with the stems of `terms` marked.
export function markedText(text, terms) {
  const box = h("div", { class: "passage-text", "data-passage-text": "1", tabindex: "0", role: "region", "aria-label": "Passage text" });
  // Single line breaks in the source are layout from the PDF or Word file: show them as spaces
  // (same length, so the marked ranges still line up) and keep blank-line paragraph breaks.
  // A hyphen at the end of a line followed by a lowercase letter ("door-\nopen") is joined first.
  // The quote checker ignores hyphens and white space, so a selection still checks.
  const shown = readable(text);
  for (const seg of segments(shown, matchedRanges(shown, terms))) {
    box.append(seg.mark ? h("mark", {}, seg.text) : seg.text);
  }
  return box;
}

export function whyPanel(hit, floor) {
  const ex = hit && hit.explanation;
  const panel = h("details", { class: "panel", "data-why": "1", open: !isNarrow() });
  panel.append(h("summary", {}, "Why this ranked"));
  if (!ex) {
    panel.append(h("p", { class: "muted" }, hit ? "The explanation was left out of this response to keep it within the size limit." : "Open a result from the search list to see why it ranked."));
    return panel;
  }
  const terms = ex.bm25_terms || [];
  panel.append(
    h("p", { class: "small muted" }, `Evidence ${fmt(hit.evidence)} against a floor of ${fmt(floor.threshold)}. Score in this mode: ${fmt(hit.score, 4)}.`),
  );
  panel.append(h("h3", {}, "BM25 terms"));
  if (terms.length) {
    panel.append(
      h("div", { class: "scroll", role: "region", "aria-label": "BM25 term table", tabindex: "0" },
        h("table", {},
          h("thead", {}, h("tr", {}, h("th", {}, "Term (stemmed)"), h("th", { class: "num" }, "idf"), h("th", { class: "num" }, "tf"), h("th", { class: "num" }, "Contribution"))),
          h("tbody", {}, terms.map((t) => h("tr", {}, h("td", { class: "mono" }, t.term), h("td", { class: "num" }, fmt(t.idf)), h("td", { class: "num" }, t.tf), h("td", { class: "num" }, fmt(t.contribution, 3))))),
          h("tfoot", {}, h("tr", {}, h("th", { colspan: 3 }, "BM25 score (terms shown)"), h("th", { class: "num" }, fmt(ex.bm25_score, 3)))))),
    );
  } else {
    panel.append(h("p", { class: "muted" }, "No BM25 term list for this hit (vector mode, or the list was shortened to fit the size limit)."));
  }
  panel.append(h("h3", {}, "Vector"));
  if (ex.vector) {
    panel.append(
      h("p", {}, `Method ${ex.vector.method}, cosine ${fmt(ex.vector.cosine, 3)}`, ex.vector.rank ? `, rank ${ex.vector.rank}` : "", ". These are lexical-statistical vectors, not neural embeddings."),
    );
  } else {
    panel.append(h("p", { class: "muted" }, "Not used in this mode."));
  }
  panel.append(h("h3", {}, "Fusion"));
  const f = ex.fusion;
  if (f) {
    const parts = (f.rrf_terms || []).map((t) => fmt(t, 5));
    panel.append(
      h("p", { class: "mono" },
        `RRF (k = ${f.rrf_k}): BM25 rank ${f.bm25_rank ?? "none"}, vector rank ${f.vector_rank ?? "none"}`),
      h("p", { class: "mono" }, (parts.length ? parts.join(" + ") : "0") + " = " + fmt(f.score, 5)),
    );
  } else {
    panel.append(h("p", { class: "muted" }, "No fusion in this mode: the score is the single method's score."));
  }
  return panel;
}

/**
 * Fill `root` with the reader for one passage. ctx: {role, passageId, hit, floor, onBack}.
 * `hit` (a SearchHit) is optional: only a result opened from a search has an explanation.
 */
export async function renderReader(root, ctx) {
  const { role, passageId, hit, floor, onBack } = ctx;
  clear(root);
  root.dataset.passage = passageId || "";
  if (!passageId) {
    root.append(h("p", { class: "reader-empty" }, "Choose a result to read the passage, see why it ranked, and check a quote against it."));
    return;
  }
  root.append(h("p", { class: "status-line", role: "status" }, "Loading passage..."));
  let p;
  try {
    p = await api.passage(passageId, role);
  } catch (err) {
    if (root.dataset.passage !== passageId) return;
    clear(root);
    const retry = h("button", { type: "button", class: "btn-secondary" }, "Retry");
    retry.addEventListener("click", () => renderReader(root, ctx));
    root.append(h("div", { class: "error-box", role: "alert" }, h("p", {}, failureText(err)), retry));
    return;
  }
  if (root.dataset.passage !== passageId) return; // another passage was chosen meanwhile
  clear(root);
  const terms = hit && hit.explanation ? (hit.explanation.bm25_terms || []).map((t) => t.term) : [];
  const back = h("button", { type: "button", class: "btn-secondary back-button" }, "Back to results");
  if (onBack) back.addEventListener("click", onBack);
  const text = markedText(p.text, terms);
  const getSelection = () => {
    const sel = window.getSelection();
    if (!sel || sel.isCollapsed) return lastSelection;
    return text.contains(sel.anchorNode) ? sel.toString().trim() : lastSelection;
  };
  let lastSelection = "";
  if (selectionWatch) selectionWatch.abort();
  selectionWatch = new AbortController();
  document.addEventListener(
    "selectionchange",
    () => {
      const sel = window.getSelection();
      if (sel && !sel.isCollapsed && text.contains(sel.anchorNode)) lastSelection = sel.toString().trim();
    },
    { signal: selectionWatch.signal },
  );
  const quote = quoteForm({ role, passageId: p.passage_id, getSelection });
  const flagRow = flagLabels(p.flags);
  root.append(
    back,
    h("div", { class: "reader-head" },
      h("h2", { tabindex: "-1", id: "reader-title" }, p.title),
      h("p", { class: "reader-meta mono" }, [p.doc_id, "v" + p.version, p.status, p.passage_id].join(" · ")),
      h("p", { class: "reader-meta" }, [p.page ? "Page " + p.page : "", p.section ? "Section: " + p.section : ""].filter(Boolean).join(" · ") || "No page or section recorded"),
      h("p", { class: "reader-meta" }, "Read as " + ROLE_LABELS[role]),
      flagRow.length ? h("div", { class: "hit-foot" }, flagRow) : null),
    h("div", { class: "reader-actions" },
      link(buildHash(["doc", p.doc_id], { r: role }), "Open whole document")),
    terms.length ? h("p", { class: "small muted" }, "Words from the query that BM25 matched are marked.") : null,
    text,
    whyPanel(hit, floor || { threshold: 1 }),
    h("div", { class: "panel", "data-quote-panel": "1" },
      h("h3", {}, "Check a quote"),
      h("p", { class: "small muted" }, "Select text in the passage and press the button, or paste your own."),
      quote.el),
  );
}
