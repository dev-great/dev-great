"""Refreshes the GitHub analytics section of README.md with real text.

Runs daily in GitHub Actions. Numbers and language names are written into README.md between
<!-- analytics:start --> and <!-- analytics:end -->. The only images it creates are the thin
language bars in assets/bars/. Uses METRICS_TOKEN if set (a personal token that can see private
repositories), otherwise the workflow's own GITHUB_TOKEN (public data only).
"""
import json, os, re, sys, urllib.request
from datetime import date, datetime, timedelta, timezone

LOGIN = os.environ.get('GH_LOGIN', 'dev-great')
ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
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
# bar colours taken from each language's logo, so the bar always matches the icon beside it
LOGO_COLORS = {
    'Dart': '#00B4AB', 'Python': '#3776AB', 'JavaScript': '#F0DB4F', 'TypeScript': '#3178C6', 'Go': '#00ADD8',
    'Rust': 'ink', 'CSS': '#1572B6', 'HTML': '#E34F26', 'SCSS': '#CC6699', 'Java': '#E76F00', 'Kotlin': '#7F52FF',
    'Swift': '#F05138', 'PHP': '#777BB4', 'C#': '#68217A', 'C++': '#00599C', 'C': '#A8B9CC', 'Shell': '#4EAA25',
    'Vue': '#42B883', 'Dockerfile': '#2496ED', 'Jupyter Notebook': '#F37626', 'Ruby': '#CC342D',
    'Objective-C': '#438EFF', 'Svelte': '#FF3E00', 'Solidity': '#363636',
}
THEMES = {'light': dict(ink='#1f2328', track='#eff2f5'), 'dark': dict(ink='#f0f6fc', track='#262c36')}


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
    days, cursor = {}, start
    while cursor < now:
        end = min(cursor + timedelta(days=365), now)
        cal = gql('''query($l:String!,$f:DateTime!,$t:DateTime!){user(login:$l){contributionsCollection(from:$f,to:$t){
              contributionCalendar{weeks{contributionDays{date contributionCount}}}}}}''',
                  {'l': LOGIN, 'f': cursor.isoformat(), 't': end.isoformat()})
        for w in cal['user']['contributionsCollection']['contributionCalendar']['weeks']:
            for d in w['contributionDays']:
                days[d['date']] = d['contributionCount']
        cursor = end

    repos, stars, langs, after = 0, 0, {}, None
    while True:
        page = gql('''query($l:String!,$a:String){user(login:$l){repositories(first:100,after:$a,ownerAffiliations:OWNER,isFork:false){
              totalCount pageInfo{hasNextPage endCursor} nodes{stargazerCount primaryLanguage{name}}}}}''',
                   {'l': LOGIN, 'a': after})['user']['repositories']
        repos = page['totalCount']
        for n in page['nodes']:
            stars += n['stargazerCount']
            if n['primaryLanguage']:
                name = n['primaryLanguage']['name']
                langs[name] = langs.get(name, 0) + 1
        if not page['pageInfo']['hasNextPage']:
            break
        after = page['pageInfo']['endCursor']

    ordered = sorted(days.items())
    longest = run = 0
    for _, c in ordered:
        run = run + 1 if c > 0 else 0
        longest = max(longest, run)
    total_langs = sum(langs.values()) or 1
    top = sorted(langs.items(), key=lambda kv: -kv[1])[:6]
    return {
        'total': sum(days.values()),
        'longest': longest,
        'repos': repos,
        'stars': stars,
        'since': ordered[0][0][:4] if ordered else '',
        'langs': [(name, round(n / total_langs * 100)) for name, n in top],
    }


def slug(name):
    return re.sub(r'[^a-z0-9]+', '-', name.lower().replace('#', 'sharp').replace('+', 'plus')).strip('-')


