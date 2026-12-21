#!/usr/bin/env python3
"""Generate a self-hosted, animated, auto-updating GitHub profile README.

Pure Python 3.12+ standard library (zero external dependencies).
Fetches live data from GitHub GraphQL API when GITHUB_TOKEN is available
(preferring GH_PAT in Actions so private contributions are included), with a
live public GitHub REST + contributions-fragment fallback for unauthenticated
local runs.
"""

from __future__ import annotations

import base64
import datetime as dt
import html
import json
import math
import os
import random
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

# ---------------------------------------------------------------------------
# Configuration & Unified Design System
# ---------------------------------------------------------------------------

ROOT = Path(__file__).resolve().parent.parent
ASSETS_DIR = ROOT / "assets"
README_PATH = ROOT / "README.md"

GITHUB_USER = os.getenv("GITHUB_USER", "Adhi1029").strip() or "Adhi1029"
GITHUB_TOKEN = (os.getenv("GH_PAT") or os.getenv("GITHUB_TOKEN") or "").strip()
USER_EMAIL = os.getenv("USER_EMAIL", "adithyaraj1029@gmail.com").strip()
FALLBACK_LOCATION = os.getenv("FALLBACK_LOCATION", "Kottayam, Kerala").strip()
FEATURED_REPO = os.getenv("FEATURED_REPO", "Leetcode-Problems").strip()
INCLUDE_FORKS = os.getenv("INCLUDE_FORKS", "false").strip().lower() in (
    "1",
    "true",
    "yes",
    "on",
)

IST = dt.timezone(dt.timedelta(hours=5, minutes=30), name="IST")

# Unified Theme Palette
BG = "#0b1117"
SURFACE = "#0f1a1f"
SURFACE_ALT = "#132229"
BORDER = "#1e333a"
BORDER_BRIGHT = "#2d4f59"
TEAL = "#3dd6c6"
TEAL_BRIGHT = "#9ff4e9"
TEAL_DIM = "#1b6b68"
GOLD = "#f0b849"
TEXT = "#edf6f7"
MUTED = "#8ba3ad"
DIM = "#4d6770"

# Shared SMIL Timing System (seconds)
DUR_FAST = "1.6s"
DUR_MED = "4.8s"
DUR_SLOW = "9.6s"

# Harmonious language colors tuned for dark teal surface
LANG_COLORS: dict[str, str] = {
    "JavaScript": "#f0b849",
    "TypeScript": "#3dd6c6",
    "Python": "#5da9e9",
    "Java": "#e87a5d",
    "HTML": "#d96b6b",
    "CSS": "#9b7ede",
    "C++": "#6ec29b",
    "C": "#7d99a8",
    "Jupyter Notebook": "#e09f56",
    "Shell": "#88c999",
    "Go": "#5ec4d4",
    "Rust": "#c97b63",
    "Ruby": "#d95f76",
    "PHP": "#8e94f2",
    "Kotlin": "#b388eb",
    "Swift": "#f28c6b",
    "Dart": "#56b6c2",
    "MATLAB": "#d4845a",
    "Other": "#6b848e",
}

FALLBACK_ARM_COLORS = [
    "#3dd6c6",
    "#f0b849",
    "#5da9e9",
    "#e87a5d",
    "#9b7ede",
    "#6ec29b",
    "#d96b6b",
    "#5ec4d4",
]

FONT_STACK = "'Segoe UI', -apple-system, BlinkMacSystemFont, Roboto, Helvetica, Arial, sans-serif"
MONO_STACK = "'JetBrains Mono', 'Fira Code', ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace"

# ---------------------------------------------------------------------------
# Utility helpers
# ---------------------------------------------------------------------------


def esc(value: Any) -> str:
    """Safely escape text for XML/SVG/HTML attributes and content."""
    return html.escape(str(value if value is not None else ""), quote=True)


def clean_description(raw: str | None) -> str:
    """Strip LeetHub v2 suffixes and raw Markdown links from descriptions."""
    if not raw:
        return ""
    text = str(raw).strip()
    # Strip "- Created using [LeetHub v2](...)" or variations
    text = re.sub(
        r"\s*[-–—]?\s*Created\s+using\s+\[LeetHub[^\]]*\]\([^)]*\)\.?\s*",
        " ",
        text,
        flags=re.IGNORECASE,
    )
    text = re.sub(
        r"\s*[-–—]?\s*Created\s+using\s+LeetHub\s*(?:v\d+(?:\.\d+)*)?\.?\s*",
        " ",
        text,
        flags=re.IGNORECASE,
    )
    # Replace remaining Markdown links [label](url) with plain label
    text = re.sub(r"\[([^\]]+)\]\((?:https?://|mailto:)[^)]+\)", r"\1", text)
    # Remove any dangling bare URLs inside brackets/parentheses or lone whitespace
    text = re.sub(r"\s+", " ", text).strip(" -–—")
    return text


def truncate(text: str, max_chars: int) -> str:
    if len(text) <= max_chars:
        return text
    return text[: max(1, max_chars - 1)].rstrip() + "…"


def wrap_text(text: str, max_chars: int, max_lines: int = 2) -> list[str]:
    """Word-wrap text into at most max_lines lines of ~max_chars width."""
    if not text:
        return []
    words = text.split()
    lines: list[str] = []
    current = ""
    for word in words:
        candidate = word if not current else f"{current} {word}"
        if len(candidate) <= max_chars:
            current = candidate
        else:
            if current:
                lines.append(current)
            current = word
            if len(lines) == max_lines - 1:
                break
    consumed_words = sum(len(line.split()) for line in lines)
    remainder = " ".join(words[consumed_words:]).strip()
    if remainder:
        lines.append(truncate(remainder, max_chars))
    return lines[:max_lines]


def estimate_text_width(text: str, font_size: float, mono: bool = False) -> float:
    """Conservative pixel width estimator for SVG layout & collision avoidance."""
    avg_ratio = 0.61 if mono else 0.56
    wide_chars = sum(1 for c in text if c in "MW@%QGHO")
    narrow_chars = sum(1 for c in text if c in "ilIj.,:;'!|()[]- ")
    base = len(text) * font_size * avg_ratio
    return base + wide_chars * font_size * 0.14 - narrow_chars * font_size * 0.22


def lang_color(lang: str | None, fallback_idx: int = 0) -> str:
    if not lang:
        return LANG_COLORS["Other"]
    if lang in LANG_COLORS:
        return LANG_COLORS[lang]
    return FALLBACK_ARM_COLORS[fallback_idx % len(FALLBACK_ARM_COLORS)]


def fmt_int(n: int) -> str:
    return f"{int(n):,}"


def fmt_date_short(iso_str: str | None) -> str:
    if not iso_str:
        return "—"
    try:
        date_part = iso_str[:10]
        d = dt.date.fromisoformat(date_part)
        return d.strftime("%d %b %Y")
    except ValueError:
        return iso_str[:10]


def http_request(
    url: str,
    *,
    method: str = "GET",
    data: bytes | None = None,
    headers: dict[str, str] | None = None,
    timeout: int = 25,
) -> tuple[bytes, dict[str, str]]:
    req_headers = {
        "User-Agent": f"{GITHUB_USER}-profile-generator/1.0",
        "Accept": "application/json",
    }
    if headers:
        req_headers.update(headers)
    req = urllib.request.Request(url, data=data, headers=req_headers, method=method)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read()
        resp_headers = {k.lower(): v for k, v in resp.headers.items()}
        return raw, resp_headers


def fetch_avatar_data_uri(avatar_url: str) -> str:
    """Fetch GitHub avatar image and encode directly as Base64 data URI."""
    if not avatar_url:
        return ""
    sep = "&" if "?" in avatar_url else "?"
    sized_url = avatar_url if "s=" in avatar_url else f"{avatar_url}{sep}s=160"
    try:
        raw, hdrs = http_request(sized_url, headers={"Accept": "image/*"})
        ctype = hdrs.get("content-type", "image/png").split(";")[0].strip()
        if not ctype.startswith("image/"):
            ctype = "image/png"
        b64 = base64.b64encode(raw).decode("ascii")
        return f"data:{ctype};base64,{b64}"
    except Exception as exc:
        print(f"[warn] Could not embed avatar ({exc})", file=sys.stderr)
        return ""


# ---------------------------------------------------------------------------
# GitHub GraphQL & Public REST Fallback Fetchers
# ---------------------------------------------------------------------------


def graphql(query: str, variables: dict[str, Any]) -> dict[str, Any]:
    if not GITHUB_TOKEN:
        raise RuntimeError("GITHUB_TOKEN is required for GraphQL queries.")
    payload = json.dumps({"query": query, "variables": variables}).encode("utf-8")
    raw, _ = http_request(
        "https://api.github.com/graphql",
        method="POST",
        data=payload,
        headers={
            "Authorization": f"bearer {GITHUB_TOKEN}",
            "Content-Type": "application/json",
            "Accept": "application/vnd.github+json",
        },
    )
    body = json.loads(raw.decode("utf-8"))
    if body.get("errors"):
        raise RuntimeError(f"GraphQL error: {body['errors']}")
    return body["data"]


def compute_streaks(
    day_counts: dict[str, int], today: dt.date
) -> tuple[int, int]:
    """Compute (current_streak, longest_streak) from {YYYY-MM-DD: count}."""
    if not day_counts:
        return 0, 0
    active_dates = sorted(
        dt.date.fromisoformat(d) for d, c in day_counts.items() if c > 0
    )
    if not active_dates:
        return 0, 0

    # Longest streak
    longest = 0
    run = 0
    prev: dt.date | None = None
    for d in active_dates:
        if prev is not None and (d - prev).days == 1:
            run += 1
        else:
            run = 1
        if run > longest:
            longest = run
        prev = d

    # Current streak: allow today to be 0 if yesterday was active
    active_set = set(active_dates)
    cursor = today if today in active_set else (today - dt.timedelta(days=1))
    current = 0
    while cursor in active_set:
        current += 1
        cursor -= dt.timedelta(days=1)

    return current, longest


def compute_commit_metrics(
    commit_dates: list[dt.date], today: dt.date
) -> dict[str, Any]:
    """Compute streak, 90-day active days, and 12-week histogram."""
    counts_by_day: dict[str, int] = {}
    for d in commit_dates:
        key = d.isoformat()
        counts_by_day[key] = counts_by_day.get(key, 0) + 1

    curr_streak, best_streak = compute_streaks(counts_by_day, today)

    cutoff_90 = today - dt.timedelta(days=89)
    active_90 = sum(
        1
        for k, v in counts_by_day.items()
        if v > 0 and dt.date.fromisoformat(k) >= cutoff_90
    )

    # 12 weeks aligned to ISO week ending with the current week (Mon..Sun or rolling 7d)
    weeks_12: list[dict[str, Any]] = []
    current_week_end = today
    for i in range(11, -1, -1):
        w_end = current_week_end - dt.timedelta(days=i * 7)
        w_start = w_end - dt.timedelta(days=6)
        w_count = 0
        cursor = w_start
        while cursor <= w_end:
            w_count += counts_by_day.get(cursor.isoformat(), 0)
            cursor += dt.timedelta(days=1)
        label = w_start.strftime("%b %d") if i in (11, 6, 0) else ""
        if i == 0:
            label = "Now"
        weeks_12.append(
            {
                "start": w_start.isoformat(),
                "end": w_end.isoformat(),
                "count": w_count,
                "label": label,
            }
        )

    return {
        "total_commits": len(commit_dates),
        "current_streak": curr_streak,
        "best_streak": best_streak,
        "active_days_90": active_90,
        "weeks_12": weeks_12,
    }


def fetch_data_graphql(now_ist: dt.datetime) -> dict[str, Any]:
    """Fetch complete profile data via GitHub GraphQL API."""
    user_query = """
    query($login: String!) {
      user(login: $login) {
        login
        name
        bio
        location
        email
        avatarUrl(size: 240)
        createdAt
        url
      }
    }
    """
    u = graphql(user_query, {"login": GITHUB_USER})["user"]
    if not u:
        raise RuntimeError(f"GitHub user {GITHUB_USER!r} not found.")

    # Paginate all public owned repositories
    repos_query = """
    query($login: String!, $cursor: String) {
      user(login: $login) {
        repositories(
          first: 100
          after: $cursor
          ownerAffiliations: OWNER
          privacy: PUBLIC
          orderBy: { field: NAME, direction: ASC }
        ) {
          pageInfo { hasNextPage endCursor }
          nodes {
            name
            nameWithOwner
            description
            url
            isFork
            isArchived
            isPrivate
            stargazerCount
            forkCount
            pushedAt
            updatedAt
            primaryLanguage { name color }
            languages(first: 12, orderBy: { field: SIZE, direction: DESC }) {
              edges {
                size
                node { name color }
              }
            }
          }
        }
      }
    }
    """
    raw_repos: list[dict[str, Any]] = []
    cursor: str | None = None
    while True:
        data = graphql(repos_query, {"login": GITHUB_USER, "cursor": cursor})
        conn = data["user"]["repositories"]
        raw_repos.extend(conn["nodes"])
        if not conn["pageInfo"]["hasNextPage"]:
            break
        cursor = conn["pageInfo"]["endCursor"]

    repos: list[dict[str, Any]] = []
    for node in raw_repos:
        if node.get("isArchived") or node.get("isPrivate"):
            continue
        if node.get("isFork") and not INCLUDE_FORKS:
            continue
        lang_bytes: dict[str, int] = {}
        for edge in node.get("languages", {}).get("edges", []):
            lname = edge["node"]["name"]
            lang_bytes[lname] = lang_bytes.get(lname, 0) + int(edge["size"])
        repos.append(
            {
                "name": node["name"],
                "description": clean_description(node.get("description")),
                "url": node["url"],
                "primary_language": (node.get("primaryLanguage") or {}).get("name"),
                "stars": int(node.get("stargazerCount") or 0),
                "forks": int(node.get("forkCount") or 0),
                "updated_at": node.get("pushedAt") or node.get("updatedAt") or "",
                "languages": lang_bytes,
            }
        )
    repos.sort(key=lambda r: r["name"].lower())

    # Rolling last 365 days contribution calendar (in IST date context)
    today = now_ist.date()
    rolling_from = today - dt.timedelta(days=364)
    contrib_query = """
    query($login: String!, $from: DateTime!, $to: DateTime!) {
      user(login: $login) {
        contributionsCollection(from: $from, to: $to) {
          contributionCalendar {
            totalContributions
            weeks {
              contributionDays {
                date
                contributionCount
              }
            }
          }
        }
      }
    }
    """
    rolling_data = graphql(
        contrib_query,
        {
            "login": GITHUB_USER,
            "from": f"{rolling_from.isoformat()}T00:00:00Z",
            "to": f"{today.isoformat()}T23:59:59Z",
        },
    )["user"]["contributionsCollection"]["contributionCalendar"]

    rolling_days: list[dict[str, Any]] = []
    for week in rolling_data["weeks"]:
        for day in week["contributionDays"]:
            rolling_days.append(
                {"date": day["date"], "count": int(day["contributionCount"])}
            )
    rolling_days.sort(key=lambda d: d["date"])

    # All-time contributions from createdAt year through current year
    created_year = int(u["createdAt"][:4])
    all_day_counts: dict[str, int] = {}
    all_time_total = 0
    for yr in range(created_year, today.year + 1):
        yr_start = f"{yr}-01-01T00:00:00Z"
        yr_end = (
            f"{today.isoformat()}T23:59:59Z"
            if yr == today.year
            else f"{yr}-12-31T23:59:59Z"
        )
        cal = graphql(
            contrib_query,
            {"login": GITHUB_USER, "from": yr_start, "to": yr_end},
        )["user"]["contributionsCollection"]["contributionCalendar"]
        all_time_total += int(cal["totalContributions"])
        for week in cal["weeks"]:
            for day in week["contributionDays"]:
                dkey = day["date"]
                cnt = int(day["contributionCount"])
                all_day_counts[dkey] = max(all_day_counts.get(dkey, 0), cnt)

    # Also merge rolling days in case of timezone boundary edge
    for d in rolling_days:
        dkey = d["date"]
        all_day_counts[dkey] = max(all_day_counts.get(dkey, 0), d["count"])

    curr_streak, best_streak = compute_streaks(all_day_counts, today)

    # Featured repository detailed commit history
    featured = fetch_featured_graphql(FEATURED_REPO, today, repos)

    return {
        "source": "graphql",
        "user": {
            "login": u["login"],
            "name": u.get("name") or u["login"],
            "location": (u.get("location") or "").strip() or FALLBACK_LOCATION,
            "email": USER_EMAIL or (u.get("email") or "").strip(),
            "avatar_url": u.get("avatarUrl") or "",
            "created_at": u["createdAt"],
        },
        "repos": repos,
        "rolling_days": rolling_days,
        "rolling_total": int(rolling_data["totalContributions"]),
        "all_time_total": max(all_time_total, sum(all_day_counts.values())),
        "current_streak": curr_streak,
        "best_streak": best_streak,
        "featured": featured,
    }


