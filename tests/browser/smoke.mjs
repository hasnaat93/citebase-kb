// Browser smoke test for the static UI (AC20). Chrome through playwright-core, 1280 and 360 px.
// Do not run this file by hand: tests/browser/run_smoke.py starts the two local API servers it needs
// (the committed role indexes, and fixture indexes with fixture traces), runs this script and
// stops the servers.
//   python tests/browser/run_smoke.py [output folder for screenshots]
import { mkdirSync, readFileSync } from "node:fs";
import { chromium } from "playwright-core";
const [real, fixture, out] = process.argv.slice(2, 5);
mkdirSync(out, { recursive: true });
const results = [];
const ok = (name, cond, detail = "") => { results.push([cond, name, detail]); console.log((cond ? "PASS " : "FAIL ") + name + (cond ? "" : "  " + detail)); };
const browser = await chromium.launch({ channel: "chrome", headless: true });

async function open(width, height, opts = {}) {
  const ctx = await browser.newContext({ viewport: { width, height }, ...opts });
  const page = await ctx.newPage();
  page.errs = [];
  page.on("console", (m) => { if (m.type() === "error" || m.type() === "warning") page.errs.push(m.type() + ": " + m.text()); });
  page.on("pageerror", (e) => page.errs.push("pageerror: " + e.message));
  page.on("requestfailed", (r) => page.errs.push("requestfailed: " + r.url()));
  return page;
}
const noScroll = (page) => page.evaluate(() => document.documentElement.scrollWidth <= document.documentElement.clientWidth);
const docIds = (page) => page.$$eval(".hit .hit-id", (els) => [...new Set(els.map((e) => e.textContent))]);
const settle = (page) => page.waitForFunction(() => !document.querySelector("#main [role=status]") || document.querySelector(".hit, [data-state], .error-box, .verify-result, table, .card"), null, { timeout: 15000 });

