// The demo dashboard in TypeORM, with lazy relations. Seed first with examples/demo_fastapi/seed.py.
//   DATABASE_URL=postgresql://dbro:dbro@127.0.0.1:5432/dbro npm run dashboard
import "reflect-metadata";
import { trackTypeorm } from "dbro-querycount";
import { DataSource, EntitySchema } from "typeorm";
import { digest, timeIt, type Row } from "../shared.js";

type User = { id: number; name: string };
type Tag = { id: number; name: string };
type Comment = { id: number; postId: number; body: string };
type Post = { id: number; userId: number; title: string; author: Promise<User>; comments: Promise<Comment[]>; tags: Promise<Tag[]> };

const UserE = new EntitySchema<User>({ name: "User", tableName: "users", columns: { id: { type: Number, primary: true }, name: { type: String } } });
const TagE = new EntitySchema<Tag>({ name: "Tag", tableName: "tags", columns: { id: { type: Number, primary: true }, name: { type: String } } });
const CommentE = new EntitySchema<Comment>({
  name: "Comment",
  tableName: "comments",
  columns: { id: { type: Number, primary: true }, postId: { type: Number, name: "post_id" }, body: { type: String } },
  relations: { post: { type: "many-to-one", target: "Post", joinColumn: { name: "post_id" }, inverseSide: "comments" } } as never,
});
const PostE = new EntitySchema<Post>({
  name: "Post",
  tableName: "posts",
  columns: { id: { type: Number, primary: true }, userId: { type: Number, name: "user_id" }, title: { type: String } },
  relations: {
    author: { type: "many-to-one", target: "User", joinColumn: { name: "user_id" }, lazy: true },
    comments: { type: "one-to-many", target: "Comment", inverseSide: "post", lazy: true },
    tags: {
      type: "many-to-many",
      target: "Tag",
      lazy: true,
      joinTable: { name: "post_tags", joinColumn: { name: "post_id" }, inverseJoinColumn: { name: "tag_id" } },
    },
  },
});

const ds = new DataSource({
  type: "postgres",
  url: process.env.DATABASE_URL ?? "postgresql://dbro:dbro@127.0.0.1:5432/dbro",
  entities: [UserE, TagE, CommentE, PostE],
  synchronize: false,
});
await ds.initialize();
const tracker = trackTypeorm(ds);
const posts = ds.getRepository(PostE);

// BEFORE: lazy relations. Every `await p.author` is a trip to the database.
async function lazy(limit: number): Promise<Row[]> {
  const rows: Row[] = [];
  for (const p of await posts.find({ order: { id: "ASC" }, take: limit })) {
    const author = await p.author;
    const comments = await p.comments;
    const tags = await p.tags;
    rows.push({ id: p.id, title: p.title, author: author.name, comments: comments.length, tags: tags.map((t) => t.name).sort() });
  }
  return rows;
}

// AFTER: one change, load the relations with the list.
async function fixed(limit: number): Promise<Row[]> {
  const list = await posts.find({ order: { id: "ASC" }, take: limit, relations: { author: true, comments: true, tags: true } });
  const rows: Row[] = [];
  for (const p of list) {
    const [author, comments, tags] = [await p.author, await p.comments, await p.tags];
    rows.push({ id: p.id, title: p.title, author: author.name, comments: comments.length, tags: tags.map((t) => t.name).sort() });
  }
  return rows;
}

const version = (await import("typeorm/package.json", { with: { type: "json" } })).default.version;
const out: Record<string, unknown> = { orm: `typeorm ${version}`, backend: "postgresql" };
for (const [name, fn] of [["lazy", lazy], ["fixed", fixed]] as const) {
  const q10 = await tracker.count(() => fn(10));
  const q100 = await tracker.count(() => fn(100));
  out[name] = { queries_10: q10.total, queries_100: q100.total, ...(await timeIt(() => fn(100))), hash: digest(q100.result) };
}
out.same_json = (out.lazy as { hash: string }).hash === (out.fixed as { hash: string }).hash;
console.log(JSON.stringify(out));
await ds.destroy();
