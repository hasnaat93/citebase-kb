// Hash routes and the shared view state. The URL is the state: role, query and selection are all
// in the hash, so a link reproduces a view.
//
//   #/search?q=...&r=support&r2=compliance&m=hybrid&s=1&p=<passage id>&pr=<role of that passage>
//   #/doc/KB-001?r=support         #/quote?r=support&pid=<passage id>
//   #/runs?r=support               #/runs/<run id>?r=support            #/evals

export const ROLES = ["support", "engineer", "ops_manager", "compliance"];
export const ROLE_LABELS = {
  support: "Support agent",
  engineer: "Engineer",
  ops_manager: "Operations manager",
  compliance: "Compliance officer",
};
export const MODES = ["hybrid", "bm25", "vector"];

// The scenario of plan section 1 (also q-conflict-02 in evals/questions.jsonl).
export const SCENARIO_QUERY =
  "Does an 8 minute door-open alarm count as a temperature excursion, and must the customer be notified?";

// Three real questions from evals/questions.jsonl (q-single-04, q-conflict-04, q-single-03).
export const EXAMPLES = [
  "May a driver leave the yard while a door sensor still reports open?",
  "How long are proof of delivery photos kept after the delivery date?",
  "Can a carrier change a dock appointment by telephone?",
];

// A malformed escape such as %E0%A4%A must not throw: keep the raw segment.
function safeDecode(part) {
  try {
    return decodeURIComponent(part);
  } catch {
    return part;
  }
}

export function parseHash(hash = window.location.hash) {
  const raw = hash.replace(/^#/, "");
  const [pathPart, queryPart = ""] = raw.split("?");
  const parts = pathPart.split("/").filter(Boolean).map(safeDecode);
  const params = new URLSearchParams(queryPart);
  const role = ROLES.includes(params.get("r")) ? params.get("r") : "support";
  return { parts, params, role, name: parts[0] || "search" };
}

export function buildHash(parts, params) {
  const path = "/" + parts.map((p) => encodeURIComponent(p)).join("/");
  const qs = new URLSearchParams();
  for (const [k, v] of Object.entries(params || {})) {
    // An empty query is meaningful (the empty state), unlike an empty option.
    if (v !== null && v !== undefined && (v !== "" || k === "q")) qs.set(k, v);
  }
  const text = qs.toString();
  return "#" + path + (text ? "?" + text : "");
}

export function navigate(parts, params, { replace = false } = {}) {
  const target = buildHash(parts, params);
  if (replace) {
    window.history.replaceState(null, "", target);
    window.dispatchEvent(new HashChangeEvent("hashchange"));
  } else if (window.location.hash === target) {
    window.dispatchEvent(new HashChangeEvent("hashchange"));
  } else {
    window.location.hash = target;
  }
}