def fetch_featured_graphql(
    repo_name: str, today: dt.date, repos: list[dict[str, Any]]
) -> dict[str, Any]:
    meta = next((r for r in repos if r["name"].lower() == repo_name.lower()), None)
    history_query = """
    query($owner: String!, $name: String!, $cursor: String) {
      repository(owner: $owner, name: $name) {
        name
        url
        description
        primaryLanguage { name }
        defaultBranchRef {
          target {
            ... on Commit {
              history(first: 100, after: $cursor) {
                totalCount
                pageInfo { hasNextPage endCursor }
                nodes {
                  messageHeadline
                  committedDate
                }
              }
            }
          }
        }
      }
    }
    """
    commit_dates: list[dt.date] = []
    latest_msg = ""
    latest_date = ""
    total_reported = 0
    cursor: str | None = None
    repo_url = meta["url"] if meta else f"https://github.com/{GITHUB_USER}/{repo_name}"
    repo_desc = meta["description"] if meta else ""
    repo_lang = meta["primary_language"] if meta else None

    for _ in range(20):  # up to 2,000 commits for exact streaks/12w; totalCount is always exact
        res = graphql(
            history_query,
            {"owner": GITHUB_USER, "name": repo_name, "cursor": cursor},
        )
        repo_node = res.get("repository")
        if not repo_node:
            break
        repo_url = repo_node["url"]
        repo_desc = clean_description(repo_node.get("description"))
        repo_lang = (repo_node.get("primaryLanguage") or {}).get("name")
        branch = repo_node.get("defaultBranchRef")
        if not branch or not branch.get("target"):
            break
        hist = branch["target"].get("history")
        if not hist:
            break
        total_reported = int(hist["totalCount"])
        for c in hist["nodes"]:
            cdate = c.get("committedDate") or ""
            if not latest_msg:
                latest_msg = (c.get("messageHeadline") or "").strip()
                latest_date = cdate
            if cdate:
                try:
                    ts = dt.datetime.fromisoformat(cdate.replace("Z", "+00:00"))
                    commit_dates.append(ts.astimezone(IST).date())
                except ValueError:
                    pass
        if not hist["pageInfo"]["hasNextPage"]:
            break
        cursor = hist["pageInfo"]["endCursor"]

    metrics = compute_commit_metrics(commit_dates, today)
    if total_reported > metrics["total_commits"]:
        metrics["total_commits"] = total_reported

    return {
        "name": repo_name,
        "url": repo_url,
        "description": repo_desc,
        "primary_language": repo_lang,
        "latest_commit": latest_msg or "No commits found yet",
        "latest_date": latest_date,
        **metrics,
    }


def parse_contributions_html(html_text: str) -> tuple[dict[str, int], int]:
    """Parse GitHub's official public contributions HTML fragment."""
    # Map element id -> date
    id_to_date: dict[str, str] = {}
    for m in re.finditer(
        r'id="(contribution-day-component-[^"]+)"[^>]*data-date="(\d{4}-\d{2}-\d{2})"',
        html_text,
    ):
        id_to_date[m.group(1)] = m.group(2)
    # Also handle reversed attribute order
    for m in re.finditer(
        r'data-date="(\d{4}-\d{2}-\d{2})"[^>]*id="(contribution-day-component-[^"]+)"',
        html_text,
    ):
        id_to_date[m.group(2)] = m.group(1)

    counts: dict[str, int] = {d: 0 for d in id_to_date.values()}
    for m in re.finditer(
        r'for="(contribution-day-component-[^"]+)"[^>]*>\s*([^<]+?)\s*</tool-tip>',
        html_text,
    ):
        cid, tip = m.group(1), m.group(2)
        d = id_to_date.get(cid)
        if not d:
            continue
        if tip.lower().startswith("no contribution"):
            counts[d] = 0
        else:
            num_m = re.match(r"([\d,]+)\s+contribution", tip)
            if num_m:
                counts[d] = int(num_m.group(1).replace(",", ""))

    heading_total = 0
    hm = re.search(r"([\d,]+)\s+contributions?\s+in", html_text)
    if hm:
        heading_total = int(hm.group(1).replace(",", ""))

    return counts, max(heading_total, sum(counts.values()))


def fetch_data_public_rest(now_ist: dt.datetime) -> dict[str, Any]:
    """Live public GitHub REST + contributions HTML fallback (no token)."""
    u_raw, _ = http_request(
        f"https://api.github.com/users/{urllib.parse.quote(GITHUB_USER)}",
        headers={"Accept": "application/vnd.github+json"},
    )
    u = json.loads(u_raw.decode("utf-8"))

    raw_repos: list[dict[str, Any]] = []
    page = 1
    while True:
        r_raw, _ = http_request(
            f"https://api.github.com/users/{urllib.parse.quote(GITHUB_USER)}/repos?per_page=100&page={page}&type=owner",
            headers={"Accept": "application/vnd.github+json"},
        )
        chunk = json.loads(r_raw.decode("utf-8"))
        if not chunk:
            break
        raw_repos.extend(chunk)
        if len(chunk) < 100:
            break
        page += 1

    repos: list[dict[str, Any]] = []
    for node in raw_repos:
        if node.get("archived") or node.get("private"):
            continue
        if node.get("fork") and not INCLUDE_FORKS:
            continue
        lang_bytes: dict[str, int] = {}
        try:
            l_raw, _ = http_request(
                node["languages_url"],
                headers={"Accept": "application/vnd.github+json"},
            )
            lang_bytes = {
                k: int(v) for k, v in json.loads(l_raw.decode("utf-8")).items()
            }
        except Exception:
            if node.get("language"):
                lang_bytes[node["language"]] = 1
        repos.append(
            {
                "name": node["name"],
                "description": clean_description(node.get("description")),
                "url": node["html_url"],
                "primary_language": node.get("language"),
                "stars": int(node.get("stargazers_count") or 0),
                "forks": int(node.get("forks_count") or 0),
                "updated_at": node.get("pushed_at") or node.get("updated_at") or "",
                "languages": lang_bytes,
            }
        )
    repos.sort(key=lambda r: r["name"].lower())

    today = now_ist.date()
    rolling_from = today - dt.timedelta(days=364)

    def get_contrib_fragment(d_from: str, d_to: str) -> tuple[dict[str, int], int]:
        url = (
            f"https://github.com/users/{urllib.parse.quote(GITHUB_USER)}"
            f"/contributions?from={d_from}&to={d_to}"
        )
        raw, _ = http_request(url, headers={"Accept": "text/html"})
        return parse_contributions_html(raw.decode("utf-8", errors="replace"))

    rolling_counts, rolling_total = get_contrib_fragment(
        rolling_from.isoformat(), today.isoformat()
    )
    rolling_days = [
        {"date": d, "count": rolling_counts[d]} for d in sorted(rolling_counts)
    ]

    created_year = int(u["created_at"][:4])
    all_day_counts: dict[str, int] = {}
    all_time_total = 0
    for yr in range(created_year, today.year + 1):
        d_from = f"{yr}-01-01"
        d_to = today.isoformat() if yr == today.year else f"{yr}-12-31"
        yr_counts, yr_total = get_contrib_fragment(d_from, d_to)
        all_time_total += yr_total
        for k, v in yr_counts.items():
            all_day_counts[k] = max(all_day_counts.get(k, 0), v)
    for k, v in rolling_counts.items():
        all_day_counts[k] = max(all_day_counts.get(k, 0), v)

    curr_streak, best_streak = compute_streaks(all_day_counts, today)

    # Featured repository commits via REST API (exact total via Link header)
    meta = next((r for r in repos if r["name"].lower() == FEATURED_REPO.lower()), None)
    exact_total_commits = 0
    try:
        _, count_hdrs = http_request(
            f"https://api.github.com/repos/{urllib.parse.quote(GITHUB_USER)}/{urllib.parse.quote(FEATURED_REPO)}/commits?per_page=1",
            headers={"Accept": "application/vnd.github+json"},
        )
        link_hdr = count_hdrs.get("link", "")
        lm = re.search(r'[?&]page=(\d+)>;\s*rel="last"', link_hdr)
        if lm:
            exact_total_commits = int(lm.group(1))
    except Exception:
        pass

    commit_dates: list[dt.date] = []
    latest_msg = ""
    latest_date = ""
    c_page = 1
    while c_page <= 5:
        try:
            c_raw, _ = http_request(
                f"https://api.github.com/repos/{urllib.parse.quote(GITHUB_USER)}/{urllib.parse.quote(FEATURED_REPO)}/commits?per_page=100&page={c_page}",
                headers={"Accept": "application/vnd.github+json"},
            )
            commits = json.loads(c_raw.decode("utf-8"))
        except Exception:
            break
        if not commits:
            break
        for c in commits:
            c_info = c.get("commit") or {}
            if not latest_msg:
                latest_msg = (c_info.get("message") or "").splitlines()[0].strip()
                latest_date = ((c_info.get("author") or {}).get("date") or "")
            dstr = (c_info.get("author") or {}).get("date") or ""
            if dstr:
                try:
                    ts = dt.datetime.fromisoformat(dstr.replace("Z", "+00:00"))
                    commit_dates.append(ts.astimezone(IST).date())
                except ValueError:
                    pass
        if len(commits) < 100:
            break
        c_page += 1

    featured_metrics = compute_commit_metrics(commit_dates, today)
    if exact_total_commits > featured_metrics["total_commits"]:
        featured_metrics["total_commits"] = exact_total_commits
    featured = {
        "name": FEATURED_REPO,
        "url": meta["url"] if meta else f"https://github.com/{GITHUB_USER}/{FEATURED_REPO}",
        "description": meta["description"] if meta else "",
        "primary_language": meta["primary_language"] if meta else None,
        "latest_commit": latest_msg or "No commits found yet",
        "latest_date": latest_date,
        **featured_metrics,
    }

    return {
        "source": "public-rest",
        "user": {
            "login": u["login"],
            "name": u.get("name") or u["login"],
            "location": (u.get("location") or "").strip() or FALLBACK_LOCATION,
            "email": USER_EMAIL or (u.get("email") or "").strip(),
            "avatar_url": u.get("avatar_url") or "",
            "created_at": u["created_at"],
        },
        "repos": repos,
        "rolling_days": rolling_days,
        "rolling_total": rolling_total,
        "all_time_total": max(all_time_total, sum(all_day_counts.values())),
        "current_streak": curr_streak,
        "best_streak": best_streak,
        "featured": featured,
    }


def fetch_profile_data(now_ist: dt.datetime) -> dict[str, Any]:
    if GITHUB_TOKEN:
        print(f"[info] Fetching live data for {GITHUB_USER} via GitHub GraphQL API...")
        return fetch_data_graphql(now_ist)
    print(
        f"[info] No GITHUB_TOKEN set; fetching live public data for {GITHUB_USER} via GitHub REST + contributions fragment..."
    )
    return fetch_data_public_rest(now_ist)


# ---------------------------------------------------------------------------
# SVG Builders
# ---------------------------------------------------------------------------


def svg_shell(width: int, height: int, defs: str, body: str, title: str) -> str:
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" '
        f'width="{width}" height="{height}" viewBox="0 0 {width} {height}" role="img" '
        f'aria-label="{esc(title)}">\n'
        f"  <title>{esc(title)}</title>\n"
        f"  <defs>\n{defs}\n  </defs>\n"
        f"{body}\n"
        f"</svg>\n"
    )


def render_header_svg(
    title: str, subtitle: str, badge_text: str, accent: str = TEAL
) -> str:
    w, h = 920, 62
    defs = f"""    <linearGradient id="hdrBg" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="{SURFACE}" />
      <stop offset="100%" stop-color="{SURFACE_ALT}" />
    </linearGradient>
    <linearGradient id="hdrShimmer" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0%" stop-color="{accent}" stop-opacity="0" />
      <stop offset="50%" stop-color="{accent}" stop-opacity="0.9" />
      <stop offset="100%" stop-color="{accent}" stop-opacity="0" />
    </linearGradient>
    <clipPath id="hdrClip">
      <rect x="0.5" y="0.5" width="{w - 1}" height="{h - 1}" rx="18" />
    </clipPath>"""

    pill_w = max(92, int(estimate_text_width(badge_text, 11.5, mono=True) + 28))
    pill_x = w - 24 - pill_w
    body = f"""  <g clip-path="url(#hdrClip)">
    <rect x="0" y="0" width="{w}" height="{h}" fill="url(#hdrBg)" />
    <rect x="22" y="20" width="5" height="22" rx="2.5" fill="{accent}">
      <animate attributeName="opacity" values="0.55;1;0.55" dur="{DUR_MED}" repeatCount="indefinite" />
    </rect>
    <circle cx="44" cy="31" r="4" fill="{GOLD}">
      <animate attributeName="r" values="3.2;4.6;3.2" dur="{DUR_FAST}" repeatCount="indefinite" />
      <animate attributeName="opacity" values="0.6;1;0.6" dur="{DUR_FAST}" repeatCount="indefinite" />
    </circle>
    <text x="58" y="29" fill="{TEXT}" font-family="{FONT_STACK}" font-size="18" font-weight="700" dominant-baseline="central">{esc(title)}</text>
    <text x="{58 + estimate_text_width(title, 18) + 18:.1f}" y="30" fill="{MUTED}" font-family="{FONT_STACK}" font-size="12" dominant-baseline="central">{esc(subtitle)}</text>
    <rect x="{pill_x}" y="17" width="{pill_w}" height="28" rx="14" fill="{BG}" stroke="{BORDER_BRIGHT}" stroke-width="1" />
    <text x="{pill_x + pill_w / 2:.1f}" y="31" fill="{accent}" font-family="{MONO_STACK}" font-size="11.5" font-weight="600" text-anchor="middle" dominant-baseline="central">{esc(badge_text)}</text>
    <rect x="-260" y="{h - 2.5}" width="260" height="2.5" fill="url(#hdrShimmer)">
      <animate attributeName="x" from="-260" to="{w}" dur="{DUR_MED}" repeatCount="indefinite" />
    </rect>
  </g>
  <rect x="0.75" y="0.75" width="{w - 1.5}" height="{h - 1.5}" rx="18" fill="none" stroke="{BORDER}" stroke-width="1.5" />"""
    return svg_shell(w, h, defs, body, f"{title} — {subtitle}")


