#!/usr/bin/env python3
"""Fetch live road conditions, weather-station wind, weather warnings and the
Kp forecast for the roadbook's route, and write one small JSON file.

Runs on GitHub Actions (see .github/workflows/live.yml); stdlib only.
usage: python3 tools/live.py data.js out/live.json
"""
import json, math, re, sys, time, urllib.request, xml.etree.ElementTree as ET
from datetime import datetime, timezone

UA = {'User-Agent': 'iceland-roadbook/1.0 (+https://github.com/BaiBaiGao/iceland-travel)'}
ERR = {}
DBG = {}

def nid(v):
    try: return str(int(float(v)))
    except (TypeError, ValueError): return str(v or '')

def get(url, timeout=40):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()

def getj(url):
    return json.loads(get(url).decode('utf-8-sig'))

# ---- route geometry from data.js (inverse of the page's map projection) ----
k, L0, A1, SX = 0.42261826174069944, -24.7, 66.62, 205.75665940456508
def unproj(x, y):
    return (A1 - y / SX, x / (k * SX) + L0)

def load_routes(path):
    s = open(path, encoding='utf-8').read()
    M = json.loads(s[s.index('{'):s.rindex('}') + 1])
    out = []  # (plan, day index, [(lat,lon)...])
    for plan in ('A', 'B'):
        for i, r in enumerate(M['routes'][plan]):
            for key in ('p', 'a'):
                if r.get(key):
                    out.append((plan, i, [unproj(x, y) for x, y in r[key]]))
    return out

KMLAT = 111.2
def km_xy(lat, lon):
    return (lon * KMLAT * math.cos(math.radians(65)), lat * KMLAT)

