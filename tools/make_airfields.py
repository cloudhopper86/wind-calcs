"""Rebuild the AIRFIELDS list in index.html from OurAirports data.

Usage:
  python3 tools/make_airfields.py --write index.html          # download fresh data and update index.html
  python3 tools/make_airfields.py --src <folder> --write index.html   # use airports.csv / runways.csv from a folder

Run monthly by .github/workflows/refresh-airfields.yml.
"""
import argparse, collections, csv, datetime, io, json, math, os, re, sys, urllib.request

OA = 'https://raw.githubusercontent.com/davidmegginson/ourairports-data/main/'
RADIUS_NM = 150
EXTRA = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'data', 'extra_runways.csv')

def load_extra():
    """Hand-maintained runways (UK Airfield Guide) for airfields OurAirports lists without runway data."""
    if not os.path.exists(EXTRA): return {}
    lines = [l for l in open(EXTRA, encoding='utf-8') if l.strip() and not l.startswith('#')]
    out = {}
    for r in csv.DictReader(lines):
        rws = []
        for part in filter(None, r['runways'].split(';')):
            des, length, sfc = part.split(':')
            le, he = des.split('/')
            h1, _ = hdg(le, ''); h2, _ = hdg(he, '')
            if h1 is None or h2 is None: sys.exit(f'Bad runway {part!r} for {r["ident"]} in extra_runways.csv')
            rws.append([le, h1, he, h2, int(length or 0), sfc.strip().upper() or 'U', 1])
        out[r['ident'].strip()] = {'aka': r['aka'].strip(), 'rws': rws, 'page': r['page'].strip(), 'check': r['check'].strip()}
    return out
CMP = {'N':360,'NE':45,'E':90,'SE':135,'S':180,'SW':225,'W':270,'NW':315,'NNE':22.5,'ENE':67.5,'ESE':112.5,'SSE':157.5,'SSW':202.5,'WSW':247.5,'WNW':292.5,'NNW':337.5}
MIL = re.compile(r'\b(RAF|AAC|RNAS|MOD|Army|Boscombe|Military|Base a[ée]rienne|BA \d)', re.I)

def load(name, src):
    if src:
        return open(f'{src}/{name}', encoding='utf-8').read()
    with urllib.request.urlopen(OA + name, timeout=120) as r:
        return r.read().decode('utf-8')

def hdg(ident, degT):
    m = re.match(r'^(\d{1,2})[LRCG]?$', ident.strip().upper())
    num = (int(m.group(1)) or 36) * 10 if m and int(m.group(1)) <= 36 else (None if m else CMP.get(ident.strip().upper()))
    try: t = float(degT)
    except ValueError: t = None
    if t is not None and num is not None and abs((t - num + 180) % 360 - 180) <= 15: return round(t) % 360 or 360, 0
    if num is not None: return round(num) % 360 or 360, 1
    if t is not None: return round(t) % 360 or 360, 0
    return None, None

def surf(s):
    s = s.lower()
    if re.search(r'gr|turf|g$|^g\b|grs', s): return 'G'
    if re.search(r'asp|con|pem|pav|tarm|bit|hard', s): return 'H'
    return 'U'

def build(src=None):
    A = {r['id']: r for r in csv.DictReader(io.StringIO(load('airports.csv', src)))}
    pop = next(a for a in A.values() if a['ident'] == 'EGHP')
    la0, lo0 = float(pop['latitude_deg']), float(pop['longitude_deg'])
    def nm(la, lo):
        p1, p2 = math.radians(la0), math.radians(la); dl = math.radians(lo - lo0)
        return 2 * math.asin(math.sqrt(math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2)) * 3440.065
    R = collections.defaultdict(list)
    for r in csv.DictReader(io.StringIO(load('runways.csv', src))): R[r['airport_ref']].append(r)
    extra, used = load_extra(), set()
    out = []
    for a in A.values():
        if a['type'] not in ('small_airport', 'medium_airport', 'large_airport'): continue
        try: la, lo = float(a['latitude_deg']), float(a['longitude_deg'])
        except ValueError: continue
        if nm(la, lo) > RADIUS_NM + 0.5: continue
        rws = []
        for r in R[a['id']]:
            if r['closed'] == '1': continue
            h1, ap1 = hdg(r['le_ident'], r['le_heading_degT']); h2, ap2 = hdg(r['he_ident'], r['he_heading_degT'])
            if h1 is None and h2 is None: continue
            if h1 is None: h1, ap1 = (h2 + 180) % 360 or 360, ap2
            if h2 is None: h2, ap2 = (h1 + 180) % 360 or 360, ap1
            try: L = round(float(r['length_ft']) * 0.3048)
            except ValueError: L = 0
            rws.append([r['le_ident'] or '', h1, r['he_ident'] or '', h2, L, surf(r['surface']), ap1 or ap2])
        x = extra.get(a['ident']) if not rws else None
        if x: rws = x['rws']; used.add(a['ident'])
        if not rws: continue
        code = a['icao_code'] or a['gps_code'] or a['ident']
        name = a['name'] + (f" ({x['aka']})" if x and x['aka'] and x['aka'].lower() not in a['name'].lower() else '')
        row = [name, code if re.match(r'^[A-Z]{4}$', code) else '', round(la, 4), round(lo, 4), a['iso_country'],
               {'small_airport': 1, 'medium_airport': 2, 'large_airport': 3}[a['type']], 1 if MIL.search(a['name']) else 0, rws]
        if x: row += [x['page'], x['check']]
        out.append(row)
    for k in sorted(set(extra) - used):
        print(f'Note: extra_runways.csv entry {k} not used (OurAirports now has runways for it, or it is outside the radius)', file=sys.stderr)
    out.sort(key=lambda x: x[0])
    if len(out) < 100 or not any(x[1] == 'EGHP' for x in out):
        sys.exit(f'Refusing to update: data looks incomplete ({len(out)} airfields)')
    return out

def write(path, data):
    html = open(path, encoding='utf-8').read()
    new = re.sub(r'const AIRFIELDS = \[.*?\];\n', lambda m: 'const AIRFIELDS = ' + json.dumps(data, separators=(',', ':'), ensure_ascii=False) + ';\n', html, count=1, flags=re.S)
    if new == html:
        print('No change to airfield data'); return False
    new = re.sub(r"const AIRFIELDS_DATE = '[\d-]+';", f"const AIRFIELDS_DATE = '{datetime.date.today().isoformat()}';", new, count=1)
    open(path, 'w', encoding='utf-8').write(new)
    print(f'Updated {path}: {len(data)} airfields, {sum(len(x[7]) for x in data)} runways'); return True

if __name__ == '__main__':
    ap = argparse.ArgumentParser(); ap.add_argument('--src'); ap.add_argument('--write'); a = ap.parse_args()
    data = build(a.src)
    if a.write: write(a.write, data)
    else: print(json.dumps(data, separators=(',', ':'), ensure_ascii=False))
