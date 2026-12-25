// Small DOM helpers. Every piece of dynamic text goes in through createTextNode or textContent.
// Nothing in this app builds markup from strings: passages are untrusted data.

const SVG_NS = "http://www.w3.org/2000/svg";
const ALLOWED_ATTRS = new Set([
  "id", "class", "type", "name", "value", "for", "href", "role", "tabindex", "title", "placeholder",
  "maxlength", "rows", "cols", "checked", "selected", "disabled", "open", "colspan", "scope",
  "autocomplete", "spellcheck", "hidden", "inputmode", "viewBox", "width", "height",
]);

function applyAttrs(el, attrs) {
  for (const [key, value] of Object.entries(attrs || {})) {
    if (value === false || value === null || value === undefined) continue;
    if (key.startsWith("data-") || key.startsWith("aria-") || ALLOWED_ATTRS.has(key)) {
      el.setAttribute(key, value === true ? "" : String(value));
    } else {
      throw new Error("attribute not allowed: " + key);
    }
  }
}

function append(el, children) {
  for (const child of children.flat(Infinity)) {
    if (child === null || child === undefined || child === false) continue;
    el.append(child instanceof Node ? child : document.createTextNode(String(child)));
  }
}

export function h(tag, attrs, ...children) {
  const el = document.createElement(tag);
  applyAttrs(el, attrs);
  append(el, children);
  return el;
}

export function s(tag, attrs, ...children) {
  const el = document.createElementNS(SVG_NS, tag);
  for (const [key, value] of Object.entries(attrs || {})) el.setAttribute(key, String(value));
  append(el, children);
  return el;
}

export function clear(el) {
  el.replaceChildren();
  return el;
}

export function fmt(n, digits = 2) {
  return typeof n === "number" && Number.isFinite(n) ? n.toFixed(digits) : "n/a";
}

export function isNarrow() {
  return window.matchMedia("(max-width: 899px)").matches;
}

// Polite status line for screen readers, separate from the visible results.
export function announce(message) {
  const el = document.getElementById("live-status");
  if (el) el.textContent = message;
}

export function focusHeading(root) {
  const target = root.querySelector("h1, h2") || root;
  target.setAttribute("tabindex", "-1");
  target.focus({ preventScroll: false });
}

// A link to another hash route. href is built by us from encoded parts, never from passage text.
export function link(href, ...children) {
  return h("a", { href }, ...children);
}
