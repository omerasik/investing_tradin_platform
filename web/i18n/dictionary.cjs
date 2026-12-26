/* eslint-disable @typescript-eslint/no-require-imports -- Read by the checks, which run without the bundler. */
const fs = require("node:fs");
const path = require("node:path");

/** Every Turkish part file merged; a text in two files is refused, so that no part silently wins. */
function turkish() {
  const dir = path.join(__dirname, "tr");
  const out = {};
  for (const name of fs.readdirSync(dir).filter((n) => n.endsWith(".json")).sort()) {
    for (const [from, to] of Object.entries(JSON.parse(fs.readFileSync(path.join(dir, name), "utf8")))) {
      if (from in out && out[from] !== to) throw new Error(`twice, differently: ${JSON.stringify(from)} in ${name}`);
      out[from] = to;
    }
  }
  return out;
}
module.exports = { turkish };