class Near:
    """Grid index of densified route points: which days pass within d km of a point."""
    def __init__(self, routes, step=0.25, cell=2.0):
        self.cell, self.g = cell, {}
        for plan, i, pts in routes:
            for (a, b), (c, d) in zip(pts, pts[1:]):
                x0, y0 = km_xy(a, b); x1, y1 = km_xy(c, d)
                n = max(1, int(math.hypot(x1 - x0, y1 - y0) / step))
                for j in range(n + 1):
                    x, y = x0 + (x1 - x0) * j / n, y0 + (y1 - y0) * j / n
                    self.g.setdefault((int(x // cell), int(y // cell)), []).append((x, y, plan, i))
    def days(self, lat, lon, dmax):
        x, y = km_xy(lat, lon); cx, cy = int(x // self.cell), int(y // self.cell)
        hit = {}
        for gx in (cx - 1, cx, cx + 1):
            for gy in (cy - 1, cy, cy + 1):
                for px, py, plan, i in self.g.get((gx, gy), ()):
                    d = math.hypot(px - x, py - y)
                    if d <= dmax and d < hit.get((plan, i), 1e9):
                        hit[(plan, i)] = d
        return hit

def simplify(pts, tol):
    """Douglas-Peucker on (lat,lon) using km distances."""
    if len(pts) < 3:
        return pts
    P = [km_xy(*p) for p in pts]
    keep = [False] * len(pts); keep[0] = keep[-1] = True
    stack = [(0, len(pts) - 1)]
    while stack:
        a, b = stack.pop(); (ax, ay), (bx, by) = P[a], P[b]
        dx, dy = bx - ax, by - ay; L = math.hypot(dx, dy) or 1e-9
        best, bi = 0, -1
        for j in range(a + 1, b):
            d = abs((P[j][0] - ax) * dy - (P[j][1] - ay) * dx) / L
            if d > best:
                best, bi = d, j
        if best > tol:
            keep[bi] = True; stack += [(a, bi), (bi, b)]
    return [p for p, f in zip(pts, keep) if f]

def daylist(hit):
    out = {'A': sorted({i for (p, i) in hit if p == 'A'}), 'B': sorted({i for (p, i) in hit if p == 'B'})}
    return {p: v for p, v in out.items() if v}

# ---- road conditions (Vegagerðin open data) ----
def surface_class(code, en, isl):
    t = f'{code} {en} {isl}'.lower()
    if any(w in t for w in ('ofaert', 'impassable', 'lokað', 'lokad', 'closed', 'ófært')): return 'closed'
    if any(w in t for w in ('thungfaert', 'þungfært', 'difficult')): return 'hard'
    if any(w in t for w in ('blettir', 'patch', 'spots')): return 'spots'
    if any(w in t for w in ('halt', 'hált', 'slippery', 'icy', 'ice')): return 'icy'
    if any(w in t for w in ('snjo', 'snjó', 'snow', 'krap', 'slush', 'skafrenn', 'drift')): return 'snow'
    if any(w in t for w in ('greidfaert', 'greiðfært', 'easily', 'passable')): return 'ok'
    return 'unknown'

def roads(near):
    status = getj('https://gagnaveita.vegagerdin.is/api/faerd2017_1')
    by_id = {nid(r.get('IdButur')): r for r in status}
    geo = getj('https://gagnaveita.vegagerdin.is/geoserver/gis/ows?service=WFS&version=1.0.0&request=GetFeature'
               '&typeName=gis:faerdferlar2017_1&outputFormat=application/json&srsName=EPSG:4326')
    segs = {}
    DBG['roads'] = {'feat': len(geo.get('features', [])), 'status': len(status), 'crs': str(geo.get('crs'))[:120],
                    'sample_props': {k: v for k, v in ((geo.get('features') or [{}])[0].get('properties') or {}).items() if k in ('IDBUTUR', 'VEGNR', 'STUTTNAFNLEIDAR')},
                    'sample_geom': str(((geo.get('features') or [{}])[0].get('geometry') or {}))[:160], 'sample_ids': list(by_id)[:5], 'lines': 0, 'near': 0}
    for f in geo.get('features', []):
        pr = f.get('properties') or {}
        bid = nid(pr.get('IDBUTUR') or pr.get('IdButur'))
        g = f.get('geometry') or {}
        lines = [g['coordinates']] if g.get('type') == 'LineString' else g.get('coordinates', []) if g.get('type') == 'MultiLineString' else []
        for line in lines:
            pts = [(c[1], c[0]) for c in line if len(c) >= 2]
            if len(pts) < 2: continue
            DBG['roads']['lines'] += 1
            # keep only roads we actually drive on: most of the line must lie on one of our routes
            dens = []
            for (a, b), (c, d) in zip(pts, pts[1:]):
                n = max(1, int(math.hypot(*[u - v for u, v in zip(km_xy(c, d), km_xy(a, b))]) / 0.2))
                dens += [(a + (c - a) * j / n, b + (d - b) * j / n) for j in range(n)]
            dens.append(pts[-1])
            hits = [near.days(la, lo, 3.0) for la, lo in dens]
            ds = sorted(min(h.values()) if h else 9.0 for h in hits)
            med, p80 = ds[len(ds) // 2], ds[int(len(ds) * 0.8)]
            if med >= 0.21 or p80 >= 0.35: continue
            DBG['roads']['near'] += 1
            cnt = {}
            for h in hits:
                for key, dist in h.items():
                    if dist < 0.35: cnt[key] = cnt.get(key, 0) + 1
            hit = {key: 0 for key, c in cnt.items() if c >= 0.5 * len(hits)}
            if not hit: continue
            s = segs.setdefault(bid, {'g': [], 'd': {}})
            s['g'].append([[round(la, 3), round(lo, 3)] for la, lo in simplify(pts, 0.12)])
            for p, v in daylist(hit).items():
                s['d'][p] = sorted(set(s['d'].get(p, [])) | set(v))
            s['road'] = pr.get('VEGNR')
    out = []
    for bid, s in segs.items():
        r = by_id.get(bid)
        if not r: continue
        en, isl = r.get('AstandLysingEn') or '', r.get('AstandLysing') or ''
        out.append({'id': bid, 'n': r.get('FulltNafnButs') or r.get('StuttNafnButs') or '', 'road': s.get('road'),
                    'c': surface_class(r.get('AstandYfirbord') or '', en, isl), 'en': en, 'is': isl,
                    'x': r.get('AstandVidbotaruppl') or '', 'u': r.get('DagsSkrad') or r.get('DagsButurBreyttist'),
                    'd': s['d'], 'g': s['g']})
    out.sort(key=lambda z: z['id'])
    codes = sorted({(r.get('AstandYfirbord'), r.get('AstandLysingEn')) for r in status}, key=str)
    return out, codes

# ---- weather stations: latest hourly wind/temp near the route ----
def stations(near):
    st = getj('https://api.vedur.is/weather/stations?active=true&station_type=sj')
    obs = getj('https://api.vedur.is/weather/observations/aws/hour/latest?parameters=basic')
    ob = {o.get('station'): o for o in obs}
    out = []
    for s in st:
        try: la, lo = float(s['lat']), float(s['lon'])
        except (KeyError, TypeError, ValueError): continue
        hit = near.days(la, lo, 3.0)
        o = ob.get(s.get('station'))
        if not hit or not o: continue
        out.append({'id': s['station'], 'n': s.get('name'), 'la': round(la, 4), 'lo': round(lo, 4), 'ele': s.get('ele'),
                    'own': s.get('owner'), 'time': o.get('time'), 't': o.get('t'), 'f': o.get('f'), 'fg': o.get('fg'),
                    'fx': o.get('fx'), 'dir': o.get('d_txt'), 'd': daylist(hit)})
    return out

# ---- weather warnings (CAP 1.2) ----
CAP = '{urn:oasis:names:tc:emergency:cap:1.2}'
def warnings():
    rss = ET.fromstring(get('https://api.vedur.is/cap/v1/capbroker/active/feed/met'))
    out = []
    for it in rss.iter('item'):
        link = (it.findtext('link') or '').strip()
        if not link: continue
        try: cap = ET.fromstring(get(link))
        except Exception as e:
            ERR.setdefault('cap', []).append(f'{link}: {e}'); continue
        infos = cap.findall(CAP + 'info')
        info = next((i for i in infos if (i.findtext(CAP + 'language') or '').lower().startswith('en')), infos[0] if infos else None)
        if info is None: continue
        color = ''
        for p in info.findall(CAP + 'parameter'):
            if (p.findtext(CAP + 'valueName') or '').lower() in ('color', 'colour', 'awareness_level'):
                color = p.findtext(CAP + 'value') or ''
        areas = []
        for a in info.findall(CAP + 'area'):
            polys = []
            for pg in a.findall(CAP + 'polygon'):
                pts = []
                for pair in (pg.text or '').split():
                    try: la, lo = pair.split(',')[:2]; pts.append([round(float(la), 3), round(float(lo), 3)])
                    except ValueError: pass
                if len(pts) > 2: polys.append(pts)
            areas.append({'n': a.findtext(CAP + 'areaDesc'), 'p': polys})
        out.append({'id': cap.findtext(CAP + 'identifier'), 'event': info.findtext(CAP + 'event'),
                    'sev': info.findtext(CAP + 'severity'), 'color': color, 'head': info.findtext(CAP + 'headline'),
                    'desc': (info.findtext(CAP + 'description') or '')[:900], 'onset': info.findtext(CAP + 'onset'),
                    'exp': info.findtext(CAP + 'expires'), 'areas': areas, 'url': info.findtext(CAP + 'web')})
    return out

def kp():
    j = getj('https://services.swpc.noaa.gov/products/noaa-planetary-k-index-forecast.json')
    rows = []
    for x in j:
        if isinstance(x, list):
            if x and x[0] == 'time_tag': continue
            t, v = x[0], x[1]
        else:
            t, v = x.get('time_tag'), x.get('kp')
        try: rows.append([str(t).replace(' ', 'T')[:16] + 'Z', round(float(v), 2)])
        except (TypeError, ValueError): pass
    return rows[-40:]

def main():
    data_js, out_path = sys.argv[1], sys.argv[2]
    near = Near(load_routes(data_js))
    res = {'v': 1, 't': datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')}
    for name, fn in (('roads', lambda: roads(near)), ('stations', lambda: stations(near)), ('warn', warnings), ('kp', kp)):
        t0 = time.time()
        try:
            v = fn()
            if name == 'roads': res['roads'], res['codes'] = v
            else: res[name] = v
        except Exception as e:
            ERR[name] = f'{type(e).__name__}: {e}'[:300]
        print(name, f'{time.time() - t0:.1f}s', len(res.get(name) or []), ERR.get(name, ''))
    res['err'] = ERR
    res['dbg'] = DBG
    import os, hashlib; os.makedirs(os.path.dirname(out_path) or '.', exist_ok=True)
    # road geometry rarely changes: keep it in its own file so phones only re-download the statuses
    if res.get('roads'):
        geo = {r['id']: {'g': r.pop('g'), 'd': r.pop('d'), 'n': r['n'], 'road': r.pop('road', None)} for r in res['roads']}
        gtxt = json.dumps(geo, ensure_ascii=False, separators=(',', ':'), sort_keys=True)
        res['sv'] = hashlib.sha1(gtxt.encode()).hexdigest()[:10]
        with open(os.path.join(os.path.dirname(out_path), 'segs.json'), 'w', encoding='utf-8') as f:
            f.write(gtxt)
    with open(out_path, 'w', encoding='utf-8') as f:
        json.dump(res, f, ensure_ascii=False, separators=(',', ':'))
    print('wrote', out_path, os.path.getsize(out_path), 'bytes')

if __name__ == '__main__':
    main()
