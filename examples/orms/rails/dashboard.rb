# frozen_string_literal: true

# The demo dashboard in ActiveRecord (Rails without the web part).
# Seed first with examples/demo_fastapi/seed.py, then:
#   make rails   (runs in a ruby:3.4 container, no Ruby install needed)
require "bundler/setup"
require "active_record"
require "digest"
require "json"
require_relative "../../../ruby/dbro_querycount"

ActiveRecord::Base.establish_connection(ENV.fetch("DATABASE_URL", "postgresql://dbro:dbro@127.0.0.1:5432/dbro"))

class User < ActiveRecord::Base; end
class Tag < ActiveRecord::Base; end
class Comment < ActiveRecord::Base; end

class Post < ActiveRecord::Base
  belongs_to :author, class_name: "User", foreign_key: :user_id
  has_many :comments
  has_and_belongs_to_many :tags, join_table: "post_tags"
end

def payload(posts)
  posts.map do |p|
    { author: p.author.name, comments: p.comments.size, id: p.id, tags: p.tags.map(&:name).sort, title: p.title }
  end
end

def lazy(limit) = payload(Post.order(:id).limit(limit).to_a)
def fixed(limit) = payload(Post.includes(:author, :comments, :tags).order(:id).limit(limit).to_a)

def time_it(n = 30, warmup = 5)
  samples = (warmup + n).times.map do
    t0 = Process.clock_gettime(Process::CLOCK_MONOTONIC)
    yield
    (Process.clock_gettime(Process::CLOCK_MONOTONIC) - t0) * 1000
  end.drop(warmup).sort
  median = samples.size.odd? ? samples[samples.size / 2] : (samples[samples.size / 2 - 1] + samples[samples.size / 2]) / 2
  { median_ms: median.round(2), p95_ms: samples[(0.95 * (samples.size - 1)).floor].round(2) }
end

out = { orm: "activerecord #{ActiveRecord.version}", backend: "postgresql" }
Post.first # load the schema before counting
{ lazy: method(:lazy), fixed: method(:fixed) }.each do |name, fn|
  q10 = DbroQuerycount.count { fn.call(10) }
  body = nil
  q100 = DbroQuerycount.count { body = fn.call(100) }
  out[name] = { queries_10: q10.total, queries_100: q100.total, **time_it { fn.call(100) },
                hash: Digest::SHA256.hexdigest(JSON.generate(body)) }
end
out[:same_json] = out[:lazy][:hash] == out[:fixed][:hash]
puts JSON.generate(out)
