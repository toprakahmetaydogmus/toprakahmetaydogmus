from __future__ import annotations

import html
import json
import os
import textwrap
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen


ROOT = Path(__file__).resolve().parents[1]
OWNER = "toprakahmetaydogmus"
PROJECT = "TZeroAlgorithm"
PACKAGE = "tzero-mcp"


def fetch_json(url: str, token: str | None = None) -> dict | list:
    headers = {
        "Accept": "application/json",
        "User-Agent": "profile-metrics-updater",
    }
    if url.startswith("https://api.github.com/"):
        headers["Accept"] = "application/vnd.github+json"
        if token:
            headers["Authorization"] = f"Bearer {token}"
    request = Request(url, headers=headers)
    with urlopen(request, timeout=30) as response:
        return json.load(response)


def github_json(path: str, token: str | None) -> dict | list:
    return fetch_json(f"https://api.github.com/{path}", token=token)


def date_from_iso(value: str) -> date:
    return date.fromisoformat(value[:10])


def format_date(value: date) -> str:
    return f"{value.strftime('%b')} {value.day}, {value.year}"


def format_date_range(start: date, end: date) -> str:
    if start.year == end.year:
        if start.month == end.month:
            return f"{start.strftime('%b')} {start.day}–{end.day}, {end.year}"
        return f"{start.strftime('%b')} {start.day}–{end.strftime('%b')} {end.day}, {end.year}"
    return f"{format_date(start)}–{format_date(end)}"


def summarize_pypi(data: dict) -> dict:
    categories: dict[str, list[tuple[date, int]]] = {
        "with_mirrors": [],
        "without_mirrors": [],
    }
    for row in data["data"]:
        category = row["category"]
        if category in categories:
            categories[category].append((date_from_iso(row["date"]), int(row["downloads"])))

    if any(not rows for rows in categories.values()):
        raise ValueError("PyPI Stats response is missing mirror or direct download data")

    start = min(day for day, _ in categories["with_mirrors"])
    end = max(day for day, _ in categories["with_mirrors"])
    thirty_day_start = end - timedelta(days=29)
    return {
        "start": start,
        "end": end,
        "with_mirrors": sum(count for _, count in categories["with_mirrors"]),
        "without_mirrors": sum(count for _, count in categories["without_mirrors"]),
        "last_30_with_mirrors": sum(
            count
            for day, count in categories["with_mirrors"]
            if thirty_day_start <= day <= end
        ),
        "last_30_without_mirrors": sum(
            count
            for day, count in categories["without_mirrors"]
            if thirty_day_start <= day <= end
        ),
    }


def search_commit_count(query: str, token: str | None) -> int:
    params = urlencode({"q": query, "per_page": 1})
    result = github_json(f"search/commits?{params}", token)
    return int(result["total_count"])


def get_public_repository_count(token: str | None) -> int:
    page = 1
    total = 0
    while True:
        repositories = github_json(
            f"users/{OWNER}/repos?type=owner&per_page=100&page={page}",
            token,
        )
        total += len(repositories)
        if len(repositories) < 100:
            return total
        page += 1


def get_recent_commits(token: str | None) -> list[dict]:
    commits = github_json(
        f"repos/{OWNER}/{PROJECT}/commits?per_page=10",
        token,
    )
    recent = []
    for commit in commits:
        if len(commit.get("parents", [])) > 1:
            continue
        title = commit["commit"]["message"].splitlines()[0].strip()
        if not title:
            continue
        prefix, separator, body = title.partition(":")
        if separator and prefix.split("(", maxsplit=1)[0].lower() in {
            "chore",
            "feat",
            "fix",
            "perf",
            "refactor",
            "test",
        }:
            title = f"{prefix.split('(', maxsplit=1)[0].title()}: {body.strip()}"
        recent.append(
            {
                "title": textwrap.shorten(title, width=26, placeholder="..."),
                "sha": commit["sha"][:7],
                "date": date_from_iso(commit["commit"]["committer"]["date"]),
            }
        )
        if len(recent) == 3:
            return recent
    raise ValueError("GitHub did not return three non-merge project commits")


