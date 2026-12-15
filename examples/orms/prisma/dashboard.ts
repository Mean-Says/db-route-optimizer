// The demo dashboard in Prisma 7. Seed first with examples/demo_fastapi/seed.py (Postgres).
//   DATABASE_URL=postgresql://dbro:dbro@127.0.0.1:5432/dbro npm run dashboard
import { PrismaPg } from "@prisma/adapter-pg";
import { trackPrisma } from "dbro-querycount";
import { PrismaClient } from "./generated/prisma/client.js";
import { digest, timeIt, type Row } from "../shared.js";

const url = process.env.DATABASE_URL ?? "postgresql://dbro:dbro@127.0.0.1:5432/dbro";
const prisma = new PrismaClient({
  adapter: new PrismaPg({ connectionString: url }),
  log: [{ emit: "event", level: "query" }],
});
const tracker = trackPrisma(prisma);

// BEFORE: the usual Prisma N+1. Prisma has no lazy loading, so it shows up as a query per row.
async function lazy(limit: number): Promise<Row[]> {
  const posts = await prisma.post.findMany({ orderBy: { id: "asc" }, take: limit });
  const rows: Row[] = [];
  for (const p of posts) {
    const author = await prisma.user.findUniqueOrThrow({ where: { id: p.userId } });
    const comments = await prisma.comment.count({ where: { postId: p.id } });
    const tags = await prisma.postTag.findMany({ where: { postId: p.id }, include: { tag: true } });
    rows.push({ id: p.id, title: p.title, author: author.name, comments, tags: tags.map((t) => t.tag.name).sort() });
  }
  return rows;
}

// Same loop, fired in parallel. Prisma batches findUnique calls made in the same tick.
async function lazyParallel(limit: number): Promise<Row[]> {
  const posts = await prisma.post.findMany({ orderBy: { id: "asc" }, take: limit });
  return Promise.all(
    posts.map(async (p) => {
      const [author, comments, tags] = await Promise.all([
        prisma.user.findUniqueOrThrow({ where: { id: p.userId } }),
        prisma.comment.count({ where: { postId: p.id } }),
        prisma.postTag.findMany({ where: { postId: p.id }, include: { tag: true } }),
      ]);
      return { id: p.id, title: p.title, author: author.name, comments, tags: tags.map((t) => t.tag.name).sort() };
    }),
  );
}

// AFTER: one change, ask for the relations in the same findMany.
async function fixed(limit: number): Promise<Row[]> {
  const posts = await prisma.post.findMany({
    orderBy: { id: "asc" },
    take: limit,
    include: { author: true, _count: { select: { comments: true } }, tags: { include: { tag: true } } },
  });
  return posts.map((p) => ({
    id: p.id,
    title: p.title,
    author: p.author.name,
    comments: p._count.comments,
    tags: p.tags.map((t) => t.tag.name).sort(),
  }));
}

const out: Record<string, unknown> = { orm: `prisma ${(await import("@prisma/client/package.json", { with: { type: "json" } })).default.version}`, backend: "postgresql" };
for (const [name, fn] of [["lazy", lazy], ["lazy_parallel", lazyParallel], ["fixed", fixed]] as const) {
  const q10 = await tracker.count(() => fn(10));
  const q100 = await tracker.count(() => fn(100));
  out[name] = { queries_10: q10.total, queries_100: q100.total, ...(await timeIt(() => fn(100))), hash: digest(q100.result) };
}
const h = (k: string) => (out[k] as { hash: string }).hash;
out.same_json = h("lazy") === h("fixed") && h("lazy_parallel") === h("fixed");
console.log(JSON.stringify(out));
await prisma.$disconnect();
