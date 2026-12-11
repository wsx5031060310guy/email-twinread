"use strict";
// Reads {"addresses": [...], "libs": [...], "paths": [...]} as JSON on stdin and
// writes {"libraries": {name: {version, path} | {error}}, "results": [{name: result}]}
// as JSON on stdout. Used by email_twinread.libs; not meant to be run by hand.

const fs = require("fs");
const path = require("path");

function readStdin() {
  return fs.readFileSync(0, "utf8");
}

function findVersion(resolved, name) {
  let dir = path.dirname(resolved);
  for (;;) {
    const candidate = path.join(dir, "package.json");
    if (fs.existsSync(candidate)) {
      try {
        const pkg = JSON.parse(fs.readFileSync(candidate, "utf8"));
        if (pkg.name === name) return pkg.version || null;
      } catch (e) {
        // not a readable package.json; keep walking up
      }
    }
    const parent = path.dirname(dir);
    if (parent === dir) return null;
    dir = parent;
  }
}

function message(e) {
  if (e && typeof e.message === "string") return e.message;
  return String(e);
}

function accepted(input, value) {
  return { ok: true, normalized: value === input ? null : value };
}

const checkers = {
  validator(mod) {
    const isEmail = mod.isEmail || (mod.default && mod.default.isEmail);
    return (s) => (isEmail(s) ? { ok: true, normalized: null } : { ok: false, error: "isEmail returned false" });
  },
  zod(mod) {
    const z = mod.z || mod;
    const schema = typeof z.email === "function" ? z.email() : z.string().email();
    return (s) => {
      const r = schema.safeParse(s);
      if (r.success) return accepted(s, r.data);
      return { ok: false, error: r.error.issues[0].message };
    };
  },
  yup(mod) {
    const schema = mod.string().email();
    return (s) => {
      try {
        return accepted(s, schema.validateSync(s));
      } catch (e) {
        return { ok: false, error: message(e) };
      }
    };
  },
  joi(mod) {
    const schema = mod.string().email();
    return (s) => {
      const r = schema.validate(s);
      if (r.error) return { ok: false, error: message(r.error) };
      return accepted(s, r.value);
    };
  },
};

function main() {
  const req = JSON.parse(readStdin());
  const libraries = {};
  const runners = {};
  for (const name of req.libs) {
    let resolved;
    try {
      resolved = require.resolve(name, { paths: req.paths });
    } catch (e) {
      libraries[name] = { error: "not installed" };
      continue;
    }
    try {
      runners[name] = checkers[name](require(resolved));
      libraries[name] = { version: findVersion(resolved, name), path: resolved };
    } catch (e) {
      libraries[name] = { error: "failed to load: " + message(e) };
    }
  }
  const results = req.addresses.map((s) => {
    const row = {};
    for (const name of Object.keys(runners)) {
      try {
        row[name] = runners[name](s);
      } catch (e) {
        row[name] = { ok: false, error: message(e) };
      }
    }
    return row;
  });
  process.stdout.write(JSON.stringify({ libraries, results }));
}

main();
