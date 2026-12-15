# frozen_string_literal: true

# Count the SQL ActiveRecord sends inside a block, then fail the test on N+1.
#
#   require "dbro_querycount"
#   qc = DbroQuerycount.count { get "/dashboard" }
#   qc.assert_max(5)  # => "expected <= 5 queries, got 301. likely N+1: [\"100x SELECT ...\"]"
#
# Subscribes to "sql.active_record" only while the block runs. Schema lookups, transaction
# markers and query-cache hits are left out, because none of them is a trip to the database.
module DbroQuerycount
  class QueryBudgetExceeded < StandardError; end

  IGNORED_NAMES = %w[SCHEMA TRANSACTION].freeze

  class Counter
    attr_reader :total, :by_type, :statements

    def initialize
      @total = 0
      @by_type = Hash.new(0)
      @statements = []
    end

    def record(sql)
      @total += 1
      @by_type[(sql[/\A\s*(\w+)/, 1] || "OTHER").upcase] += 1
      @statements << sql
    end

    def repeated(top = 2)
      @statements
        .map { |s| s.gsub(/\s+/, " ").gsub(/\$\d+|\b\d+\b/, "?").strip[0, 120] }
        .tally.select { |_, c| c > 1 }.sort_by { |_, c| -c }.first(top)
        .map { |k, c| "#{c}x #{k}" }
    end

    def assert_max(n)
      return self if @total <= n

      hint = repeated.empty? ? "" : " likely N+1: #{repeated.inspect}"
      raise QueryBudgetExceeded, "expected <= #{n} queries, got #{@total}.#{hint}"
    end

    def to_s
      "<QueryCounter total=#{@total} by_type=#{@by_type.to_h}>"
    end
  end

  def self.count(max: nil)
    counter = Counter.new
    callback = lambda do |*, payload|
      next if payload[:cached] || IGNORED_NAMES.include?(payload[:name])

      counter.record(payload[:sql])
    end
    ActiveSupport::Notifications.subscribed(callback, "sql.active_record") { yield }
    counter.assert_max(max) if max
    counter
  end
end
