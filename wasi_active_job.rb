# Require before setting config.active_job.queue_adapter = :wasi.
require "active_job"
require "wasi/jobs"
require "json"

module WASI
  # One persistent interpreter owns this queue. Delete only after execution:
  # a crash between perform and acknowledgement may cause redelivery.
  class JobStore
    def initialize(dir)
      require "sqlite3"
      @db = SQLite3::Database.new(File.join(dir, "gruby-jobs.sqlite3"))
      @db.execute("PRAGMA journal_mode=DELETE")
      @db.execute("CREATE TABLE IF NOT EXISTS jobs(id INTEGER PRIMARY KEY, due REAL, payload TEXT NOT NULL, failure TEXT)")
      @db.execute("CREATE INDEX IF NOT EXISTS queue_order ON jobs(due, id)")
    end

    def enqueue(timestamp, payload)
      raise RangeError, "job queue full" if @db.get_first_value("SELECT count(*) FROM jobs") >= 1024
      @db.execute("INSERT INTO jobs(due,payload) VALUES (?,?)", [timestamp, payload])
    end

    def tick(now)
      row = @db.get_first_row("SELECT id,payload FROM jobs WHERE due <= ? ORDER BY due,id LIMIT 1", [now])
      return unless row
      id, payload = row
      begin
        ActiveJob::Base.execute(JSON.parse(payload))
      rescue StandardError => error
        @db.execute("UPDATE jobs SET due=NULL, failure=? WHERE id=?", [error.class.name, id])
        raise
      end
      @db.execute("DELETE FROM jobs WHERE id=?", [id])
      nil
    end
  end

  if ENV["GRUBY_DATA_DIR"] == "/data"
    Jobs.store = JobStore.new("/data")
  end
end

module ActiveJob
  module QueueAdapters
    class WasiAdapter < AbstractAdapter
      def enqueue(job)
        enqueue_at(job, Time.now.to_f)
      end

      def enqueue_at(job, timestamp)
        payload = JSON.generate(job.serialize)
        if WASI::Jobs.store
          WASI::Jobs.store.enqueue(timestamp, payload)
        else
          WASI::Jobs.enqueue(at: timestamp) do
            ActiveJob::Base.execute(JSON.parse(payload))
            nil
          end
        end
      rescue RangeError => e
        raise ActiveJob::EnqueueError, e.message
      end
    end
  end
end
