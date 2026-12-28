"""Builds the profile cards from the GitHub API into profile/*.svg (standard library only)."""
import datetime as dt
import json
import os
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


def fetch():
    user = gql("""query($u:String!){user(login:$u){
      createdAt followers{totalCount} pullRequests{totalCount} issues{totalCount}
      contributionsCollection{contributionYears}}}""", u=USER)["user"]
    repos, cursor = [], None
    while True:
        page = gql("""query($u:String!,$c:String){user(login:$u){
          repositories(first:100,after:$c,ownerAffiliations:OWNER,isFork:false,privacy:PUBLIC){
            pageInfo{hasNextPage endCursor}
            nodes{stargazerCount languages(first:10){edges{size node{name color}}}}}}}""",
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

    created = dt.date.fromisoformat(user["createdAt"][:10])
    return {
        "stars": sum(r["stargazerCount"] for r in repos), "commits": commits,
        "prs": user["pullRequests"]["totalCount"], "issues": user["issues"]["totalCount"],
        "reviews": reviews, "repos": len(repos), "followers": user["followers"]["totalCount"],
        "years": (dt.date.today() - created).days // 365, "total": total,
        "days": days, "langs": langs,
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


# (label, key, thresholds for ranks C, B, A, S)
TROPHIES = [("Commits", "commits", (1, 100, 500, 2000)), ("Pull Requests", "prs", (1, 10, 50, 200)),
            ("Repositories", "repos", (1, 10, 30, 80)), ("Stars", "stars", (1, 10, 100, 500)),
            ("Followers", "followers", (1, 10, 50, 200)), ("Issues", "issues", (1, 10, 50, 200)),
            ("Reviews", "reviews", (1, 10, 50, 200)), ("Years on GitHub", "years", (1, 2, 4, 7))]
RANKS = [("-", BORDER), ("C", "#cd7f32"), ("B", "#c0c7d1"), ("A", GOLD), ("S", CYAN)]
CUP = ('M-16-20H16V-6C16 4 9 11 3 12V19H11V25H-11V19H-3V12C-9 11-16 4-16-6Z'
       'M-16-16H-24V-10C-24-3-19 2-13 3L-15-2C-18-4-20-6-20-10V-12H-16Z'
       'M16-16H24V-10C24-3 19 2 13 3L15-2C18-4 20-6 20-10V-12H16Z')


def trophy_card(d):
    body = title("Trophy Cabinet")
    for i, (label, key, marks) in enumerate(TROPHIES):
        value = d[key]
        level = sum(value >= m for m in marks)
        rank, color = RANKS[level]
        x, y = 24 + (i % 4) * 212, 66 + (i // 4) * 154
        body += f'<rect x="{x}" y="{y}" width="196" height="140" rx="12" fill="#161b22" stroke="{color}"/>'
        body += f'<path d="{CUP}" transform="translate({x+98} {y+42})" fill="{color}"/>'
        body += text(x + 98, y + 42, rank, 15, BG, 800, "middle")
        body += text(x + 98, y + 96, label, 14, TEXT, 700, "middle")
        nxt = f"next rank at {marks[level]:,}" if level < 4 else "top rank"
        body += text(x + 98, y + 116, f"{value:,}", 13, GOLD, 600, "middle")
        body += text(x + 98, y + 131, nxt, 10, MUTED, 400, "middle")
    return card(880, 380, body)


def write(d):
    os.makedirs(OUT, exist_ok=True)
    for name, svg in (("stats", stats_card(d)), ("languages", langs_card(d)), ("trophies", trophy_card(d))):
        with open(f"{OUT}/{name}.svg", "w", encoding="utf-8") as f:
            f.write(svg)


if __name__ == "__main__":
    write(fetch())
