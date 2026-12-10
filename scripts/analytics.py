"""Builds assets/analytics-light.svg and assets/analytics-dark.svg from the GitHub GraphQL API.

Runs daily in GitHub Actions. Uses METRICS_TOKEN if set (a personal token that can see
private repositories), otherwise the workflow's own GITHUB_TOKEN (public data only).
"""
import base64, json, os, sys, urllib.request
from collections import OrderedDict
from datetime import date, datetime, timedelta, timezone

LOGIN = os.environ.get('GH_LOGIN', 'dev-great')
HERE = os.path.dirname(os.path.abspath(__file__))
ASSETS = os.path.join(HERE, '..', 'assets')
DEVICON = 'https://cdn.jsdelivr.net/gh/devicons/devicon@v2.16.0/icons/'
LANG_ICONS = {
    'Dart': 'dart/dart-original', 'Python': 'python/python-original', 'JavaScript': 'javascript/javascript-original',
    'TypeScript': 'typescript/typescript-original', 'Go': 'go/go-original-wordmark', 'Rust': 'rust/rust-original',
    'CSS': 'css3/css3-original', 'HTML': 'html5/html5-original', 'SCSS': 'sass/sass-original', 'Java': 'java/java-original',
    'Kotlin': 'kotlin/kotlin-original', 'Swift': 'swift/swift-original', 'PHP': 'php/php-original', 'C#': 'csharp/csharp-original',
    'C++': 'cplusplus/cplusplus-original', 'C': 'c/c-original', 'Shell': 'bash/bash-original', 'Vue': 'vuejs/vuejs-original',
    'Dockerfile': 'docker/docker-original', 'Jupyter Notebook': 'jupyter/jupyter-original', 'Ruby': 'ruby/ruby-original',
    'Objective-C': 'objectivec/objectivec-plain', 'Svelte': 'svelte/svelte-original', 'Solidity': 'solidity/solidity-original',
}
INVERT_DARK = {'Rust'}
# bar colours taken from each language's logo, so the bar always matches the icon beside it
LOGO_COLORS = {
    'Dart': '#00B4AB', 'Python': '#3776AB', 'JavaScript': '#F0DB4F', 'TypeScript': '#3178C6', 'Go': '#00ADD8',
    'Rust': 'ink', 'CSS': '#1572B6', 'HTML': '#E34F26', 'SCSS': '#CC6699', 'Java': '#E76F00', 'Kotlin': '#7F52FF',
    'Swift': '#F05138', 'PHP': '#777BB4', 'C#': '#68217A', 'C++': '#00599C', 'C': '#A8B9CC', 'Shell': '#4EAA25',
    'Vue': '#42B883', 'Dockerfile': '#2496ED', 'Jupyter Notebook': '#F37626', 'Ruby': '#CC342D',
    'Objective-C': '#438EFF', 'Svelte': '#FF3E00', 'Solidity': '#363636',
}
FONT = "-apple-system, BlinkMacSystemFont, 'Segoe UI', 'Noto Sans', Helvetica, Arial, sans-serif"
THEMES = {
    'light': dict(title='#1f2328', muted='#59636e', line='#d1d9e0', track='#eff2f5'),
    'dark': dict(title='#f0f6fc', muted='#9198a1', line='#3d444d', track='#21262d'),
}


def gql(query, variables):
    token = os.environ.get('METRICS_TOKEN') or os.environ['GITHUB_TOKEN']
    req = urllib.request.Request(
        'https://api.github.com/graphql',
        data=json.dumps({'query': query, 'variables': variables}).encode(),
        headers={'Authorization': f'bearer {token}', 'Content-Type': 'application/json'},
    )
    with urllib.request.urlopen(req, timeout=60) as r:
        out = json.load(r)
    if out.get('errors'):
        sys.exit(json.dumps(out['errors']))
    return out['data']