def fetch_metrics(today: date | None = None, token: str | None = None) -> dict:
    today = today or datetime.now(timezone.utc).date()
    token = token or os.environ.get("GITHUB_TOKEN")
    date_range = f"{today.year}-01-01..{today.isoformat()}"

    repository = github_json(f"repos/{OWNER}/{PROJECT}", token)
    release = github_json(f"repos/{OWNER}/{PROJECT}/releases/latest", token)
    project_commits = search_commit_count(
        f"repo:{OWNER}/{PROJECT} author:{OWNER} committer-date:{date_range}",
        token,
    )
    public_commits = search_commit_count(
        f"author:{OWNER} committer-date:{date_range}",
        token,
    )
    pypi = summarize_pypi(
        fetch_json(f"https://pypistats.org/api/packages/{PACKAGE}/overall")
    )
    npm = fetch_json(f"https://api.npmjs.org/downloads/point/last-month/{PACKAGE}")
    release_date = date_from_iso(release["published_at"])
    npm_start = date_from_iso(npm["start"])
    npm_end = date_from_iso(npm["end"])

    return {
        "snapshot_date": today,
        "release_tag": release["tag_name"],
        "release_date": release_date,
        "release_downloads": sum(
            int(asset["download_count"]) for asset in release.get("assets", [])
        ),
        "forks": int(repository["forks_count"]),
        "pypi": pypi,
        "npm_downloads": int(npm["downloads"]),
        "npm_start": npm_start,
        "npm_end": npm_end,
        "public_commits": public_commits,
        "project_commits": project_commits,
        "public_repositories": get_public_repository_count(token),
        "recent_commits": get_recent_commits(token),
    }


def replace_marked_block(
    text: str,
    start_marker: str,
    end_marker: str,
    replacement: str,
) -> str:
    if text.count(start_marker) != 1 or text.count(end_marker) != 1:
        raise ValueError(f"Expected one pair of markers: {start_marker}, {end_marker}")
    start = text.index(start_marker) + len(start_marker)
    end = text.find(end_marker)
    if end < start:
        raise ValueError(f"Markers are out of order: {start_marker}, {end_marker}")
    end_line_start = text.rfind("\n", 0, end) + 1
    suffix_start = end_line_start if not text[end_line_start:end].strip() else end
    return f"{text[:start]}\n{replacement}\n{text[suffix_start:]}"


def render_metrics(report: dict) -> str:
    pypi = report["pypi"]
    return "\n".join(
        (
            f"> **Automated snapshot — {format_date(report['snapshot_date'])} UTC**",
            (
                f"> - **T-Zero:** `{report['release_tag']}` (released "
                f"{format_date(report['release_date'])}); {report['forks']:,} forks; "
                f"{report['release_downloads']:,} downloads across latest release assets."
            ),
            (
                f"> - **PyPI Stats (`{PACKAGE}`):** {pypi['with_mirrors']:,} downloads "
                f"including mirrors / {pypi['without_mirrors']:,} excluding mirrors "
                f"({format_date_range(pypi['start'], pypi['end'])}); last 30 days: "
                f"{pypi['last_30_with_mirrors']:,} including / "
                f"{pypi['last_30_without_mirrors']:,} excluding mirrors."
            ),
            (
                f"> - **npm:** {report['npm_downloads']:,} downloads "
                f"({format_date_range(report['npm_start'], report['npm_end'])}). "
                "GitHub stars are shown in the live badge below."
            ),
            "> Download totals are events, not unique installs.",
        )
    )


def render_svg_description(report: dict) -> str:
    day = format_date(report["snapshot_date"])
    tag = html.escape(report["release_tag"])
    return (
        f'  <desc id="description">Local AST context engine and MCP server. '
        f'{day} snapshot: {report["public_commits"]:,} indexed public commits in '
        f'{report["snapshot_date"].year}, {report["project_commits"]:,} indexed project '
        f'commits, and {report["public_repositories"]:,} public repositories. '
        f'GitHub stars are shown by the live profile badge. Latest release: {tag}.</desc>'
    )


