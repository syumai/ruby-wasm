"""Package pure Ruby libraries from the matching CRuby source checkout."""
from pathlib import Path
import zipfile
import sys
src=Path(sys.argv[1])
with zipfile.ZipFile('ruby-stdlib.zip','w') as z:
    for root in ['lib','ext/date/lib','ext/digest/lib','ext/digest/sha2/lib','ext/strscan/lib','ext/ripper/lib','ext/psych/lib', '../.wasmify/decimal/lib']:
        for file in sorted((src/root).rglob('*.rb')):
            name=file.relative_to(src/root)
            if name.parts[0].split('.')[0] in 'bundler rdoc irb prism reline mkmf ruby_vm'.split(): continue
            z.writestr(zipfile.ZipInfo(str(name)),file.read_bytes(),zipfile.ZIP_DEFLATED)

    config=(src/'rbconfig.rb').read_text()
    config=config.replace(str(src.resolve().parent / '.wasmify' / 'wasi-sdk'),'/opt/wasi-sdk')
    config=config.replace(str(src.resolve()),'/ruby-src')
    config=config.replace(str(src.resolve().parent),'/build')
    z.writestr(zipfile.ZipInfo('wasm32-wasi/rbconfig.rb'),config,zipfile.ZIP_DEFLATED)
