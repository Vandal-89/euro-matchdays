#!/usr/bin/env python3
"""Refresh results.json, details/*.json and standings.json from ESPN's public soccer feed.
Env: ESPN_LOCAL=<dir> reads saved samples instead of the network; TODAY=YYYY-MM-DD overrides today (Chicago)."""
import json, os, re, sys, time, unicodedata, datetime, urllib.request
from zoneinfo import ZoneInfo

CT = ZoneInfo('America/Chicago')
B = 'https://site.api.espn.com/apis'
LG = {'eng.1': 'PL', 'esp.1': 'LL', 'ita.1': 'SA', 'ger.1': 'BL', 'fra.1': 'L1', 'uefa.champions': 'CL'}
ALIAS = {'Manchester City': 'Man City', 'Manchester United': 'Man United', 'Brighton & Hove Albion': 'Brighton',
 'Leeds United': 'Leeds', 'Tottenham Hotspur': 'Tottenham', 'Newcastle United': 'Newcastle', 'Coventry City': 'Coventry',
 'Ipswich Town': 'Ipswich', 'Real Betis': 'Betis', 'Internazionale': 'Inter', 'Bayer Leverkusen': 'Leverkusen',
 'Borussia Dortmund': 'Dortmund', 'Eintracht Frankfurt': 'Frankfurt', 'VfB Stuttgart': 'Stuttgart', 'FC Cologne': 'Köln',
 '1. FC Köln': 'Köln', 'TSG Hoffenheim': 'Hoffenheim', 'Borussia Mönchengladbach': 'Gladbach', 'Paris Saint-Germain': 'PSG',
 'Stade Rennais': 'Rennes', 'AJ Auxerre': 'Auxerre', 'Bodo/Glimt': 'Bodø/Glimt', 'LASK Linz': 'LASK',
 'Shakhtar Donetsk': 'Shakhtar', 'PSV Eindhoven': 'PSV', 'Feyenoord Rotterdam': 'Feyenoord'}
LOCAL = os.environ.get('ESPN_LOCAL')
warn = []

def get(path, name):
    if LOCAL:
        p = os.path.join(LOCAL, name)
        return json.load(open(p)) if os.path.exists(p) else None
    for i in range(3):
        try:
            req = urllib.request.Request(B + path, headers={'User-Agent': 'Mozilla/5.0', 'Accept-Encoding': 'identity'})
            return json.loads(urllib.request.urlopen(req, timeout=25).read())
        except Exception as e:
            err = e; time.sleep(2 + 3 * i)
    warn.append('fetch failed %s: %s' % (path, err)); return None

def norm(s):
    s = unicodedata.normalize('NFKD', s).encode('ascii', 'ignore').decode().lower()
    return re.sub(r'\b(fc|afc|cf|sc|ac|as|us|ud|ca|rc|fk|sk|bc|calcio|ssc|acf|1|04|07|1907|29|sv)\b|[^a-z]', '', s)

std = json.load(open('standings.json'))
SITE = sorted({r[1] for rows in std['t'].values() for r in rows})
BYN = {norm(n): n for n in SITE}
def site(name):
    if name in ALIAS: return ALIAS[name]
    if name in SITE: return name
    return BYN.get(norm(name))

def key(d, h, a): return d + '_' + re.sub(r'[^A-Za-z0-9]+', '_', h + '_' + a)
def mins(s): return (s or '').replace("'", '').replace(' ', '')
def split(n):
    p = n.split(' ', 1); return (p[1], p[0]) if len(p) == 2 else (n, '')
def lastname(n): return split(n)[0]
def full(n):
    l, f = split(n); return l + ', ' + f if f else l

today = os.environ.get('TODAY') or datetime.datetime.now(CT).strftime('%Y-%m-%d')
td = datetime.date.fromisoformat(today)
days = [(td + datetime.timedelta(d)).strftime('%Y%m%d') for d in (-1, 0, 1)]

res = json.load(open('results.json'))
os.makedirs('details', exist_ok=True)
nres = ndet = 0
games = []
for lg in LG:
    for d in days:
        sb = get('/site/v2/sports/soccer/%s/scoreboard?dates=%s' % (lg, d), 'sb_%s_%s.json' % (lg, d))
        for ev in (sb or {}).get('events', []):
            games.append((lg, ev))

