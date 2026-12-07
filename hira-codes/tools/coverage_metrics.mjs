import fs from "node:fs";
import path from "node:path";
import { execFileSync } from "node:child_process";
import { createHash } from "node:crypto";
import { gunzipSync } from "node:zlib";
import { fileURLToPath } from "node:url";

const data = fileURLToPath(new URL("../data/", import.meta.url));
const read = name => JSON.parse(fs.readFileSync(path.join(data, name), "utf8"));
const unpack = name => JSON.parse(gunzipSync(fs.readFileSync(path.join(data, name))));
const catalog = read("coverage.json");
const notices = unpack(catalog.board);
const review = read("source-review.json");
const output = path.join(data, "coverage-metrics.json");
const previous = fs.existsSync(output) ? JSON.parse(fs.readFileSync(output, "utf8")).groups : {};
const categories = {drug:"약제", fee:"행위", material:"치료재료", drg:"포괄수가(DRG)"};
const groups = {};
const digest = value => createHash("sha256").update(value).digest("hex");

function latestNotice(rows) {
  let latest = null;
  for (const row of rows) {
    if (!/^\d{4}-\d\d-\d\d$/.test(row.posted)) continue;
    if (!latest || row.posted > latest.posted || (row.posted === latest.posted && Number(row.id) > Number(latest.id))) latest = row;
  }
  return latest && {posted:latest.posted, url:latest.url};
}

function feeBreakdown(meta, board) {
  const sources = unpack(meta.sources);
  const records = new Map(board.map(row => [String(row.id), row]));
  const kinds = Object.fromEntries(Object.keys(meta.kinds).map(kind =>
    [kind, {codes:0, events:0, sources:new Set()}]));
  // The packer emits each base history shard in index order.
  let currentPath, currentHistory;
  const overlays = new Map();
  for (const index of meta.indexes) {
    for (const row of unpack(index)) {
      const [code, , kind, , shard, offset] = row;
      const group = kinds[kind];
      const historyPath = meta.histories[shard];
      if (currentPath !== historyPath) {
        currentHistory = unpack(historyPath);
        currentPath = historyPath;
      }
      function visit(pair) {
        if (!pair || pair[0] !== code) throw Error("History mismatch: " + code);
        group.events += pair[1].length;
        for (const event of pair[1]) group.sources.add(event[5]);
      }
      group.codes++;
      visit(currentHistory[offset]);
      for (const [index, pos] of row[7] || []) {
        if (!overlays.has(index)) overlays.set(index, unpack(meta.overlays[index]));
        visit(overlays.get(index)[pos]);
      }
      for (const variant of row[8] || []) group.sources.add(variant.at(-1));
    }
  }
  const normalized = name => name.normalize("NFC").toLowerCase().trim();
  const stripPrefix = name => normalized(name).replace(/^(?:\d{4}-\d\d-\d\d_)?\d+_/, "");
  const result = {};
  for (const [kind, stats] of Object.entries(kinds)) {
    const posts = new Set(), files = new Set();
    for (const source of stats.sources) {
      const [label, , link] = sources[source];
      if (!link) continue;
      const url = new URL(link);
      if (url.hostname !== "www.hira.or.kr") continue;
      const id = url.searchParams.get("brdBltNo");
      const notice = records.get(id);
      if (!notice) continue;
      posts.add(id);
      // Count only an outer file actually matched in this notice's register.
      const filename = label.split(" > ")[0].split(/[\\/]/).at(-1);
      const matched = notice.localFiles.find(name => normalized(name) === normalized(filename));
      const candidates = matched ? [matched] : notice.localFiles.filter(name => stripPrefix(name) === stripPrefix(filename));
      if (candidates.length === 1) files.add(id + "/" + normalized(candidates[0]));
    }
    if (stats.codes !== meta.kinds[kind]) throw Error("Code count mismatch: " + kind);
    result[kind] = {codes:stats.codes, events:stats.events, posts:posts.size, files:files.size, latest:latestNotice([...posts].map(id => records.get(id)))};
  }
  if (Object.values(result).reduce((sum, kind) => sum + kind.events, 0) !== meta.events)
    throw Error("Fee history count mismatch");
  return result;
}

for (const key of catalog.groups) {
  const name = key + ".json", meta = read(name);
  const rows = notices.filter(row => row.category === categories[key]);
  if (!rows.length || new Set(rows.map(r => r.id)).size !== rows.length) throw Error("Invalid notice register: " + key);
  const pins = key === "drug" ? JSON.parse(fs.readFileSync(new URL("./drug-attachment-checksums.json", import.meta.url))) : null;
  const reviewed = pins ? Object.keys(pins).length : review[key]?.files;
  if (!Number.isSafeInteger(reviewed) || reviewed < 0) throw Error("Missing file review count: " + key);
  const sourceVersion = digest(JSON.stringify([meta, rows.slice().sort((a,b) => String(a.id).localeCompare(String(b.id))), pins || reviewed]));
  const prior = previous[key];
  let updatedAt;
  if (prior?.sourceVersion === sourceVersion) updatedAt = prior.updatedAt;
  else if (!prior) {
    updatedAt = execFileSync("git", ["log", "-1", "--format=%cI", "--", name], {cwd:data, encoding:"utf8"}).trim();
  } else {
    updatedAt = process.env.HIRA_UPDATED_AT || new Date().toISOString();
  }
  if (!Number.isFinite(Date.parse(updatedAt))) throw Error("Missing publication time: " + key);
  const group = {sourceVersion, updatedAt, codes:meta.codes, events:meta.events, posts:rows.length, latest:latestNotice(rows), reviewed};
  if (key === "fee") group.kinds = feeBreakdown(meta, rows);
  groups[key] = group;
}
fs.writeFileSync(output, JSON.stringify({board:catalog.board, groups}, null, 2) + "\n");