def write_bar(name, pct, theme):
    c = THEMES[theme]
    color = LOGO_COLORS.get(name, '#8b949e')
    color = c['ink'] if color == 'ink' else color
    os.makedirs(os.path.join(ROOT, 'assets', 'bars'), exist_ok=True)
    with open(os.path.join(ROOT, 'assets', 'bars', f'{slug(name)}-{theme}.svg'), 'w') as f:
        f.write(f'<svg xmlns="http://www.w3.org/2000/svg" width="230" height="6" viewBox="0 0 320 6" preserveAspectRatio="none">'
                f'<rect width="320" height="6" fill="{c["track"]}"/><rect width="{3.2 * pct:.1f}" height="6" fill="{color}"/></svg>')


def themed(path_light, path_dark, attrs):
    return (f'<picture><source media="(prefers-color-scheme: dark)" srcset="{path_dark}" />'
            f'<img src="{path_light}" {attrs} /></picture>')


def cell(content, width=None, top_space=True):
    w = f' width="{width}"' if width else ''
    dt = '<dt></dt>' if top_space else ''
    return f'<td{w} valign="top">\n<dl>{dt}<dd>\n{content}\n</dd></dl>\n</td>'


def table(rows):
    # every row sits in its own tbody, so GitHub never shades alternate rows
    body = '\n'.join('<tbody>\n<tr>\n' + '\n'.join(r) + '\n</tr>\n</tbody>' for r in rows)
    return f'<table>\n{body}\n</table>'


def block(data):
    def icon(name, themed_icon=False):
        light = f'./assets/icons/{name}-light.svg' if themed_icon else f'./assets/icons/{name}.svg'
        dark = f'./assets/icons/{name}-dark.svg' if themed_icon else f'./assets/icons/{name}.svg'
        return themed(light, dark, 'height="24" align="top" alt=""')
    kpis = [
        (icon('contributions', True), f"{data['total']:,}", 'Contributions', f"since {data['since']}"),
        (icon('streak'), f"{data['longest']}", 'Longest streak', 'days in a row'),
        (icon('repos'), f"{data['repos']}", 'Repositories', 'owned'),
        (icon('stars'), f"{data['stars']}", 'Stars', 'earned'),
    ]
    kpi_row = [cell(f'<h3>{ic}&nbsp; {num}</h3>\n<b>{label}</b><br/>\n<sub>{sub}</sub><br/>\n<img src="./assets/icons/spacer.svg" width="170" height="1" alt="" />', '25%', top_space=False)
               for ic, num, label, sub in kpis]

    # one bar split by language, coloured to match each logo, then a row of logos with percentages
    for th, c in THEMES.items():
        x, rects = 0.0, []
        total = sum(p for _, p in data['langs']) or 1
        for name, pct in data['langs']:
            w = 600 * pct / total
            color = LOGO_COLORS.get(name, '#8b949e')
            color = c['ink'] if color == 'ink' else color
            rects.append(f'<rect x="{x:.1f}" width="{w:.1f}" height="10" fill="{color}"/>')
            x += w
        os.makedirs(os.path.join(ROOT, 'assets', 'bars'), exist_ok=True)
        with open(os.path.join(ROOT, 'assets', 'bars', f'split-{th}.svg'), 'w') as f:
            f.write('<svg xmlns="http://www.w3.org/2000/svg" width="600" height="10" viewBox="0 0 600 10">' + ''.join(rects) + '</svg>')
    legend = ' &nbsp;&nbsp;&nbsp; '.join(
        (f'<img src="{DEVICON}{LANG_ICONS[name]}.svg" height="22" align="top" alt="" />&nbsp; ' if name in LANG_ICONS else '')
        + f'<b>{name}</b> <sub>{pct}%</sub>' for name, pct in data['langs'])
    langs_html = (themed('./assets/bars/split-light.svg', './assets/bars/split-dark.svg', 'width="600" height="10" alt=""')
                  + f'\n\n<p>\n{legend}\n</p>')

    return '\n'.join(['<!-- analytics:start -->', table([kpi_row]), '', '#### Top languages', '',
                      langs_html, '<!-- analytics:end -->'])


def update_readme(data):
    path = os.path.join(ROOT, 'README.md')
    text = open(path).read()
    new = re.sub(r'<!-- analytics:start -->.*?<!-- analytics:end -->', lambda m: block(data), text, flags=re.S)
    with open(path, 'w') as f:
        f.write(new)


if __name__ == '__main__':
    update_readme(fetch())