def fetch():
    created = gql('query($l:String!){user(login:$l){createdAt}}', {'l': LOGIN})['user']['createdAt']
    start = datetime.fromisoformat(created.replace('Z', '+00:00'))
    now = datetime.now(timezone.utc)
    days = {}
    cursor = start
    while cursor < now:
        end = min(cursor + timedelta(days=365), now)
        cal = gql('''query($l:String!,$f:DateTime!,$t:DateTime!){user(login:$l){contributionsCollection(from:$f,to:$t){
              contributionCalendar{weeks{contributionDays{date contributionCount }}}}}}''',
                  {'l': LOGIN, 'f': cursor.isoformat(), 't': end.isoformat()})
        for w in cal['user']['contributionsCollection']['contributionCalendar']['weeks']:
            for d in w['contributionDays']:
                days[d['date']] = (d['contributionCount'], 0)
        cursor = end

    repos, stars, langs, after = 0, 0, {}, None
    while True:
        page = gql('''query($l:String!,$a:String){user(login:$l){repositories(first:100,after:$a,ownerAffiliations:OWNER,isFork:false){
              totalCount pageInfo{hasNextPage endCursor} nodes{stargazerCount primaryLanguage{name color}}}}}''',
                   {'l': LOGIN, 'a': after})['user']['repositories']
        repos = page['totalCount']
        for n in page['nodes']:
            stars += n['stargazerCount']
            pl = n['primaryLanguage']
            if pl:
                langs.setdefault(pl['name'], [0, pl['color'] or '#8b949e'])[0] += 1
        if not page['pageInfo']['hasNextPage']:
            break
        after = page['pageInfo']['endCursor']
    return summarise(days, repos, stars, langs)


def summarise(days, repos, stars, langs):
    ordered = sorted(days.items())
    longest = run = 0
    for _, (c, _lvl) in ordered:
        run = run + 1 if c > 0 else 0
        longest = max(longest, run)
    today = date.today()
    year_ago = (today - timedelta(days=365)).isoformat()
    total = sum(v[0] for v in langs.values()) or 1
    top = sorted(langs.items(), key=lambda kv: -kv[1][0])[:6]
    return {
        'total': sum(c for c, _ in days.values()),
        'year': sum(c for d, (c, _) in ordered if d > year_ago),
        'longest': longest,
        'repos': repos,
        'stars': stars,
        'since': ordered[0][0][:4] if ordered else '',
        'langs': [(name, round(v[0] / total * 100), v[1]) for name, v in top],
    }


def esc(t):
    return str(t).replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')


def data_uri(path, mime):
    with open(path, 'rb') as f:
        return f'data:{mime};base64,' + base64.b64encode(f.read()).decode()


_lang_cache = {}


def lang_icon(name):
    if name not in _lang_cache:
        uri = None
        if name in LANG_ICONS:
            try:
                with urllib.request.urlopen(DEVICON + LANG_ICONS[name] + '.svg', timeout=30) as r:
                    uri = 'data:image/svg+xml;base64,' + base64.b64encode(r.read()).decode()
            except Exception:
                uri = None
        _lang_cache[name] = uri
    return _lang_cache[name]