def render_svg_numbers(report: dict) -> str:
    return "\n".join(
        (
            '      <g fill="#faf8ff" font-size="43" font-weight="750" letter-spacing="-1.4">',
            (
                f'        <text x="69" y="268">{report["public_commits"]:,}</text>'
                f'<text x="298" y="268">{report["project_commits"]:,}</text>'
                '<text x="527" y="268">LIVE</text>'
                f'<text x="756" y="268">{report["public_repositories"]:,}</text>'
            ),
            "      </g>",
        )
    )


def render_svg_labels(report: dict) -> str:
    return "\n".join(
        (
            '      <g fill="#dcd2ff" font-size="15" font-weight="650">',
            (
                f'        <text x="70" y="299">Public commits in '
                f'{report["snapshot_date"].year}</text>'
                '<text x="299" y="299">TZeroAlgorithm commits</text>'
            ),
            (
                '        <text x="528" y="299">Star count · badge below</text>'
                '<text x="757" y="299">Public repositories</text>'
            ),
            "      </g>",
        )
    )


def render_svg_commits(report: dict) -> str:
    x_positions = (49, 360, 671)
    labels = "".join(
        f'<text x="{x}" y="465">{html.escape(commit["title"])}</text>'
        for x, commit in zip(x_positions, report["recent_commits"], strict=True)
    )
    dates = "".join(
        (
            f'<text x="{x}" y="488">'
            f'{commit["date"].strftime("%b").upper()} {commit["date"].day:02d}  ·  '
            f'{html.escape(commit["sha"])}</text>'
        )
        for x, commit in zip(x_positions, report["recent_commits"], strict=True)
    )
    return "\n".join(
        (
            '      <g fill="#f1eaff" font-size="21" font-weight="700">',
            f"        {labels}",
            "      </g>",
            '      <g fill="#bdb0e4" font-family="Consolas, monospace" font-size="14">',
            f"        {dates}",
            "      </g>",
        )
    )


def update_readme(text: str, report: dict) -> str:
    return replace_marked_block(
        text,
        "<!-- TZERO_METRICS_START -->",
        "<!-- TZERO_METRICS_END -->",
        render_metrics(report),
    )


def update_svg(text: str, report: dict) -> str:
    replacements = (
        (
            "METRICS_DESCRIPTION",
            render_svg_description(report),
        ),
        (
            "METRICS_NUMBERS",
            render_svg_numbers(report),
        ),
        (
            "METRICS_LABELS",
            render_svg_labels(report),
        ),
        (
            "METRICS_COMMITS",
            render_svg_commits(report),
        ),
        (
            "METRICS_FOOTER",
            (
                f'      <text x="49" y="521" fill="#a499c5" font-size="13">'
                f"GitHub snapshot · {format_date(report['snapshot_date'])} · "
                "Commit counts from public search</text>"
            ),
        ),
    )
    for name, replacement in replacements:
        text = replace_marked_block(
            text,
            f"<!-- {name}_START -->",
            f"<!-- {name}_END -->",
            replacement,
        )
    return text


def main() -> None:
    report = fetch_metrics()
    readme_path = ROOT / "README.md"
    svg_path = ROOT / "profile-showcase.svg"
    readme = update_readme(readme_path.read_text(encoding="utf-8"), report)
    svg = update_svg(svg_path.read_text(encoding="utf-8"), report)
    readme_path.write_text(readme, encoding="utf-8", newline="\n")
    svg_path.write_text(svg, encoding="utf-8", newline="\n")
    print(
        f"Updated profile metrics for {report['snapshot_date']}: "
        f"{report['release_tag']}, {report['pypi']['with_mirrors']:,} mirror-inclusive "
        "PyPI downloads."
    )


if __name__ == "__main__":
    main()
