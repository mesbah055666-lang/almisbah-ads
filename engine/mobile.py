"""Small mobile listing plus detail pages, built locally from the same Salla snapshot."""
import gzip
import json
import os
import re
from engine import store

SIZE = re.compile(r'-(?:[0-9.]+)x([0-9.]+)-([^/]+)$')


def photos(urls):
    unique = {}
    for url in urls:
        if not isinstance(url, str) or not url.startswith('https://'):
            continue
        match = SIZE.search(url)
        key = match[2] if match else url.replace('-thumbnail.', '-standard.')
        rank = float(match[1]) if match else int('-thumbnail.' not in url)
        if key not in unique or unique[key][0] < rank:
            unique[key] = (rank, url)
    # The new Salla CDN remains available on some devices where the old one stalls.
    return sorted([x[1] for x in unique.values()], key=lambda u: not u.startswith('https://cdn.files.salla.network/'))


def compress(name, data):
    path = os.path.join(store.DATA, 'mobile', name + '.gz')
    os.makedirs(os.path.dirname(path), exist_ok=True)
    raw = json.dumps(data, ensure_ascii=False, separators=(',', ':')).encode()
    with open(path+'.tmp', 'wb') as f:
        f.write(gzip.compress(raw, compresslevel=4, mtime=0))
    os.replace(path+'.tmp', path)


def build(catalog):
    groups = [{} for _ in range(32)]
    rows = []
    for pid, p in catalog['products'].items():
        if not str(pid).isdigit(): continue
        images = photos(p.get('images') or [])
        groups[int(pid) % len(groups)][pid] = {**p, 'images': images}
        rows.append([pid, p.get('name'), p.get('sku'), p.get('brand'), p.get('categories'),
                     p.get('price'), p.get('status'), p.get('quantity'), p.get('unlimited'),
                     p.get('last_ad'), p.get('last_made'), images[0] if images else None])
    for idx, group in enumerate(groups):
        compress(str(idx), group)
    compress('list', dict(categories=catalog['categories'], synced=catalog.get('synced'), rows=rows))


if __name__ == '__main__':
    build(store.catalog())
