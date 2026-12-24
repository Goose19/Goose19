
import os
import json
import urllib.request
from pathlib import Path
from datetime import datetime, timezone
from xml.sax.saxutils import escape


ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "assets" / "stats.svg"

USERNAME = os.getenv("PROFILE_USERNAME", "Goose19")
TOKEN = os.environ["GITHUB_TOKEN"]

QUERY = """
query ($login: String!) {
  user(login: $login) {
    login
    followers {
      totalCount
    }
    repositories(
      privacy: PUBLIC
      ownerAffiliations: OWNER
      isFork: false
    ) {
      totalCount
    }
    contributionsCollection {
      contributionCalendar {
        totalContributions
      }
    }
  }
}
"""


def fetch_stats():
    payload = json.dumps({
        "query": QUERY,
        "variables": {"login": USERNAME}
    }).encode("utf-8")

    request = urllib.request.Request(
        "https://api.github.com/graphql",
        data=payload,
        headers={
            "Authorization": f"Bearer {TOKEN}",
            "Content-Type": "application/json",
            "User-Agent": "Goose19-Profile"
        },
        method="POST"
    )

    with urllib.request.urlopen(request, timeout=30) as response:
        result = json.load(response)

    if result.get("errors"):
        raise RuntimeError(result["errors"])

    user = result["data"]["user"]

    if user is None:
        raise RuntimeError("GitHub user not found")

    return user


def render_card(x, y, label, value):
    return f"""
    <rect x="{x}" y="{y}" width="360" height="78"
          rx="6" fill="#0d1510" stroke="#26382c"/>

    <text x="{x + 16}" y="{y + 23}"
          font-size="11" fill="#799480">
      {escape(str(label))}
    </text>

    <text x="{x + 16}" y="{y + 58}"
          font-size="28" font-weight="bold" fill="#39d353">
      {escape(str(value))}
    </text>
    """


def generate_svg(user):
    contributions = user["contributionsCollection"][
        "contributionCalendar"
    ]["totalContributions"]

    repositories = user["repositories"]["totalCount"]
    followers = user["followers"]["totalCount"]

    updated = datetime.now(timezone.utc).strftime(
        "%Y-%m-%d %H:%M UTC"
    )

    cards = [
        render_card(28, 62, "CONTRIBUTIONS", f"{contributions:,}"),
        render_card(412, 62, "PUBLIC NON-FORK REPOS", repositories),
        render_card(28, 156, "FOLLOWERS", followers),
        render_card(412, 156, "API STATUS", "ONLINE")
    ]

    svg = f"""<svg xmlns="http://www.w3.org/2000/svg"
    width="800" height="285" viewBox="0 0 800 285">

    <rect x="1" y="1" width="798" height="283"
          rx="10" fill="#090d0b" stroke="#26382c"/>

    <g font-family="Consolas, monospace">

      <text x="28" y="34" font-size="14"
            font-weight="bold" fill="#39d353">
        GITHUB ACTIVITY MONITOR
      </text>

      <path d="M28 46 H772" stroke="#26382c"/>

      {''.join(cards)}

      <text x="28" y="262" font-size="10" fill="#799480">
        SOURCE: GITHUB API / LAST UPDATED: {updated}
      </text>

    </g>
</svg>
"""

    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(svg, encoding="utf-8")
    print(f"Generated: {OUTPUT}")


if __name__ == "__main__":
    generate_svg(fetch_stats())
