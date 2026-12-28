.PHONY: all wasm tools generate test
all: wasm generate

tools:
	bash tools.sh

wasm: tools
	npm ci
	bash source.sh
	bash bridge.sh
	python3 build_gems.py
	bash link.sh
	python3 pack_stdlib.py ruby-src
	node instrument.mjs
	npm test

generate: tools
	node test.mjs
	bash generate.sh

test:
	npm test

# Reuse an existing SDK after gruby ext build.
.PHONY: relink
relink:
	bash link.sh
	python3 pack_stdlib.py ruby-src
	node instrument.mjs
	npm test

.PHONY: purego
purego:
	sh purego.sh
