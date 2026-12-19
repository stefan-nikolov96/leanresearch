import json
from pathlib import Path
for f in Path("library").glob("*.json"):
    src=json.loads(f.read_text())
    print(src['query'],src['version'])
    for h in src["hits"]:
        print(h['rank'],h['formal_name'],h['type'][:340] if 'abs' in h['formal_name'] else '')