def render_hero_desk(data: dict[str, Any], avatar_uri: str, now_ist: dt.datetime) -> str:
    w, h = 920, 380
    repos = data["repos"]
    # Exact IST clock hand angles
    sec = now_ist.second + now_ist.microsecond / 1_000_000.0
    minute = now_ist.minute + sec / 60.0
    hour = (now_ist.hour % 12) + minute / 60.0
    sec_angle = sec * 6.0
    min_angle = minute * 6.0
    hr_angle = hour * 30.0

    # Wall stripes
    stripes = []
    for sx in range(0, w, 46):
        stripes.append(
            f'    <rect x="{sx}" y="0" width="23" height="292" fill="{SURFACE}" opacity="0.52" />'
        )
    stripes_svg = "\n".join(stripes)

    # Wood floor planks
    planks = []
    plank_rows = [294, 315, 336, 358]
    for r_idx, py in enumerate(plank_rows):
        shade = "#121d22" if r_idx % 2 == 0 else "#162329"
        planks.append(
            f'    <rect x="0" y="{py}" width="{w}" height="22" fill="{shade}" />'
        )
        planks.append(
            f'    <line x1="0" y1="{py}" x2="{w}" y2="{py}" stroke="#0a1015" stroke-width="1.2" />'
        )
        offset = (r_idx % 2) * 58
        for px in range(offset, w, 116):
            planks.append(
                f'    <line x1="{px}" y1="{py}" x2="{px}" y2="{py + 22}" stroke="#0a1015" stroke-width="1" opacity="0.8" />'
            )
    planks_svg = "\n".join(planks)

    # Window twinkling stars (inside x=54..218, y=62..208)
    rng = random.Random(1029)
    win_stars = []
    for idx in range(14):
        sx = rng.randint(64, 208)
        sy = rng.randint(72, 178)
        sr = rng.choice([1.0, 1.3, 1.6])
        dur = DUR_FAST if idx % 3 == 0 else (DUR_MED if idx % 3 == 1 else DUR_SLOW)
        beg = f"{(idx % 6) * 0.4:.1f}s"
        color = GOLD if idx % 5 == 0 else TEAL_BRIGHT
        win_stars.append(
            f'      <circle cx="{sx}" cy="{sy}" r="{sr}" fill="{color}" opacity="0.4">'
            f'<animate attributeName="opacity" values="0.2;1;0.2" dur="{dur}" begin="{beg}" repeatCount="indefinite" />'
            f"</circle>"
        )
    win_stars_svg = "\n".join(win_stars)

    # Monitor scrolling repo list (seamless infinite loop)
    row_h = 16
    list_count = max(1, len(repos))
    loop_h = list_count * row_h
    repo_rows_svg_parts = []
    for dup in (0, 1):
        for i, repo in enumerate(repos):
            ry = 136 + i * row_h + dup * loop_h
            col = lang_color(repo["primary_language"], i)
            lang_short = truncate(repo["primary_language"] or "—", 10)
            rname = truncate(repo["name"], 17)
            repo_rows_svg_parts.append(
                f'        <circle cx="364" cy="{ry + 5}" r="2.6" fill="{col}" />'
                f'<text x="372" y="{ry + 8.5}" fill="{TEXT}" font-family="{MONO_STACK}" font-size="8.6">{esc(rname)}</text>'
                f'<text x="536" y="{ry + 8.5}" fill="{col}" font-family="{MONO_STACK}" font-size="7.4" text-anchor="end">{esc(lang_short)}</text>'
            )
    repo_rows_svg = "\n".join(repo_rows_svg_parts)

    # Clock ticks (center 760, 90, r=42 outer bezel, inner face r=36)
    cx_clk, cy_clk = 760, 90
    clock_ticks = []
    for i in range(12):
        ang = math.radians(i * 30 - 90)
        is_major = i % 3 == 0
        r_in = 28 if is_major else 31
        r_out = 34
        x1 = cx_clk + math.cos(ang) * r_in
        y1 = cy_clk + math.sin(ang) * r_in
        x2 = cx_clk + math.cos(ang) * r_out
        y2 = cy_clk + math.sin(ang) * r_out
        t_col = GOLD if is_major else MUTED
        t_w = "2.2" if is_major else "1.2"
        clock_ticks.append(
            f'    <line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" stroke="{t_col}" stroke-width="{t_w}" stroke-linecap="round" />'
        )
    clock_ticks_svg = "\n".join(clock_ticks)

    # Avatar portrait image (right wall under clock: frame x=714..806, y=168..264)
    if avatar_uri:
        portrait_inner = (
            f'    <image href="{avatar_uri}" '
            f'x="726" y="180" width="68" height="72" preserveAspectRatio="xMidYMid slice" '
            f'clip-path="url(#portraitClip)" />'
        )
    else:
        portrait_inner = (
            f'    <rect x="726" y="180" width="68" height="72" fill="{SURFACE_ALT}" />'
            f'    <text x="760" y="220" fill="{GOLD}" font-family="{FONT_STACK}" font-size="24" font-weight="700" text-anchor="middle">A</text>'
        )

    defs = f"""    <linearGradient id="wallBg" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="{BG}" />
      <stop offset="100%" stop-color="#0d171d" />
    </linearGradient>
    <linearGradient id="skyGrad" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#071017" />
      <stop offset="55%" stop-color="#0e222a" />
      <stop offset="100%" stop-color="#173842" />
    </linearGradient>
    <linearGradient id="lampCone" x1="0.4" y1="0" x2="0.55" y2="1">
      <stop offset="0%" stop-color="{GOLD}" stop-opacity="0.42" />
      <stop offset="55%" stop-color="{GOLD}" stop-opacity="0.14" />
      <stop offset="100%" stop-color="{GOLD}" stop-opacity="0" />
    </linearGradient>
    <linearGradient id="screenBg" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#081317" />
      <stop offset="100%" stop-color="#0d1f24" />
    </linearGradient>
    <linearGradient id="deskTop" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0%" stop-color="#1d3138" />
      <stop offset="50%" stop-color="#243c44" />
      <stop offset="100%" stop-color="#1a2c33" />
    </linearGradient>
    <radialGradient id="screenGlow" cx="50%" cy="50%" r="55%">
      <stop offset="0%" stop-color="{TEAL}" stop-opacity="0.18" />
      <stop offset="100%" stop-color="{TEAL}" stop-opacity="0" />
    </radialGradient>
    <clipPath id="heroClip">
      <rect x="0.5" y="0.5" width="{w - 1}" height="{h - 1}" rx="18" />
    </clipPath>
    <clipPath id="winClip">
      <rect x="54" y="62" width="164" height="146" rx="4" />
    </clipPath>
    <clipPath id="screenClip">
      <rect x="354" y="132" width="188" height="68" />
    </clipPath>
    <clipPath id="portraitClip">
      <rect x="726" y="180" width="68" height="72" rx="3" />
    </clipPath>"""

    body = f"""  <g clip-path="url(#heroClip)">
    <!-- Wall & Floor -->
    <rect x="0" y="0" width="{w}" height="292" fill="url(#wallBg)" />
{stripes_svg}
    <rect x="0" y="286" width="{w}" height="8" fill="#172830" />
    <line x1="0" y1="286" x2="{w}" y2="286" stroke="{BORDER_BRIGHT}" stroke-width="1" />
{planks_svg}

    <!-- Subtle ambient monitor wall glow -->
    <ellipse cx="448" cy="170" rx="190" ry="110" fill="url(#screenGlow)">
      <animate attributeName="opacity" values="0.7;1;0.7" dur="{DUR_MED}" repeatCount="indefinite" />
    </ellipse>

    <!-- Left Window with clipped drifting clouds & twinkling sky -->
    <rect x="44" y="52" width="184" height="166" rx="6" fill="#1a2c34" stroke="{BORDER_BRIGHT}" stroke-width="2" />
    <g clip-path="url(#winClip)">
      <rect x="54" y="62" width="164" height="146" fill="url(#skyGrad)" />
      <!-- Subtle glowing crescent moon -->
      <circle cx="184" cy="92" r="14" fill="{GOLD}" opacity="0.92" />
      <circle cx="190" cy="87" r="12" fill="#0b1a21" />
      <circle cx="184" cy="92" r="24" fill="{GOLD}" opacity="0.12">
        <animate attributeName="opacity" values="0.08;0.18;0.08" dur="{DUR_MED}" repeatCount="indefinite" />
      </circle>
{win_stars_svg}
      <!-- Drifting cloud layer 1 (pixel-art stepped clouds) -->
      <g>
        <animateTransform attributeName="transform" type="translate" from="-180 0" to="180 0" dur="{DUR_SLOW}" repeatCount="indefinite" />
        <g fill="#264b56" opacity="0.82">
          <rect x="66" y="132" width="48" height="12" rx="2" />
          <rect x="76" y="122" width="26" height="12" rx="2" />
          <rect x="84" y="116" width="12" height="8" rx="1" />
        </g>
        <g fill="#1d3c46" opacity="0.85">
          <rect x="148" y="158" width="54" height="12" rx="2" />
          <rect x="160" y="148" width="30" height="12" rx="2" />
        </g>
        <g fill="#264b56" opacity="0.72">
          <rect x="246" y="126" width="44" height="10" rx="2" />
          <rect x="256" y="118" width="24" height="10" rx="2" />
        </g>
      </g>
      <!-- Drifting cloud layer 2 (seamless wrap offset) -->
      <g>
        <animateTransform attributeName="transform" type="translate" from="-180 0" to="180 0" dur="{DUR_SLOW}" begin="-4.8s" repeatCount="indefinite" />
        <g fill="#2c5966" opacity="0.76">
          <rect x="92" y="168" width="60" height="12" rx="2" />
          <rect x="106" y="158" width="34" height="12" rx="2" />
        </g>
        <g fill="#20444f" opacity="0.7">
          <rect x="186" y="138" width="42" height="10" rx="2" />
          <rect x="196" y="130" width="20" height="10" rx="2" />
        </g>
      </g>
      <!-- Distant dark silhouette skyline inside window -->
      <path d="M54 208 L54 190 L72 190 L72 182 L88 182 L88 194 L106 194 L106 176 L124 176 L124 192 L144 192 L144 184 L164 184 L164 196 L186 196 L186 180 L204 180 L204 190 L218 190 L218 208 Z" fill="#09151a" opacity="0.92" />
    </g>
    <!-- Window mullions & sill -->
    <rect x="134" y="62" width="4" height="146" fill="#1a2c34" />
    <rect x="54" y="133" width="164" height="4" fill="#1a2c34" />
    <rect x="36" y="216" width="200" height="10" rx="3" fill="#223842" stroke="{BORDER_BRIGHT}" stroke-width="1" />

    <!-- Wall Nameplate: ADITHYARAJ -->
    <g>
      <rect x="338" y="42" width="220" height="38" rx="7" fill="{SURFACE_ALT}" stroke="{BORDER_BRIGHT}" stroke-width="1.5" />
      <line x1="354" y1="44" x2="542" y2="44" stroke="{GOLD}" stroke-width="1.5" opacity="0.85" />
      <circle cx="348" cy="61" r="2.2" fill="{GOLD}" opacity="0.7" />
      <circle cx="548" cy="61" r="2.2" fill="{GOLD}" opacity="0.7" />
      <text x="448" y="63" fill="{TEXT}" font-family="{MONO_STACK}" font-size="16" font-weight="700" letter-spacing="3.5" text-anchor="middle" dominant-baseline="central">ADITHYARAJ</text>
    </g>

    <!-- Right Wall: Analog Wall Clock (exact IST UTC+5:30) -->
    <g>
      <circle cx="{cx_clk}" cy="{cy_clk}" r="45" fill="#132229" stroke="{BORDER_BRIGHT}" stroke-width="2" />
      <circle cx="{cx_clk}" cy="{cy_clk}" r="41" fill="none" stroke="{GOLD}" stroke-width="1" opacity="0.45" />
      <circle cx="{cx_clk}" cy="{cy_clk}" r="36" fill="{BG}" stroke="{BORDER}" stroke-width="1" />
{clock_ticks_svg}
      <text x="{cx_clk}" y="{cy_clk + 20}" fill="{DIM}" font-family="{MONO_STACK}" font-size="7.5" letter-spacing="1" text-anchor="middle">IST</text>
      <!-- Hour hand -->
      <line x1="{cx_clk}" y1="{cy_clk}" x2="{cx_clk}" y2="{cy_clk - 18}" stroke="{TEXT}" stroke-width="2.8" stroke-linecap="round" transform="rotate({hr_angle:.2f} {cx_clk} {cy_clk})">
        <animateTransform attributeName="transform" type="rotate" from="{hr_angle:.2f} {cx_clk} {cy_clk}" to="{hr_angle + 360:.2f} {cx_clk} {cy_clk}" dur="43200s" repeatCount="indefinite" />
      </line>
      <!-- Minute hand -->
      <line x1="{cx_clk}" y1="{cy_clk}" x2="{cx_clk}" y2="{cy_clk - 26}" stroke="{TEAL_BRIGHT}" stroke-width="2" stroke-linecap="round" transform="rotate({min_angle:.2f} {cx_clk} {cy_clk})">
        <animateTransform attributeName="transform" type="rotate" from="{min_angle:.2f} {cx_clk} {cy_clk}" to="{min_angle + 360:.2f} {cx_clk} {cy_clk}" dur="3600s" repeatCount="indefinite" />
      </line>
      <!-- Second hand -->
      <line x1="{cx_clk}" y1="{cy_clk + 6}" x2="{cx_clk}" y2="{cy_clk - 30}" stroke="{GOLD}" stroke-width="1.2" stroke-linecap="round" transform="rotate({sec_angle:.2f} {cx_clk} {cy_clk})">
        <animateTransform attributeName="transform" type="rotate" from="{sec_angle:.2f} {cx_clk} {cy_clk}" to="{sec_angle + 360:.2f} {cx_clk} {cy_clk}" dur="60s" repeatCount="indefinite" />
      </line>
      <circle cx="{cx_clk}" cy="{cy_clk}" r="3" fill="{GOLD}" />
    </g>

    <!-- Right Wall: Hanging Framed Portrait (Base64 avatar, clear under clock) -->
    <g>
      <circle cx="760" cy="152" r="2.5" fill="{GOLD}" />
      <line x1="760" y1="152" x2="730" y2="168" stroke="{MUTED}" stroke-width="1.2" opacity="0.8" />
      <line x1="760" y1="152" x2="790" y2="168" stroke="{MUTED}" stroke-width="1.2" opacity="0.8" />
      <rect x="716" y="170" width="90" height="96" rx="4" fill="#060b0f" opacity="0.55" />
      <rect x="714" y="168" width="92" height="96" rx="4" fill="#1e2d33" stroke="{GOLD}" stroke-width="2" />
      <rect x="722" y="176" width="76" height="80" rx="2" fill="{SURFACE}" stroke="{BORDER_BRIGHT}" stroke-width="1" />
{portrait_inner}
    </g>

    <!-- Desk Shadow -->
    <ellipse cx="446" cy="322" rx="196" ry="11" fill="#060b0f" opacity="0.55" />

    <!-- Desk Structure -->
    <rect x="270" y="242" width="14" height="78" fill="#142329" />
    <rect x="608" y="242" width="14" height="78" fill="#142329" />
    <rect x="284" y="242" width="324" height="50" fill="#0f1c22" opacity="0.92" />
    <rect x="256" y="226" width="380" height="16" rx="3" fill="url(#deskTop)" stroke="{BORDER_BRIGHT}" stroke-width="1" />
    <line x1="258" y1="227.5" x2="634" y2="227.5" stroke="{TEAL}" stroke-width="1" opacity="0.4" />

    <!-- Desk Lamp with warm animated cone -->
    <g>
      <polygon points="296,158 334,158 378,226 254,226" fill="url(#lampCone)">
        <animate attributeName="opacity" values="0.72;1;0.78;0.96;0.72" dur="{DUR_MED}" repeatCount="indefinite" />
      </polygon>
      <rect x="278" y="219" width="28" height="7" rx="3" fill="#233b44" stroke="{BORDER_BRIGHT}" stroke-width="1" />
      <line x1="290" y1="219" x2="278" y2="180" stroke="#365560" stroke-width="4" stroke-linecap="round" />
      <line x1="278" y1="180" x2="306" y2="152" stroke="#365560" stroke-width="4" stroke-linecap="round" />
      <circle cx="278" cy="180" r="3.5" fill="{GOLD}" />
      <path d="M294 158 L302 142 L328 142 L336 158 Z" fill="#1b3038" stroke="{GOLD}" stroke-width="1.2" />
      <ellipse cx="315" cy="158" rx="14" ry="3.5" fill="{GOLD}">
        <animate attributeName="opacity" values="0.82;1;0.82" dur="{DUR_FAST}" repeatCount="indefinite" />
      </ellipse>
    </g>

    <!-- Computer Monitor scrolling ALL repositories -->
    <g>
      <rect x="434" y="212" width="28" height="10" fill="#182a31" />
      <rect x="414" y="220" width="68" height="6" rx="2" fill="#233a43" stroke="{BORDER_BRIGHT}" stroke-width="1" />
      <rect x="344" y="106" width="208" height="106" rx="8" fill="#17272e" stroke="{BORDER_BRIGHT}" stroke-width="2" />
      <rect x="352" y="114" width="192" height="90" rx="4" fill="url(#screenBg)" />
      <!-- Screen header bar -->
      <rect x="352" y="114" width="192" height="17" rx="3" fill="#11252b" />
      <circle cx="362" cy="122.5" r="2.5" fill="{GOLD}" />
      <circle cx="370" cy="122.5" r="2.5" fill="{TEAL}">
        <animate attributeName="opacity" values="0.35;1;0.35" dur="{DUR_FAST}" repeatCount="indefinite" />
      </circle>
      <text x="380" y="125" fill="{TEAL_BRIGHT}" font-family="{MONO_STACK}" font-size="8" font-weight="600">REPOS // {len(repos)} TOTAL</text>
      <text x="536" y="125" fill="{MUTED}" font-family="{MONO_STACK}" font-size="7.2" text-anchor="end">A → Z</text>
      <!-- Scrolling list clipped cleanly inside monitor -->
      <g clip-path="url(#screenClip)">
        <g>
          <animateTransform attributeName="transform" type="translate" from="0 0" to="0 -{loop_h}" dur="{DUR_SLOW}" repeatCount="indefinite" />
{repo_rows_svg}
        </g>
      </g>
      <rect x="444" y="206.5" width="8" height="2" rx="1" fill="{TEAL}">
        <animate attributeName="opacity" values="0.4;1;0.4" dur="{DUR_FAST}" repeatCount="indefinite" />
      </rect>
    </g>

    <!-- Coffee Mug with rising animated steam -->
    <g>
      <path d="M585 211 C592 211 592 221 585 221" fill="none" stroke="{TEAL}" stroke-width="2" />
      <rect x="565" y="207" width="20" height="19" rx="3" fill="#1d323a" stroke="{TEAL}" stroke-width="1.2" />
      <rect x="569" y="213" width="12" height="3" rx="1" fill="{GOLD}" opacity="0.85" />
      <!-- Steam wisps -->
      <path d="M571 204 C568 196 574 192 571 184" fill="none" stroke="{TEAL_BRIGHT}" stroke-width="1.4" stroke-linecap="round">
        <animateTransform attributeName="transform" type="translate" values="0 2;0 -8" dur="{DUR_MED}" begin="0s" repeatCount="indefinite" />
        <animate attributeName="opacity" values="0;0.7;0" dur="{DUR_MED}" begin="0s" repeatCount="indefinite" />
      </path>
      <path d="M576 204 C579 195 573 191 576 182" fill="none" stroke="{TEAL_BRIGHT}" stroke-width="1.3" stroke-linecap="round">
        <animateTransform attributeName="transform" type="translate" values="0 2;0 -10" dur="{DUR_MED}" begin="1.6s" repeatCount="indefinite" />
        <animate attributeName="opacity" values="0;0.65;0" dur="{DUR_MED}" begin="1.6s" repeatCount="indefinite" />
      </path>
      <path d="M581 204 C578 196 584 192 581 185" fill="none" stroke="{GOLD}" stroke-width="1.1" stroke-linecap="round">
        <animateTransform attributeName="transform" type="translate" values="0 2;0 -8" dur="{DUR_MED}" begin="3.2s" repeatCount="indefinite" />
        <animate attributeName="opacity" values="0;0.55;0" dur="{DUR_MED}" begin="3.2s" repeatCount="indefinite" />
      </path>
    </g>

    <!-- Gently Swaying Potted Plant (left of desk, clear under window) -->
    <g>
      <ellipse cx="184" cy="326" rx="22" ry="5" fill="#060b0f" opacity="0.55" />
      <g>
        <animateTransform attributeName="transform" type="rotate" values="-3 184 290;3 184 290;-3 184 290" dur="{DUR_MED}" repeatCount="indefinite" />
        <path d="M184 290 C172 268 158 260 156 244 C172 248 182 264 184 290 Z" fill="{TEAL_DIM}" />
        <path d="M184 290 C196 266 210 258 214 242 C196 246 186 262 184 290 Z" fill="{TEAL}" opacity="0.82" />
        <path d="M184 290 C176 262 178 242 184 228 C192 242 192 264 184 290 Z" fill="#2aa396" />
        <path d="M184 288 C168 278 158 276 150 268 C164 264 176 274 184 288 Z" fill="#23887f" />
        <path d="M184 288 C200 278 210 276 218 268 C204 264 192 274 184 288 Z" fill="#2ea89c" />
      </g>
      <polygon points="166,290 202,290 196,325 172,325" fill="#22363e" stroke="{BORDER_BRIGHT}" stroke-width="1" />
      <rect x="163" y="286" width="42" height="7" rx="2" fill="#2c4550" stroke="{GOLD}" stroke-width="0.9" opacity="0.9" />
    </g>

    <!-- Sleek Low-Back Chair tucked cleanly in front of desk (does not block monitor) -->
    <g>
      <ellipse cx="448" cy="340" rx="38" ry="6" fill="#060b0f" opacity="0.5" />
      <line x1="448" y1="306" x2="448" y2="336" stroke="#243c44" stroke-width="5" />
      <path d="M418 338 L448 330 L478 338" fill="none" stroke="#2b4650" stroke-width="4" stroke-linecap="round" />
      <circle cx="418" cy="340" r="3.5" fill="#3a5964" />
      <circle cx="448" cy="339" r="3.5" fill="#3a5964" />
      <circle cx="478" cy="340" r="3.5" fill="#3a5964" />
      <rect x="412" y="294" width="72" height="12" rx="5" fill="#1b3038" stroke="{BORDER_BRIGHT}" stroke-width="1.2" />
      <rect x="418" y="254" width="60" height="40" rx="9" fill="#14252c" stroke="{TEAL_DIM}" stroke-width="1.4" />
      <line x1="428" y1="268" x2="468" y2="268" stroke="{TEAL}" stroke-width="1" opacity="0.35" />
    </g>

    <!-- Right Floor: Sleeping Orange Cat actively snoring -->
    <g>
      <!-- Cozy round rug underneath -->
      <ellipse cx="762" cy="344" rx="74" ry="16" fill="#15262d" stroke="{BORDER_BRIGHT}" stroke-width="1.2" />
      <ellipse cx="762" cy="344" rx="56" ry="11" fill="none" stroke="{GOLD}" stroke-width="0.9" stroke-dasharray="4 5" opacity="0.45" />
      <!-- Floor shadow -->
      <ellipse cx="760" cy="343" rx="46" ry="8" fill="#060b0f" opacity="0.55" />
      <!-- Gently swaying tail -->
      <g>
        <animateTransform attributeName="transform" type="rotate" values="-5 796 334;7 796 334;-5 796 334" dur="{DUR_MED}" repeatCount="indefinite" />
        <path d="M792 336 C814 334 824 320 812 312 C806 308 800 314 804 320" fill="none" stroke="#e08a3c" stroke-width="7.5" stroke-linecap="round" />
        <path d="M812 312 C809 310 805 312 804 316" fill="none" stroke="#b56021" stroke-width="2.5" stroke-linecap="round" />
      </g>
      <!-- Breathing curled orange tabby body (anchored cleanly at base y=346) -->
      <g transform="translate(766 346)">
        <g>
          <animateTransform attributeName="transform" type="scale" values="1 1;1.035 1.09;1 1" dur="{DUR_MED}" repeatCount="indefinite" />
          <ellipse cx="0" cy="-14" rx="34" ry="16" fill="#e08a3c" stroke="#9e5018" stroke-width="1" />
          <!-- Tabby stripes -->
          <path d="M-12 -28 C-9 -23 -9 -17 -12 -12" fill="none" stroke="#b56021" stroke-width="3" stroke-linecap="round" />
          <path d="M2 -29 C5 -23 5 -16 2 -10" fill="none" stroke="#b56021" stroke-width="3" stroke-linecap="round" />
          <path d="M16 -26 C18 -21 18 -16 15 -11" fill="none" stroke="#b56021" stroke-width="2.8" stroke-linecap="round" />
          <ellipse cx="-4" cy="-6" rx="18" ry="6" fill="#f3c48f" opacity="0.65" />
        </g>
      </g>
      <!-- Cat head resting on paws -->
      <g>
        <!-- Ears -->
        <polygon points="722,324 726,308 737,319" fill="#e08a3c" stroke="#9e5018" stroke-width="0.8" />
        <polygon points="725,321 727,313 733,319" fill="#f0a888" />
        <polygon points="742,320 752,307 755,324" fill="#e08a3c" stroke="#9e5018" stroke-width="0.8">
          <animateTransform attributeName="transform" type="rotate" values="0 748 320;6 748 320;0 748 320;0 748 320" keyTimes="0;0.05;0.1;1" dur="{DUR_SLOW}" repeatCount="indefinite" />
        </polygon>
        <ellipse cx="739" cy="331" rx="18" ry="13" fill="#e89445" stroke="#9e5018" stroke-width="0.9" />
        <!-- Paws -->
        <ellipse cx="724" cy="341" rx="7" ry="4" fill="#f3c48f" />
        <ellipse cx="742" cy="342" rx="7" ry="4" fill="#f3c48f" />
        <!-- Closed sleepy eye & cute pink nose -->
        <path d="M730 331 Q734 334.5 738 331" fill="none" stroke="#3b1d08" stroke-width="1.6" stroke-linecap="round" />
        <path d="M743 331 Q746 334 749 331" fill="none" stroke="#3b1d08" stroke-width="1.4" stroke-linecap="round" />
        <circle cx="741" cy="336" r="1.8" fill="#d97268" />
      </g>
      <!-- Staggered floating snoring Z's (4.8s cycle, 1.6s stagger) -->
      <text x="720" y="309" fill="{GOLD}" font-family="{MONO_STACK}" font-size="11" font-weight="700" opacity="0">z
        <animateTransform attributeName="transform" type="translate" values="0 0;-8 -24" dur="{DUR_MED}" begin="0s" repeatCount="indefinite" />
        <animate attributeName="opacity" values="0;0.95;0" dur="{DUR_MED}" begin="0s" repeatCount="indefinite" />
      </text>
      <text x="728" y="304" fill="{TEAL_BRIGHT}" font-family="{MONO_STACK}" font-size="14" font-weight="700" opacity="0">Z
        <animateTransform attributeName="transform" type="translate" values="0 0;-12 -30" dur="{DUR_MED}" begin="1.6s" repeatCount="indefinite" />
        <animate attributeName="opacity" values="0;0.9;0" dur="{DUR_MED}" begin="1.6s" repeatCount="indefinite" />
      </text>
      <text x="716" y="306" fill="{GOLD}" font-family="{MONO_STACK}" font-size="10" font-weight="700" opacity="0">z
        <animateTransform attributeName="transform" type="translate" values="0 0;-6 -20" dur="{DUR_MED}" begin="3.2s" repeatCount="indefinite" />
        <animate attributeName="opacity" values="0;0.85;0" dur="{DUR_MED}" begin="3.2s" repeatCount="indefinite" />
      </text>
    </g>

    <!-- Corner ambient status badge (minimal, no watermark) -->
    <g>
      <rect x="20" y="16" width="128" height="22" rx="11" fill="{SURFACE}" opacity="0.88" stroke="{BORDER}" stroke-width="1" />
      <circle cx="33" cy="27" r="3" fill="{TEAL}">
        <animate attributeName="opacity" values="0.35;1;0.35" dur="{DUR_FAST}" repeatCount="indefinite" />
      </circle>
      <text x="42" y="27.5" fill="{MUTED}" font-family="{MONO_STACK}" font-size="9.5" dominant-baseline="central">LIVE · {now_ist.strftime("%H:%M IST")}</text>
    </g>
  </g>
  <rect x="0.75" y="0.75" width="{w - 1.5}" height="{h - 1.5}" rx="18" fill="none" stroke="{BORDER}" stroke-width="1.5" />"""
    return svg_shell(w, h, defs, body, "Adithyaraj Animated Pixel Desk")


