#!/usr/bin/env python3
"""
Builds dark_mode.svg and light_mode.svg: a neofetch-style profile card.

    python3 build_card.py           # re-render from the saved stats in stats.json
    python3 build_card.py --fetch   # pull fresh stats from GitHub first (needs GH_TOKEN)

The GitHub Action in .github/workflows/build-card.yml runs this every day.
Everything you'd normally want to change is in the CONFIG section below.
No third-party packages needed: standard library only.
"""

import datetime as dt
import html
import json
import os
import sys
import urllib.request
from pathlib import Path

# ════════════════════════════════════════════════════════════════════════
#  CONFIG: edit freely
# ════════════════════════════════════════════════════════════════════════

USERNAME = "Mayurin-C"           # GitHub login the stats are pulled for
PROMPT = ("mayurin", "chetty")   # shown as  mayurin@chetty

# "Uptime" counts from this date (YYYY-MM-DD), e.g. your birthday or the day
# you started in IT. Leave it empty to count from the day you joined GitHub.
UPTIME_SINCE = ""

# Rows of the info column. A tuple is "key: value" (dotted keys like
# "Languages.Code" get coloured per part), None is a spacer row, and a plain
# string starts a new section. {uptime} and {stats} are filled in for you.
INFO = [
    ("OS", "macOS, Ubuntu Server, RouterOS, Raspberry Pi OS"),
    ("Uptime", "{uptime}"),
    ("Host", "Homelab: MikroTik RB2011 + Raspberry Pi 4"),
    ("Kernel", "Networking, Infrastructure & Security"),
    ("IDE", "WinBox, VS Code, Cisco Packet Tracer"),
    None,
    ("Languages.Code", "PowerShell, Bash, JavaScript, HTML/CSS"),
    ("Languages.Network", "VLANs, OSPF, EIGRP, LACP, PPPoE, NAT"),
    None,
    ("Homelab.Running", "Pi-hole, Docker, LibreNMS, Tailscale"),
    ("Homelab.Learning", "Kubernetes, Zero Trust, SD-WAN"),
    "Certifications",
    ("Cisco", "CCNA, Network Defense"),
    ("CompTIA", "A+, Network+, Security+, CSIS, CIOS"),
    ("Other", "Microsoft MCSA, Fortinet Cybersecurity"),
    "Contact",
    ("Email", "mayurinchetty@gmail.com"),
    ("LinkedIn", "mayurin-chetty-0214031b7"),
    "GitHub Stats",
    "{stats}",
]

# The picture on the left: a network topology, internet down to the VLANs.
# Markup:
#   «text»  bold device name        ‹text›  blue annotation
#   ¦       link: packets travel down these, top to bottom
#   •       green port LED (blinks) ¤       amber LED (blinks)
ART = r"""
        .-~~~~~-.  .-~~~~-.
    .-~(         )(        )~-.
   (         «internet»          )
    '-._____________________.-'
                 ¦
                 ¦  ‹wan · pppoe›
         .-------¦-------.
         |_|___|___|___|_|
         |___|___|___|___|  «fw1»
         '-------¦-------'
                 ¦  ‹g0/0›
            .----¦----.
           (  <- «R1» -> )  ‹ospf›
           |'---------'|  ‹area 0›
            '----¦----'
                 ¦  ‹g0/1 · 802.1q›
     .-----------¦-----------.
     | «sw1»  • • • • • • • •  |
     '---¦-------¦-------¦---'
         ¦       ¦       ¦
      ‹vlan10›  ‹vlan20›  ‹vlan99›
       users  servers  mgmt
"""

# Colours: GitHub's own dark and light palettes.
THEMES = {
    "dark": {
        "bg": "#161b22", "text": "#c9d1d9", "key": "#ffa657", "value": "#a5d6ff",
        "dots": "#616e7f", "head": "#7ee787", "rule": "#8b949e",
        "frame": "#8b949e", "label": "#e6edf3", "led": "#3fb950", "amber": "#d29922",
        "act": "#58a6ff", "add": "#3fb950", "del": "#f85149",
    },
    "light": {
        "bg": "#f6f8fa", "text": "#24292f", "key": "#953800", "value": "#0a3069",
        "dots": "#c2cfde", "head": "#116329", "rule": "#57606a",
        "frame": "#57606a", "label": "#1f2328", "led": "#1a7f37", "amber": "#9a6700",
        "act": "#0969da", "add": "#1a7f37", "del": "#cf222e",
    },
}

