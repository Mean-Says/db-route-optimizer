// Helpers shared by the Node demos: same payload hash and same stats as the Python side.
import { createHash } from "node:crypto";

export type Row = { id: number; title: string; author: string; comments: number; tags: string[] };

/** sha256 of JSON with sorted keys and no spaces, identical to json.dumps(sort_keys=True). */
export function digest(rows: Row[]): string {
  const sorted = rows.map((r) => ({ author: r.author, comments: r.comments, id: r.id, tags: r.tags, title: r.title }));
  return createHash("sha256").update(JSON.stringify(sorted)).digest("hex");
}

export async function timeIt(fn: () => Promise<unknown>, n = 30, warmup = 5) {
  const samples: number[] = [];
  for (let i = 0; i < warmup + n; i++) {
    const t0 = performance.now();
    await fn();
    if (i >= warmup) samples.push(performance.now() - t0);
  }
  samples.sort((a, b) => a - b);
  const mid = samples.length / 2;
  const median = samples.length % 2 ? samples[Math.floor(mid)] : (samples[mid - 1] + samples[mid]) / 2;
  const p95 = samples[Math.floor(0.95 * (samples.length - 1))];
  return { median_ms: +median.toFixed(2), p95_ms: +p95.toFixed(2) };
}