def render_profile_card(data: dict[str, Any], avatar_uri: str) -> str:
    w, h = 920, 210
    user = data["user"]
    repo_count = len(data["repos"])
    location = user["location"] or FALLBACK_LOCATION
    email = user["email"] or USER_EMAIL
    repos_label = f"{repo_count} repositories"

    # Dynamic non-overlapping metadata row layout
    meta_items = [
        ("pin", location, MUTED),
        ("mail", email, TEAL),
        ("repo", repos_label, GOLD),
    ]
    cur_x = 38.0
    meta_y = 166.0
    meta_svg_parts = []
    icon_size = 14.0
    for idx, (kind, label, color) in enumerate(meta_items):
        if idx > 0:
            meta_svg_parts.append(
                f'    <circle cx="{cur_x + 12:.1f}" cy="{meta_y - 4:.1f}" r="2" fill="{DIM}" />'
            )
            cur_x += 26.0
        # Inline tiny geometric vector icons (no emoji variance!)
        if kind == "pin":
            meta_svg_parts.append(
                f'    <path d="M{cur_x + 6:.1f} {meta_y - 11:.1f} C{cur_x + 2.5:.1f} {meta_y - 11:.1f} {cur_x:.1f} {meta_y - 8.5:.1f} {cur_x:.1f} {meta_y - 5.5:.1f} C{cur_x:.1f} {meta_y - 1.5:.1f} {cur_x + 6:.1f} {meta_y + 2:.1f} {cur_x + 6:.1f} {meta_y + 2:.1f} C{cur_x + 6:.1f} {meta_y + 2:.1f} {cur_x + 12:.1f} {meta_y - 1.5:.1f} {cur_x + 12:.1f} {meta_y - 5.5:.1f} C{cur_x + 12:.1f} {meta_y - 8.5:.1f} {cur_x + 9.5:.1f} {meta_y - 11:.1f} {cur_x + 6:.1f} {meta_y - 11:.1f} Z" fill="none" stroke="{TEAL}" stroke-width="1.3" />'
                f'<circle cx="{cur_x + 6:.1f}" cy="{meta_y - 6:.1f}" r="1.8" fill="{TEAL}" />'
            )
        elif kind == "mail":
            meta_svg_parts.append(
                f'    <rect x="{cur_x:.1f}" y="{meta_y - 10:.1f}" width="13" height="9.5" rx="1.5" fill="none" stroke="{TEAL}" stroke-width="1.3" />'
                f'<path d="M{cur_x + 0.8:.1f} {meta_y - 9.2:.1f} L{cur_x + 6.5:.1f} {meta_y - 4.5:.1f} L{cur_x + 12.2:.1f} {meta_y - 9.2:.1f}" fill="none" stroke="{TEAL}" stroke-width="1.3" />'
            )
        else:
            meta_svg_parts.append(
                f'    <rect x="{cur_x + 1:.1f}" y="{meta_y - 10:.1f}" width="11" height="11" rx="2" fill="none" stroke="{GOLD}" stroke-width="1.3" />'
                f'<line x1="{cur_x + 3.8:.1f}" y1="{meta_y - 6:.1f}" x2="{cur_x + 9.2:.1f}" y2="{meta_y - 6:.1f}" stroke="{GOLD}" stroke-width="1.2" />'
                f'<line x1="{cur_x + 3.8:.1f}" y1="{meta_y - 2.5:.1f}" x2="{cur_x + 7.5:.1f}" y2="{meta_y - 2.5:.1f}" stroke="{GOLD}" stroke-width="1.2" />'
            )
        text_x = cur_x + icon_size + 5.0
        font_sz = 12.5
        meta_svg_parts.append(
            f'    <text x="{text_x:.1f}" y="{meta_y:.1f}" fill="{color}" font-family="{FONT_STACK}" font-size="{font_sz}" font-weight="500">{esc(label)}</text>'
        )
        cur_x = text_x + estimate_text_width(label, font_sz)
    meta_row_svg = "\n".join(meta_svg_parts)

    # Circular avatar right side (cx=798, cy=105, r=60)
    cx_av, cy_av = 798, 105
    if avatar_uri:
        av_svg = (
            f'    <image href="{avatar_uri}" '
            f'x="{cx_av - 58}" y="{cy_av - 58}" width="116" height="116" '
            f'preserveAspectRatio="xMidYMid slice" clip-path="url(#avClip)" />'
        )
    else:
        av_svg = (
            f'    <circle cx="{cx_av}" cy="{cy_av}" r="58" fill="{SURFACE_ALT}" />'
            f'    <text x="{cx_av}" y="{cy_av + 12}" fill="{GOLD}" font-family="{FONT_STACK}" font-size="42" font-weight="700" text-anchor="middle">A</text>'
        )

    defs = f"""    <linearGradient id="profBg" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="{SURFACE}" />
      <stop offset="65%" stop-color="{SURFACE_ALT}" />
      <stop offset="100%" stop-color="#102127" />
    </linearGradient>
    <linearGradient id="sheenGrad" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0%" stop-color="{TEAL_BRIGHT}" stop-opacity="0" />
      <stop offset="50%" stop-color="{TEAL_BRIGHT}" stop-opacity="0.09" />
      <stop offset="100%" stop-color="{TEAL_BRIGHT}" stop-opacity="0" />
    </linearGradient>
    <radialGradient id="goldAura" cx="50%" cy="50%" r="50%">
      <stop offset="60%" stop-color="{GOLD}" stop-opacity="0.24" />
      <stop offset="100%" stop-color="{GOLD}" stop-opacity="0" />
    </radialGradient>
    <clipPath id="profClip">
      <rect x="0.5" y="0.5" width="{w - 1}" height="{h - 1}" rx="18" />
    </clipPath>
    <clipPath id="avClip">
      <circle cx="{cx_av}" cy="{cy_av}" r="58" />
    </clipPath>"""

    body = f"""  <g clip-path="url(#profClip)">
    <rect x="0" y="0" width="{w}" height="{h}" fill="url(#profBg)" />
    <!-- Subtle decorative grid accent right edge -->
    <circle cx="805" cy="105" r="92" fill="url(#goldAura)">
      <animate attributeName="opacity" values="0.5;1;0.5" dur="{DUR_MED}" repeatCount="indefinite" />
    </circle>

    <!-- Diagonal animated light sheen -->
    <g transform="rotate(-18 460 105)">
      <rect x="-260" y="-120" width="190" height="460" fill="url(#sheenGrad)">
        <animate attributeName="x" from="-260" to="{w + 180}" dur="{DUR_SLOW}" repeatCount="indefinite" />
      </rect>
    </g>

    <!-- Left Content -->
    <rect x="38" y="34" width="22" height="3" rx="1.5" fill="{GOLD}" />
    <text x="68" y="36" fill="{GOLD}" font-family="{MONO_STACK}" font-size="11.5" font-weight="700" letter-spacing="2.6" dominant-baseline="central">THE LEAD</text>

    <text x="38" y="80" fill="{TEXT}" font-family="{FONT_STACK}" font-size="38" font-weight="800" letter-spacing="-0.5">{esc(user["name"])}</text>

    <text x="38" y="112" fill="{TEXT}" opacity="0.92" font-family="{FONT_STACK}" font-size="14.5">Building intelligent apps across AI, Machine Learning &amp; Full-Stack Development.</text>
    <text x="38" y="135" fill="{MUTED}" font-family="{FONT_STACK}" font-size="13.5">Core Stack: <tspan fill="{TEAL_BRIGHT}" font-weight="600">JavaScript, TypeScript, CSS, Java, Python &amp; React</tspan></text>

    <!-- Dynamically spaced metadata row -->
{meta_row_svg}

    <!-- Pulsing gold ring + Base64 circular photo -->
    <circle cx="{cx_av}" cy="{cy_av}" r="66" fill="none" stroke="{GOLD}" stroke-width="2" opacity="0.3">
      <animate attributeName="r" values="62;70;62" dur="{DUR_MED}" repeatCount="indefinite" />
      <animate attributeName="opacity" values="0.65;0.1;0.65" dur="{DUR_MED}" repeatCount="indefinite" />
    </circle>
    <circle cx="{cx_av}" cy="{cy_av}" r="62" fill="none" stroke="{GOLD}" stroke-width="2.6" />
{av_svg}
  </g>
  <rect x="0.75" y="0.75" width="{w - 1.5}" height="{h - 1.5}" rx="18" fill="none" stroke="{BORDER}" stroke-width="1.5" />"""
    return svg_shell(w, h, defs, body, f"Profile Card — {user['name']}")