for (const [w, h] of [[1280, 900], [360, 740]]) {
  const tag = `@${w}`;
  const page = await open(w, h);
  await page.goto(real + "/", { waitUntil: "networkidle" });
  await page.waitForSelector(".hit");
  ok("search renders hits " + tag, (await page.$$(".hit")).length > 0);
  ok("no horizontal scroll, search " + tag, await noScroll(page));
  ok("page text shows no file-system path " + tag, !/[A-Za-z]:\\|\/Users\/|\/home\//.test(await page.evaluate(() => document.body.innerText)));
  const ids = await docIds(page);
  ok("support sees KB-001 and KB-002 with CONFLICT labels " + tag, ids.includes("KB-001") && ids.includes("KB-002") && (await page.locator(".flag-conflict").count()) > 0, ids.join());
  ok("support page never shows KB-029 or the customer name " + tag, !ids.includes("KB-029") && !(await page.content()).includes("Alder"));
  ok("strip has a dashed floor line and 10 points " + tag, (await page.locator("svg line.strip-floor").count()) === 1 && (await page.locator("svg circle").count()) === 10);
  ok("input prefilled with the scenario query " + tag, (await page.inputValue("#q")).startsWith("Does an 8 minute door-open alarm"));
  await page.screenshot({ path: `${out}/search-support-${w}.png`, fullPage: true });

  // reader
  if (w < 900) {
    ok("phone: reader hidden until a result is opened", !(await page.locator("#reader").isVisible()));
    await page.locator(".hit a").first().click();
    await page.waitForSelector("#reader-title");
    ok("phone: reader is a full view with Back button", (await page.locator(".col-left").isVisible()) === false && (await page.locator(".back-button").isVisible()));
    ok("no horizontal scroll, reader " + tag, await noScroll(page));
    await page.screenshot({ path: `${out}/reader-${w}.png`, fullPage: true });
    await page.locator(".back-button").click();
    await page.waitForSelector(".hit");
    ok("phone: Back returns focus to the result link", await page.evaluate(() => document.activeElement && document.activeElement.closest(".hit") !== null));
  } else {
    await page.waitForSelector("#reader-title");
    ok("desktop: first result opens in the reader without a click", (await page.locator("#reader mark").count()) > 0);
    ok("reader joins source line breaks into spaces", !/[^\n]\n[^\n]/.test(await page.locator("#reader .passage-text").first().evaluate((e) => e.textContent)));
    ok("first screen says what the tool does", (await page.locator(".lede").innerText()).includes("cold-chain company's documents"));
    const shot = process.env.CITEBASE_README_SHOT;
    if (shot) {
      await page.waitForTimeout(700); // let the strip draw finish
      await page.screenshot({ path: shot });
      console.log("README screenshot written to", shot);
    }
    await page.locator(".hit a").nth(1).click();
    await page.waitForFunction(() => document.querySelector(".hit[data-selected=true]")?.dataset.passageId === document.querySelector("#reader").dataset.passage);
    ok("clicking a result selects it (aria-current) and loads the reader", (await page.locator(".hit a[aria-current=true]").count()) === 1);
    ok("why table has BM25 terms and fusion arithmetic", (await page.locator("[data-why] table tbody tr").count()) > 0 && (await page.locator("[data-why]").innerText()).includes("RRF"));
  }

  // quote check inline (use the reader passage)
  if (w >= 900) {
    const text = await page.locator("#reader .passage-text").first().innerText();
    const words = text.split(/\s+/).filter(Boolean);
    const quote = words.slice(2, 14).join(" ");
    await page.fill("[data-quote-form] textarea", quote);
    await page.click("[data-quote-form] button[type=submit]");
    await page.waitForSelector(".verify-result");
    const verdict = await page.locator(".verify-result .verdict").innerText();
    ok("real quote is FOUND (exactly or after normalising) " + tag, /^FOUND/.test(verdict), verdict);
    ok("found span is highlighted", (await page.locator(".verify-result mark.span-found").count()) === 1);
    const altered = quote.replace(/\d+/, (m) => String(Number(m) + 3)).replace(/alarm/i, "klaxon");
    await page.fill("[data-quote-form] textarea", altered === quote ? quote + " zzz" : altered);
    await page.click("[data-quote-form] button[type=submit]");
    await page.waitForFunction(() => document.querySelector(".verify-result .verdict")?.textContent === "NOT FOUND");
    ok("altered quote is NOT FOUND and shows the nearest passage", (await page.locator(".verify-result mark.span-run").count()) <= 1 && (await page.locator(".verify-result").innerText()).includes("NOT FOUND"));
    await page.fill("[data-quote-form] textarea", "too short");
    await page.click("[data-quote-form] button[type=submit]");
    ok("short quote is refused in the page, no request", (await page.locator(".verify-out .error-box").innerText()).includes("at least 5 words"));
  }

  // role switch
  await page.selectOption("#role", "compliance");
  await page.waitForFunction(() => document.querySelector("[data-count]") && /Compliance/.test(document.querySelector("[data-count]").textContent));
  const cIds = await docIds(page);
  ok("compliance sees KB-029 for the same query " + tag, cIds.includes("KB-029"), cIds.join());
  await page.screenshot({ path: `${out}/search-compliance-${w}.png`, fullPage: true });

  // second role
  await page.selectOption("#role", "support");
  await page.waitForSelector(".hit");
  await page.selectOption("#role2", "compliance");
  await page.waitForSelector(".diff-line:not([hidden])");
  ok("two-role view: two strips and two counts " + tag, (await page.locator("figure.strip").count()) === 2 && (await page.locator("[data-count]").count()) === 2);
  const diff = await page.locator(".diff-line").innerText();
  ok("diff line names the passages only compliance sees " + tag, /Shown to Compliance officer but not to Support agent: .*KB-029/.test(diff), diff);
  const cols = await page.$$eval(".role-results", (els) => els.map((e) => Math.round(e.getBoundingClientRect().left)));
  ok("two columns side by side on desktop, stacked on phone " + tag, w >= 900 ? cols[0] !== cols[1] : cols[0] === cols[1], cols.join());
  ok("no horizontal scroll, compare " + tag, await noScroll(page));
  await page.screenshot({ path: `${out}/compare-${w}.png`, fullPage: true });
  await page.selectOption("#role2", "");

  // superseded toggle
  await page.check("#sup");
  await page.waitForFunction(() => document.querySelector("[data-count]")?.textContent.includes("superseded documents included"));
  ok("include superseded shows SUPERSEDED labels " + tag, (await page.locator(".flag-superseded").count()) > 0);
  await page.uncheck("#sup");
  await page.waitForFunction(() => document.querySelector("[data-count]") && !document.querySelector("[data-count]").textContent.includes("superseded documents included") && document.querySelector(".hit"));

  // nonsense, empty
  await page.fill("#q", "zzxqv qwxzv plorf");
  await page.press("#q", "Enter");
  await page.waitForSelector("[data-state=no-results]");
  ok("no results: standard text, floor line, no points " + tag, (await page.locator("[data-state=no-results]").innerText()).includes("Not found in the documents searched. Try other words.") && (await page.locator("svg line.strip-floor").count()) === 1 && (await page.locator("svg circle").count()) === 0);
  await page.screenshot({ path: `${out}/noresults-${w}.png` });
  await page.fill("#q", "");
  await page.press("#q", "Enter");
  await page.waitForSelector("[data-state=empty]");
  ok("empty state shows three example chips " + tag, (await page.locator("button.chip").count()) === 3);
  await page.locator("button.chip").first().click();
  await page.waitForSelector(".hit");
  ok("chip runs its question " + tag, (await page.inputValue("#q")).startsWith("May a driver leave the yard"));

  // other screens
  for (const [hash, sel, label] of [["#/doc/KB-001?r=support", "table.kv", "document"], ["#/quote?r=support", "[data-quote-form]", "quote"], ["#/evals?r=support", ".eval-section", "evals"]]) {
    await page.goto(real + "/" + hash);
    await page.waitForSelector(sel);
    if (label === "evals") await page.waitForSelector("table");
    ok(`${label} screen has no horizontal scroll ${tag}`, await noScroll(page));
    await page.screenshot({ path: `${out}/${label}-${w}.png`, fullPage: true });
  }
  await page.goto(real + "/#/doc/KB-003?r=support");
  await page.waitForSelector(".doc-passage");
  ok("document: no stray text node reading null " + tag, await page.evaluate(() => ![...document.querySelectorAll("#main *")].some((e) => [...e.childNodes].some((n) => n.nodeType === 3 && n.nodeValue.trim() === "null"))));
  await page.locator("[data-passage-id=p_094f4de9] button.link-button").click();
  await page.waitForSelector("[data-passage-id=p_094f4de9] .passage-text");
  ok("document: passage text joins a hyphen at a line end " + tag, /door-open alarm/.test(await page.locator("[data-passage-id=p_094f4de9] .passage-text").innerText()));
  await page.goto(real + "/#/evals?r=support");
  await page.waitForSelector(".eval-section table");
  const floorTable = await page.locator("table", { has: page.locator("th", { hasText: "Dev, default floor" }) }).innerText();
  ok("evals: floor accuracy is a table of 'k of n' with readable labels " + tag, /28 of 35/.test(floorTable) && /Answerable questions, kept/.test(floorTable) && !/_dev_n|answerable_kept_dev/.test(await page.locator("[data-kind=retrieval]").innerText()));
  const kinds = await page.$$eval(".eval-section", (els) => els.map((e) => e.dataset.kind));
  ok("evals screen has a section for every kind " + tag, ["retrieval", "relations", "leakage", "mutation", "faithfulness"].every((k) => kinds.includes(k)), kinds.join());
  const faith = await page.locator("[data-kind=faithfulness]").innerText();
  ok("evals: faithfulness lists its failures and the cases that were not run", /FAIL/.test(faith) && /NOT RUN/.test(faith));
  ok("evals: faithfulness shows model, driver and n", /claude-code/.test(faith) && /n 21/.test(faith));
  ok("evals: every table sits in its own scroll container", await page.evaluate(() => [...document.querySelectorAll("#main table")].every((t) => t.closest(".scroll"))));
  ok("evals: numbers link to commands", (await page.locator("a.num-link").count()) > 20);
  await page.locator("a.num-link").first().click();
  ok("evals: clicking a number focuses its command", await page.evaluate(() => document.activeElement?.classList.contains("cmd")));
  await page.goto(real + "/#/quote?r=support");
  await page.waitForSelector("[data-quote-form]");
  await page.fill("[data-quote-form] textarea", "The door-open alarm fires after 10 minutes of continuous door-open state on a reefer trailer");
  await page.click("[data-quote-form] button[type=submit]");
  await page.waitForSelector(".verify-result");
  ok("quote screen: verdict shown " + tag, /FOUND/.test(await page.locator(".verify-result .verdict").innerText()));
  await page.fill("[data-quote-form] textarea", "The door-open alarm fires after 12 minutes of continuous door-open state on a reefer trailer");
  await page.click("[data-quote-form] button[type=submit]");
  await page.waitForFunction(() => document.querySelector(".verify-result .verdict")?.textContent === "NOT FOUND");
  ok("quote screen: altered number is NOT FOUND with a reason " + tag, (await page.locator(".verify-result").innerText()).length > 40);
  await page.screenshot({ path: `${out}/quote-notfound-${w}.png`, fullPage: true });
  ok(`no console errors on the happy paths ${tag}`, page.errs.length === 0, page.errs.join(" | "));
  await page.context().close();
}

// ---- states that make errors on purpose, reported apart from the happy paths
{
  const page = await open(1280, 900);
  await page.goto(real + "/#/doc/KB-029?r=support");
  await page.waitForSelector("h1");
  await page.waitForFunction(() => document.querySelector("h1")?.textContent === "Document not found");
  ok("forbidden document id shows 'Document not found' (404 logged by Chrome: expected)", true);
  await page.goto(real + "/#/doc/KB-999?r=support");
  await page.waitForFunction(() => document.querySelector("h1")?.textContent === "Document not found");
  ok("unknown document id looks the same", true);
  await page.context().close();
}
{
  const page = await open(1280, 900);
  let fail = true;
  await page.route("**/api/search**", (route) => (fail ? route.fulfill({ status: 500, contentType: "application/json", body: '{"error":"bad_request"}' }) : route.continue()));
  await page.goto(real + "/");
  await page.waitForSelector(".error-box");
  ok("search error shows message and Retry", (await page.locator(".error-box button").innerText()) === "Retry");
  await page.screenshot({ path: `${out}/error-1280.png` });
  fail = false;
  await page.locator(".error-box button").click();
  await page.waitForSelector(".hit");
  ok("Retry recovers", true);
  await page.context().close();
}
{
  const page = await open(1280, 900);
  await page.route("**/api/health", (route) => route.fulfill({ status: 503, contentType: "application/json", body: '{"ok":false,"python":"x","roles_loaded":[],"chunk_counts":{}}' }));
  await page.goto(real + "/");
  await page.waitForSelector("#health-banner:not([hidden])");
  ok("index unavailable banner appears when /api/health fails", (await page.locator("#health-banner").innerText()).includes("unavailable"));
  await page.screenshot({ path: `${out}/banner-1280.png` });
  await page.context().close();
}
{
  const page = await open(1280, 900);
  await page.goto(real + "/");
  await page.waitForSelector(".hit");
  ok("strip draw animation runs by default", (await page.locator("path.strip-line").evaluate((e) => getComputedStyle(e).animationName)) === "strip-draw");
  await page.context().close();
  const page2 = await open(1280, 900, { reducedMotion: "reduce" });
  await page2.goto(real + "/");
  await page2.waitForSelector(".hit");
  ok("reduced motion removes the strip draw", (await page2.locator("path.strip-line").evaluate((e) => getComputedStyle(e).animationName)) === "none");
  await page2.context().close();
}
// keyboard
{
  const page = await open(1280, 900);
  await page.goto(real + "/");
  await page.waitForSelector(".hit");
  const visited = [];
  for (let i = 0; i < 40; i++) {
    await page.keyboard.press("Tab");
    if (await page.evaluate(() => document.activeElement === document.body)) break; // focus left the page
    visited.push(await page.evaluate(() => { const e = document.activeElement; const cs = getComputedStyle(e); return [e.id || e.className || e.tagName, cs.outlineWidth, cs.outlineStyle, e.closest(".hit") ? "hit" : e.closest("#reader") ? "reader" : ""].join("|"); }));
  }
  console.log("tab order:", visited.join("  "));
  ok("Tab reaches skip link, nav, role select, query box", visited.some((v) => v.startsWith("skip-link")) && visited.some((v) => v.startsWith("role")) && visited.some((v) => v.startsWith("q|")));
  ok("Tab reaches a result link and the reader", visited.some((v) => v.endsWith("|hit")) && visited.some((v) => v.endsWith("|reader")), visited.join(" "));
  ok("every focused element shows a 3px outline", visited.every((v) => v.split("|")[1] === "3px" && v.split("|")[2] === "solid"), visited.join(" "));
  await page.keyboard.press("Enter");
  await page.context().close();
}
// skip link
{
  const page = await open(1280, 900);
  await page.goto(real + "/");
  await page.waitForSelector(".hit");
  await page.keyboard.press("Tab");
  await page.keyboard.press("Enter");
  ok("skip link moves focus to main and keeps the route", (await page.evaluate(() => document.activeElement.id)) === "main" && !page.url().includes("#main"));
  await page.context().close();
}

// ---- a malformed escape in the hash must not break the router
{
  const page = await open(1280, 900);
  await page.goto(real + "/#/%E0%A4%A");
  await page.waitForSelector(".hit");
  ok("malformed percent escape in the hash falls back to search, no error", page.errs.length === 0 && page.url().includes("#/search"), page.errs.join(" | ") + " " + page.url());
  await page.context().close();
}

// ---- the pages must work under the Content-Security-Policy the host sends (vercel.json)
{
  const config = JSON.parse(readFileSync(new URL("../../vercel.json", import.meta.url), "utf8"));
  const pageRule = config.headers.find((r) => !r.source.startsWith("/api"));
  const csp = pageRule.headers.find((x) => x.key === "Content-Security-Policy").value;
  const page = await open(1280, 900);
  await page.addInitScript(() => document.addEventListener("securitypolicyviolation", (e) => console.error("CSP violation: " + e.violatedDirective + " " + e.blockedURI)));
  await page.route("**/*", async (route) => {
    if (route.request().resourceType() !== "document") return route.continue();
    const response = await route.fetch();
    await route.fulfill({ response, headers: { ...response.headers(), "content-security-policy": csp } });
  });
  await page.goto(real + "/", { waitUntil: "networkidle" });
  await page.waitForSelector(".hit");
  await page.selectOption("#role2", "compliance");
  await page.waitForSelector(".diff-line:not([hidden])");
  await page.goto(real + "/#/doc/KB-001?r=support");
  await page.waitForSelector("table.kv");
  await page.goto(real + "/#/quote?r=support");
  await page.fill("[data-quote-form] textarea", "The door-open alarm fires after 12 minutes of continuous door-open state on a reefer trailer");
  await page.click("[data-quote-form] button[type=submit]");
  await page.waitForSelector(".verify-result");
  await page.goto(real + "/#/evals?r=support");
  await page.waitForSelector(".eval-section table");
  await page.waitForTimeout(200);
  ok("search, compare, document, quote and evals screens run under the host's CSP with no violation", page.errs.length === 0, csp + " :: " + page.errs.join(" | "));
  await page.context().close();
}

// ---- runs (fixture indexes and fixture traces)
for (const [w, h] of [[1280, 900], [360, 740]]) {
  const page = await open(w, h);
  await page.goto(fixture + "/#/runs?r=support");
  await page.waitForSelector(".banner");
  ok(`runs: banner and persistent label @${w}`, (await page.locator(".banner").innerText()).includes("not interactive") && (await page.locator(".run-persist-label").innerText()) === "Recorded model decisions, live tools");
  ok(`runs: no horizontal scroll @${w}`, await noScroll(page));
  await page.screenshot({ path: `${out}/runs-support-${w}.png`, fullPage: true });
  const rows = await page.$$eval("tr[data-run]", (els) => els.map((e) => [e.dataset.run, e.innerText.replace(/\s+/g, " ")]));
  console.log(w, "runs as support:", JSON.stringify(rows));
  ok(`runs: list has rows @${w}`, rows.length >= 4);
  ok(`runs: every outcome tag is explained and a run for a wider role has an Open as link @${w}`, (await page.locator("tbody tr .tag-help").count()) >= 3 && (await page.locator("tbody tr a", { hasText: "Open as" }).count()) >= 1);
  await page.context().close();
}
{
  const summary = [];
  for (const role of ["support", "engineer", "compliance"]) {
    const page = await open(1280, 900);
    await page.goto(fixture + `/#/runs?r=${role}`);
    await page.waitForSelector("tr[data-run]");
    const ids = await page.$$eval("tr[data-run]", (els) => els.map((e) => e.dataset.run));
    for (const id of ids) {
      await page.goto(fixture + `/#/runs/${id}?r=${role}`);
      await page.waitForFunction(() => !document.querySelector("#main [role=status]") && document.querySelector("h1"));
      await page.waitForTimeout(150);
      const info = await page.evaluate(() => ({
        badges: [...document.querySelectorAll(".step .badge")].map((b) => b.textContent),
        notValid: !!document.querySelector("[data-not-valid]"),
        notViewable: !!document.querySelector("[data-state=not-viewable]"),
        verdict: !!document.querySelector("[data-verdict-live]"),
        kept: document.querySelectorAll("[data-kept]").length, dropped: document.querySelectorAll("[data-dropped]").length,
        label: document.querySelector("[data-label=runs]")?.textContent,
        sw: document.documentElement.scrollWidth <= document.documentElement.clientWidth,
        answerText: document.querySelector("[data-answer]")?.innerText.slice(0, 80),
      }));
      summary.push({ role, id, ...info });
      if (info.notValid || role === "compliance") await page.screenshot({ path: `${out}/run-${role}-${id}.png`, fullPage: true });
    }
    ok(`runs as ${role}: no console errors`, page.errs.length === 0, page.errs.join(" | "));
    await page.context().close();
  }
  for (const r of summary) console.log(JSON.stringify(r));
  ok("runs: a run that diverges shows DIVERGED, not run, greyed answer and live verdict", summary.some((r) => r.badges.includes("DIVERGED") && r.badges.includes("not run") && r.notValid && r.verdict) || summary.some((r) => r.badges.includes("DIVERGED") && r.notValid));
  ok("runs: a matching run shows 'matches recording' and a checked answer", summary.some((r) => !r.notValid && !r.notViewable && r.badges.every((b) => b === "matches recording") && r.badges.length > 0 && r.label));
  ok("runs: a run recorded at a wider role is a card for a narrower role", summary.some((r) => r.notViewable));
  ok("runs: no horizontal scroll on any detail page", summary.every((r) => r.sw));
  const page = await open(360, 740);
  const mid = summary.find((r) => r.role === "compliance" && r.notValid) || summary.find((r) => r.role === "compliance");
  await page.goto(fixture + `/#/runs/${mid.id}?r=compliance`);
  await page.waitForSelector(".timeline");
  ok("runs phone: detail has no horizontal scroll, step details are disclosures", (await noScroll(page)) && (await page.locator(".step details").count()) > 0);
  await page.screenshot({ path: `${out}/run-phone.png`, fullPage: true });
  await page.context().close();
}
// ---- runs: the four recorded traces against the committed indexes
{
  const page = await open(1280, 900);
  const seen = {};
  for (const [role, id] of [["support", "r1_conflict"], ["support", "r2_insufficient"], ["engineer", "r3_injection"], ["compliance", "r1_conflict"]]) {
    await page.goto(real + `/#/runs/${id}?r=${role}`);
    await page.waitForSelector(".timeline");
    await page.waitForTimeout(150);
    seen[role + ":" + id] = await page.evaluate(() => ({
      badges: [...document.querySelectorAll(".step .badge")].map((b) => b.textContent),
      notValid: !!document.querySelector("[data-not-valid]"),
      kept: document.querySelectorAll("[data-kept]").length,
      dropped: document.querySelectorAll("[data-dropped]").length,
    }));
  }
  console.log("real runs:", JSON.stringify(seen));
  await page.goto(real + "/#/runs?r=support");
  await page.waitForSelector("tr[data-run]");
  const ids = await page.$$eval("tr[data-run]", (els) => els.map((e) => e.dataset.run));
  ok("runs (recorded): the four traces are listed", ["r1_conflict", "r2_insufficient", "r3_injection", "r4_rejected"].every((id) => ids.includes(id)), ids.join());
  ok("runs (recorded): a run replayed as its own role matches the recording", ["support:r1_conflict", "support:r2_insufficient", "engineer:r3_injection"].every((k) => seen[k].badges.length > 0 && seen[k].badges.every((b) => b === "matches recording") && !seen[k].notValid), JSON.stringify(seen));
  ok("runs (recorded): the run recorded as engineer can be opened from the support list", (await page.locator("tr[data-run=r3_injection] a", { hasText: "Open as Engineer" }).count()) === 1);
  await page.goto(real + "/#/runs/r1_conflict?r=support");
  await page.waitForSelector("[data-dropped]");
  ok("runs (recorded): a dropped number sentence names the missing number", /Not found in the cited passages: 8/.test(await page.locator("[data-answer]").innerText()));
  ok("runs (recorded): the conflict run shows kept and dropped sentences", seen["support:r1_conflict"].kept > 0 && seen["support:r1_conflict"].dropped > 0);
  ok("runs (recorded): a support run replayed as compliance diverges and is not shown as a valid answer", seen["compliance:r1_conflict"].badges.includes("DIVERGED") && seen["compliance:r1_conflict"].notValid);
  ok("runs (recorded): no console errors", page.errs.length === 0, page.errs.join(" | "));
  await page.context().close();
}
await browser.close();
const bad = results.filter((r) => !r[0]);
console.log(`\n${results.length - bad.length}/${results.length} passed`);
process.exit(bad.length ? 1 : 0);