seen = set()
for lg, ev in games:
    if ev['id'] in seen: continue
    seen.add(ev['id'])
    st = ev['status']['type']
    if st['state'] == 'pre' or st['name'] in ('STATUS_POSTPONED', 'STATUS_CANCELED', 'STATUS_SUSPENDED'): continue
    c = ev['competitions'][0]
    cp = {x['homeAway']: x for x in c['competitors']}
    h, a = site(cp['home']['team']['displayName']), site(cp['away']['team']['displayName'])
    if not h or not a:
        warn.append('unmatched team: %s / %s' % (cp['home']['team']['displayName'], cp['away']['team']['displayName'])); continue
    ko = datetime.datetime.fromisoformat(ev['date'].replace('Z', '+00:00')).astimezone(CT)
    k = key(ko.strftime('%Y-%m-%d'), h, a)
    hid, aid = cp['home']['team']['id'], cp['away']['team']['id']
    hg, ag = int(cp['home']['score']), int(cp['away']['score'])
    if st['completed']: state = 'FT'
    elif st['name'] == 'STATUS_HALFTIME': state = 'HT'
    else: state = mins(ev['status'].get('displayClock', '')).replace('+', '+') + "'"
    old = res['m'].get(k)
    if old and old[2] == 'FT' and state == 'FT' and old[0] == hg and old[1] == ag:
        pass  # finished and unchanged: keep the stored goal list
    else:
        goals = []
        for dd in c.get('details', []):
            if not dd.get('scoringPlay') or dd.get('shootout'): continue
            side = 'h' if dd['team']['id'] == hid else 'a'
            who = (dd.get('athletesInvolved') or [{}])[0].get('displayName', '')
            flag = 'og' if dd.get('ownGoal') else ('pen' if dd.get('penaltyKick') else '')
            m = mins(dd['clock']['displayValue'])
            goals.append([int(m) if m.isdigit() else m, side, lastname(who), flag])
        res['m'][k] = [hg, ag, state, goals]; nres += 1
    dp = 'details/%s.json' % k
    if state == 'FT' and os.path.exists(dp): continue
    sm = get('/site/v2/sports/soccer/%s/summary?event=%s' % (lg, ev['id']), 'sum_%s.json' % ev['id'])
    if not sm: continue
    stt = {}
    for t in sm['boxscore']['teams']:
        stt[t['homeAway']] = {s['name']: s.get('displayValue') for s in t['statistics']}
    if 'home' not in stt or 'away' not in stt: continue
    def num(side, nm):
        try: return int(round(float(stt[side].get(nm) or 0)))
        except ValueError: return 0
    pair = lambda nm: [num('home', nm), num('away', nm)]
    evs = []
    for e in sm.get('keyEvents', []):
        t = e['type']['text']; text = e.get('text', '')
        tid = (e.get('team') or {}).get('id'); s = 'h' if tid == hid else 'a'
        pl = [p['athlete']['displayName'] for p in e.get('participants', []) if p.get('athlete')]
        m = mins(e['clock']['displayValue'])
        if e.get('scoringPlay') and not e.get('shootout') and pl:
            x = {'Own Goal': 'own_goal', 'Penalty - Scored': 'penalty', 'Goal - Header': 'header', 'Goal - Volley': 'volley',
                 'Goal - Free-kick': 'free_kick'}.get(t, 'shot')
            o = {'t': 'g', 'm': m, 'p': full(pl[0]), 's': s, 'x': x}
            if len(pl) > 1 and x != 'own_goal': o['a'] = full(pl[1])
            evs.append(o)
        elif t == 'Yellow Card' and pl: evs.append({'t': 'y', 'm': m, 'p': full(pl[0]), 's': s})
        elif t == 'Red Card' and pl:
            evs.append({'t': 'yr' if text.lower().startswith('second yellow') else 'r', 'm': m, 'p': full(pl[0]), 's': s})
        elif t == 'Substitution':
            mm = re.search(r'Substitution, .*?\. (.+?) replaces (.+?)\.?$', text)
            if mm: evs.append({'t': 's', 'm': m, 'p': full(mm.group(2)), 'a': full(mm.group(1)), 's': s})
    det = {'p': pair('possessionPct'), 'sh': pair('totalShots'), 'sot': pair('shotsOnTarget'), 'co': pair('wonCorners'),
           'fo': pair('foulsCommitted'), 'of': pair('offsides'), 'yc': pair('yellowCards'), 'rc': pair('redCards'), 'ev': evs}
    json.dump(det, open(dp, 'w'), ensure_ascii=False, separators=(',', ':')); ndet += 1

# standings
nt = 0
for lg, code in LG.items():
    sd = get('/v2/sports/soccer/%s/standings' % lg, 'st_%s.json' % lg)
    try:
        ents = sd['children'][0]['standings']['entries']; rows = []
        for e in ents:
            n = site(e['team']['displayName']); s = {x['name']: x.get('value') for x in e['stats']}
            if not n: raise ValueError('unmatched ' + e['team']['displayName'])
            rows.append([int(s['rank']), n, int(s['wins']), int(s['ties']), int(s['losses']), int(s['points'])])
        rows.sort(key=lambda r: r[0])
        if len(rows) != len(std['t'][code]) or len({r[1] for r in rows}) != len(rows): raise ValueError('size mismatch')
        std['t'][code] = rows; nt += 1
    except Exception as ex:
        warn.append('standings %s kept: %s' % (code, ex))

now = datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
if nres: res['updated'] = now
if nt: std['updated'] = now
json.dump(res, open('results.json', 'w'), ensure_ascii=False, separators=(',', ':'))
json.dump(std, open('standings.json', 'w'), ensure_ascii=False, separators=(',', ':'))
print('scores written %d, detail files %d, tables %d' % (nres, ndet, nt))
for w in warn: print('WARN', w)