def render_leetcode_card(data: dict[str, Any]) -> str:
    w, h = 920, 236
    feat = data["featured"]
    lang = feat.get("primary_language") or "Java"
    lcol = lang_color(lang)
    desc = feat.get("description") or "Daily Data Structures & Algorithms practice repository."
    desc_lines = wrap_text(desc, 62, max_lines=2)
    latest_commit = truncate(feat.get("latest_commit") or "No commits yet", 52)
    latest_date = fmt_date_short(feat.get("latest_date"))

    # Four stat tiles on left side
    tiles = [
        ("TOTAL COMMITS", fmt_int(feat["total_commits"]), TEAL_BRIGHT),
        ("CURRENT STREAK", f"{feat['current_streak']}d", GOLD),
        ("BEST STREAK", f"{feat['best_streak']}d", TEAL),
        ("ACTIVE (90D)", f"{feat['active_days_90']} / 90", TEXT),
    ]
    tile_parts = []
    for i, (lbl, val, col) in enumerate(tiles):
        tx = 32 + i * 130
        ty = 152
        tw, th = 120, 62
        tile_parts.append(
            f'    <rect x="{tx}" y="{ty}" width="{tw}" height="{th}" rx="10" fill="{SURFACE_ALT}" stroke="{BORDER}" stroke-width="1" />'
            f'    <text x="{tx + 12}" y="{ty + 21}" fill="{MUTED}" font-family="{MONO_STACK}" font-size="8.6" font-weight="600" letter-spacing="0.8">{esc(lbl)}</text>'
            f'    <text x="{tx + 12}" y="{ty + 46}" fill="{col}" font-family="{FONT_STACK}" font-size="18.5" font-weight="700">{esc(val)}</text>'
        )
    tiles_svg = "\n".join(tile_parts)

    # Description tspans
    desc_svg_parts = []
    for i, line in enumerate(desc_lines):
        desc_svg_parts.append(
            f'    <text x="32" y="{94 + i * 18}" fill="{MUTED}" font-family="{FONT_STACK}" font-size="12.8">{esc(line)}</text>'
        )
    desc_svg = "\n".join(desc_svg_parts)

    # Right side: 12-week animated commit consistency bar chart
    weeks = feat["weeks_12"]
    max_w = max((wk["count"] for wk in weeks), default=1)
    max_w = max(1, max_w)
    chart_x, chart_y, chart_w, chart_h = 568, 22, 320, 192
    bar_area_top = 66
    bar_area_bottom = 186
    bar_max_h = bar_area_bottom - bar_area_top
    bar_w = 17
    bar_gap = 6.5
    bars_start_x = chart_x + 22

    # Gridlines
    grid_svg = []
    for frac in (0.0, 0.5, 1.0):
        gy = bar_area_bottom - frac * bar_max_h
        grid_svg.append(
            f'    <line x1="{bars_start_x - 6}" y1="{gy:.1f}" x2="{chart_x + chart_w - 16}" y2="{gy:.1f}" stroke="{BORDER}" stroke-width="1" stroke-dasharray="3 4" />'
        )
    grid_lines_svg = "\n".join(grid_svg)

    bar_parts = []
    for i, wk in enumerate(weeks):
        bx = bars_start_x + i * (bar_w + bar_gap)
        cnt = wk["count"]
        target_h = 4.0 if cnt == 0 else max(8.0, (cnt / max_w) * bar_max_h)
        target_y = bar_area_bottom - target_h
        bar_col = GOLD if cnt == max_w and cnt > 0 else (TEAL if cnt > 0 else BORDER)
        # Synchronized 9.6s wave: rises smoothly from bottom baseline, holds clearly, gently resets
        delay = f"{i * 0.12:.2f}s"
        bar_parts.append(
            f'    <rect x="{bx:.1f}" y="{target_y:.1f}" width="{bar_w}" height="{target_h:.1f}" rx="4" fill="{bar_col}" opacity="{0.95 if cnt > 0 else 0.45}">'
            f'<animate attributeName="height" values="0;{target_h:.1f};{target_h:.1f};0" keyTimes="0;0.14;0.88;1" dur="{DUR_SLOW}" begin="{delay}" repeatCount="indefinite" />'
            f'<animate attributeName="y" values="{bar_area_bottom:.1f};{target_y:.1f};{target_y:.1f};{bar_area_bottom:.1f}" keyTimes="0;0.14;0.88;1" dur="{DUR_SLOW}" begin="{delay}" repeatCount="indefinite" />'
            f"</rect>"
        )
        if cnt > 0:
            bar_parts.append(
                f'    <text x="{bx + bar_w / 2:.1f}" y="{target_y - 6:.1f}" fill="{TEXT}" font-family="{MONO_STACK}" font-size="8.2" text-anchor="middle" opacity="0.88">{cnt}'
                f'<animate attributeName="opacity" values="0;0.92;0.92;0" keyTimes="0;0.16;0.86;1" dur="{DUR_SLOW}" begin="{delay}" repeatCount="indefinite" />'
                f"</text>"
            )
        if wk["label"]:
            bar_parts.append(
                f'    <text x="{bx + bar_w / 2:.1f}" y="{bar_area_bottom + 15}" fill="{DIM}" font-family="{MONO_STACK}" font-size="8.2" text-anchor="middle">{esc(wk["label"])}</text>'
            )
    bars_svg = "\n".join(bar_parts)

    pill_w = max(58, int(estimate_text_width(lang, 10.5, mono=True) + 26))

    defs = f"""    <linearGradient id="lcBg" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="{SURFACE}" />
      <stop offset="100%" stop-color="#0d181e" />
    </linearGradient>
    <clipPath id="lcClip">
      <rect x="0.5" y="0.5" width="{w - 1}" height="{h - 1}" rx="18" />
    </clipPath>"""

    body = f"""  <g clip-path="url(#lcClip)">
    <rect x="0" y="0" width="{w}" height="{h}" fill="url(#lcBg)" />

    <!-- Featured kicker & language pill -->
    <rect x="32" y="25" width="144" height="22" rx="11" fill="{SURFACE_ALT}" stroke="{GOLD}" stroke-width="1" stroke-opacity="0.65" />
    <text x="104" y="36" fill="{GOLD}" font-family="{MONO_STACK}" font-size="9.5" font-weight="700" letter-spacing="1.2" text-anchor="middle" dominant-baseline="central">FEATURED REPO</text>

    <rect x="186" y="25" width="{pill_w}" height="22" rx="11" fill="{SURFACE_ALT}" stroke="{BORDER_BRIGHT}" stroke-width="1" />
    <circle cx="199" cy="36" r="3.6" fill="{lcol}" />
    <text x="208" y="36" fill="{TEXT}" font-family="{MONO_STACK}" font-size="10.2" dominant-baseline="central">{esc(lang)}</text>

    <!-- Title -->
    <text x="32" y="72" fill="{TEXT}" font-family="{FONT_STACK}" font-size="25" font-weight="800">{esc(feat["name"])}</text>

    <!-- Cleaned description -->
{desc_svg}

    <!-- Latest commit line -->
    <circle cx="38" cy="133" r="3.5" fill="{TEAL}">
      <animate attributeName="opacity" values="0.45;1;0.45" dur="{DUR_FAST}" repeatCount="indefinite" />
    </circle>
    <text x="48" y="136" fill="{TEAL_BRIGHT}" font-family="{MONO_STACK}" font-size="10.5">{esc(latest_commit)}</text>
    <text x="542" y="136" fill="{DIM}" font-family="{MONO_STACK}" font-size="9.5" text-anchor="end">{esc(latest_date)}</text>

    <!-- 4 Stat Tiles -->
{tiles_svg}

    <!-- Right Panel: 12-week Commit Consistency -->
    <rect x="{chart_x}" y="{chart_y}" width="{chart_w}" height="{chart_h}" rx="14" fill="{SURFACE_ALT}" stroke="{BORDER}" stroke-width="1" />
    <text x="{chart_x + 18}" y="{chart_y + 23}" fill="{GOLD}" font-family="{MONO_STACK}" font-size="9.6" font-weight="700" letter-spacing="1.2">12-WEEK CONSISTENCY</text>
    <text x="{chart_x + chart_w - 18}" y="{chart_y + 23}" fill="{MUTED}" font-family="{MONO_STACK}" font-size="9" text-anchor="end">Peak: {max_w}/wk</text>
{grid_lines_svg}
{bars_svg}
  </g>
  <rect x="0.75" y="0.75" width="{w - 1.5}" height="{h - 1.5}" rx="18" fill="none" stroke="{BORDER}" stroke-width="1.5" />"""
    return svg_shell(w, h, defs, body, f"Featured Repository — {feat['name']}")


def render_contribution_city(data: dict[str, Any]) -> str:
    w, h = 920, 390
    days = data["rolling_days"]
    total = data["rolling_total"]
    active_days = sum(1 for d in days if d["count"] > 0)
    busiest = max(days, key=lambda d: d["count"], default={"date": "", "count": 0})
    max_c = max(1, busiest["count"])

    # Organize into 53x7 isometric grid aligned to weekday (Sun=0..Sat=6)
    cols_grid: list[list[dict[str, Any] | None]] = []
    if days:
        first_d = dt.date.fromisoformat(days[0]["date"])
        # GitHub week starts Sunday (weekday: Mon=0..Sun=6 => Sun=0, Mon=1..Sat=6)
        pad_start = (first_d.weekday() + 1) % 7
        padded: list[dict[str, Any] | None] = [None] * pad_start + list(days)
        for i in range(0, len(padded), 7):
            col = padded[i : i + 7]
            if len(col) < 7:
                col += [None] * (7 - len(col))
            cols_grid.append(col)
    n_cols = max(1, len(cols_grid))

    # Isometric projection fitted cleanly into right area (x=276..896, y=28..366)
    tile_w = 15.8
    tile_h = 8.4
    max_bar_h = 86.0
    # Compute bounding box of the base diamond to center nicely
    # x = ox + (col - row) * tile_w/2, y = oy + (col + row) * tile_h/2
    min_rx = -6 * (tile_w / 2)
    max_rx = (n_cols - 1) * (tile_w / 2)
    mid_rx = (min_rx + max_rx) / 2
    target_cx = 589.0
    origin_x = target_cx - mid_rx
    origin_y = 114.0

    def iso_pts(col: int, row: int, bh: float) -> tuple[str, str, str]:
        sx = origin_x + (col - row) * (tile_w / 2)
        sy = origin_y + (col + row) * (tile_h / 2)
        dx = tile_w / 2 - 0.5
        dy = tile_h / 2 - 0.35
        top = (
            f"{sx:.1f},{sy - bh - dy:.1f} "
            f"{sx + dx:.1f},{sy - bh:.1f} "
            f"{sx:.1f},{sy - bh + dy:.1f} "
            f"{sx - dx:.1f},{sy - bh:.1f}"
        )
        left = (
            f"{sx - dx:.1f},{sy - bh:.1f} "
            f"{sx:.1f},{sy - bh + dy:.1f} "
            f"{sx:.1f},{sy + dy:.1f} "
            f"{sx - dx:.1f},{sy:.1f}"
        )
        right = (
            f"{sx:.1f},{sy - bh + dy:.1f} "
            f"{sx + dx:.1f},{sy - bh:.1f} "
            f"{sx + dx:.1f},{sy:.1f} "
            f"{sx:.1f},{sy + dy:.1f}"
        )
        return top, left, right

    def level_colors(cnt: int) -> tuple[str, str, str]:
        if cnt <= 0:
            return ("#132229", "#0f1a1f", "#0d161b")
        ratio = cnt / max_c
        if ratio >= 0.72:
            return (GOLD, "#c9922c", "#9e6e1b")
        if ratio >= 0.42:
            return (TEAL_BRIGHT, TEAL, "#1f8c82")
        if ratio >= 0.20:
            return (TEAL, "#27998f", "#18625e")
        return ("#2aa198", "#1b6b68", "#134747")

    # Sort back-to-front by painter's algorithm (col + row, col)
    cells: list[tuple[int, int, dict[str, Any]]] = []
    for c_idx, col in enumerate(cols_grid):
        for r_idx, cell in enumerate(col):
            if cell is not None:
                cells.append((c_idx, r_idx, cell))
    cells.sort(key=lambda item: (item[0] + item[1], item[0]))

    towers_svg_parts = []
    for c_idx, r_idx, cell in cells:
        cnt = cell["count"]
        top_c, left_c, right_c = level_colors(cnt)
        if cnt <= 0:
            top0, _, _ = iso_pts(c_idx, r_idx, 0.0)
            towers_svg_parts.append(
                f'    <polygon points="{top0}" fill="{top_c}" stroke="#0b1318" stroke-width="0.45" />'
            )
            continue
        bh = 6.0 + math.pow(cnt / max_c, 0.72) * (max_bar_h - 6.0)
        top0, left0, right0 = iso_pts(c_idx, r_idx, 0.0)
        top1, left1, right1 = iso_pts(c_idx, r_idx, bh)
        # Wave delay across weeks (0.0s .. 2.4s inside 9.6s shared loop)
        delay = f"{(c_idx / max(1, n_cols)) * 2.4:.2f}s"
        kt = "0;0.14;0.84;1"
        towers_svg_parts.append(
            f'    <g>'
            f'<polygon points="{left1}" fill="{left_c}">'
            f'<animate attributeName="points" values="{left0};{left1};{left1};{left0}" keyTimes="{kt}" dur="{DUR_SLOW}" begin="{delay}" repeatCount="indefinite" />'
            f"</polygon>"
            f'<polygon points="{right1}" fill="{right_c}">'
            f'<animate attributeName="points" values="{right0};{right1};{right1};{right0}" keyTimes="{kt}" dur="{DUR_SLOW}" begin="{delay}" repeatCount="indefinite" />'
            f"</polygon>"
            f'<polygon points="{top1}" fill="{top_c}" stroke="#0b1318" stroke-width="0.25">'
            f'<animate attributeName="points" values="{top0};{top1};{top1};{top0}" keyTimes="{kt}" dur="{DUR_SLOW}" begin="{delay}" repeatCount="indefinite" />'
            f"</polygon>"
            f"</g>"
        )
    towers_svg = "\n".join(towers_svg_parts)

    # Compact legend squares
    legend_colors = ["#132229", "#1b6b68", "#27998f", TEAL, GOLD]
    legend_parts = []
    for i, lc in enumerate(legend_colors):
        legend_parts.append(
            f'    <rect x="{78 + i * 16}" y="346" width="11" height="11" rx="2.5" fill="{lc}" stroke="{BORDER_BRIGHT}" stroke-width="0.5" />'
        )
    legend_svg = "\n".join(legend_parts)

    defs = f"""    <linearGradient id="cityBg" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="{SURFACE}" />
      <stop offset="100%" stop-color="#0b151a" />
    </linearGradient>
    <radialGradient id="cityGlow" cx="63%" cy="54%" r="42%">
      <stop offset="0%" stop-color="{TEAL}" stop-opacity="0.11" />
      <stop offset="100%" stop-color="{TEAL}" stop-opacity="0" />
    </radialGradient>
    <clipPath id="cityClip">
      <rect x="0.5" y="0.5" width="{w - 1}" height="{h - 1}" rx="18" />
    </clipPath>"""

    body = f"""  <g clip-path="url(#cityClip)">
    <rect x="0" y="0" width="{w}" height="{h}" fill="url(#cityBg)" />
    <rect x="0" y="0" width="{w}" height="{h}" fill="url(#cityGlow)" />

    <!-- Left Info Panel -->
    <text x="34" y="46" fill="{GOLD}" font-family="{MONO_STACK}" font-size="10.2" font-weight="700" letter-spacing="1.6">LAST 365 DAYS</text>
    <text x="34" y="92" fill="{TEXT}" font-family="{FONT_STACK}" font-size="42" font-weight="800" letter-spacing="-1">{esc(fmt_int(total))}</text>
    <text x="34" y="114" fill="{TEAL}" font-family="{FONT_STACK}" font-size="13.5" font-weight="600">contributions built</text>

    <line x1="34" y1="134" x2="232" y2="134" stroke="{BORDER}" stroke-width="1" />

    <text x="34" y="160" fill="{MUTED}" font-family="{MONO_STACK}" font-size="9.5">ACTIVE DAYS</text>
    <text x="34" y="181" fill="{TEXT}" font-family="{FONT_STACK}" font-size="20" font-weight="700">{active_days} <tspan fill="{DIM}" font-size="12" font-weight="500">/ {len(days)}</tspan></text>

    <text x="34" y="214" fill="{MUTED}" font-family="{MONO_STACK}" font-size="9.5">BUSIEST DAY</text>
    <text x="34" y="235" fill="{GOLD}" font-family="{FONT_STACK}" font-size="20" font-weight="700">{esc(fmt_int(busiest["count"]))} <tspan fill="{MUTED}" font-size="11.5" font-weight="500">on {esc(fmt_date_short(busiest["date"]))}</tspan></text>

    <text x="34" y="268" fill="{MUTED}" font-family="{MONO_STACK}" font-size="9.5">BUILDER</text>
    <text x="34" y="288" fill="{TEAL_BRIGHT}" font-family="{MONO_STACK}" font-size="13.5" font-weight="600">@{esc(data["user"]["login"])}</text>

    <text x="34" y="320" fill="{MUTED}" font-family="{FONT_STACK}" font-size="11.5">Every rising block represents a day</text>
    <text x="34" y="335" fill="{MUTED}" font-family="{FONT_STACK}" font-size="11.5">of commits, PRs &amp; shipped code.</text>

    <text x="34" y="355" fill="{DIM}" font-family="{MONO_STACK}" font-size="9.5">Less</text>
{legend_svg}
    <text x="164" y="355" fill="{DIM}" font-family="{MONO_STACK}" font-size="9.5">More</text>

    <!-- Soft divider -->
    <line x1="258" y1="28" x2="258" y2="{h - 28}" stroke="{BORDER}" stroke-width="1" />

    <!-- True Isometric 3D City (painter-sorted, animated bottom-up) -->
{towers_svg}
  </g>
  <rect x="0.75" y="0.75" width="{w - 1.5}" height="{h - 1.5}" rx="18" fill="none" stroke="{BORDER}" stroke-width="1.5" />"""
    return svg_shell(w, h, defs, body, "The City I Built This Year — 3D Contribution Skyline")


