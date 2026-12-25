// Thin client for the read-only API. Same origin, relative URLs, GET and one POST.

export class ApiFailure extends Error {
  constructor(kind, status) {
    super(kind);
    this.kind = kind; // not_found | bad_request | unavailable | network | server
    this.status = status;
  }
}

const TIMEOUT_MS = 15000;

async function request(url, options = {}) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), TIMEOUT_MS);
  const outer = options.signal;
  if (outer) outer.addEventListener("abort", () => controller.abort(), { once: true });
  let response;
  try {
    response = await fetch(url, { ...options, signal: controller.signal });
  } catch (err) {
    if (outer && outer.aborted) throw err;
    throw new ApiFailure("network", 0);
  } finally {
    clearTimeout(timer);
  }
  let body = null;
  try {
    body = await response.json();
  } catch {
    body = null;
  }
  if (response.ok) return body;
  const kind = body && typeof body.error === "string" ? body.error : "server";
  throw new ApiFailure(response.status >= 500 && kind !== "unavailable" ? "server" : kind, response.status);
}

function qs(params) {
  const u = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) {
    if (v !== undefined && v !== null && v !== "") u.set(k, String(v));
  }
  return u.toString();
}

export const api = {
  health: () => request("/api/health"),
  search: (params, signal) => request("/api/search?" + qs(params), { signal }),
  passage: (id, role, signal) => request("/api/passage/" + encodeURIComponent(id) + "?" + qs({ role }), { signal }),
  doc: (id, role, signal) => request("/api/doc/" + encodeURIComponent(id) + "?" + qs({ role }), { signal }),
  verify: (body, signal) =>
    request("/api/verify", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
      signal,
    }),
  runs: (role, signal) => request("/api/runs?" + qs({ role }), { signal }),
  run: (id, role, signal) => request("/api/runs/" + encodeURIComponent(id) + "?" + qs({ role }), { signal }),
  evals: (signal) => request("/api/evals", { signal }),
};

export function failureText(err) {
  if (!(err instanceof ApiFailure)) return "Something went wrong in the page. Try again.";
  switch (err.kind) {
    case "unavailable":
      return "The search index is unavailable right now. Try again in a moment.";
    case "network":
      return "The server did not answer. Check the connection and try again.";
    case "bad_request":
      return "The request was not accepted. Check the text and try again.";
    case "not_found":
      return "Not found.";
    default:
      return "The server returned an error (" + err.status + "). Try again.";
  }
}
