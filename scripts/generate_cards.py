"""Builds the profile cards (profile/*.svg) and the open source sections of README.md."""
import datetime as dt
import json
import math
import os
import random
import re
import urllib.parse
import urllib.request
from html import escape

USER = os.environ.get("GH_USER", "Hirak-abc")
OUT = "profile"
BG, BORDER, TEXT, MUTED = "#0d1117", "#30363d", "#f0f6fc", "#8b949e"
GOLD, PURPLE, CYAN = "#e3b341", "#a371f7", "#39d0d8"
FONT = "-apple-system,BlinkMacSystemFont,'Segoe UI',Helvetica,Arial,sans-serif"


def gql(query, **variables):
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=json.dumps({"query": query, "variables": variables}).encode(),
        headers={"Authorization": f"bearer {os.environ['GH_TOKEN']}"},
    )
    with urllib.request.urlopen(req, timeout=60) as res:
        body = json.load(res)
    if body.get("errors"):
        raise SystemExit(f"GitHub API error: {body['errors']}")
    return body["data"]


# practice and badge repos, left out of the open source numbers
SKIP = {"firstcontributions/first-contributions", "yfosp/start-here", "Ouroboros-0/yolo_badge", "PREM2450/SoilSavant",
        "Luson045/mosaa-counselling", "Luson045/jee-books"}


def merged_prs():
    """Public pull requests merged into other people's repositories, newest first."""
    q = urllib.parse.quote(f"author:{USER} -user:{USER} is:pr is:merged is:public")
    items, page = [], 1
    while True:
        req = urllib.request.Request(
            f"https://api.github.com/search/issues?q={q}&per_page=100&page={page}",
            headers={"Authorization": f"bearer {os.environ['GH_TOKEN']}", "Accept": "application/vnd.github+json"})
        with urllib.request.urlopen(req, timeout=60) as res:
            batch = json.load(res)["items"]
        items += batch
        if len(batch) < 100:
            break
        page += 1
    prs = [{"repo": i["repository_url"].split("/repos/")[1], "title": i["title"], "url": i["html_url"],
            "merged": i["pull_request"]["merged_at"]} for i in items]
    return sorted((p for p in prs if p["repo"] not in SKIP), key=lambda p: p["merged"], reverse=True)


def fetch():
    user = gql("""query($u:String!){user(login:$u){
      createdAt followers{totalCount} pullRequests{totalCount} issues{totalCount}
      contributionsCollection{contributionYears}}}""", u=USER)["user"]
    repos, cursor = [], None
    while True:
        page = gql("""query($u:String!,$c:String){user(login:$u){
          repositories(first:100,after:$c,ownerAffiliations:OWNER,isFork:false,privacy:PUBLIC){
            pageInfo{hasNextPage endCursor}
            nodes{stargazerCount forkCount languages(first:10){edges{size node{name color}}}}}}}""",
                   u=USER, c=cursor)["user"]["repositories"]
        repos += page["nodes"]
        if not page["pageInfo"]["hasNextPage"]:
            break
        cursor = page["pageInfo"]["endCursor"]

    days, commits, reviews, total = {}, 0, 0, 0
    for year in user["contributionsCollection"]["contributionYears"]:
        c = gql("""query($u:String!,$f:DateTime!,$t:DateTime!){user(login:$u){
          contributionsCollection(from:$f,to:$t){
            totalCommitContributions totalPullRequestReviewContributions
            contributionCalendar{totalContributions weeks{contributionDays{date contributionCount}}}}}}""",
                u=USER, f=f"{year}-01-01T00:00:00Z", t=f"{year}-12-31T23:59:59Z")["user"]["contributionsCollection"]
        commits += c["totalCommitContributions"]
        reviews += c["totalPullRequestReviewContributions"]
        total += c["contributionCalendar"]["totalContributions"]
        for week in c["contributionCalendar"]["weeks"]:
            for d in week["contributionDays"]:
                days[d["date"]] = d["contributionCount"]

    langs = {}
    for repo in repos:
        for edge in repo["languages"]["edges"]:
            name = edge["node"]["name"]
            size, color = langs.get(name, (0, edge["node"]["color"] or MUTED))
            langs[name] = (size + edge["size"], color)

    merged = merged_prs()
    created = dt.date.fromisoformat(user["createdAt"][:10])
    return {
        "stars": sum(r["stargazerCount"] for r in repos), "commits": commits,
        "prs": user["pullRequests"]["totalCount"], "issues": user["issues"]["totalCount"],
        "reviews": reviews, "repos": len(repos), "forks": sum(r["forkCount"] for r in repos), "followers": user["followers"]["totalCount"],
        "years": (dt.date.today() - created).days // 365, "total": total,
        "days": days, "langs": langs, "merged_list": merged, "merged": len(merged),
        "projects": len({p["repo"] for p in merged}), "languages": len(langs),
        "streak": streaks(days, dt.date.today().isoformat())[1],
        "active": sum(1 for n in days.values() if n), "best": max(days.values(), default=0),
    }


