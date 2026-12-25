// Check a quote: the form, the checks done before anything is sent, and the result view.
// The same pieces serve the Check-a-quote screen, the reader panel and the Runs screen.
import { api, ApiFailure, failureText } from "./api.js";
import { h, clear, announce, focusHeading } from "./dom.js";
import { ROLE_LABELS, parseHash } from "./state.js";

export const MAX_QUOTE_CHARS = 1200;
const MIN_WORDS = 5;
const MIN_ALNUM = 25;
const MAX_BODY_BYTES = 4096;

// The checks the API makes (422 for a short quote, 413 for a big body), done first so an
// ordinary typing mistake never produces a failed request.
export function quoteProblem(quote, body) {
  const text = quote.trim();
  if (!text) return "Paste or type the quote to check.";
  if (text.length > MAX_QUOTE_CHARS) return `A quote can be at most ${MAX_QUOTE_CHARS} characters.`;
  const words = text.split(/\s+/).filter(Boolean).length;
  const alnum = (text.normalize("NFKC").match(/[\p{L}\p{N}]/gu) || []).length;
  if (words < MIN_WORDS || alnum < MIN_ALNUM) {
    return `A quote needs at least ${MIN_WORDS} words and ${MIN_ALNUM} letters or digits, so it can be told apart from common phrases.`;
  }
  if (body && new TextEncoder().encode(JSON.stringify(body)).length > MAX_BODY_BYTES) return "That text is too long to send.";
  return "";
}

function sliceCodePoints(text, start, end) {
  const cps = Array.from(text);
  return [cps.slice(0, start).join(""), cps.slice(start, end).join(""), cps.slice(end).join("")];
}

// Passage text as DOM, with the span [start, end) in a <mark>.
export function passageWithSpan(text, start, end, kind) {
  const box = h("div", { class: "passage-text", "data-passage-text": "1" });
  if (start === null || start === undefined || end === null || end === undefined || end <= start) {
    box.append(text);
    return box;
  }
  const [before, span, after] = sliceCodePoints(text, start, end);
  box.append(before, h("mark", { class: kind === "found" ? "span-found" : "span-run" }, span), after);
  return box;
}

const REASONS = {
  altered_word: "The closest visible passage shares the run of words marked below, but a word differs from your quote.",
  number_mismatch: "A number in your quote does not appear in the closest visible passage.",
  different_passage: "That text is in a different visible passage than the one you named. The passage below is the one that holds it.",
};

function metaLine(parts) {
  return h("p", { class: "reader-meta mono" }, parts.filter(Boolean).join(" · "));
}

// detail: VerifyDetail from POST /api/verify.
export function renderVerifyResult(detail, role) {
  const root = h("div", { class: "verify-result", "data-verdict": detail.verdict });
  if (detail.verdict === "found_exact" || detail.verdict === "found_normalised") {
    const exact = detail.verdict === "found_exact";
    root.append(
      h("p", {}, h("span", { class: "verdict verdict-ok" }, exact ? "FOUND exactly" : "FOUND after normalising")),
      h(
        "p",
        { class: "small muted" },
        exact
          ? "The quote appears in this passage character for character."
          : "The quote matches once case, spacing, hyphens and punctuation are ignored.",
      ),
      metaLine([detail.match.passage_id, detail.match.doc_id, detail.match.page ? "page " + detail.match.page : "", detail.match.section]),
      passageWithSpan(detail.passage_text || "", detail.span_start, detail.span_end, "found"),
    );
    return root;
  }
  root.append(h("p", {}, h("span", { class: "verdict verdict-bad" }, "NOT FOUND")));
  if (!detail.nearest_passage_id) {
    root.append(
      h("p", {}, "Not found in the documents searched. No visible passage shares a run of words with this text."),
    );
    return root;
  }
  root.append(
    h("p", {}, REASONS[detail.nearest_reason] || "This is the closest visible passage."),
    detail.longest_shared_run
      ? h("p", {}, "Longest shared run: ", h("q", { class: "mono" }, detail.longest_shared_run))
      : null,
  );
  const meta = h("p", { class: "reader-meta mono" }, detail.nearest_passage_id);
  root.append(
    h("p", { class: "small muted" }, "Closest visible passage"),
    meta,
    passageWithSpan(detail.passage_text || "", detail.span_start, detail.span_end, "run"),
  );
  api
    .passage(detail.nearest_passage_id, role)
    .then((p) => {
      meta.textContent = [p.passage_id, p.doc_id, p.title, p.page ? "page " + p.page : "", p.section].filter(Boolean).join(" · ");
    })
    .catch(() => {});
  return root;
}

