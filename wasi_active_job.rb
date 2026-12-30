# Load after Active Job and before setting config.active_job.queue_adapter = :wasi.
require "active_job"
require "wasi/jobs"
require "json"

module ActiveJob
  module QueueAdapters
    class WasiAdapter < AbstractAdapter
      def enqueue(job)
        enqueue_at(job, Time.now.to_f)
      end

      def enqueue_at(job, timestamp)
        # Serialize before crossing the request boundary, like a remote queue.
        payload = JSON.generate(job.serialize)
        WASI::Jobs.enqueue(at: timestamp) do
          ActiveJob::Base.execute(JSON.parse(payload))
          nil
        end
      rescue RangeError => e
        raise ActiveJob::EnqueueError, e.message
      end
    end
  end
end
