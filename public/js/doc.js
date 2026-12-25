// Screen 2: Document. Control block, outline, passages.
import { api, ApiFailure, failureText } from "./api.js";
import { h, clear, link, focusHeading } from "./dom.js";
import { flagLabels, markedText } from "./reader.js";
import { buildHash, parseHash } from "./state.js";

function docLinks(ids, role) {
  if (!ids.length) return "none";
  const out = [];
  ids.forEach((id, i) => {
    if (i) out.push(", ");
    out.push(link(buildHash(["doc", id], { r: role }), id));
  });
  return out;
}

function passageItem(ref, role) {
  const body = h("div", { class: "doc-passage-text" });
  const open = h("button", { type: "button", class: "link-button" }, "Show full text");
  let loaded = false;
  open.addEventListener("click", async () => {
    if (loaded) {
      body.hidden = !body.hidden;
      open.textContent = body.hidden ? "Show full text" : "Hide full text";
      return;
    }
    open.disabled = true;
    try {
      const p = await api.passage(ref.passage_id, role);
      body.append(markedText(p.text, []));
      loaded = true;
      open.textContent = "Hide full text";
    } catch (err) {
      body.append(h("p", { class: "error-box", role: "alert" }, failureText(err)));
    } finally {
      open.disabled = false;
    }
  });
  const flags = flagLabels(ref.flags);
  return h("li", { class: "doc-passage", "data-passage-id": ref.passage_id },
    h("p", { class: "hit-meta mono" }, [ref.page ? "page " + ref.page : "no page", ref.section || "no section", ref.passage_id].join(" · ")),
    h("p", {}, ref.snippet),
    flags.length ? h("div", { class: "hit-foot" }, flags) : null,
    h("div", { class: "reader-actions" }, open,
      link(buildHash(["quote"], { r: role, pid: ref.passage_id }), "Check a quote against it")),
    body);
}

export async function renderDoc(root, docId) {
  const { role } = parseHash();
  clear(root);
  root.dataset.screen = "doc";
  root.append(h("p", { class: "status-line", role: "status" }, "Loading document..."));
  let d;
  try {
    d = await api.doc(docId, role);
  } catch (err) {
    clear(root);
    if (err instanceof ApiFailure && err.kind === "not_found") {
      root.append(
        h("div", { class: "page-head" }, h("h1", {}, "Document not found"),
          h("p", {}, "There is no such document among the documents this role can search."),
          link(buildHash(["search"], { r: role }), "Back to search")));
      focusHeading(root);
      return;
    }
    const retry = h("button", { type: "button", class: "btn-secondary" }, "Retry");
    retry.addEventListener("click", () => renderDoc(root, docId));
    root.append(h("h1", {}, "Document"), h("div", { class: "error-box", role: "alert" }, h("p", {}, failureText(err)), retry));
    focusHeading(root);
    return;
  }
  clear(root);
  const superseded = d.superseded_by.length > 0;
  const row = (k, v) => h("tr", {}, h("th", { scope: "row" }, k), h("td", {}, v));
  // h() skips null children; the native append() would print them as the text "null".
  root.append(h("div", { class: "doc-body" },
    h("div", { class: "page-head" },
      h("h1", {}, d.title),
      h("p", { class: "reader-meta mono" }, d.doc_id),
      superseded ? h("p", {}, h("span", { class: "flag flag-superseded" }, "SUPERSEDED by " + d.superseded_by.join(", "))) : null,
      !d.owner ? h("p", {}, h("span", { class: "flag flag-noowner" }, "NO OWNER")) : null),
    h("h2", {}, "Control block"),
    h("div", { class: "scroll" },
      h("table", { class: "kv" }, h("tbody", {},
        row("Doc ID", d.doc_id), row("Title", d.title), row("Family", d.family), row("Version", d.version),
        row("Status", d.status), row("Effective from", d.effective_from || "not set"),
        row("Effective to", d.effective_to || "not set"), row("Owner", d.owner || "none recorded"),
        row("Review due", d.review_due || "not set"),
        row("Supersedes", docLinks(d.supersedes, role)), row("Superseded by", docLinks(d.superseded_by, role))))),
    h("p", { class: "small muted" }, "Status is the document's own status. A newer version is named in the Superseded by row above."),
    h("h2", {}, "Outline"),
    d.outline.length
      ? h("ul", { class: "outline" }, d.outline.map((o) =>
          h("li", {}, h("span", { class: "mono", "data-level": o.level }, "\u00a0\u00a0".repeat(Math.max(0, o.level - 1))), o.label, o.page ? h("span", { class: "muted" }, " (page " + o.page + ")") : null)))
      : h("p", { class: "muted" }, "No section outline."),
    h("h2", {}, "Passages"),
    h("ol", { class: "hits" }, d.passages.map((ref) => passageItem(ref, role))),
    d.truncated ? h("p", { class: "notice" }, "The last passages were left out to keep the response within its size limit.") : null,
  ));
  focusHeading(root);
}