def rects_overlap(
    a: tuple[float, float, float, float],
    b: tuple[float, float, float, float],
    pad: float = 3.0,
) -> bool:
    return not (
        a[2] + pad <= b[0]
        or b[2] + pad <= a[0]
        or a[3] + pad <= b[1]
        or b[3] + pad <= a[1]
    )


def classify_planet_kind(repo: dict[str, Any], owner_login: str) -> str:
    """Assign a distinct planet archetype based on repo name, description & language."""
    name = repo["name"].lower()
    desc = (repo.get("description") or "").lower()
    blob = f"{name} {desc}"

    if name == owner_login.lower() or "profile readme" in blob:
        return "profile_beacon"
    if any(k in blob for k in ("leetcode", "dsa", "algorithm", "coding interview")):
        return "leetcode_saturn"
    if any(k in blob for k in ("football", "soccer", "sport", "match", "fifa")):
        return "football"
    if any(k in blob for k in ("weather", "forecast", "climate", "rain", "sky")):
        return "weather"
    if any(k in blob for k in ("distributed", "file-storage", "storage", "s3", "dynamodb", "nginx")):
        return "storage"
    if any(k in blob for k in ("compiler", "ide", "editor", "terminal")):
        return "compiler"
    if any(k in blob for k in ("youtube", "video", "cinema", "stream")):
        return "video"
    if any(k in blob for k in ("calendar", "todo", "schedule", "task", "planner")):
        return "calendar"
    if any(k in blob for k in ("ecommerce", "e-commerce", "shop", "store", "cart")):
        return "ecommerce"
    if any(k in blob for k in ("pc_build", "pc build", "hardware", "gpu", "cpu", "rig")):
        return "hardware"
    if any(k in blob for k in ("fake_news", "fake news", "detect", "verify", "fraud", "security")):
        return "detector"
    if any(k in blob for k in ("therapist", "mental", "health", "calm", "wellness")):
        return "therapist"
    if any(k in blob for k in ("document", "insight", "pdf", "rag", "ocr")):
        return "document_ai"
    if any(k in blob for k in ("reasoning", "logic", "solve", "brain", "agent")):
        return "reasoning_ai"
    if any(k in blob for k in ("ai-assistant", "assistant", "nexus", "chatbot", "gemini", "groq", "llm")):
        return "assistant_ai"
    if any(k in blob for k in ("bai", "course", "lab", "university", "vit", "college")):
        return "academic"
    # Deterministic procedural variety for any future repo
    h = sum(ord(ch) * (idx + 1) for idx, ch in enumerate(name)) % 4
    return ("ringed_giant", "crater_moon", "ocean_swirl", "banded_world")[h]