/**
 * The form. options: {role, passageId (fixed passage or ""), allowPassageField, getSelection, initialQuote}.
 * Returns {el, setQuote}. The result appears under the form in an aria-live region.
 */
export function quoteForm({ role, passageId = "", allowPassageField = false, getSelection = null, initialQuote = "" }) {
  const uid = "qf" + Math.random().toString(36).slice(2, 8);
  const area = h("textarea", { id: uid + "-q", maxlength: MAX_QUOTE_CHARS, rows: 4, spellcheck: "false", "aria-describedby": uid + "-hint" });
  area.value = initialQuote;
  const pidInput = allowPassageField
    ? h("input", { type: "text", id: uid + "-p", value: passageId, autocomplete: "off", spellcheck: "false", placeholder: "p_1a2b3c4d" })
    : null;
  const result = h("div", { class: "verify-out", "aria-live": "polite" });
  const submit = h("button", { type: "submit", class: "btn-primary" }, "Check quote");
  const useSel = getSelection ? h("button", { type: "button", class: "btn-secondary" }, "Use selected text") : null;

  async function run(event) {
    event.preventDefault();
    const quote = area.value;
    const pid = pidInput ? pidInput.value.trim() : passageId;
    const body = { role, quote };
    if (pid) body.passage_id = pid;
    const problem = quoteProblem(quote, body);
    clear(result);
    if (problem) {
      result.append(h("p", { class: "error-box", role: "alert" }, problem));
      return;
    }
    submit.disabled = true;
    const waiting = h("p", { class: "status-line" }, "Checking as " + ROLE_LABELS[role] + "...");
    result.append(waiting);
    // The hosted function can be asleep. Say so after a few seconds instead of showing nothing new.
    const slow = setTimeout(() => {
      waiting.textContent = "Checking as " + ROLE_LABELS[role] + ". The server may be waking up after a quiet spell; the first check can take up to half a minute.";
    }, 3000);
    try {
      const detail = await api.verify(body);
      clearTimeout(slow);
      clear(result);
      result.append(renderVerifyResult(detail, role));
      announce("Quote check finished: " + detail.verdict.replace("_", " "));
    } catch (err) {
      clearTimeout(slow);
      clear(result);
      const notFound = err instanceof ApiFailure && err.kind === "not_found";
      result.append(
        h(
          "div",
          { class: "error-box", role: "alert" },
          h("p", {}, notFound ? "That passage id is not in the documents this role can search." : failureText(err)),
          notFound ? null : h("button", { type: "submit", class: "btn-secondary" }, "Retry"),
        ),
      );
    } finally {
      submit.disabled = false;
    }
  }

  const form = h(
    "form",
    { class: "form-grid", "data-quote-form": "1" },
    h("div", {}, h("label", { for: uid + "-q" }, "Quote to check"), area,
      h("p", { id: uid + "-hint", class: "small muted" },
        `At least ${MIN_WORDS} words and ${MIN_ALNUM} letters or digits, at most ${MAX_QUOTE_CHARS} characters. Checked as ${ROLE_LABELS[role]} only.`)),
    pidInput ? h("div", {}, h("label", { for: uid + "-p" }, "Passage id (optional)"), pidInput) : null,
    h("div", { class: "options" }, submit, useSel),
    result,
  );
  form.addEventListener("submit", run);
  if (useSel) {
    useSel.addEventListener("click", () => {
      const text = getSelection();
      if (text) {
        area.value = text.slice(0, MAX_QUOTE_CHARS);
        area.focus();
      } else {
        clear(result);
        result.append(h("p", { class: "notice", role: "status" }, "Select some text in the passage above first, then press the button."));
      }
    });
  }
  return { el: form, setQuote: (t) => { area.value = t; } };
}

// Check-a-quote screen (#/quote?r=...&pid=...).
export function renderQuoteScreen(root) {
  const { role, params } = parseHash();
  clear(root);
  const form = quoteForm({ role, passageId: params.get("pid") || "", allowPassageField: true });
  root.append(
    h("div", { class: "page-head" },
      h("h1", {}, "Check a quote"),
      h("p", {}, "Paste a quote and the same checker the agent uses looks for it in the passages this role can search. It needs no model.")),
    form.el,
  );
  focusHeading(root);
}
