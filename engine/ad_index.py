"""Small list rows keyed by exact Git blob ID for fast, consistent mobile reads."""
import json
import subprocess
from pathlib import Path


def build(data):
    paths = sorted((data / 'ads').glob('*/meta.json'))
    hashes = subprocess.check_output(['git','hash-object','--stdin-paths'],text=True,
                                     input=''.join(str(p)+'\n' for p in paths)).splitlines()
    rows = {}
    for path, oid in zip(paths, hashes, strict=True):
        m = json.loads(path.read_text(encoding='utf-8'))
        row = {key:m[key] for key in ('id','status','slot','created','updated','version',
               'approved_version','failed_action','deleted') if key in m}
        if not row.get('deleted'):
            row['product'] = {'name':(m.get('product') or {}).get('name','')}
        rows[oid] = row
    (data/'ad-index.json').write_text(json.dumps(rows,ensure_ascii=False,separators=(',',':')),encoding='utf-8')


if __name__ == '__main__':
    build(Path('data'))
