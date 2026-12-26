
"use strict";
const crypto = require("crypto");
const fs = require("fs");
const GRANTS = new Set();
let __chain = "GENESIS";
const __receipts = [];
function __receipt(kind, detail, data) {
  const i = __receipts.length;
  let base = `${i}|${kind}|${detail}|${__chain}`;
  if (data !== undefined && data !== null) base += `|${data}`;
  const h = crypto.createHash("sha256").update(base).digest("hex");
  const entry = { i, kind, detail, prev: __chain, hash: h };
  if (data !== undefined && data !== null) entry.data = data;
  __receipts.push(entry);
  __chain = h;
}
function __fmt(v) {
  if (v === true) return "true";
  if (v === false) return "false";
  if (v === null || v === undefined) return "nothing";
  if (typeof v === "number" && Number.isInteger(v)) return String(v);
  if (Array.isArray(v)) return "[" + v.map(__fmt).join(", ") + "]";
  if (typeof v === "object")
    return "{" + Object.entries(v).map(([k, x]) => k + ": " + __fmt(x)).join(", ") + "}";
  return String(v);
}
function __add(a, b) {
  if (typeof a === "string" || typeof b === "string") return __fmt(a) + __fmt(b);
  if (Array.isArray(a) && Array.isArray(b)) return a.concat(b);
  return a + b;
}
function __need(cap, f) {
  if (!GRANTS.has(cap))
    throw new Error(`CAPABILITY DENIED: ${f}() needs 'grant ${cap}' at the top of the program`);
}
function __pay(amount, to) {
  __need("money", "pay");
  __receipt("power", `pay ${__fmt(amount)} to ${to}`);
  return amount;
}
function __readFile(p) {
  __need("files", "read_file");
  const c = fs.readFileSync(p, "utf8");
  __receipt("power", `read_file ${p} (${c.length} chars)`, c);
  return c;
}
function __writeFile(p, c) {
  __need("files", "write_file");
  fs.writeFileSync(p, String(c));
  __receipt("power", `write_file ${p} (${String(c).length} chars)`, String(c));
  return String(c).length;
}
async function __fetchText(u) {
  __need("net", "fetch");
  const r = await fetch(u, { headers: { "User-Agent": "Ola/1.0" } });
  const t = await r.text();
  __receipt("power", `fetch ${u} (${t.length} chars)`, t);
  return t;
}
const __len = x => x.length;
function __push(l, v) { l.push(v); return l; }
const __keys = o => Object.keys(o);
function __range(n) { return Array.from({ length: n }, (_, i) => i); }
const __upper = s => String(s).toUpperCase();
const __lower = s => String(s).toLowerCase();
const __split = (s, sep) => String(s).split(sep);
const __join = (l, sep) => l.map(__fmt).join(sep);
const __contains = (a, b) => a.includes(b);
const SHAPES = {};
const __SHAPED = new WeakMap();
function __defShape(name, fields) { SHAPES[name] = fields; }
function __ruleOk(rule, v) {
  switch (rule) {
    case "text": return typeof v === "string";
    case "number": return typeof v === "number";
    case "cents": return typeof v === "number" && v >= 0;
    case "count": return Number.isInteger(v) && v >= 0;
    case "bool": return typeof v === "boolean";
    case "anything": return true;
    default: return __SHAPED.get(v) === rule;
  }
}
function __checkShape(name, obj) {
  const fields = SHAPES[name];
  if (!fields) throw new Error(`SHAPE BROKEN: '${name}' is not a declared shape`);
  for (const k of Object.keys(obj))
    if (!(k in fields))
      throw new Error(`SHAPE BROKEN: ${name} has no field called '${k}'`);
  for (const [f, spec] of Object.entries(fields)) {
    if (!(f in obj))
      throw new Error(`SHAPE BROKEN: ${name} is missing its '${f}' field`);
    const v = obj[f];
    if (!__ruleOk(spec.rule, v))
      throw new Error(`SHAPE BROKEN: ${name}.${f} must be ${spec.rule}, got ${__fmt(v)}`);
    if (spec.where && !spec.where(v))
      throw new Error(`SHAPE BROKEN: ${name}.${f} failed its where rule, got ${__fmt(v)}`);
  }
}
function __makeShape(name, obj) {
  const fields = SHAPES[name];
  if (fields)
    for (const [f, spec] of Object.entries(fields)) {
      const v = obj[f];
      if (v && typeof v === "object" && !Array.isArray(v)
          && spec.rule in SHAPES && __SHAPED.get(v) !== spec.rule)
        obj[f] = __makeShape(spec.rule, v);
    }
  __checkShape(name, obj);
  __receipt("shape", `${name} made — valid by construction`);
  __SHAPED.set(obj, name);
  const proxy = new Proxy(obj, {
    set(t, k, v) {
      const spec = (SHAPES[name] || {})[k];
      if (spec && v && typeof v === "object" && spec.rule in SHAPES
          && __SHAPED.get(v) !== spec.rule)
        v = __makeShape(spec.rule, v);
      const had = k in t, old = t[k];
      t[k] = v;
      try { __checkShape(name, t); }
      catch (e) { if (had) t[k] = old; else delete t[k]; throw e; }
      return true;
    }
  });
  __SHAPED.set(proxy, name);
  return proxy;
}
const __CHECK = process.argv.includes("check");
let __checks = 0, __examples = 0;