def streaks(days, today):
    current = longest = run = 0
    for date in sorted(d for d in days if d <= today):
        if days[date]:
            run += 1
            longest = max(longest, run)
            current = run
        elif date != today:  # an empty "today" does not break the streak yet
            run = current = 0
    return current, longest


def card(w, h, body):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" font-family="{FONT}">'
            f'<defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="{PURPLE}"/>'
            f'<stop offset="1" stop-color="{CYAN}"/></linearGradient></defs>'
            f'<rect x="1" y="1" width="{w-2}" height="{h-2}" rx="14" fill="{BG}" stroke="{BORDER}"/>{body}</svg>')


def text(x, y, value, size=14, fill=TEXT, weight=400, anchor="start"):
    return (f'<text x="{x}" y="{y}" font-size="{size}" fill="{fill}" font-weight="{weight}" '
            f'text-anchor="{anchor}">{escape(str(value))}</text>')


def title(value):
    return text(24, 36, value, 17, TEXT, 700) + '<rect x="24" y="46" width="44" height="3" rx="1.5" fill="url(#g)"/>'


def stats_card(d):
    current, longest = streaks(d["days"], dt.date.today().isoformat())
    cells = [("Total contributions", d["total"]), ("Commits", d["commits"]), ("Pull requests", d["prs"]),
             ("Stars earned", d["stars"]), ("Current streak", f"{current} d"), ("Longest streak", f"{longest} d")]
    body = title("GitHub Activity")
    for i, (label, value) in enumerate(cells):
        x, y = 24 + (i % 3) * 138, 96 + (i // 3) * 68
        body += text(x, y, f"{value:,}" if isinstance(value, int) else value, 26, TEXT, 700)
        body += text(x, y + 20, label, 12, MUTED)
    return card(440, 200, body)


def langs_card(d):
    top = sorted(d["langs"].items(), key=lambda kv: -kv[1][0])[:6]
    total = sum(size for _, (size, _) in top) or 1
    body, x = title("Most Used Languages"), 24.0
    body += '<clipPath id="bar"><rect x="24" y="68" width="392" height="10" rx="5"/></clipPath>'
    for i, (name, (size, color)) in enumerate(top):
        width = 392 * size / total
        body += f'<rect x="{x:.2f}" y="68" width="{width:.2f}" height="10" fill="{color}" clip-path="url(#bar)"/>'
        x += width
        lx, ly = 30 + (i % 2) * 200, 110 + (i // 2) * 28
        body += f'<circle cx="{lx}" cy="{ly-5}" r="5" fill="{color}"/>'
        body += text(lx + 13, ly, f"{name}  {100*size/total:.1f}%", 13)
    return card(440, 200, body)


# (label, key, icon, thresholds for ranks C, B, A, S)
TROPHIES = [
    ("Commits", "commits", "cup", (1, 100, 500, 2000)), ("Pull Requests", "prs", "cup", (1, 10, 50, 200)),
    ("Merged Upstream", "merged", "medal", (1, 5, 10, 50)), ("Open Source Projects", "projects", "medal", (1, 3, 5, 15)),
    ("Contributions", "total", "star", (1, 200, 1000, 5000)), ("Longest Streak", "streak", "flame", (1, 7, 30, 100)),
    ("Active Days", "active", "flame", (1, 50, 150, 365)), ("Best Single Day", "best", "bolt", (1, 10, 30, 75)),
    ("Repositories", "repos", "shield", (1, 10, 30, 80)), ("Languages", "languages", "shield", (1, 3, 6, 12)),
    ("Stars", "stars", "star", (1, 10, 100, 500)), ("Followers", "followers", "medal", (1, 10, 50, 200)),
    ("Issues", "issues", "bolt", (1, 10, 50, 200)), ("Reviews", "reviews", "shield", (1, 10, 50, 200)),
    ("Years on GitHub", "years", "cup", (1, 2, 4, 7))]
RANKS = [("-", BORDER), ("C", "#cd7f32"), ("B", "#c0c7d1"), ("A", GOLD), ("S", CYAN)]
ICONS = {
    "cup": ("M-16-20H16V-6C16 4 9 11 3 12V19H11V25H-11V19H-3V12C-9 11-16 4-16-6Z"
            "M-16-16H-24V-10C-24-3-19 2-13 3L-15-2C-18-4-20-6-20-10V-12H-16Z"
            "M16-16H24V-10C24-3 19 2 13 3L15-2C18-4 20-6 20-10V-12H16Z"),
    "medal": "M-18-26H-6L2-10H-10ZM18-26H6L-2-10H10ZM0-12A19 19 0 1 1-.1-12Z",
    "star": "M0-26L7-9L26-7L12 6L16 25L0 15L-16 25L-12 6L-26-7L-7-9Z",
    "flame": "M2-27C4-14 20-8 20 8C20 19 11 26 0 26S-20 19-20 8C-20 0-15-6-10-10C-10-3-7 0-3 1C-8-11-5-20 2-27Z",
    "bolt": "M5-27L-17 4H-3L-7 27L17-6H3Z",
    "shield": "M0-26L22-17V0C22 13 12 22 0 27C-12 22-22 13-22 0V-17Z",
}
STYLE = ("<style>.t{animation:in .6s ease-out both}@keyframes in{from{opacity:0}to{opacity:1}}"
         ".s{animation:shine 4s ease-in-out infinite}@keyframes shine{0%,70%,100%{opacity:1}85%{opacity:.55}}</style>")


def trophy_card(d):
    earned = [t for t in TROPHIES if d[t[1]] > 0]
    body = STYLE + title("Trophy Cabinet") + text(856, 36, f"{len(earned)} unlocked", 13, MUTED, 600, "end")
    for i, (label, key, icon, marks) in enumerate(earned):
        value = d[key]
        level = sum(value >= m for m in marks)
        rank, color = RANKS[level]
        row = i // 5
        in_row = min(5, len(earned) - row * 5)
        x = 24 + (5 - in_row) * 84 + (i % 5) * 168
        y = 66 + row * 154
        nxt = f"next rank at {marks[level]:,}" if level < 4 else "top rank"
        body += f'<g class="t" style="animation-delay:{i * .08:.2f}s">'
        body += f'<rect x="{x}" y="{y}" width="160" height="142" rx="12" fill="#161b22" stroke="{color}"/>'
        body += (f'<g transform="translate({x+80} {y+42})"><path class="s" style="animation-delay:{i * .25:.2f}s" '
                 f'd="{ICONS[icon]}" fill="{color}"/></g>')
        body += text(x + 80, y + 90, f"{value:,}", 20, TEXT, 800, "middle")
        body += text(x + 80, y + 109, label, 12, TEXT, 600, "middle")
        body += text(x + 80, y + 126, f"Rank {rank} · {nxt}", 10, MUTED, 400, "middle")
        body += "</g>"
    return card(880, 74 + 154 * ((len(earned) + 4) // 5), body)


def shade(color, factor):
    return "#" + "".join(f"{min(255, int(int(color[i:i+2], 16) * factor)):02x}" for i in (1, 3, 5))


def poly(points, fill, extra=""):
    pts = " ".join(f"{x:.1f},{y:.1f}" for x, y in points)
    return f'<polygon points="{pts}" fill="{fill}"{extra}/>'


def city_card(d, today=None):
    """The last year of contributions as an isometric city: one lot per day."""
    today = today or dt.date.today()
    start = today - dt.timedelta(days=364)
    start -= dt.timedelta(days=(start.weekday() + 1) % 7)  # back to a Sunday
    dates = [start + dt.timedelta(days=i) for i in range((today - start).days + 1)]
    counts = [d["days"].get(x.isoformat(), 0) for x in dates]
    total, peak = sum(counts), max(counts)
    best = dates[counts.index(peak)]
    weeks = (len(dates) + 6) // 7
    step_x, step_y = 10.5, 4.7

    def at(week, day):
        return 304 + (week - day) * step_x, 110 + (week + day) * step_y

    body = STYLE + ('<defs><radialGradient id="sky" cx=".65" cy=".55" r=".7"><stop offset="0" stop-color="#1d1638"/>'
                    f'<stop offset="1" stop-color="{BG}"/></radialGradient></defs>'
                    '<rect x="2" y="2" width="876" height="436" rx="13" fill="url(#sky)"/>')
    body += poly([at(0, 0), at(weeks, 0), at(weeks, 7), at(0, 7)], "#17132b", ' stroke="#6e40c9" stroke-opacity=".5"')

    rnd = random.Random(7)  # fixed seed, so unchanged data gives an unchanged file
    for i in sorted(range(len(dates)), key=lambda i: (i // 7 + i % 7, i // 7)):
        week, day = divmod(i, 7)
        n = counts[i]
        x, y = at(week + .5, day + .5)
        if not n:
            if rnd.random() < .3:
                body += (f'<rect x="{x-.6:.1f}" y="{y-4:.1f}" width="1.2" height="4" fill="#3d2f1f"/>'
                         f'<circle cx="{x:.1f}" cy="{y-6:.1f}" r="3" fill="#4b3a8c"/>')
            continue
        height = 8 + 70 * math.sqrt(n / peak)
        is_best = dates[i] == best
        base = "#d29922" if is_best else ("#6e40c9", PURPLE, CYAN)[rnd.randrange(3)]
        corners = [at(week + .08, day + .08), at(week + .92, day + .08), at(week + .92, day + .92), at(week + .08, day + .92)]
        _, east, south, west = corners
        roof = [(px, py - height) for px, py in corners]
        body += f'<g><title>{dates[i].isoformat()}: {n}</title>'
        body += poly([west, south, roof[2], roof[3]], shade(base, .55))
        body += poly([south, east, roof[1], roof[2]], shade(base, .8))
        body += poly(roof, shade(base, 1.25))
        for floor in range(1, int(height // 9)):
            for a, b in ((west, south), (south, east)):
                if rnd.random() < .35:
                    wx, wy = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2 - floor * 9
                    body += f'<rect x="{wx-1:.1f}" y="{wy:.1f}" width="2" height="3" fill="#f2e088"/>'
        if is_best:
            top = y - height
            body += (f'<line x1="{x:.1f}" y1="{top:.1f}" x2="{x:.1f}" y2="{top-18:.1f}" stroke="{GOLD}" stroke-width="1.5"/>'
                     f'<circle class="s" cx="{x:.1f}" cy="{top-19:.1f}" r="3" fill="#fff1a8"/>')
        body += "</g>"

    body += text(30, 42, "CONTRIBUTION CITY", 12, CYAN, 700)
    body += text(30, 82, f"{total:,}", 36, TEXT, 800)
    body += text(30, 102, "contributions in the last year", 12, MUTED)
    body += text(30, 128, f"{sum(1 for n in counts if n)} active days", 12, TEXT, 600)
    if peak:
        body += text(30, 146, f"Busiest day: {peak} \u00b7 {best.strftime('%d %b %Y')}", 12, MUTED)
    body += text(30, 164, f"\u2605 {d['stars']:,} stars across my projects \u00b7 {d['forks']:,} forks", 12, MUTED)

    # radar of all-time activity on a log scale: 1,000 or more reaches the rim
    axes = [("Commit", d["commits"]), ("Issue", d["issues"]), ("PullReq", d["prs"]),
            ("Review", d["reviews"]), ("Repo", d["repos"])]

    def spoke(i, r):
        angle = math.radians(-90 + i * 72)
        return 782 + r * math.cos(angle), 98 + r * math.sin(angle)

    for r in (18, 36, 54):
        body += poly([spoke(i, r) for i in range(5)], "none", f' stroke="{BORDER}"')
    body += poly([spoke(i, 54 * min(1, math.log10(v + 1) / 3)) for i, (_, v) in enumerate(axes)],
                 CYAN, f' fill-opacity=".3" stroke="{CYAN}" stroke-width="1.5"')
    for i, (label, value) in enumerate(axes):
        x, y = spoke(i, 68)
        body += text(round(x), round(y + 4), label, 10, MUTED, 400, "middle")

    size_total = sum(size for size, _ in d["langs"].values()) or 1
    x = 30
    for name, (size, color) in sorted(d["langs"].items(), key=lambda kv: -kv[1][0])[:5]:
        label = f"{name} {100 * size / size_total:.0f}%"
        body += f'<circle cx="{x}" cy="417" r="4" fill="{color}"/>' + text(x + 9, 421, label, 11, TEXT)
        x += 28 + int(len(label) * 6)
    body += text(850, 421, f"{dates[0].strftime('%d %b %Y')} to {today.strftime('%d %b %Y')} \u00b7 refreshes daily",
                 10, MUTED, 400, "end")
    return card(880, 440, body)


def md(value):
    """Keeps a pull request title from being read as Markdown or HTML."""
    return re.sub(r"([\\`*_\[\]|@#])", r"\\\1", escape(value, quote=False))


def update_readme(prs, path="README.md", limit=6):
    with open(path, encoding="utf-8") as f:
        readme = f.read()
    lines = []
    for p in prs[:limit]:
        date = dt.date.fromisoformat(p["merged"][:10]).strftime("%d %b %Y")
        lines.append(f'- 🟣 [{md(p["title"])}]({p["url"]}) · **{p["repo"].split("/")[1]}** · {date}')
    block = "<!--RECENT:START-->\n" + "\n".join(lines) + "\n<!--RECENT:END-->"
    new = re.sub(r"<!--RECENT:START-->.*?<!--RECENT:END-->", lambda _: block, readme, flags=re.S)
    with open(path, "w", encoding="utf-8") as f:
        f.write(new)


# hand-written card text; any other project shows its GitHub description and latest PR titles
CARDS = {
    'NAMAN-VERMA-02/wirecheck': (
        'Checks whether a coding agent\'s "done, tests pass" is actually true.',
        ['Checks for Jupyter notebook code cells', 'Checks for <code>mock.patch</code> targets and async callers', 'Claim checks for lint, types, dependencies and partial test runs']),
    'praveshjainnn/CollabAI': (
        'A real-time collaborative document editor with AI.',
        ['Wrote tests for DOCX export', 'Then fixed the five export bugs those tests found']),
    'bhav-17/DineOS': (
        'Multi-tenant restaurant management with Next.js, Supabase and Razorpay.',
        ['Blocked dine-in orders outside opening hours', 'Fixed refund lookups stopping at 100 results']),
    'SynthReaper/Kenri': (
        'A public benefits directory that checks eligibility privately in your browser.',
        ['Stopped the screener comparing incomes across different currencies']),
    'Mayanknishad9/agentleak': (
        'Finds and redacts secrets that AI coding agents saved to disk.',
        ['Added scanning of agent logs inside WSL from Windows']),
}


def repo_description(repo):
    req = urllib.request.Request(
        f"https://api.github.com/repos/{repo}",
        headers={"Authorization": f"bearer {os.environ['GH_TOKEN']}", "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=60) as res:
        return json.load(res)["description"] or ""


def featured(prs):
    """The project with the most merged PRs, then the three others merged into most recently."""
    repos = {}
    for p in prs:  # newest first, so the dict is ordered by latest merge
        repos.setdefault(p["repo"], []).append(p)
    if not repos:
        return []
    top = max(repos, key=lambda r: len(repos[r]))  # a tie goes to the more recent one
    return [(r, repos[r]) for r in [top] + [r for r in repos if r != top][:3]]


def project_card(repo, prs):
    name, n = repo.split("/")[1], len(prs)
    if repo in CARDS:
        about, points = CARDS[repo]
    else:
        about = escape(repo_description(repo), quote=False)
        points = [escape(p["title"], quote=False) for p in prs[:3]]
    word = "PR" if n == 1 else "PRs"
    query = f"https://github.com/{repo}/pulls?q=is%3Apr+author%3A{USER}+is%3Amerged"
    items = "".join(f"<li>{point}</li>" for point in points)
    return (f'<td width="50%" valign="top">\n<h4><a href="https://github.com/{repo}">{name}</a></h4>\n'
            f'<a href="{query}"><img src="https://img.shields.io/badge/merged_{word}-{n}-8957e5?style=flat-square'
            f'&logo=git&logoColor=white" alt="{n} merged {word}" /></a>\n<p>{about}</p>\n<ul>{items}</ul>\n</td>')


def update_projects(prs, path="README.md"):
    with open(path, encoding="utf-8") as f:
        readme = f.read()
    cards = [project_card(repo, mine) for repo, mine in featured(prs)]
    rows = ["<tr>\n" + "\n".join(cards[i:i + 2]) + "\n</tr>" for i in range(0, len(cards), 2)]
    projects = len({p["repo"] for p in prs})
    block = (f"<!--PROJECTS:START-->\n**{len(prs)} merged pull requests across {projects} projects**\n\n"
             "<table>\n" + "\n".join(rows) + "\n</table>\n<!--PROJECTS:END-->")
    new = re.sub(r"<!--PROJECTS:START-->.*?<!--PROJECTS:END-->", lambda _: block, readme, flags=re.S)
    with open(path, "w", encoding="utf-8") as f:
        f.write(new)


def write(d):
    os.makedirs(OUT, exist_ok=True)
    for name, svg in (("stats", stats_card(d)), ("languages", langs_card(d)), ("trophies", trophy_card(d)),
                      ("city", city_card(d))):
        with open(f"{OUT}/{name}.svg", "w", encoding="utf-8") as f:
            f.write(svg)


if __name__ == "__main__":
    data = fetch()
    write(data)
    update_readme(data["merged_list"])
    update_projects(data["merged_list"])