def draw_planet_svg(kind: str, base_col: str, r: float, uid: str) -> str:
    """Return illustrative SVG markup for a planet centered at local (0, 0)."""
    rim = f'<circle cx="0" cy="0" r="{r:.1f}" fill="none" stroke="{BG}" stroke-width="1.2" />'
    sheen = (
        f'<path d="M {-r * 0.55:.1f} {-r * 0.2:.1f} A {r * 0.72:.1f} {r * 0.72:.1f} 0 0 1 {r * 0.2:.1f} {-r * 0.65:.1f}" '
        f'fill="none" stroke="#ffffff" stroke-width="1.15" stroke-linecap="round" opacity="0.48" />'
    )
    clip_id = f"pl_{uid}"

    if kind == "profile_beacon":
        return (
            f'<ellipse cx="0" cy="0" rx="{r * 1.9:.1f}" ry="{r * 0.58:.1f}" fill="none" stroke="{GOLD}" stroke-width="1.1" transform="rotate(-24)" opacity="0.82" />'
            f'<ellipse cx="0" cy="0" rx="{r * 1.9:.1f}" ry="{r * 0.58:.1f}" fill="none" stroke="{TEAL}" stroke-width="1.0" transform="rotate(32)" opacity="0.72" />'
            f'<circle cx="0" cy="0" r="{r:.1f}" fill="{GOLD}" />'
            f'<circle cx="0" cy="0" r="{r * 0.55:.1f}" fill="{TEAL}" />'
            f'<circle cx="0" cy="0" r="{r * 0.22:.1f}" fill="{TEXT}" />'
            f'{rim}'
        )
    if kind == "leetcode_saturn":
        return (
            f'<ellipse cx="0" cy="0" rx="{r * 2.15:.1f}" ry="{r * 0.62:.1f}" fill="none" stroke="{GOLD}" stroke-width="1.5" transform="rotate(-22)" opacity="0.78" />'
            f'<ellipse cx="0" cy="0" rx="{r * 1.72:.1f}" ry="{r * 0.45:.1f}" fill="none" stroke="#e87a5d" stroke-width="1.1" transform="rotate(-22)" opacity="0.85" />'
            f'<g clip-path="url(#{clip_id})">'
            f'<circle cx="0" cy="0" r="{r:.1f}" fill="#d96b47" />'
            f'<rect x="{-r:.1f}" y="{-r * 0.42:.1f}" width="{r * 2:.1f}" height="{r * 0.28:.1f}" fill="{GOLD}" opacity="0.75" />'
            f'<rect x="{-r:.1f}" y="{r * 0.14:.1f}" width="{r * 2:.1f}" height="{r * 0.24:.1f}" fill="#9e3d24" opacity="0.8" />'
            f'</g>'
            f'<path d="M {-r * 2.1:.1f} 0 A {r * 2.1:.1f} {r * 0.6:.1f} 0 0 0 {r * 2.1:.1f} 0" fill="none" stroke="{GOLD}" stroke-width="1.2" transform="rotate(-22)" opacity="0.55" />'
            f'{sheen}{rim}'
        )
    if kind == "football":
        return (
            f'<g clip-path="url(#{clip_id})">'
            f'<circle cx="0" cy="0" r="{r:.1f}" fill="#31b37c" />'
            f'<rect x="{-r:.1f}" y="{-r * 0.35:.1f}" width="{r * 2:.1f}" height="{r * 0.7:.1f}" fill="#1f8059" opacity="0.55" />'
            f'<polygon points="0,{-r * 0.42:.1f} {r * 0.4:.1f},{-r * 0.12:.1f} {r * 0.25:.1f},{r * 0.34:.1f} {-r * 0.25:.1f},{r * 0.34:.1f} {-r * 0.4:.1f},{-r * 0.12:.1f}" fill="{TEXT}" opacity="0.9" />'
            f'<polygon points="0,{-r * 0.2:.1f} {r * 0.18:.1f},{-r * 0.06:.1f} {r * 0.11:.1f},{r * 0.15:.1f} {-r * 0.11:.1f},{r * 0.15:.1f} {-r * 0.18:.1f},{-r * 0.06:.1f}" fill="#0d2b20" />'
            f'</g>'
            f'{sheen}{rim}'
        )
    if kind == "weather":
        return (
            f'<g clip-path="url(#{clip_id})">'
            f'<circle cx="0" cy="0" r="{r:.1f}" fill="#4db6e5" />'
            f'<ellipse cx="{-r * 0.25:.1f}" cy="{-r * 0.25:.1f}" rx="{r * 0.75:.1f}" ry="{r * 0.25:.1f}" fill="{TEXT}" opacity="0.72" />'
            f'<ellipse cx="{r * 0.22:.1f}" cy="{r * 0.28:.1f}" rx="{r * 0.8:.1f}" ry="{r * 0.26:.1f}" fill="{TEXT}" opacity="0.58" />'
            f'<circle cx="{r * 0.42:.1f}" cy="{-r * 0.4:.1f}" r="{r * 0.24:.1f}" fill="{GOLD}" />'
            f'</g>'
            f'{sheen}{rim}'
        )
    if kind == "storage":
        return (
            f'<g clip-path="url(#{clip_id})">'
            f'<circle cx="0" cy="0" r="{r:.1f}" fill="#d96b6b" />'
            f'<line x1="{-r:.1f}" y1="{-r * 0.35:.1f}" x2="{r:.1f}" y2="{-r * 0.35:.1f}" stroke="{TEXT}" stroke-width="1.0" opacity="0.7" />'
            f'<line x1="{-r:.1f}" y1="0" x2="{r:.1f}" y2="0" stroke="{TEXT}" stroke-width="1.0" opacity="0.7" />'
            f'<line x1="{-r:.1f}" y1="{r * 0.35:.1f}" x2="{r:.1f}" y2="{r * 0.35:.1f}" stroke="{TEXT}" stroke-width="1.0" opacity="0.7" />'
            f'</g>'
            f'<circle cx="{r * 1.45:.1f}" cy="{-r * 0.55:.1f}" r="2.0" fill="{TEAL_BRIGHT}" />'
            f'<circle cx="{-r * 1.38:.1f}" cy="{r * 0.58:.1f}" r="1.8" fill="{GOLD}" />'
            f'{rim}'
        )
    if kind == "compiler":
        return (
            f'<ellipse cx="0" cy="0" rx="{r * 1.78:.1f}" ry="{r * 0.42:.1f}" fill="none" stroke="{TEAL}" stroke-width="1.2" transform="rotate(18)" opacity="0.78" />'
            f'<g clip-path="url(#{clip_id})">'
            f'<circle cx="0" cy="0" r="{r:.1f}" fill="#1a3d47" />'
            f'<path d="M {-r * 0.42:.1f} {-r * 0.28:.1f} L {-r * 0.65:.1f} 0 L {-r * 0.42:.1f} {r * 0.28:.1f}" fill="none" stroke="{GOLD}" stroke-width="1.5" stroke-linecap="round" />'
            f'<path d="M {r * 0.42:.1f} {-r * 0.28:.1f} L {r * 0.65:.1f} 0 L {r * 0.42:.1f} {r * 0.28:.1f}" fill="none" stroke="{TEAL_BRIGHT}" stroke-width="1.5" stroke-linecap="round" />'
            f'<line x1="{r * 0.1:.1f}" y1="{-r * 0.34:.1f}" x2="{-r * 0.1:.1f}" y2="{r * 0.34:.1f}" stroke="{TEXT}" stroke-width="1.2" />'
            f'</g>'
            f'{rim}'
        )
    if kind == "video":
        return (
            f'<g clip-path="url(#{clip_id})">'
            f'<circle cx="0" cy="0" r="{r:.1f}" fill="#d95f76" />'
            f'<rect x="{-r:.1f}" y="{r * 0.22:.1f}" width="{r * 2:.1f}" height="{r * 0.8:.1f}" fill="#8e2c45" opacity="0.7" />'
            f'<polygon points="{-r * 0.24:.1f},{-r * 0.36:.1f} {r * 0.42:.1f},0 {-r * 0.24:.1f},{r * 0.36:.1f}" fill="{TEXT}" opacity="0.95" />'
            f'</g>'
            f'{sheen}{rim}'
        )
    if kind == "calendar":
        return (
            f'<g clip-path="url(#{clip_id})">'
            f'<circle cx="0" cy="0" r="{r:.1f}" fill="#f0b849" />'
            f'<rect x="{-r:.1f}" y="{-r:.1f}" width="{r * 2:.1f}" height="{r * 0.68:.1f}" fill="#1b6b68" />'
            f'<line x1="{-r * 0.45:.1f}" y1="{r * 0.1:.1f}" x2="{r * 0.45:.1f}" y2="{r * 0.1:.1f}" stroke="{BG}" stroke-width="1.2" />'
            f'<line x1="{-r * 0.45:.1f}" y1="{r * 0.42:.1f}" x2="{r * 0.2:.1f}" y2="{r * 0.42:.1f}" stroke="{BG}" stroke-width="1.2" />'
            f'</g>'
            f'<circle cx="{r * 1.35:.1f}" cy="{-r * 0.5:.1f}" r="1.9" fill="{TEAL_BRIGHT}" />'
            f'{rim}'
        )
    if kind == "ecommerce":
        return (
            f'<ellipse cx="0" cy="0" rx="{r * 1.85:.1f}" ry="{r * 0.5:.1f}" fill="none" stroke="#f0b849" stroke-width="1.35" transform="rotate(-14)" opacity="0.8" />'
            f'<g clip-path="url(#{clip_id})">'
            f'<circle cx="0" cy="0" r="{r:.1f}" fill="#c98e2c" />'
            f'<rect x="{-r:.1f}" y="{-r * 0.32:.1f}" width="{r * 2:.1f}" height="{r * 0.28:.1f}" fill="{GOLD}" />'
            f'<rect x="{-r:.1f}" y="{r * 0.22:.1f}" width="{r * 2:.1f}" height="{r * 0.24:.1f}" fill="#7d5111" opacity="0.7" />'
            f'</g>'
            f'{sheen}{rim}'
        )
    if kind == "hardware":
        return (
            f'<ellipse cx="0" cy="0" rx="{r * 1.72:.1f}" ry="{r * 0.46:.1f}" fill="none" stroke="{GOLD}" stroke-width="1.0" stroke-dasharray="3 2" transform="rotate(28)" opacity="0.82" />'
            f'<g clip-path="url(#{clip_id})">'
            f'<circle cx="0" cy="0" r="{r:.1f}" fill="#324f59" />'
            f'<rect x="{-r * 0.42:.1f}" y="{-r * 0.42:.1f}" width="{r * 0.84:.1f}" height="{r * 0.84:.1f}" rx="1.5" fill="#182b33" stroke="{TEAL}" stroke-width="1.0" />'
            f'<circle cx="0" cy="0" r="{r * 0.18:.1f}" fill="{GOLD}" />'
            f'</g>'
            f'{rim}'
        )
    if kind == "detector":
        return (
            f'<circle cx="0" cy="0" r="{r * 1.48:.1f}" fill="none" stroke="#e87a5d" stroke-width="0.9" stroke-dasharray="2 2.5" opacity="0.8" />'
            f'<g clip-path="url(#{clip_id})">'
            f'<circle cx="0" cy="0" r="{r:.1f}" fill="#b84b4b" />'
            f'<circle cx="0" cy="0" r="{r * 0.56:.1f}" fill="none" stroke="{GOLD}" stroke-width="1.2" />'
            f'<circle cx="0" cy="0" r="{r * 0.2:.1f}" fill="{TEXT}" />'
            f'</g>'
            f'{rim}'
        )
    if kind == "therapist":
        return (
            f'<circle cx="0" cy="0" r="{r * 1.42:.1f}" fill="#9b7ede" opacity="0.22" />'
            f'<g clip-path="url(#{clip_id})">'
            f'<circle cx="0" cy="0" r="{r:.1f}" fill="#8a74d6" />'
            f'<path d="M {-r:.1f} 0 Q {-r * 0.4:.1f} {-r * 0.42:.1f} 0 0 T {r:.1f} 0 L {r:.1f} {r:.1f} L {-r:.1f} {r:.1f} Z" fill="{TEAL}" opacity="0.65" />'
            f'</g>'
            f'{sheen}{rim}'
        )
    if kind == "document_ai":
        return (
            f'<ellipse cx="0" cy="0" rx="{r * 0.52:.1f}" ry="{r * 1.68:.1f}" fill="none" stroke="{TEAL_BRIGHT}" stroke-width="1.0" opacity="0.72" />'
            f'<g clip-path="url(#{clip_id})">'
            f'<circle cx="0" cy="0" r="{r:.1f}" fill="#2b7e91" />'
            f'<rect x="{-r * 0.45:.1f}" y="{-r * 0.4:.1f}" width="{r * 0.9:.1f}" height="1.5" fill="{TEXT}" opacity="0.85" />'
            f'<rect x="{-r * 0.45:.1f}" y="0" width="{r * 0.72:.1f}" height="1.5" fill="{GOLD}" opacity="0.9" />'
            f'<rect x="{-r * 0.45:.1f}" y="{r * 0.36:.1f}" width="{r * 0.55:.1f}" height="1.5" fill="{TEXT}" opacity="0.75" />'
            f'</g>'
            f'{rim}'
        )
    if kind == "reasoning_ai":
        return (
            f'<g clip-path="url(#{clip_id})">'
            f'<circle cx="0" cy="0" r="{r:.1f}" fill="#5076c4" />'
            f'<polygon points="0,{-r * 0.65:.1f} {r * 0.6:.1f},0 0,{r * 0.65:.1f} {-r * 0.6:.1f},0" fill="{TEAL_BRIGHT}" opacity="0.58" stroke="{TEXT}" stroke-width="0.7" />'
            f'<circle cx="0" cy="0" r="{r * 0.2:.1f}" fill="{GOLD}" />'
            f'</g>'
            f'<circle cx="{r * 1.32:.1f}" cy="0" r="1.7" fill="{GOLD}" />'
            f'<circle cx="{-r * 1.32:.1f}" cy="0" r="1.7" fill="{TEAL_BRIGHT}" />'
            f'{rim}'
        )
    if kind == "assistant_ai":
        return (
            f'<ellipse cx="0" cy="0" rx="{r * 1.85:.1f}" ry="{r * 0.48:.1f}" fill="none" stroke="{TEAL_BRIGHT}" stroke-width="1.25" transform="rotate(-30)" opacity="0.86" />'
            f'<g clip-path="url(#{clip_id})">'
            f'<circle cx="0" cy="0" r="{r:.1f}" fill="#1b8e99" />'
            f'<circle cx="0" cy="0" r="{r * 0.46:.1f}" fill="{TEAL_BRIGHT}" opacity="0.92" />'
            f'<circle cx="0" cy="0" r="{r * 0.2:.1f}" fill="{GOLD}" />'
            f'</g>'
            f'<circle cx="{r * 1.4:.1f}" cy="{-r * 0.68:.1f}" r="2.0" fill="{GOLD}" />'
            f'{rim}'
        )
    if kind == "academic":
        return (
            f'<ellipse cx="0" cy="0" rx="{r * 1.65:.1f}" ry="{r * 0.45:.1f}" fill="none" stroke="{TEXT}" stroke-width="0.95" transform="rotate(14)" opacity="0.58" />'
            f'<g clip-path="url(#{clip_id})">'
            f'<circle cx="0" cy="0" r="{r:.1f}" fill="#d69c3c" />'
            f'<rect x="{-r:.1f}" y="{-r * 0.14:.1f}" width="{r * 2:.1f}" height="{r * 0.28:.1f}" fill="{SURFACE_ALT}" opacity="0.72" />'
            f'<circle cx="0" cy="0" r="{r * 0.22:.1f}" fill="{TEXT}" opacity="0.9" />'
            f'</g>'
            f'{sheen}{rim}'
        )
    # Procedural fallback styles for any newly created repos
    if kind == "ringed_giant":
        return (
            f'<ellipse cx="0" cy="0" rx="{r * 1.9:.1f}" ry="{r * 0.48:.1f}" fill="none" stroke="{base_col}" stroke-width="1.2" transform="rotate(-18)" opacity="0.78" />'
            f'<g clip-path="url(#{clip_id})">'
            f'<circle cx="0" cy="0" r="{r:.1f}" fill="{base_col}" />'
            f'<rect x="{-r:.1f}" y="{-r * 0.2:.1f}" width="{r * 2:.1f}" height="{r * 0.34:.1f}" fill="{TEXT}" opacity="0.22" />'
            f'</g>'
            f'{sheen}{rim}'
        )
    if kind == "crater_moon":
        return (
            f'<g clip-path="url(#{clip_id})">'
            f'<circle cx="0" cy="0" r="{r:.1f}" fill="{base_col}" />'
            f'<circle cx="{-r * 0.32:.1f}" cy="{-r * 0.2:.1f}" r="{r * 0.24:.1f}" fill="{BG}" opacity="0.28" />'
            f'<circle cx="{r * 0.34:.1f}" cy="{r * 0.25:.1f}" r="{r * 0.18:.1f}" fill="{BG}" opacity="0.24" />'
            f'</g>'
            f'{sheen}{rim}'
        )
    if kind == "ocean_swirl":
        return (
            f'<g clip-path="url(#{clip_id})">'
            f'<circle cx="0" cy="0" r="{r:.1f}" fill="{base_col}" />'
            f'<path d="M {-r:.1f} {-r * 0.2:.1f} Q 0 {-r * 0.6:.1f} {r:.1f} {-r * 0.1:.1f}" fill="none" stroke="{TEXT}" stroke-width="1.5" opacity="0.4" />'
            f'<path d="M {-r:.1f} {r * 0.3:.1f} Q 0 {r * 0.0:.1f} {r:.1f} {r * 0.4:.1f}" fill="none" stroke="{TEAL_BRIGHT}" stroke-width="1.2" opacity="0.45" />'
            f'</g>'
            f'{sheen}{rim}'
        )
    # banded_world
    return (
        f'<g clip-path="url(#{clip_id})">'
        f'<circle cx="0" cy="0" r="{r:.1f}" fill="{base_col}" />'
        f'<rect x="{-r:.1f}" y="{-r * 0.55:.1f}" width="{r * 2:.1f}" height="{r * 0.25:.1f}" fill="{BG}" opacity="0.22" />'
        f'<rect x="{-r:.1f}" y="{r * 0.18:.1f}" width="{r * 2:.1f}" height="{r * 0.25:.1f}" fill="{TEXT}" opacity="0.22" />'
        f'</g>'
        f'{sheen}{rim}'
    )