# ════════════════════════════════════════════════════════════════════════
#  Layout
# ════════════════════════════════════════════════════════════════════════

FONT_SIZE = 16
CHAR_W = 9.6            # monospace advance at 16px (0.6em)
LINE_H = 20
TOP = 30                # baseline of the first row
PAD = 15
INFO_W = 60             # width of the info column, in characters
STATS_LEFT = 33         # width of the left half of the two-column stats rows

HERE = Path(__file__).resolve().parent
STATS_FILE = HERE / "stats.json"

# ════════════════════════════════════════════════════════════════════════
#  GitHub stats
# ════════════════════════════════════════════════════════════════════════

def gql(query, variables, token):
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=json.dumps({"query": query, "variables": variables}).encode(),
        headers={"Authorization": f"bearer {token}", "User-Agent": "profile-card"},
    )
    with urllib.request.urlopen(req, timeout=60) as r:
        body = json.load(r)
    if body.get("errors"):
        raise RuntimeError(body["errors"])
    return body["data"]


def fetch_stats(token):
    user = gql(
        """query($login: String!) {
          user(login: $login) {
            id createdAt
            followers { totalCount }
            contributed: repositories(ownerAffiliations: [OWNER, COLLABORATOR, ORGANIZATION_MEMBER]) { totalCount }
          }
        }""",
        {"login": USERNAME}, token,
    )["user"]

    repos, cursor = [], None
    while True:
        page = gql(
            """query($login: String!, $cursor: String) {
              user(login: $login) {
                repositories(ownerAffiliations: OWNER, first: 100, after: $cursor) {
                  totalCount
                  pageInfo { hasNextPage endCursor }
                  nodes { name isFork stargazerCount defaultBranchRef { name } }
                }
              }
            }""",
            {"login": USERNAME, "cursor": cursor}, token,
        )["user"]["repositories"]
        repos += page["nodes"]
        if not page["pageInfo"]["hasNextPage"]:
            break
        cursor = page["pageInfo"]["endCursor"]

    commits = added = deleted = 0
    for repo in repos:
        if repo["isFork"] or not repo["defaultBranchRef"]:
            continue
        cursor = None
        while True:
            hist = gql(
                """query($owner: String!, $name: String!, $author: ID!, $cursor: String) {
                  repository(owner: $owner, name: $name) {
                    defaultBranchRef { target { ... on Commit {
                      history(first: 100, after: $cursor, author: { id: $author }) {
                        totalCount
                        pageInfo { hasNextPage endCursor }
                        nodes { additions deletions }
                      }
                    } } }
                  }
                }""",
                {"owner": USERNAME, "name": repo["name"], "author": user["id"], "cursor": cursor}, token,
            )["repository"]["defaultBranchRef"]["target"]["history"]
            if cursor is None:
                commits += hist["totalCount"]
            for c in hist["nodes"]:
                added += c["additions"]
                deleted += c["deletions"]
            if not hist["pageInfo"]["hasNextPage"]:
                break
            cursor = hist["pageInfo"]["endCursor"]

    return {
        "created_at": user["createdAt"][:10],
        "repos": len(repos),
        "contributed": user["contributed"]["totalCount"],
        "stars": sum(r["stargazerCount"] for r in repos),
        "followers": user["followers"]["totalCount"],
        "commits": commits,
        "loc_add": added,
        "loc_del": deleted,
        "updated": dt.date.today().isoformat(),
    }

# ════════════════════════════════════════════════════════════════════════
#  Rendering
# ════════════════════════════════════════════════════════════════════════

def plural(n, unit):
    return f"{n} {unit}{'' if n == 1 else 's'}"


