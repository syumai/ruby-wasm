# Cooperative timers for a single interpreter. The embedding host drives tick.
module WASI
  module Jobs
    @pending = []
    class << self
      attr_accessor :store
    end
    Delivery = Struct.new(:body)

    def self.enqueue(at: Time.now.to_f, &job)
      raise ArgumentError, 'missing job' unless job
      raise RangeError, 'job queue full' if @pending.length >= 1024
      time = Float(at)
      raise ArgumentError unless time.finite?
      index = @pending.bsearch_index { |entry| entry.first > time }
      @pending.insert(index || @pending.length, [time, job])
      true
    end

    def self.size = @pending.size

    def self.tick(now = Time.now.to_f)
      return @store&.tick(now) if @pending.empty? || @pending.first.first > now
      result = @pending.shift.last.call
      result.body if Delivery === result
    end
  end
end
