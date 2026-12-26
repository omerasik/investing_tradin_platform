/* eslint-disable @typescript-eslint/no-require-imports -- Checks of the Turkish pages, loaded through the TypeScript transpiler. */
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const ts = require("typescript");

require.extensions[".ts"] = require.extensions[".tsx"] = (module, file) => module._compile(
  ts.transpileModule(fs.readFileSync(file, "utf8"), { fileName: file, compilerOptions: { target: ts.ScriptTarget.ES2022, module: ts.ModuleKind.CommonJS, esModuleInterop: true, resolveJsonModule: true, jsx: ts.JsxEmit.ReactJSX } }).outputText, file);
const ROOT = path.join(__dirname, "..");
const { translateTurkish, parseLocale, PATTERN_LIMIT } = require(path.join(ROOT, "i18n/translate.ts"));
const { turkish } = require(path.join(ROOT, "i18n/dictionary.cjs"));
const { allTexts } = require("./i18n-texts.cjs");

// Every part file is part of the dictionary the pages use, and no text is in two parts differently (dictionary.cjs throws).
const dictionary = turkish();
const parts = fs.readdirSync(path.join(ROOT, "i18n/tr")).filter((name) => name.endsWith(".json"));
const index = fs.readFileSync(path.join(ROOT, "i18n/tr/index.ts"), "utf8");
for (const part of parts) assert.ok(index.includes(`./${part}"`), `${part} is not in i18n/tr/index.ts`);

// A Turkish sentence keeps every gap of its English one ("{1=}" leaves one out on purpose), so that no value is lost or shown twice.
const gaps = (text) => (text.match(/\{\d+=?\}/g) ?? []).map((gap) => gap.replace("=", "")).sort().join();
for (const [english, turkishText] of Object.entries(dictionary)) {
  assert.equal(gaps(turkishText), gaps(english), `gaps differ: ${JSON.stringify(english)}`);
  assert.equal(turkishText.trim() === "" && /\{\d+\}/.test(english), false, `empty: ${JSON.stringify(english)}`);
}

// The translator: whole texts, gaps that are translated too, sentences joined by code, dates, space kept, unknown text kept.
assert.equal(translateTurkish("  Live trading: disabled "), "  Canlı işlem: kapalı ");
assert.equal(translateTurkish("Theme: system. Switch to light"), "Tema: sistem. açık temaya geç");
assert.equal(translateTurkish("Showing 5 of 12 recorded series. See all"), "12 kayıtlı seriden 5 tanesi gösteriliyor. Tümünü gör");
assert.equal(
  translateTurkish("Deepest fall in the year to 24 Dec 2026: −1.0%. Report of the year that ended 31 Dec 2025. Valid until 31 Mar 2027."),
  "24 Ara 2026 tarihine kadarki yılda en derin düşüş: −1.0%. 31 Ara 2025 tarihinde biten yılın raporu. Son geçerlilik günü: 31 Mar 2027.");
assert.equal(translateTurkish("Speaks for it\n   "), "Lehine olanlar\n   ");
assert.equal(translateTurkish("AAPL"), "AAPL");
assert.equal(translateTurkish("A sentence nobody wrote down."), "A sentence nobody wrote down.");
assert.equal(translateTurkish("12.50 USD"), "12.50 USD");

// Words of trading keep their meaning: a position is long or short, a status is open.
assert.equal(translateTurkish("Long"), "Long (alış)");
assert.equal(translateTurkish("Short"), "Short (açığa satış)");
assert.equal(translateTurkish("Open"), "Açık");

// A long text cannot make the sentences with gaps slow: they are tried on short texts only, a long one sentence by sentence.
{
  const slowest = "Dividends in these days: you recorded {0} {1}, the price source lists {2} {3} before tax for what you held.";
  const middle = slowest.split(/\{\d+\}/).slice(0, -1).join(" x ");
  let text = "";
  while (text.length < 1999) text += `${middle} y `;
  const started = process.hrtime.bigint();
  translateTurkish(`${text.slice(0, 1999)} zz`);
  translateTurkish(`${text.slice(0, PATTERN_LIMIT)} zz`);
  const ms = Number(process.hrtime.bigint() - started) / 1e6;
  assert.ok(ms < 150, `a crafted long text took ${ms.toFixed(0)} ms`);
}

// translate="no" covers every element below it: what a person typed stays as it is, also inside a link or a paragraph.
{
  const { jsx } = require("react/jsx-runtime");
  const { renderToStaticMarkup } = require("react-dom/server");
  const { inLocale } = require(path.join(ROOT, "i18n/element.tsx"));
  const Text = ({ tag, given }) => inLocale("tr", tag, given);
  const typed = (props) => jsx(Text, { tag: "div", given: { ...props, children: [jsx(Text, { tag: "p", given: { children: "Open" } }, "a"), jsx("span", { children: jsx(Text, { tag: "b", given: { title: "Long", children: "Short" } }) }, "b")] } });
  assert.equal(renderToStaticMarkup(typed({})), '<div><p>Açık</p><span><b title="Long (alış)">Short (açığa satış)</b></span></div>');
  assert.equal(renderToStaticMarkup(typed({ translate: "no" })), '<div translate="no"><p>Open</p><span><b title="Long">Short</b></span></div>');
}

// The language: the reader's choice first, then the browser's first language, English otherwise.
assert.equal(parseLocale("tr", "en-US"), "tr");
assert.equal(parseLocale("en", "tr-TR"), "en");
assert.equal(parseLocale(undefined, "tr-TR,tr;q=0.9,en;q=0.8"), "tr");
assert.equal(parseLocale("de", "nl-NL,en;q=0.5"), "en");
assert.equal(parseLocale(undefined, null), "en");

// How much of the site has Turkish. It may only grow: raise the floor with every part that is added.
const FLOOR = Number(fs.readFileSync(path.join(ROOT, "i18n/covered-floor.txt"), "utf8"));
const texts = [...allTexts().keys()];
const covered = texts.filter((text) => text in dictionary).length;
console.log(`i18n: ${covered} of ${texts.length} texts of the site have Turkish; ${parts.length} parts, ${Object.keys(dictionary).length} entries.`);
assert.ok(covered >= FLOOR, `Turkish covers ${covered} texts, fewer than the floor ${FLOOR}`);
console.log("i18n checks passed.");
