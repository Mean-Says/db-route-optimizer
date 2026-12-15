/**
 * Count the SQL a code path sends, then fail the test when it grows with the list (N+1).
 *
 *   const tracker = trackPrisma(prisma);          // or trackTypeorm(dataSource), trackKnex(knex)
 *   const qc = await tracker.count(() => loadDashboard());
 *   qc.assertMax(5);  // throws: "expected <= 5 queries, got 301. likely N+1: ['100x SELECT ...']"
 *
 * A tracker hooks the client once and forwards each statement to the counters that are open.
 * It counts everything the client sends while the block runs, so use it in tests or scripts
 * where nothing else is querying through the same client at the same time.
 */

export class QueryBudgetExceeded extends Error {
  override name = "QueryBudgetExceeded";
}

export class QueryCounter {
  total = 0;
  byType: Record<string, number> = {};
  statements: string[] = [];

  record(sql: string): void {
    this.total += 1;
    const verb = (/^\s*(\w+)/.exec(sql)?.[1] ?? "OTHER").toUpperCase();
    this.byType[verb] = (this.byType[verb] ?? 0) + 1;
    this.statements.push(sql);
  }

  /** Statements that repeat with only literals/placeholders changing: the N+1 fingerprint. */
  repeated(top = 2): string[] {
    const counts = new Map<string, number>();
    for (const s of this.statements) {
      const key = normalize(s);
      counts.set(key, (counts.get(key) ?? 0) + 1);
    }
    return [...counts.entries()]
      .filter(([, c]) => c > 1)
      .sort((a, b) => b[1] - a[1])
      .slice(0, top)
      .map(([k, c]) => `${c}x ${k}`);
  }

  assertMax(n: number): void {
    if (this.total <= n) return;
    const dupes = this.repeated();
    const hint = dupes.length ? ` likely N+1: ${JSON.stringify(dupes)}` : "";
    throw new QueryBudgetExceeded(`expected <= ${n} queries, got ${this.total}.${hint}`);
  }

  toString(): string {
    return `<QueryCounter total=${this.total} byType=${JSON.stringify(this.byType)}>`;
  }
}

function normalize(sql: string): string {
  return sql
    .replace(/\s+/g, " ")
    .replace(/\$\d+/g, "?")
    .replace(/\b\d+\b/g, "?")
    .trim()
    .slice(0, 120);
}

export interface Tracker {
  count<T>(fn: () => Promise<T> | T): Promise<QueryCounter & { result: T }>;
}

/** Build a tracker from any hook that can call `record(sql)` for each statement. */
export function createTracker(): Tracker & { record(sql: string): void } {
  const open = new Set<QueryCounter>();
  return {
    record(sql: string) {
      for (const c of open) c.record(sql);
    },
    async count<T>(fn: () => Promise<T> | T) {
      const counter = new QueryCounter() as QueryCounter & { result: T };
      open.add(counter);
      try {
        counter.result = await fn();
      } finally {
        open.delete(counter);
      }
      return counter;
    },
  };
}

type PrismaLike = { $on(event: "query", cb: (e: { query: string }) => void): void };

/**
 * Prisma: the client must be created with query events on:
 *   new PrismaClient({ adapter, log: [{ emit: "event", level: "query" }] })
 * Counts the SQL Prisma actually sends (after its own batching), not the calls you made.
 */
export function trackPrisma(prisma: PrismaLike): Tracker {
  const t = createTracker();
  prisma.$on("query", (e) => t.record(e.query));
  return t;
}

type TypeormLogger = { logQuery(query: string, parameters?: unknown[], queryRunner?: unknown): unknown };
type DataSourceLike = { logger: TypeormLogger };

/** TypeORM: wraps `dataSource.logger.logQuery`, which TypeORM calls for every statement. */
export function trackTypeorm(dataSource: DataSourceLike): Tracker {
  const t = createTracker();
  const logger = dataSource.logger;
  const original = logger.logQuery.bind(logger);
  logger.logQuery = (query, parameters, queryRunner) => {
    t.record(query);
    return original(query, parameters, queryRunner);
  };
  return t;
}

type KnexLike = { on(event: "query", cb: (q: { sql: string }) => void): unknown };

/** Knex (and Objection, which runs on Knex). */
export function trackKnex(knex: KnexLike): Tracker {
  const t = createTracker();
  knex.on("query", (q) => t.record(q.sql));
  return t;
}