(async () => {
  __receipt("run", "program started");
  GRANTS.add("net");
  GRANTS.add("money");
  async function total_for(orders) {
    if (!((__len(orders) > 0))) throw new Error("VOW BROKEN in total_for(): requires failed \u2014 (len(orders) > 0) with " + "orders=" + __fmt(orders));
    __receipt("vow", "total_for requires held");
    let __result = null;
    try {
      let t = 0;
      for (let o of (orders)) {
        t = __add(t, ((o)["price"] * (o)["qty"]));
      }
      throw { __ola_return: t };
    } catch (__e) {
      if (__e && typeof __e === "object" && "__ola_return" in __e) { __result = __e.__ola_return; } else { throw __e; }
    }
    if (!((__result >= 0))) throw new Error("VOW BROKEN in total_for(): ensures failed \u2014 (result >= 0) with result=" + __fmt(__result));
    __receipt("vow", "total_for ensures held");
    return __result;
  }
  if (__CHECK) {
    __examples++;
    if (!(((await total_for([{"item": "Mug", "price": 10, "qty": 2}])) === 20))) throw new Error("CHECK FAILED: (total_for([...]) == 20)");
    __checks++;
    if (!(((await total_for([{"item": "Cake", "price": 48, "qty": 1}])) === 48))) throw new Error("CHECK FAILED: (total_for([...]) == 48)");
    __checks++;
  }
  let page = (await __fetchText("https://example.com"));
  if (__contains(page, "Example Domain")) {
    console.log(__fmt("fetched the live web \u2014 allowed under grant net"));
  }
  let orders = [{"item": "Morning Bouquet", "price": 35, "qty": 1}, {"item": "Sourdough & Jam Box", "price": 24, "qty": 2}];
  for (let o of (orders)) {
    console.log(__fmt(__add(__add(__add(__add(__add("  ", (o)["item"]), " x"), (o)["qty"]), " \u2014 $"), ((o)["price"] * (o)["qty"]))));
  }
  let due = (await total_for(orders));
  console.log(__fmt(__add("total due: $", due)));
  __pay(due, "Juniper & Rye");
  console.log(__fmt("paid under grant money"));
  console.log(__fmt("the run's receipts are chained \u2014 run verify and try rewriting one"));
  __receipt("run", "program finished clean");
  if (__CHECK) console.log(`✓ ${__checks} checks passed across ${__examples} examples`);
  if (process.argv.includes("--receipts")) {
    const __out = process.argv[1] + ".receipts.json";
    fs.writeFileSync(__out, JSON.stringify(__receipts, null, 1));
    console.log(`⛓ ${__receipts.length} receipts written to ${__out} — chain head ${__chain.slice(0, 16)}…`);
  }
})().catch(e => { console.error("ola: " + e.message); process.exit(1); });