def uptime(since):
    if not since:
        return "—"
    start, end = dt.date.fromisoformat(since), dt.date.today()
    months = (end.year - start.year) * 12 + end.month - start.month - (end.day < start.day)
    ay, am = divmod(start.month - 1 + months, 12)
    ay, am = start.year + ay, am + 1
    next_month = dt.date(ay + (am == 12), am % 12 + 1, 1)
    anchor = dt.date(ay, am, min(start.day, (next_month - dt.timedelta(days=1)).day))
    y, m, d = months // 12, months % 12, (end - anchor).days
    parts = [plural(y, "year")] if y else []
    return ", ".join(parts + [plural(m, "month"), plural(d, "day")])


def num(v):
    return "—" if v is None else f"{v:,}"


def width(segs):
    return sum(len(t) for t, _ in segs)


def kv(keys, value, total, lead=True):
    """'. Key.Sub: ....... value' padded with dots to exactly `total` chars."""
    segs = [(". ", "dots")] if lead else []
    for i, k in enumerate(keys):
        if i:
            segs.append((".", None))
        segs.append((k, "key"))
    segs.append((":", None))
    value = value if isinstance(value, list) else [(value, "value")]
    dots = max(1, total - width(segs) - width(value) - 2)
    return segs + [(" " + "." * dots + " ", "dots")] + value


def info_rows(stats):
    rows = []
    since = UPTIME_SINCE or stats.get("created_at")
    head = [(PROMPT[0], "head"), ("@", None), (PROMPT[1], "head"), (" ", None)]
    rows.append(head + [("─" * (INFO_W - width(head)), "rule")])
    for item in INFO:
        if item is None:
            rows.append([(". ", "dots")])
        elif isinstance(item, str) and item != "{stats}":
            title = [("- ", None), (item, None), (" ", None)]
            rows.append([])
            rows.append(title + [("─" * (INFO_W - width(title)), "rule")])
        elif item == "{stats}":
            right = INFO_W - STATS_LEFT - 3
            repos = kv(["Repos"], [(num(stats.get("repos")), "value"), (" {", None), ("Contributed", "key"),
                                   (": ", None), (num(stats.get("contributed")), "value"), ("}", None)], STATS_LEFT)
            rows.append(repos + [(" | ", None)] + kv(["Stars"], num(stats.get("stars")), right, lead=False))
            rows.append(kv(["Commits"], num(stats.get("commits")), STATS_LEFT) + [(" | ", None)]
                        + kv(["Followers"], num(stats.get("followers")), right, lead=False))
            a, d = stats.get("loc_add"), stats.get("loc_del")
            net = None if a is None or d is None else a - d
            rows.append(kv(["Lines of Code"], [(num(net), "value"), (" ( ", None), (num(a), "add"), ("++", "add"),
                                               (", ", None), (num(d), "del"), ("--", "del"), (" )", None)], INFO_W))
        else:
            keys, value = item
            rows.append(kv(keys.split("."), value.replace("{uptime}", uptime(since)), INFO_W))
    return rows


ART_MARKS = {"•": ("•", "led"), "¤": ("•", "amber"), "¦": ("|", "pkt")}


def art_rows():
    lines = ART.strip("\n").split("\n")
    rows = []
    for line in lines:
        segs, mode = [], None
        for ch in line:
            if ch in "«‹":
                mode = "label" if ch == "«" else "act"
                continue
            if ch in "»›":
                mode = None
                continue
            if ch in ART_MARKS:
                segs.append(ART_MARKS[ch])
            else:
                segs.append((ch, mode or "frame"))
        # merge runs of the same class
        merged = []
        for t, c in segs:
            if merged and merged[-1][1] == c and c not in ("led", "amber"):
                merged[-1] = (merged[-1][0] + t, c)
            else:
                merged.append((t, c))
        rows.append(merged)
    return rows, max(width(r) for r in rows)


def tspans(segs, led_counter, row=0):
    out = []
    for text, cls in segs:
        text = html.escape(text, quote=False)
        if cls == "pkt":
            out.append(f'<tspan class="pkt p{row}">{text}</tspan>')
        elif cls in ("led", "amber") and text == "•":
            n = next(led_counter)
            out.append(f'<tspan class="{cls} blink b{n % 5}">{text}</tspan>')
        elif cls:
            out.append(f'<tspan class="{cls}">{text}</tspan>')
        else:
            out.append(text)
    return "".join(out)


