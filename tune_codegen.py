"""Tune Go compilation while preserving wasm2go's native data.bin embedding."""
from pathlib import Path

root = Path("build/internal/internal/wasm2go")
main = root / "wasm2go.go"
source = main.read_text()
if not (root / "data.bin").is_file() or "//go:embed data.bin\n" not in source:
    raise ValueError("unexpected wasm2go data layout")

# wasm2go v0.9.1 emits one chain of blank imports, independently of the
# actual calls (//go:linkname). Split it into ten chains to bound compiler
# concurrency without serializing all chunks. The root imports every tail.
lanes = 10
prefix = "github.com/syumai/go-ruby/internal/internal/wasm2go"
count = len(list(root.glob("p[0-9]*")))
if count < lanes:
    raise ValueError("unexpected wasm2go package count")


def dependency(i):
    return f'_ "{prefix}/p{i}"'


for i in range(count):
    chunk = root / f"p{i}"
    if i == 0:
        continue
    previous = dependency(i - 1)
    if previous not in (chunk / f"p{i}.go").read_text():
        raise ValueError(f"missing dependency in {chunk}")
    for path in chunk.glob("*.go"):
        src = path.read_text()
        if previous not in src:
            continue
        if i >= lanes:
            src = src.replace(previous, dependency(i - lanes))
        else:
            src = src.replace(f"import {previous}\n", "").replace(f"\t{previous}\n", "")
        path.write_text(src)

tails = "\n\t".join(dependency(i) for i in range(count - lanes, count))
if source.count(dependency(count - 1)) != 1:
    raise ValueError("missing final chunk import")
main.write_text(source.replace(dependency(count - 1), tails))

# Go 1.27.5 arm64 incorrectly fuses adjacent loads at a large constant
# offset into LDPSW without a literal pool. Keep the offset dynamic.
for chunk in root.glob('p*/p*_pure.go'):
    src = chunk.read_text()
    pattern = 'oU = m.G2\n\toV = *(*int32)(unsafe.Add(a, uint32(oU)))\n\toW = m.G2\n\toX = *(*int32)(unsafe.Add(a, uint32(oW)+4))'
    if pattern in src:
        src = src.replace(pattern, pattern.replace('oU = m.G2', 'oU = dynamicOffset(m.G2)'))
        chunk.write_text(src + '\n//go:noinline\nfunc dynamicOffset(i int32) int32 { return i }\n')