def render(data, theme):
    c = THEMES[theme]
    W, PAD = 900, 30
    out = ['<defs><filter id="inv"><feColorMatrix type="matrix" values="-1 0 0 0 1  0 -1 0 0 1  0 0 -1 0 1  0 0 0 1 0"/></filter></defs>']

    # key numbers with 3D icons
    kpis = [
        ('contributions', f"{data['total']:,}", 'Contributions', f"since {data['since']}"),
        ('year', f"{data['year']:,}", 'This year', 'contributions in 365 days'),
        ('streak', f"{data['longest']}", 'Longest streak', 'days in a row'),
        ('repos', f"{data['repos']}", 'Repositories', 'owned'),
        ('stars', f"{data['stars']}", 'Stars', 'earned'),
    ]
    kw = W / len(kpis)
    for i, (ic, num, label, sub) in enumerate(kpis):
        x = i * kw + PAD - (6 if i else 0)
        themed = os.path.join(ASSETS, 'icons', f'{ic}-{theme}.svg')
        uri = data_uri(themed if os.path.exists(themed) else os.path.join(ASSETS, 'icons', f'{ic}.svg'), 'image/svg+xml')
        out.append(f'<image x="{x:.1f}" y="{PAD - 4}" width="36" height="36" href="{uri}"/>')
        out.append(f'<text x="{x:.1f}" y="{PAD + 72}" font-size="28" font-weight="600" fill="{c["title"]}">{esc(num)}</text>')
        out.append(f'<text x="{x:.1f}" y="{PAD + 94}" font-size="13" font-weight="600" fill="{c["title"]}">{esc(label)}</text>')
        out.append(f'<text x="{x:.1f}" y="{PAD + 112}" font-size="12" fill="{c["muted"]}">{esc(sub)}</text>')
        if i:
            out.append(f'<line x1="{i * kw:.1f}" y1="18" x2="{i * kw:.1f}" y2="{PAD + 122}" stroke="{c["line"]}"/>')
    top = PAD + 144
    out.append(f'<line x1="{PAD}" y1="{top}" x2="{W - PAD}" y2="{top}" stroke="{c["line"]}"/>')

    # top languages with logos, 3 per row
    y0 = top + PAD
    out.append(f'<text x="{PAD}" y="{y0 + 4}" font-size="16" font-weight="600" fill="{c["title"]}">Top languages</text>')
    out.append(f'<text x="{PAD}" y="{y0 + 24}" font-size="12" fill="{c["muted"]}">Share of repositories</text>')
    cols, gap, ICON = 3, 40, 30
    cw = (W - 2 * PAD - gap * (cols - 1)) / cols
    ly = y0 + 50
    ROW = 62
    for i, (name, pct, color) in enumerate(data['langs']):
        r, col = divmod(i, cols)
        x = PAD + col * (cw + gap)
        y = ly + r * ROW
        uri = lang_icon(name)
        if uri:
            f = ' filter="url(#inv)"' if theme == 'dark' and name in INVERT_DARK else ''
            out.append(f'<image x="{x:.1f}" y="{y:.1f}" width="{ICON}" height="{ICON}" href="{uri}"{f}/>')
        else:
            out.append(f'<rect x="{x + 5:.1f}" y="{y + 5:.1f}" width="{ICON - 10}" height="{ICON - 10}" fill="{color}"/>')
        color = LOGO_COLORS.get(name, color)
        if color == 'ink':
            color = c['title']
        tx = x + ICON + 12
        bw = cw - ICON - 12
        out.append(f'<text x="{tx:.1f}" y="{y + 12}" font-size="14" font-weight="600" fill="{c["title"]}">{esc(name)}</text>')
        out.append(f'<text x="{tx + bw:.1f}" y="{y + 12}" font-size="13" text-anchor="end" fill="{c["muted"]}">{pct}%</text>')
        out.append(f'<rect x="{tx:.1f}" y="{y + 22}" width="{bw:.1f}" height="6" fill="{c["track"]}"/>')
        out.append(f'<rect x="{tx:.1f}" y="{y + 22}" width="{bw * pct / 100:.1f}" height="6" fill="{color}"/>')
    rows = max(1, (len(data['langs']) + cols - 1) // cols)
    H = ly + (rows - 1) * ROW + 44
    head = f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" font-family="{FONT}">'
    return '\n'.join([head] + out + ['</svg>'])


def write(data, folder):
    for t in THEMES:
        with open(os.path.join(folder, f'analytics-{t}.svg'), 'w') as f:
            f.write(render(data, t))


if __name__ == '__main__':
    write(fetch(), os.path.join(os.path.dirname(__file__), '..', 'assets'))
