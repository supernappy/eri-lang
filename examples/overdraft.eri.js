
"use strict";
const crypto = require("crypto");
const fs = require("fs");
const GRANTS = new Set();
let __chain = "GENESIS";
const __receipts = [];
function __receipt(kind, detail) {
  const i = __receipts.length;
  const h = crypto.createHash("sha256")
    .update(`${i}|${kind}|${detail}|${__chain}`).digest("hex");
  __receipts.push({ i, kind, detail, prev: __chain, hash: h });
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
  __receipt("power", `read_file ${p} (${c.length} chars)`);
  return c;
}
async function __fetchText(u) {
  __need("net", "fetch");
  const r = await fetch(u, { headers: { "User-Agent": "Ola/1.0" } });
  const t = await r.text();
  __receipt("power", `fetch ${u} (${t.length} chars)`);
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
const __CHECK = process.argv.includes("check");
let __checks = 0, __examples = 0;

(async () => {
  __receipt("run", "program started");
  async function withdraw(balance, amount) {
    if (!(((amount > 0) && (amount <= balance)))) throw new Error("VOW BROKEN in withdraw(): requires failed \u2014 (amount > 0 and amount <= balance) with " + "balance=" + __fmt(balance) + ", " + "amount=" + __fmt(amount));
    __receipt("vow", "withdraw requires held");
    let __result = null;
    try {
      throw { __ola_return: (balance - amount) };
    } catch (__e) {
      if (__e && typeof __e === "object" && "__ola_return" in __e) { __result = __e.__ola_return; } else { throw __e; }
    }
    if (!((__result === (balance - amount)))) throw new Error("VOW BROKEN in withdraw(): ensures failed \u2014 (result == balance - amount) with result=" + __fmt(__result));
    __receipt("vow", "withdraw ensures held");
    return __result;
  }
  let my_balance = 50;
  console.log(__fmt("attempting to withdraw 100 from a balance of 50..."));
  my_balance = (await withdraw(my_balance, 100));
  console.log(__fmt("this line never prints"));
  __receipt("run", "program finished clean");
  if (__CHECK) console.log(`✓ ${__checks} checks passed across ${__examples} examples`);
  if (process.argv.includes("--receipts")) {
    const __out = process.argv[1] + ".receipts.json";
    fs.writeFileSync(__out, JSON.stringify(__receipts, null, 1));
    console.log(`⛓ ${__receipts.length} receipts written to ${__out} — chain head ${__chain.slice(0, 16)}…`);
  }
})().catch(e => { console.error("ola: " + e.message); process.exit(1); });
