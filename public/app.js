// Entry point: header wiring, hash router, index-unavailable banner.
import { api } from "./js/api.js";
import { announce, clear } from "./js/dom.js";
import { renderSearch, redrawStrips, leaveSearch } from "./js/search.js";
import { renderDoc } from "./js/doc.js";
import { renderQuoteScreen } from "./js/quote.js";
import { renderRuns, renderRunDetail } from "./js/runs.js";
import { renderEvals } from "./js/evals.js";
import { ROLES, buildHash, navigate, parseHash } from "./js/state.js";

const main = document.getElementById("main");
const roleSelect = document.getElementById("role");
const banner = document.getElementById("health-banner");
const retryHealth = document.getElementById("health-retry");

const TITLES = {
  search: "Search",
  doc: "Document",
  quote: "Check a quote",
  runs: "Agent runs",
  evals: "Evals",
};

function updateChrome(route) {
  roleSelect.value = route.role;
  const nav = {
    search: ["search"],
    quote: ["quote"],
    runs: ["runs"],
    evals: ["evals"],
  };
  for (const a of document.querySelectorAll(".site-nav a")) {
    const key = a.dataset.route;
    a.href = buildHash(nav[key], { r: route.role });
    if (key === route.name || (route.name === "doc" && key === "search")) a.setAttribute("aria-current", "page");
    else a.removeAttribute("aria-current");
  }
  document.title = (TITLES[route.name] || "Search") + " | citebase-kb";
}

function render() {
  const route = parseHash();
  if (!TITLES[route.name]) {
    navigate(["search"], { r: route.role }, { replace: true });
    return;
  }
  updateChrome(route);
  if (route.name !== "search") {
    leaveSearch();
    main.dataset.screen = "";
  }
  switch (route.name) {
    case "search":
      if (main.dataset.screen !== "search") clear(main);
      renderSearch(main, route);
      break;
    case "doc":
      renderDoc(main, route.parts[1] || "");
      break;
    case "quote":
      renderQuoteScreen(main);
      break;
    case "runs":
      if (route.parts[1]) renderRunDetail(main, route.parts[1]);
      else renderRuns(main);
      break;
    case "evals":
      renderEvals(main, route.params);
      break;
  }
}

roleSelect.addEventListener("change", () => {
  const route = parseHash();
  const role = ROLES.includes(roleSelect.value) ? roleSelect.value : "support";
  const params = {};
  for (const [k, v] of route.params) if (k !== "p" && k !== "pr") params[k] = v;
  params.r = role;
  navigate(route.parts.length ? route.parts : ["search"], params);
});

async function checkHealth() {
  try {
    const h = await api.health();
    banner.hidden = h.ok;
    return h.ok;
  } catch {
    banner.hidden = false;
    return false;
  }
}

retryHealth.addEventListener("click", async () => {
  announce("Checking the index...");
  if (await checkHealth()) {
    announce("The index is available again.");
    render();
  } else {
    announce("The index is still unavailable.");
  }
});

// The skip link must not change the hash: the hash is the route.
document.querySelector(".skip-link").addEventListener("click", (e) => {
  e.preventDefault();
  main.focus();
});

window.addEventListener("hashchange", render);
window.addEventListener("resize", redrawStrips);
checkHealth();
render();
