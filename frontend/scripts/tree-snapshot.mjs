/**
 * Snapshot of a directory tree for change detection: relative path, size and modification time of every file and
 * directory, plus BUILD_ID if present. Used by scripts/e2e.mjs (diagnostics) and by test E6.
 *
 * Limitations: a write that keeps the size and restores the mtime is not detected. Access-time changes are ignored
 * on purpose, because reads change them.
 */
import fs from "node:fs";
import path from "node:path";

/** @returns {{ exists: boolean, build_id: string | null, entries: Record<string, { type: "file" | "dir", size: number, mtime_ms: number }> }} */
export function snapshotTree(root) {
  const entries = {};
  if (!fs.existsSync(root)) return { exists: false, build_id: null, entries };
  const walk = (dir) => {
    for (const dirent of fs.readdirSync(dir, { withFileTypes: true })) {
      const abs = path.join(dir, dirent.name);
      const rel = path.relative(root, abs).split(path.sep).join("/");
      const st = fs.lstatSync(abs);
      entries[rel] = { type: dirent.isDirectory() ? "dir" : "file", size: dirent.isDirectory() ? 0 : st.size, mtime_ms: st.mtimeMs };
      if (dirent.isDirectory()) walk(abs);
    }
  };
  walk(root);
  let buildId = null;
  try {
    buildId = fs.readFileSync(path.join(root, "BUILD_ID"), "utf8").trim();
  } catch {
    buildId = null;
  }
  return { exists: true, build_id: buildId, entries };
}

/** Lists what differs between two snapshots. Directory mtimes are reported apart from file changes. */
export function diffTrees(before, after) {
  const added = [];
  const removed = [];
  const changed = [];
  const dirMtimeChanged = [];
  for (const [rel, a] of Object.entries(after.entries)) {
    const b = before.entries[rel];
    if (!b) added.push(rel);
    else if (b.type !== a.type || b.size !== a.size) changed.push(rel);
    else if (b.mtime_ms !== a.mtime_ms) (a.type === "dir" ? dirMtimeChanged : changed).push(rel);
  }
  for (const rel of Object.keys(before.entries)) if (!after.entries[rel]) removed.push(rel);
  return {
    existed_before: before.exists,
    exists_after: after.exists,
    build_id_before: before.build_id,
    build_id_after: after.build_id,
    added: added.sort(),
    removed: removed.sort(),
    changed: changed.sort(),
    dir_mtime_changed: dirMtimeChanged.sort(),
    identical:
      before.exists === after.exists &&
      before.build_id === after.build_id &&
      added.length === 0 &&
      removed.length === 0 &&
      changed.length === 0 &&
      dirMtimeChanged.length === 0,
  };
}
