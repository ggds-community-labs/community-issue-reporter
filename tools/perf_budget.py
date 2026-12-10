"""Offline CI guard for compressed entry markup, JS and styles (not a substitute for network tracing)."""
import gzip
import os
from pathlib import Path
from fastapi.testclient import TestClient
from app import app
base=Path(__file__).resolve().parents[1]
root=TestClient(app).get('/')
assert root.status_code==200
html=gzip.compress(root.content,mtime=0)
css=(base/'static'/'app.css').read_bytes()
css_comp=gzip.compress(css,mtime=0)
ggds=(base/'static'/'ggds.min.css')
if os.environ.get('GGDS_CI_REQUIRE')=='1':
    assert ggds.exists(), 'Official GGDS CSS asset is required for CI; run npm install && npm run ggds:assets'
ggds_comp=gzip.compress(ggds.read_bytes(),mtime=0) if ggds.exists() else b''
initial=len(html)+len(css_comp)+len(ggds_comp)
print(f'homepage HTTP {root.status_code}, gzip HTML {len(html)} B, layout CSS {len(css_comp)} B, GGDS CSS {len(ggds_comp)} B; total {initial} B')
assert initial<=100*1024, f'Homepage static budget exceeded: {initial} bytes'
print('NOTE: measured gzip estimates for first-party static markup/styles; NOT actual cold 3G wire transfer.')
