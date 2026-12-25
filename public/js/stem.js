// Port of src/citebase/retrieval/tokenize.py (tokenizer and light stemmer), used only to mark
// the passage words that the BM25 terms of a hit came from. tests/unit/test_contrast.py compares
// this file's stem() with the Python one on a word list when node is available.

const VOWELS = new Set("aeiou");
export const STOPWORDS = new Set(
  (
    "a an the and or but of to in on at for by with from into onto over under about as than then " +
    "is are was were be been being am it its this that these those there their they them he she " +
    "his her we us our you your i me my do does did done can could would should will what which " +
    "who whom whose how when where why while if so such also any each per via during after before " +
    "has have had having"
  ).split(/\s+/),
);

const hasVowel = (w) => [...w].some((ch) => VOWELS.has(ch));
const isAlpha = (w) => /^\p{L}+$/u.test(w);

function undouble(stem) {
  const n = stem.length;
  if (n >= 3 && stem[n - 1] === stem[n - 2] && !"lszaeiou".includes(stem[n - 1])) return stem.slice(0, -1);
  return stem;
}

export function stem(token) {
  if (token.length <= 2 || !isAlpha(token)) return token;
  let word = token;
  if (word.length > 4 && (word.endsWith("ies") || word.endsWith("ied"))) return word.slice(0, -3) + "y";
  if (word.endsWith("sses")) word = word.slice(0, -2);
  else if (word.length > 3 && word.endsWith("s") && !/(ss|us|is)$/.test(word)) word = word.slice(0, -1);
  for (const suffix of ["ing", "ed"]) {
    if (word.length <= 3 || !word.endsWith(suffix)) continue;
    if (suffix === "ed" && word.endsWith("eed")) continue;
    const rest = word.slice(0, -suffix.length);
    if (rest.length >= 2 && hasVowel(rest)) {
      word = rest;
      break;
    }
  }
  if (word.length >= 3 && word.endsWith("e") && !word.endsWith("ee")) word = word.slice(0, -1);
  return undouble(word);
}

export function normaliseToken(raw) {
  return raw.normalize("NFKC").replace(/\u00ad/g, "").toLowerCase().replace(/['\u2019]/g, "");
}

// Word spans of the original text with their stems (stopwords have stem null).
const WORD_RE = /[\p{L}\p{N}\u00ad]+(?:\.[0-9]+)*/gu;
export function wordSpans(text) {
  const spans = [];
  for (const m of text.matchAll(WORD_RE)) {
    const norm = normaliseToken(m[0]);
    if (!norm || STOPWORDS.has(norm)) continue;
    spans.push({ start: m.index, end: m.index + m[0].length, stem: stem(norm) });
  }
  return spans;
}

// Ranges [start, end) of words whose stem is one of `terms`, merged when they touch.
export function matchedRanges(text, terms) {
  const wanted = new Set(terms);
  if (wanted.size === 0) return [];
  return wordSpans(text)
    .filter((w) => wanted.has(w.stem))
    .map((w) => [w.start, w.end]);
}

// Split text into segments [{text, mark}] for the given ranges (sorted, non-overlapping).
export function segments(text, ranges) {
  const out = [];
  let at = 0;
  for (const [start, end] of [...ranges].sort((a, b) => a[0] - b[0])) {
    if (start < at) continue;
    if (start > at) out.push({ text: text.slice(at, start), mark: false });
    out.push({ text: text.slice(start, end), mark: true });
    at = end;
  }
  if (at < text.length) out.push({ text: text.slice(at), mark: false });
  return out;
}
