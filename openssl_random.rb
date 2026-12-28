# The upstream bcrypt gem uses OpenSSL::Random for salt bytes. On WASI
# CRuby obtains these from random_get. Do not fall back to a PRNG.
module OpenSSL
  class OpenSSLError < StandardError; end
  module Random
    def self.random_bytes(length)
      ::Random.urandom(length) or raise OpenSSLError, "random source unavailable"
    end
  end
end