def render(theme, stats):
    c = THEMES[theme]
    art, art_cols = art_rows()
    info = info_rows(stats)
    info_x = PAD + art_cols * CHAR_W + 22
    n = max(len(art), len(info))
    w = round(info_x + INFO_W * CHAR_W + PAD + 5)
    h = TOP + (n - 1) * LINE_H + 20
    art_top = TOP + ((len(info) - len(art)) // 2) * LINE_H if len(art) < len(info) else TOP

    def counter():
        i = 0
        while True:
            yield i
            i += 1
    leds = counter()

    art_svg = "\n".join(
        f'<tspan x="{PAD}" y="{art_top + i * LINE_H}">{tspans(r, leds, i)}</tspan>' for i, r in enumerate(art)
    )
    pkt_rows = sorted({i for i, r in enumerate(art) if any(cl == "pkt" for _, cl in r)})
    info_svg = "\n".join(
        f'<tspan x="{info_x:g}" y="{TOP + i * LINE_H}">{tspans(r, leds)}</tspan>' for i, r in enumerate(info) if r
    )
    delays = "\n".join([f".b{i} {{animation-delay: {i * 0.37:.2f}s;}}" for i in range(5)]
                       + [f".p{i} {{animation-delay: {i * 0.1:.1f}s;}}" for i in pkt_rows])
    return f"""<?xml version='1.0' encoding='UTF-8'?>
<svg xmlns="http://www.w3.org/2000/svg" font-family="ConsolasFallback,Consolas,Menlo,'DejaVu Sans Mono',monospace" width="{w}px" height="{h}px" font-size="{FONT_SIZE}px">
<title>{html.escape(PROMPT[0])}@{html.escape(PROMPT[1])}</title>
<style>
@font-face {{
src: local('Consolas'), local('Consolas Bold');
font-family: 'ConsolasFallback';
font-display: swap;
-webkit-size-adjust: 109%;
size-adjust: 109%;
}}
.key {{fill: {c['key']};}}
.value {{fill: {c['value']};}}
.dots {{fill: {c['dots']};}}
.head {{fill: {c['head']}; font-weight: bold;}}
.rule {{fill: {c['rule']};}}
.frame {{fill: {c['frame']};}}
.label {{fill: {c['label']}; font-weight: bold;}}
.led {{fill: {c['led']};}}
.amber {{fill: {c['amber']};}}
.act {{fill: {c['act']};}}
.add {{fill: {c['add']};}}
.del {{fill: {c['del']};}}
text, tspan {{white-space: pre;}}
@keyframes blink {{ 0%, 55% {{opacity: 1;}} 60%, 100% {{opacity: .2;}} }}
.blink {{animation: blink 1.9s steps(1) infinite;}}
.pkt {{fill: {c['frame']}; animation: pkt 2.8s linear infinite;}}
@keyframes pkt {{ 0%, 8% {{fill: {c['led']};}} 16%, 100% {{fill: {c['frame']};}} }}
{delays}
@media (prefers-reduced-motion: reduce) {{ .blink, .pkt {{animation: none;}} }}
</style>
<rect width="{w}px" height="{h}px" fill="{c['bg']}" rx="15"/>
<text fill="{c['text']}">
{art_svg}
</text>
<text fill="{c['text']}">
{info_svg}
</text>
</svg>
"""


def main():
    stats = json.loads(STATS_FILE.read_text()) if STATS_FILE.exists() else {}
    if "--fetch" in sys.argv:
        token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
        if not token:
            sys.exit("--fetch needs a GH_TOKEN environment variable")
        try:
            stats = fetch_stats(token)
            STATS_FILE.write_text(json.dumps(stats, indent=2) + "\n")
            print("fetched:", stats)
        except Exception as e:  # keep the last good numbers rather than break the card
            print(f"warning: could not fetch stats ({e}); using saved values", file=sys.stderr)
    for theme in THEMES:
        (HERE / f"{theme}_mode.svg").write_text(render(theme, stats))
    print("wrote dark_mode.svg, light_mode.svg")


if __name__ == "__main__":
    main()