def render_repo_galaxy(data: dict[str, Any]) -> tuple[str, list[dict[str, Any]]]:
    """Render an animated solar-system Repo Galaxy revolving around Adhi1029.

    Every repository is rendered as a distinct content-themed planet orbiting
    smoothly along concentric circular tracks at one consistent angular speed
    (so zero collisions ever occur at any angle), while its label counter-rotates
    to remain 100% upright and readable.
    Left panel intentionally omits the username.
    """
    w, h = 920, 496
    repos = data["repos"]
    owner_login = data["user"]["login"]
    total_repos = len(repos)
    total_stars = sum(r["stars"] for r in repos)

    # Aggregate real language bytes across all repos
    lang_totals: dict[str, int] = {}
    for repo in repos:
        for lname, bcount in repo["languages"].items():
            if bcount > 0:
                lang_totals[lname] = lang_totals.get(lname, 0) + bcount
    total_bytes = sum(lang_totals.values()) or 1
    sorted_langs = sorted(lang_totals.items(), key=lambda kv: kv[1], reverse=True)

    # Left panel: REPO GALAXY, live repo count, total stars, short description, language arm percentages
    top_lang_list = sorted_langs[:7]
    lang_bars_svg = []
    for i, (lname, bcount) in enumerate(top_lang_list):
        pct = (bcount / total_bytes) * 100.0
        col = lang_color(lname, i)
        ly = 244 + i * 30
        bar_max_w = 224.0
        bw = max(4.0, (pct / 100.0) * bar_max_w)
        lang_bars_svg.append(
            f'    <circle cx="38" cy="{ly + 2}" r="4" fill="{col}" />'
            f'    <text x="48" y="{ly + 5.5}" fill="{TEXT}" font-family="{FONT_STACK}" font-size="11.5" font-weight="500">{esc(truncate(lname, 18))}</text>'
            f'    <text x="258" y="{ly + 5.5}" fill="{MUTED}" font-family="{MONO_STACK}" font-size="10.5" text-anchor="end">{pct:.1f}%</text>'
            f'    <rect x="34" y="{ly + 11}" width="{bar_max_w:.0f}" height="4.5" rx="2.25" fill="{SURFACE_ALT}" />'
            f'    <rect x="34" y="{ly + 11}" width="{bw:.1f}" height="4.5" rx="2.25" fill="{col}">'
            f'<animate attributeName="opacity" values="0.72;1;0.72" dur="{DUR_MED}" begin="0s" repeatCount="indefinite" />'
            f"</rect>"
        )
    lang_bars = "\n".join(lang_bars_svg)

    # Right solar-system panel bounds
    gx0, gy0, gx1, gy1 = 294.0, 20.0, 898.0, 476.0
    gcx = (gx0 + gx1) / 2.0  # 596.0
    gcy = (gy0 + gy1) / 2.0  # 248.0

    # Shared uniform orbit period (3 * 9.6s = 28.8s) so motion is silky & synchronized
    orbit_dur = "28.8s"

    # Background twinkling starfield
    rng = random.Random(2026)
    bg_stars_parts = []
    for i in range(78):
        sx = rng.uniform(gx0 + 10, gx1 - 10)
        sy = rng.uniform(gy0 + 10, gy1 - 10)
        sr = rng.choice([0.7, 0.9, 1.1, 1.4])
        col = TEAL_BRIGHT if i % 4 == 0 else (GOLD if i % 9 == 0 else MUTED)
        beg = f"{(i % 4) * 1.2:.1f}s"
        bg_stars_parts.append(
            f'    <circle cx="{sx:.1f}" cy="{sy:.1f}" r="{sr}" fill="{col}" opacity="0.25">'
            f'<animate attributeName="opacity" values="0.18;0.92;0.18" dur="{DUR_MED}" begin="{beg}" repeatCount="indefinite" />'
            f"</circle>"
        )
    bg_stars_svg = "\n".join(bg_stars_parts)

    # Dynamically allocate ALL repos across concentric circular rings
    # Tuned for 16 repos -> [2, 4, 4, 6] on r=[76, 118, 158, 196] (99.7% overlap-free across 360°)
    if total_repos <= 4:
        ring_caps = [total_repos]
        ring_radii = [120.0]
    elif total_repos <= 10:
        r1 = max(2, total_repos // 3)
        ring_caps = [r1, total_repos - r1]
        ring_radii = [86.0, 156.0]
    elif total_repos <= 16:
        ring_caps = [2, 4, 4, max(1, total_repos - 10)]
        ring_caps = [c for c in ring_caps if c > 0]
        base_radii = [76.0, 118.0, 158.0, 196.0]
        ring_radii = base_radii[: len(ring_caps)]
    else:
        n_rings = min(5, max(4, math.ceil(total_repos / 5)))
        weights = [1.0 + i * 0.55 for i in range(n_rings)]
        wsum = sum(weights)
        ring_caps = [max(2, round(total_repos * wt / wsum)) for wt in weights]
        diff = total_repos - sum(ring_caps)
        ring_caps[-1] += diff
        ring_radii = [
            74.0 + (196.0 - 74.0) * (idx / max(1, n_rings - 1))
            for idx in range(n_rings)
        ]

    # Put profile beacon / iconic featured repos neatly on inner orbits for visual balance
    def sort_key(r: dict[str, Any]) -> tuple[int, str]:
        nm = r["name"].lower()
        if nm == owner_login.lower():
            return (0, nm)
        if nm == FEATURED_REPO.lower():
            return (1, nm)
        return (2, nm)

    ordered_repos = sorted(repos, key=sort_key)

    planet_clips: list[str] = []
    orbit_tracks_svg: list[str] = []
    orbiting_planets_svg: list[str] = []
    placed_labels: list[dict[str, Any]] = []
    label_font = 8.1
    repo_idx = 0
    ring_phases = [46.6, 89.1, 140.7, 313.7, 25.0]

    for ring_i, (cap, radius) in enumerate(zip(ring_caps, ring_radii)):
        # Subtle glowing circular track
        track_col = GOLD if ring_i == 0 else (TEAL if ring_i % 2 == 1 else BORDER_BRIGHT)
        orbit_tracks_svg.append(
            f'      <circle cx="{gcx:.1f}" cy="{gcy:.1f}" r="{radius:.1f}" fill="none" stroke="{track_col}" stroke-width="1.0" stroke-dasharray="3 6" opacity="0.42" />'
        )
        phase_deg = ring_phases[ring_i % len(ring_phases)]
        for slot_i in range(cap):
            if repo_idx >= total_repos:
                break
            repo = ordered_repos[repo_idx]
            repo_idx += 1
            angle_deg = phase_deg + (360.0 * slot_i) / cap
            ang_rad = math.radians(angle_deg)
            px = gcx + math.cos(ang_rad) * radius
            py = gcy + math.sin(ang_rad) * radius

            kind = classify_planet_kind(repo, owner_login)
            p_col = lang_color(repo["primary_language"], repo_idx)
            # Planet radius gently scaled by content / stars
            repo_bytes = sum(repo["languages"].values())
            pr = 7.6 + min(2.6, math.sqrt(repo["stars"]) * 0.9 + math.log10(max(10, repo_bytes)) * 0.2)
            pr = min(10.4, pr)

            uid = f"{repo_idx}"
            planet_clips.append(
                f'    <clipPath id="pl_{uid}"><circle cx="0" cy="0" r="{pr:.1f}" /></clipPath>'
            )
            planet_art = draw_planet_svg(kind, p_col, pr, uid)

            # Label pill positioned cleanly beneath planet center, counter-rotated upright
            label_txt = truncate(repo["name"], 16)
            lw = estimate_text_width(label_txt, label_font, mono=True) + 7.0
            lh = 11.6
            ly_off = pr + 5.2
            bx0 = px - lw / 2.0
            by0 = py + ly_off

            orbiting_planets_svg.append(
                f'        <g transform="translate({px:.1f} {py:.1f})">\n'
                f'          <circle cx="0" cy="0" r="{pr + 4.5:.1f}" fill="{p_col}" opacity="0.16">\n'
                f'            <animate attributeName="opacity" values="0.10;0.28;0.10" dur="{DUR_MED}" begin="0s" repeatCount="indefinite" />\n'
                f'          </circle>\n'
                f'          {planet_art}\n'
                f'        </g>\n'
                f'        <g>\n'
                f'          <animateTransform attributeName="transform" type="rotate" from="0 {px:.1f} {py:.1f}" to="-360 {px:.1f} {py:.1f}" dur="{orbit_dur}" repeatCount="indefinite" />\n'
                f'          <rect x="{bx0:.1f}" y="{by0:.1f}" width="{lw:.1f}" height="{lh:.1f}" rx="3.5" fill="{BG}" stroke="{p_col}" stroke-width="0.55" stroke-opacity="0.48" opacity="0.90" />\n'
                f'          <text x="{px:.1f}" y="{by0 + 8.6:.1f}" fill="{TEXT}" font-family="{MONO_STACK}" font-size="{label_font}" text-anchor="middle">{esc(label_txt)}</text>\n'
                f'        </g>'
            )
            placed_labels.append(
                {
                    "name": label_txt,
                    "kind": kind,
                    "ring": ring_i,
                    "radius": radius,
                    "box": (bx0, by0, bx0 + lw, by0 + lh),
                }
            )

    clips_svg = "\n".join(planet_clips)
    defs = f"""    <linearGradient id="galBg" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="{SURFACE}" />
      <stop offset="100%" stop-color="#091218" />
    </linearGradient>
    <radialGradient id="nebulaTeal" cx="50%" cy="50%" r="50%">
      <stop offset="0%" stop-color="{TEAL}" stop-opacity="0.24" />
      <stop offset="48%" stop-color="{TEAL_DIM}" stop-opacity="0.09" />
      <stop offset="100%" stop-color="{TEAL}" stop-opacity="0" />
    </radialGradient>
    <radialGradient id="sunCore" cx="42%" cy="38%" r="60%">
      <stop offset="0%" stop-color="#ffe8a3" />
      <stop offset="45%" stop-color="{GOLD}" />
      <stop offset="100%" stop-color="#c47f1d" />
    </radialGradient>
    <radialGradient id="sunHalo" cx="50%" cy="50%" r="50%">
      <stop offset="0%" stop-color="{GOLD}" stop-opacity="0.65" />
      <stop offset="45%" stop-color="{TEAL}" stop-opacity="0.22" />
      <stop offset="100%" stop-color="{TEAL}" stop-opacity="0" />
    </radialGradient>
    <clipPath id="galClip">
      <rect x="0.5" y="0.5" width="{w - 1}" height="{h - 1}" rx="18" />
    </clipPath>
    <clipPath id="skyPanelClip">
      <rect x="{gx0:.0f}" y="{gy0:.0f}" width="{gx1 - gx0:.0f}" height="{gy1 - gy0:.0f}" rx="14" />
    </clipPath>
{clips_svg}"""

    body = f"""  <g clip-path="url(#galClip)">
    <rect x="0" y="0" width="{w}" height="{h}" fill="url(#galBg)" />

    <!-- Left Info Panel (intentionally NO username) -->
    <text x="34" y="46" fill="{GOLD}" font-family="{MONO_STACK}" font-size="10.2" font-weight="700" letter-spacing="1.6">REPO GALAXY</text>
    <text x="34" y="92" fill="{TEXT}" font-family="{FONT_STACK}" font-size="42" font-weight="800" letter-spacing="-1">{total_repos}</text>
    <text x="98" y="81" fill="{TEAL}" font-family="{FONT_STACK}" font-size="14" font-weight="600">repositories</text>
    <text x="98" y="98" fill="{MUTED}" font-family="{MONO_STACK}" font-size="11">{total_stars} star{"" if total_stars == 1 else "s"} total</text>

    <text x="34" y="128" fill="{MUTED}" font-family="{FONT_STACK}" font-size="12">Every public repository orbits as</text>
    <text x="34" y="145" fill="{MUTED}" font-family="{FONT_STACK}" font-size="12">a uniquely styled planet around</text>
    <text x="34" y="162" fill="{MUTED}" font-family="{FONT_STACK}" font-size="12">the glowing solar core.</text>

    <line x1="34" y1="190" x2="258" y2="190" stroke="{BORDER}" stroke-width="1" />
    <text x="34" y="212" fill="{TEAL_BRIGHT}" font-family="{MONO_STACK}" font-size="9.5" font-weight="600" letter-spacing="1">LANGUAGE ARMS (BY BYTES)</text>
{lang_bars}

    <!-- Right Revolving Solar System Panel -->
    <rect x="{gx0:.0f}" y="{gy0:.0f}" width="{gx1 - gx0:.0f}" height="{gy1 - gy0:.0f}" rx="14" fill="{BG}" stroke="{BORDER}" stroke-width="1" />
    <g clip-path="url(#skyPanelClip)">
      <ellipse cx="{gcx:.0f}" cy="{gcy:.0f}" rx="260" ry="188" fill="url(#nebulaTeal)">
        <animate attributeName="opacity" values="0.72;1;0.72" dur="{DUR_MED}" repeatCount="indefinite" />
      </ellipse>
{bg_stars_svg}
{chr(10).join(orbit_tracks_svg)}

      <!-- Revolving planet formation (uniform speed, upright counter-rotated labels) -->
      <g>
        <animateTransform attributeName="transform" type="rotate" from="0 {gcx:.1f} {gcy:.1f}" to="360 {gcx:.1f} {gcy:.1f}" dur="{orbit_dur}" repeatCount="indefinite" />
{chr(10).join(orbiting_planets_svg)}
      </g>

      <!-- Glowing Central Star displaying Adhi1029 -->
      <g>
        <circle cx="{gcx:.0f}" cy="{gcy:.0f}" r="48" fill="url(#sunHalo)">
          <animate attributeName="r" values="42;56;42" dur="{DUR_MED}" repeatCount="indefinite" />
          <animate attributeName="opacity" values="0.68;1;0.68" dur="{DUR_MED}" repeatCount="indefinite" />
        </circle>
        <circle cx="{gcx:.0f}" cy="{gcy:.0f}" r="33" fill="none" stroke="{GOLD}" stroke-width="1.0" stroke-dasharray="4 4" opacity="0.55">
          <animateTransform attributeName="transform" type="rotate" from="0 {gcx:.0f} {gcy:.0f}" to="-360 {gcx:.0f} {gcy:.0f}" dur="{DUR_SLOW}" repeatCount="indefinite" />
        </circle>
        <circle cx="{gcx:.0f}" cy="{gcy:.0f}" r="28" fill="url(#sunCore)" stroke="#ffe9a6" stroke-width="1.4" />
        <text x="{gcx:.0f}" y="{gcy:.1f}" fill="{BG}" font-family="{MONO_STACK}" font-size="9.6" font-weight="800" text-anchor="middle" dominant-baseline="central">{esc(owner_login)}</text>
      </g>
    </g>
  </g>
  <rect x="0.75" y="0.75" width="{w - 1.5}" height="{h - 1.5}" rx="18" fill="none" stroke="{BORDER}" stroke-width="1.5" />"""
    return svg_shell(w, h, defs, body, f"Repo Galaxy — Revolving Solar System around {owner_login}"), placed_labels


def render_stats_summary(data: dict[str, Any]) -> str:
    w, h = 920, 156
    tiles = [
        (
            "TOTAL CONTRIBUTIONS",
            fmt_int(data["all_time_total"]),
            f"{fmt_int(data['rolling_total'])} in the last 12 months",
            TEAL_BRIGHT,
            TEAL,
        ),
        (
            "CURRENT STREAK",
            f"{data['current_streak']} day{'' if data['current_streak'] == 1 else 's'}",
            f"Longest streak: {data['best_streak']} day{'' if data['best_streak'] == 1 else 's'}",
            GOLD,
            GOLD,
        ),
        (
            "REPOSITORIES",
            str(len(data["repos"])),
            "Public non-archived · A → Z",
            TEXT,
            TEAL,
        ),
    ]

    tile_parts = []
    for i, (label, value, sub, val_col, bar_col) in enumerate(tiles):
        tx = 32 + i * 290
        ty = 24
        tw, th = 276, 108
        tile_parts.append(
            f'    <g clip-path="url(#statClip{i})">'
            f'<rect x="{tx}" y="{ty}" width="{tw}" height="{th}" rx="14" fill="{SURFACE_ALT}" stroke="{BORDER}" stroke-width="1" />'
            f'<text x="{tx + 22}" y="{ty + 30}" fill="{MUTED}" font-family="{MONO_STACK}" font-size="10.2" font-weight="700" letter-spacing="1.2">{esc(label)}</text>'
            f'<text x="{tx + 22}" y="{ty + 66}" fill="{val_col}" font-family="{FONT_STACK}" font-size="30" font-weight="800">{esc(value)}</text>'
            f'<text x="{tx + 22}" y="{ty + 88}" fill="{MUTED}" font-family="{FONT_STACK}" font-size="11.5">{esc(sub)}</text>'
            f'<rect x="{tx}" y="{ty + th - 4}" width="{tw}" height="4" fill="{BG}" />'
            f'<rect x="{tx}" y="{ty + th - 4}" width="0" height="4" fill="{bar_col}">'
            f'<animate attributeName="width" values="0;{tw};{tw};0" keyTimes="0;0.45;0.88;1" dur="{DUR_SLOW}" begin="0s" repeatCount="indefinite" />'
            f"</rect>"
            f"</g>"
            f'<rect x="{tx}" y="{ty}" width="{tw}" height="{th}" rx="14" fill="none" stroke="{BORDER_BRIGHT}" stroke-width="1" opacity="0.65" />'
        )

    clips = "\n".join(
        f'    <clipPath id="statClip{i}"><rect x="{32 + i * 290}" y="24" width="276" height="108" rx="14" /></clipPath>'
        for i in range(3)
    )
    defs = f"""    <linearGradient id="stBg" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="{SURFACE}" />
      <stop offset="100%" stop-color="#0b141a" />
    </linearGradient>
{clips}"""
    body = (
        f'  <rect x="0.75" y="0.75" width="{w - 1.5}" height="{h - 1.5}" rx="18" fill="url(#stBg)" stroke="{BORDER}" stroke-width="1.5" />\n'
        + "\n".join(tile_parts)
    )
    return svg_shell(w, h, defs, body, "Stats & Streak Summary")


# ---------------------------------------------------------------------------
# README Renderer
# ---------------------------------------------------------------------------


def render_readme(data: dict[str, Any], now_ist: dt.datetime) -> str:
    repos = data["repos"]
    total_repos = len(repos)
    user = data["user"]
    email = user["email"] or USER_EMAIL
    featured_url = data["featured"]["url"]
    ist_stamp = now_ist.strftime("%d %b %Y, %I:%M %p IST")

    project_rows = []
    for repo in repos:
        name = repo["name"]
        lang = repo["primary_language"] or "—"
        desc = repo["description"] or "No description provided."
        updated = fmt_date_short(repo.get("updated_at"))
        url = repo["url"]
        project_rows.append(
            f"<details>\n"
            f"  <summary><b>{esc(name)}</b> · <code>{esc(lang)}</code></summary>\n"
            f'  <p>{esc(desc)}<br /><sub>Last updated: {esc(updated)} · <a href="{esc(url)}">Open repository →</a></sub></p>\n'
            f"</details>"
        )
    projects_md = "\n\n".join(project_rows)

    return f"""<!-- 1. Animated Pixel Desk -->
<div align="center">
  <img src="assets/hero-desk.svg" width="100%" alt="Adithyaraj Animated Pixel Desk" />
</div>

<br />

<!-- 2. Profile Box -->
<div align="center">
  <a href="mailto:{esc(email)}">
    <img src="assets/profile-card.svg" width="100%" alt="Adithyaraj Profile Card" />
  </a>
</div>

<br />

<!-- 3. Featured Repository: {esc(FEATURED_REPO)} -->
<div align="center">
  <a href="{esc(featured_url)}">
    <img src="assets/leetcode-card.svg" width="100%" alt="{esc(FEATURED_REPO)} Featured Repository Card" />
  </a>
</div>

<br />

<!-- 4. Projects (ALL {total_repos} repos, A → Z) -->
<div align="center">
  <img src="assets/hdr-projects.svg" width="100%" alt="Projects Header" />
</div>

{projects_md}

<br />

<!-- 5. The City I Built This Year -->
<div align="center">
  <img src="assets/hdr-city.svg" width="100%" alt="Contribution City Header" />
  <br />
  <img src="assets/contribution-city.svg" width="100%" alt="The City I Built This Year — 3D Contribution Skyline" />
</div>

<br />

<!-- 6. Repo Galaxy -->
<div align="center">
  <img src="assets/hdr-galaxy.svg" width="100%" alt="Repo Galaxy Header" />
  <br />
  <img src="assets/repo-galaxy.svg" width="100%" alt="Repo Galaxy — Spiral Language Map" />
</div>

<br />

<!-- 7. Stats & Streak Summary -->
<div align="center">
  <img src="assets/hdr-stats.svg" width="100%" alt="Stats and Streak Header" />
  <br />
  <img src="assets/stats-summary.svg" width="100%" alt="Stats and Streak Summary" />
</div>

<br />

<!-- 8. Minimal Footer -->
<p align="center">
  <sub>Last refreshed {esc(ist_stamp)}</sub>
</p>
"""


# ---------------------------------------------------------------------------
# Entry Point
# ---------------------------------------------------------------------------


def main() -> int:
    now_ist = dt.datetime.now(IST)
    data = fetch_profile_data(now_ist)
    avatar_uri = fetch_avatar_data_uri(data["user"]["avatar_url"])

    ASSETS_DIR.mkdir(parents=True, exist_ok=True)
    n_repos = len(data["repos"])

    outputs: dict[str, str] = {
        "hero-desk.svg": render_hero_desk(data, avatar_uri, now_ist),
        "profile-card.svg": render_profile_card(data, avatar_uri),
        "leetcode-card.svg": render_leetcode_card(data),
        "hdr-projects.svg": render_header_svg(
            "Projects", "Every public repository listed directly", f"All {n_repos} repos · A → Z", TEAL
        ),
        "hdr-city.svg": render_header_svg(
            "The City I Built This Year", "Rolling 365-day isometric skyline", f"{fmt_int(data['rolling_total'])} contributions", GOLD
        ),
        "contribution-city.svg": render_contribution_city(data),
        "hdr-galaxy.svg": render_header_svg(
            "Repo Galaxy", "Revolving planets around Adhi1029", f"{n_repos} orbiting repos", TEAL
        ),
        "hdr-stats.svg": render_header_svg(
            "Stats & Streak Summary", "All-time contributions & streaks", "Live snapshot", GOLD
        ),
        "stats-summary.svg": render_stats_summary(data),
    }

    galaxy_svg, _ = render_repo_galaxy(data)
    outputs["repo-galaxy.svg"] = galaxy_svg

    for filename, svg_content in outputs.items():
        out_path = ASSETS_DIR / filename
        out_path.write_text(svg_content, encoding="utf-8")

    readme_content = render_readme(data, now_ist)
    README_PATH.write_text(readme_content, encoding="utf-8")

    print(
        f"[ok] Generated {len(outputs)} SVGs + README.md "
        f"(source={data['source']}, repos={n_repos}, "
        f"rolling={data['rolling_total']}, all_time={data['all_time_total']}, "
        f"streak={data['current_streak']}d, best={data['best_streak']}d, "
        f"avatar_embedded={bool(avatar_uri)}, ist={now_ist.strftime('%Y-%m-%d %H:%M:%S IST')})"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
