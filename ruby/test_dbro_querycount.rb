# frozen_string_literal: true

# bundle exec ruby test_dbro_querycount.rb
require "bundler/setup"
require "active_record"
require "minitest/autorun"
require_relative "dbro_querycount"

ActiveRecord::Base.establish_connection(adapter: "sqlite3", database: ":memory:")
ActiveRecord::Schema.verbose = false
ActiveRecord::Schema.define do
  create_table(:authors) { |t| t.string :name }
  create_table(:books) { |t| t.references :author }
end

class Author < ActiveRecord::Base; end

class Book < ActiveRecord::Base
  belongs_to :author
end

authors = 10.times.map { |i| Author.create!(name: "a#{i}") }
authors.each { |a| Book.create!(author: a) }

class DbroQuerycountTest < Minitest::Test
  def test_counts_n_plus_one_and_the_fix
    lazy = DbroQuerycount.count { Book.all.map { |b| b.author.name } }
    fixed = DbroQuerycount.count { Book.includes(:author).map { |b| b.author.name } }
    assert_equal 11, lazy.total
    assert_equal 2, fixed.total
  end

  def test_assert_max_names_the_repeated_statement
    qc = DbroQuerycount.count { Book.all.map { |b| b.author.name } }
    err = assert_raises(DbroQuerycount::QueryBudgetExceeded) { qc.assert_max(2) }
    assert_match(/got 11\. likely N\+1: \["10x SELECT/, err.message)
  end

  def test_max_raises_on_exit
    assert_raises(DbroQuerycount::QueryBudgetExceeded) do
      DbroQuerycount.count(max: 2) { Book.all.map { |b| b.author.name } }
    end
  end

  def test_ignores_query_cache_hits
    qc = DbroQuerycount.count do
      ActiveRecord::Base.cache { 2.times { Author.find(1) } }
    end
    assert_equal 1, qc.total
  end
end
