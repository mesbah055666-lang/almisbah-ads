"""Small mobile listing plus detail pages, built locally from the same Salla snapshot."""
import gzip
import json
import os
import re
from engine import store, spec_count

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


def card_photo(urls, images):
    """Use a smaller rendition of the same shot, never a different angle."""
    if not images:
        return None
    first = images[0]
    match = SIZE.search(first)
    if match:
        copies = [(float(m[1]),url) for url in urls if isinstance(url,str)
                  and url.startswith('https://') and (m := SIZE.search(url)) and m[2] == match[2]]
        return min(copies, key=lambda x: (x[0]<240,abs(x[0]-360)))[1]
    thumb = first.replace('-standard.', '-thumbnail.')
    return thumb if thumb in urls else first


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
                     p.get('last_ad'), p.get('last_made'), card_photo(p.get("images") or [], images), spec_count.count(p)])
    for idx, group in enumerate(groups):
        compress(str(idx), group)
    compress('list', dict(categories=catalog['categories'], synced=catalog.get('synced'), rows=rows))


if __name__ == '__main__':
    build(store.catalog())
