#!/usr/bin/env node
/**
 * Repack the extracted game tree into app.asar.
 *
 * Usage: node tools/repack.js <extracted-dir> <output-asar>
 * Requires: npm install   (pins @electron/asar, see package.json)
 *
 * Why not `npx @electron/asar pack`:
 *  - Its --unpack/--unpack-dir flags silently did nothing for us (patterns must
 *    start with a `**` + `/` prefix, and repeated flags did not all apply),
 *    which left node_modules/greenworks/*.node *inside* the archive. Electron
 *    cannot dlopen native modules from inside an asar -- Steamworks would break.
 *  - This glob keeps every file under the five modules the original game
 *    unpacks externally (a superset of its 217 files), so nothing the game
 *    loads by a real path ends up packed.
 *
 * Writes <output-asar> plus <output-asar>.unpacked/ -- deploy BOTH.
 */
const asar = require("@electron/asar");
const fs = require("fs");
const path = require("path");

const UNPACK_GLOB = "**/{greenworks,terser,node-notifier,svgo,webpack}/**";

function unpackedFileCount(dir) {
  let n = 0;
  for (const e of fs.readdirSync(dir, { withFileTypes: true, recursive: true })) {
    if (e.isFile()) n++;
  }
  return n;
}

async function main() {
  const [src, dest] = process.argv.slice(2);
  if (!src || !dest) {
    console.error("usage: node tools/repack.js <extracted-dir> <output-asar>");
    process.exit(1);
  }
  await asar.createPackageWithOptions(src, dest, { unpack: UNPACK_GLOB });

  const unpackedDir = dest + ".unpacked";
  const n = unpackedFileCount(unpackedDir);
  console.log(`packed ${src} -> ${dest} (${fs.statSync(dest).size} bytes)`);
  console.log(`unpacked files: ${n} in ${unpackedDir} -- deploy this too, not just the .asar`);

  // Fail loudly if the natives ended up inside the archive instead of beside it.
  const header = fs.readFileSync(dest);
  const headerLen = header.readUInt32LE(12);
  const json = header.subarray(16, 16 + headerLen).toString();
  const unpackedEntries = (json.match(/"unpacked":true/g) || []).length;
  const nativesExternal =
    fs.existsSync(path.join(unpackedDir, "node_modules/greenworks/bin/win32-x64-73/greenworks.node")) &&
    fs.existsSync(path.join(unpackedDir, "node_modules/greenworks/lib/greenworks-win64.node"));
  if (unpackedEntries === 0 || !nativesExternal) {
    console.error("ERROR: native modules are not stored externally; Steamworks will fail.");
    process.exit(2);
  }
  console.log(`verified: ${unpackedEntries} unpacked entries, greenworks natives external`);
}

main();
