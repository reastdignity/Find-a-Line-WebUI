// The licences of the libraries a bundle may hold, as one text (dist/THIRD-PARTY-LICENSES.txt, written by build.mjs).
// Which packages: the ones the lock file reaches from package.json's `dependencies`, each resolved as Node resolves
// it (the nearest node_modules upwards), through their dependencies, peers and optional ones. Not esbuild's inputs
// alone: a package may come prebuilt with its own dependencies inside (@geoman-io/leaflet-geoman-free holds Turf and
// lodash), and esbuild then sees one package. `exclude` (patterns on name@version) stops the walk at a package, so
// what only it needs stays out too (apache-arrow's @types/node and its undici-types: types, never bundled).
// Which text: every file of the package's own folder named LICENSE, LICENCE, COPYING or NOTICE (the notices after
// "With the following notices:"), as it is but for the line endings (LF) and the white space at its ends. A package
// without such a file needs its text kept by hand in `byHand` (licences/<name>@<version>.txt, a scope's "/" written
// "__"; where each came from: licences/README.md): its version is in the file's name, so an upgrade asks for the
// text again. The build stops, and writes nothing, on a package without a text, on a hand-kept text no package
// uses, on a package of one platform (os or cpu in the lock: dist must be the same everywhere), and on a package
// esbuild bundled that the walk did not reach (`bundled`: the inputs of esbuild's metafile).
// Packages with the same text share one block. The order is by name, in code units (the same on every system).
import { existsSync, readdirSync, readFileSync } from "node:fs";

const TEXT_FILE = /^(licen[sc]e|copying|notice)(-[a-z0-9_]+)*(\.(txt|md|markdown))?$/i;
const NOTICE_FILE = /^notice/i;
const RULE = "\n\n-----------\n\n";

const lf = (text) => text.replace(/\r\n?/g, "\n").trim();
const byCodeUnit = (a, b) => (a < b ? -1 : a > b ? 1 : 0);
const handName = (id) => `${id.replace("/", "__")}.txt`;

/** The lock's path of `name` as seen from the package at `from` ("" is the root), or null when the lock has none. */
function resolve(packages, from, name) {
  for (let at = from; ; at = at.slice(0, Math.max(0, at.lastIndexOf("/node_modules/")))) {
    const path = `${at ? `${at}/` : ""}node_modules/${name}`;
    if (packages[path]) return path;
    if (!at) return null;
  }
}

/** The packages to name, {id: path}: the walk of the lock from the root's `dependencies`. */
export function runtimePackages(lock, exclude = []) {
  const packages = lock.packages;
  const found = new Map();
  const seen = new Set();
  const walk = (from, names, mayMiss) => {
    for (const name of names) {
      const path = resolve(packages, from, name);
      if (!path) {
        if (mayMiss) continue;
        throw new Error(`licences: package-lock.json has no ${name} for "${from || "the root"}": run npm install`);
      }
      if (seen.has(path)) continue;
      seen.add(path);
      const entry = packages[path];
      const id = `${name}@${entry.version}`;
      if (exclude.some((pattern) => pattern.test(id))) continue;
      if (entry.os || entry.cpu) {
        throw new Error(`licences: ${id} is a package of one platform (os or cpu in package-lock.json), and dist `
          + "must be the same on every system: exclude it if it is never bundled");
      }
      found.set(id, path);
      walk(path, Object.keys(entry.dependencies ?? {}), false);
      walk(path, [...Object.keys(entry.optionalDependencies ?? {}), ...Object.keys(entry.peerDependencies ?? {})], true);
    }
  };
  walk("", Object.keys(packages[""].dependencies ?? {}), false);
  return found;
}

/** A package's text from its own folder, or null without a licence file there. */
function ownText(dir) {
  const names = existsSync(dir) ? readdirSync(dir).filter((name) => TEXT_FILE.test(name)).sort(byCodeUnit) : [];
  const read = (name) => lf(readFileSync(`${dir}/${name}`, "utf8"));
  const licences = names.filter((name) => !NOTICE_FILE.test(name)).map(read);
  const notices = names.filter((name) => NOTICE_FILE.test(name)).map(read);
  if (!licences.length) return null;
  return [...licences, ...notices.map((notice) => `With the following notices:\n\n${notice}`)].join("\n\n");
}

/**
 * The file's text and the packages it names.
 * root: the folder of package-lock.json and node_modules; byHand: the folder of the hand-kept texts;
 * append: whole blocks added at the end (code copied into src, which is no package);
 * bundled: the paths of esbuild's inputs (metafile.inputs' keys), each of whose packages the text must name.
 */
export function licenceFile({ root = ".", byHand = "licences", exclude = [], append = [], bundled = [] } = {}) {
  const lock = JSON.parse(readFileSync(`${root}/package-lock.json`, "utf8"));
  const packages = runtimePackages(lock, exclude);
  const hand = new Set(existsSync(byHand) ? readdirSync(byHand).filter((name) => /@[^@]*\.txt$/.test(name)) : []);
  const texts = new Map();      // a text -> the ids with it
  const without = [];
  for (const [id, path] of packages) {
    let text = ownText(`${root}/${path}`);
    if (text === null && hand.delete(handName(id))) text = lf(readFileSync(`${byHand}/${handName(id)}`, "utf8"));
    if (text === null) without.push(id);
    else texts.set(text, [...(texts.get(text) ?? []), id]);
  }
  if (without.length) {
    throw new Error(`licences: no licence file in ${without.join(", ")}: put the text of each, from its own `
      + `repository, into ${byHand}/ as ${without.map(handName).join(", ")} and name the source in its README.md`);
  }
  if (hand.size) {
    throw new Error(`licences: ${[...hand].join(", ")} in ${byHand}/ belongs to no package of this version without `
      + "a licence file of its own: remove it, or check the text again and rename it after an upgrade");
  }
  const missed = new Set();
  for (const input of bundled) {
    const at = input.lastIndexOf("node_modules/");
    if (at < 0) continue;
    const parts = input.slice(at + "node_modules/".length).split("/");
    const dir = input.slice(0, at) + `node_modules/${parts[0].startsWith("@") ? `${parts[0]}/${parts[1]}` : parts[0]}`;
    const { name, version } = JSON.parse(readFileSync(`${root}/${dir}/package.json`, "utf8"));
    if (!packages.has(`${name}@${version}`)) missed.add(`${name}@${version}`);
  }
  if (missed.size) {
    throw new Error(`licences: bundled, but not among the runtime dependencies of package-lock.json: `
      + `${[...missed].join(", ")} (a dev dependency imported by src, or one that an exclude pattern drops)`);
  }
  const blocks = [...texts].map(([text, ids]) => [ids.sort(byCodeUnit), text]).sort((a, b) => byCodeUnit(a[0][0], b[0][0]))
    .map(([ids, text]) => (ids.length === 1
      ? `The following npm package may be included in this product:\n\n - ${ids[0]}\n\n`
        + `This package contains the following license:\n\n${text}`
      : `The following npm packages may be included in this product:\n\n${ids.map((id) => ` - ${id}`).join("\n")}\n\n`
        + `These packages each contain the following license:\n\n${text}`));
  const head = "The licences of the third-party libraries in the files of this folder.";
  const text = [head, ...blocks, ...append.map((path) => lf(readFileSync(path, "utf8")))].join(RULE) + "\n";
  return { text, packages: [...packages.keys()].sort(byCodeUnit) };
}
