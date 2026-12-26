/* eslint-disable @typescript-eslint/no-require-imports -- A command-line tool. */
/**
 * Lists the English texts of the site as the translation dictionary wants them: what a reader can see, with every value that
 * code puts in written as a numbered gap. node scripts/i18n-texts.cjs [--missing] prints one JSON string per line.
 */
const fs = require("node:fs");
const path = require("node:path");
const ts = require("typescript");

const ROOT = path.join(__dirname, "..");
const SKIP_ATTRIBUTES = /^(className|href|src|id|htmlFor|key|name|type|role|method|action|target|rel|lang|dateTime|value|defaultValue|inputMode|autoComplete|pattern|step|min|max|form|accept|encType|data-.*|aria-(keyshortcuts|controls|describedby|labelledby|current|live|hidden|expanded|haspopup|sort|selected|pressed|checked|orientation|owns|activedescendant)|variant|tone|size|icon|align|kind|mode|as|status|state)$/;
const SKIP_CALLS = /^(cn|clsx|require|fetch|authorityUrl|getByTestId|querySelector|querySelectorAll|startsWith|endsWith|includes|split|join|replace|test|exec|match|get|set|has|delete|append|getItem|setItem|redirect|URL|URLSearchParams|RegExp|encodeURIComponent|Error|readEvidence|readJson|cookie|addEventListener|removeEventListener|dispatchEvent|CustomEvent|Event|toLocaleString|toLocaleDateString|DateTimeFormat|NumberFormat|localeCompare|padStart|padEnd|indexOf|lastIndexOf|at|slice|substring|createElement|setAttribute|getAttribute|getPropertyValue|closest|matches|matchMedia|setProperty)$/;

/** Whether a literal is a text for people, not a code, a class list, an address or a key. */
function readable(text) {
  const t = text.replace(/\{\d+\}/g, " ").trim();
  if (!/[a-z]{2}/.test(t) || /^(\/|#|\.|https?:|mailto:|use (client|server)$)/.test(t) || /[{}<>=;]|=>|\$\(|\\/.test(t)) return false;
  if (!/ /.test(t)) return /^[A-Z][a-z]+(['’][a-z]+)?[.!?:]?$/.test(t) || /^[A-Z][a-z]+[A-Z]?[a-z]*$/.test(t) && false;
  if (/^[\w-]+(:[\w-]+)*( [\w:/[\].%&>*#()-]+)*$/.test(t) && !/^[A-Z]/.test(t) && /(^|\s)[a-z]+(-|:)[a-z0-9]/.test(t)) return false; // class lists
  return true;
}

/** JSX text as React reads it: lines trimmed, empty lines dropped, joined by a space. */
function jsxText(raw) {
  const lines = raw.split(/\r?\n/);
  return lines.map((line, i) => {
    let l = line.replace(/\t/g, " ");
    if (i > 0) l = l.replace(/^ +/, "");
    if (i < lines.length - 1) l = l.replace(/ +$/, "");
    return l;
  }).filter((l, i, all) => l !== "" || i === 0 || i === all.length - 1).join(" ");
}

const norm = (text) => text.replace(/\s+/g, " ").trim();

function texts(file) {
  const found = new Set();
  const source = ts.createSourceFile(file, fs.readFileSync(file, "utf8"), ts.ScriptTarget.Latest, true, file.endsWith("x") ? ts.ScriptKind.TSX : ts.ScriptKind.TS);
  const add = (text) => { const t = norm(text); if (readable(t)) found.add(t); };
  function template(node) {
    let n = 0;
    return node.head.text + node.templateSpans.map((span) => `{${n++}}${span.literal.text}`).join("");
  }
  function skipped(node) {
    for (let p = node.parent; p; p = p.parent) {
      if (ts.isImportDeclaration(p) || ts.isExportDeclaration(p) || ts.isTypeNode(p) || ts.isLiteralTypeNode(p)) return true;
      if (ts.isJsxAttribute(p)) return SKIP_ATTRIBUTES.test(p.name.getText(source));
      if (ts.isCallExpression(p) || ts.isNewExpression(p)) {
        const callee = p.expression.getText(source).split(".").pop();
        if (SKIP_CALLS.test(callee)) return true;
        break;
      }
      if (ts.isPropertyAssignment(p) && p.name === node) return true;
      if (ts.isPropertyAssignment(p) && /^(keywords|testId|key|id|href|path|className|icon)$/.test(p.name.getText(source))) return true;
      if (ts.isElementAccessExpression(p) || ts.isCaseClause(p) || ts.isBinaryExpression(p) && /^(===|!==|==|!=|in)$/.test(p.operatorToken.getText(source))) return true;
      if (ts.isJsxExpression(p) || ts.isBlock(p) || ts.isSourceFile(p)) break;
    }
    return false;
  }
  function children(node) {
    let n = 0, sentence = "", letters = false, count = 0;
    for (const child of node.children) {
      if (ts.isJsxText(child)) {
        const t = jsxText(child.text);
        if (t) { sentence += t; count++; if (/[A-Za-z]{2}/.test(t)) letters = true; }
      } else if (ts.isJsxExpression(child)) {
        if (!child.expression) continue;
        const e = child.expression;
        if (ts.isStringLiteral(e) || ts.isNoSubstitutionTemplateLiteral(e)) { sentence += e.text; count++; if (/[A-Za-z]{2}/.test(e.text)) letters = true; }
        else { sentence += `{${n++}}`; count++; }
      } else { sentence += `{${n++}}`; count++; }
    }
    if (letters && count > 1) add(sentence);
  }
  (function visit(node) {
    if (ts.isJsxElement(node) || ts.isJsxFragment(node)) children(node);
    if (ts.isJsxText(node)) add(jsxText(node.text));
    else if ((ts.isStringLiteral(node) || ts.isNoSubstitutionTemplateLiteral(node)) && !skipped(node)) add(node.text);
    else if (ts.isTemplateExpression(node) && !skipped(node)) add(template(node));
    ts.forEachChild(node, visit);
  })(source);
  return found;
}

function files(dir) {
  return fs.readdirSync(dir, { withFileTypes: true }).flatMap((entry) => {
    const full = path.join(dir, entry.name);
    if (entry.isDirectory()) return files(full);
    return /\.tsx?$/.test(entry.name) && !/\.d\.ts$/.test(entry.name) ? [full] : [];
  });
}

function allTexts() {
  const out = new Map();
  for (const file of files(path.join(ROOT, "app")).sort()) for (const text of texts(file)) if (!out.has(text)) out.set(text, path.relative(ROOT, file));
  return out;
}

module.exports = { allTexts, readable };
if (require.main === module) {
  const missing = process.argv.includes("--missing");
  const dictionary = missing ? require(path.join(ROOT, "i18n", "dictionary.cjs")).turkish() : {};
  const filter = process.argv.find((arg) => arg.startsWith("--file="))?.slice(7);
  for (const [text, file] of allTexts()) if (!(text in dictionary) && (!filter || file.includes(filter))) console.log(JSON.stringify(text));
}
