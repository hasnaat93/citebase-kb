// The rank strip (the signature element): a recorder chart on ruled paper. x is rank 1 to 10,
// the line is the evidence of each ranked passage, the dashed red line is the evidence floor.
// Points below the floor are hollow and are not listed. SVG, no library.
import { h, s, fmt } from "./dom.js";

let counter = 0;
const RANKS = 10;

// Shared y maximum so two roles are drawn on the same scale.
export function yMaxFor(responses) {
  let top = 0;
  for (const r of responses) {
    if (!r) continue;
    top = Math.max(top, r.floor.threshold);
    for (const p of r.strip) top = Math.max(top, p.evidence);
  }
  return top > 0 ? top * 1.15 : 1;
}

function grid(id, plotW, plotH, left, top) {
  const defs = s("defs", {});
  const minor = s("pattern", { id: id + "-minor", width: 8, height: 8, patternUnits: "userSpaceOnUse" });
  minor.append(s("path", { d: "M 8 0 L 0 0 0 8", class: "strip-minor" }));
  const major = s("pattern", { id: id + "-major", width: 40, height: 40, patternUnits: "userSpaceOnUse" });
  major.append(s("path", { d: "M 40 0 L 0 0 0 40", class: "strip-major" }));
  defs.append(minor, major);
  return [
    defs,
    s("rect", { x: left, y: top, width: plotW, height: plotH, fill: `url(#${id}-minor)` }),
    s("rect", { x: left, y: top, width: plotW, height: plotH, fill: `url(#${id}-major)` }),
  ];
}

/**
 * response: SearchResponse ({strip, floor, not_found}); options: {width, height, yMax, label}.
 * Returns a <figure> holding the SVG and a text table alternative.
 */
export function renderStrip(response, { width, height, yMax, label }) {
  const id = "strip" + ++counter;
  const left = 36;
  const right = 10;
  const top = 10;
  const bottom = 22;
  const plotW = Math.max(120, width - left - right);
  const plotH = Math.max(60, height - top - bottom);
  const y = (v) => top + plotH - (Math.min(v, yMax) / yMax) * plotH;
  const x = (rank) => left + ((rank - 1) / (RANKS - 1)) * plotW;
  const floorY = y(response.floor.threshold);
  const points = response.strip;

  const title = `Rank strip for ${label}: evidence of the top ${RANKS} ranked passages against the floor.`;
  const svg = s("svg", {
    viewBox: `0 0 ${width} ${height}`,
    width,
    height,
    role: "img",
    "aria-label": title,
    "data-points": points.length,
  });
  svg.append(...grid(id, plotW, plotH, left, top));

  // Floor line and label.
  svg.append(
    s("line", { x1: left, x2: left + plotW, y1: floorY, y2: floorY, class: "strip-floor", "data-role": "floor" }),
    s("text", { x: left + plotW - 4, y: floorY - 5, "text-anchor": "end", class: "strip-floor-label" }, "floor"),
  );

  // Axis text: y max, zero, rank ticks.
  svg.append(
    s("text", { x: left - 4, y: top + 9, "text-anchor": "end", class: "strip-text" }, fmt(yMax, 1)),
    s("text", { x: left - 4, y: top + plotH, "text-anchor": "end", class: "strip-text" }, "0"),
  );
  for (const rank of [1, 5, 10]) {
    svg.append(s("text", { x: x(rank), y: height - 6, "text-anchor": "middle", class: "strip-text" }, String(rank)));
  }
  svg.append(s("text", { x: left + plotW * 0.75, y: height - 6, "text-anchor": "middle", class: "strip-text" }, "rank"));

  if (points.length > 0) {
    const d = points.map((p, i) => `${i === 0 ? "M" : "L"} ${x(p.rank).toFixed(1)} ${y(p.evidence).toFixed(1)}`).join(" ");
    svg.append(s("path", { d, class: "strip-line", pathLength: 1 }));
    for (const p of points) {
      const dot = s("circle", {
        cx: x(p.rank).toFixed(1),
        cy: y(p.evidence).toFixed(1),
        r: 4.5,
        class: p.above_floor ? "strip-point-solid" : "strip-point-hollow",
        "data-above": p.above_floor ? "1" : "0",
      });
      dot.append(s("title", {}, `rank ${p.rank}: evidence ${fmt(p.evidence)}, ${p.above_floor ? "above" : "below"} the floor`));
      svg.append(dot);
    }
  }

  const rows = points.map((p) =>
    h("tr", {}, h("td", { class: "num" }, p.rank), h("td", { class: "num" }, fmt(p.evidence)),
      h("td", {}, p.above_floor ? "above the floor, listed" : "below the floor, hollow point, not listed")),
  );
  const table = h(
    "table",
    {},
    h("caption", {}, `Rank strip for ${label}, as a table`),
    h("thead", {}, h("tr", {}, h("th", { class: "num" }, "Rank"), h("th", { class: "num" }, "Evidence"), h("th", {}, "Against the floor"))),
    h("tbody", {}, rows.length ? rows : h("tr", {}, h("td", { colspan: 3 }, "No ranked passage reached the floor."))),
  );
  const caption = response.not_found
    ? `Floor ${fmt(response.floor.threshold)}. No passage reached it, so no points are drawn.`
    : `Floor ${fmt(response.floor.threshold)}. Of the top ${points.length} candidates, ${points.filter((p) => p.above_floor).length} are above it (filled, listed) and ${points.filter((p) => !p.above_floor).length} below it (hollow, not listed). The list can also hold passages ranked below the strip.`;
  return h(
    "figure",
    { class: "strip", "data-strip": label },
    svg,
    h("figcaption", {}, caption),
    h("details", {}, h("summary", {}, "Rank strip as a table"), h("div", { class: "scroll" }, table)),
  );
}

// Width for a strip drawn inside `container`.
export function stripSize(container) {
  const width = Math.max(260, Math.floor(container.clientWidth || 320));
  const height = width < 420 ? 120 : 160;
  return { width, height };
}
