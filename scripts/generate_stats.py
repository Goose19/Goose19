
import os
import json
import urllib.request

from pathlib import Path
from datetime import datetime, timezone, date, timedelta
from xml.sax.saxutils import escape


# Configuration
# Resolve paths relative to the repository, not the working directory.
ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "assets"

# Read the profile owner and authentication token from the environment.
USERNAME = os.getenv("PROFILE_USERNAME", "Goose19")
TOKEN = os.environ["GITHUB_TOKEN"]

# Use a single UTC timestamp across all generated assets.
UPDATED = datetime.now(timezone.utc).strftime(
    "%Y-%m-%d %H:%M UTC"
)

# Shared terminal theme used by every SVG component.
BACKGROUND = "#090d0b"
CARD_BACKGROUND = "#0d1510"
BORDER = "#26382c"
PRIMARY = "#39d353"
TEXT = "#b4c6b8"
MUTED = "#799480"

# Map GitHub contribution levels from no activity to the highest quartile.
ACTIVITY_COLORS = [
    "#152019",
    "#0e4429",
    "#006d32",
    "#26a641",
    "#39d353"
]

# English month abbreviations for calendar labels.
MONTHS = [
    "Jan", "Feb", "Mar", "Apr",
    "May", "Jun", "Jul", "Aug",
    "Sep", "Oct", "Nov", "Dec"
]


# GitHub GraphQL queries
# Request profile totals and the daily contribution calendar for the default annual period.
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
      totalCommitContributions
      totalPullRequestContributions
      totalIssueContributions
      totalPullRequestReviewContributions

      contributionCalendar {
        totalContributions

        weeks {
          contributionDays {
            date
            weekday
            contributionCount
            contributionLevel
          }
        }
      }
    }
  }
}
"""


# Retrieve public, owned, non-fork repositories in pages of 20.
LANGUAGES_QUERY = """
query ($login: String!, $cursor: String) {
  user(login: $login) {
    repositories(
      first: 20
      after: $cursor
      privacy: PUBLIC
      ownerAffiliations: OWNER
      isFork: false
    ) {
      pageInfo {
        hasNextPage
        endCursor
      }

      nodes {
        name

        languages(
          first: 100
          orderBy: {
            field: SIZE
            direction: DESC
          }
        ) {
          totalSize

          edges {
            size

            node {
              name
              color
            }
          }
        }
      }
    }
  }
}
"""


# GitHub API
# Send an authenticated GraphQL request and return its data payload.
def graphql_request(query, variables):
    # Encode the GraphQL query and variables as a JSON request body.
    payload = json.dumps({
        "query": query,
        "variables": variables
    }).encode("utf-8")

    # Authenticate the request using the token supplied by GitHub Actions.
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

    # Limit network waiting time and decode the JSON response.
    with urllib.request.urlopen(
        request,
        timeout=30
    ) as response:
        result = json.load(response)

    # GraphQL can return errors even when the HTTP request succeeds.
    if result.get("errors"):
        raise RuntimeError(result["errors"])

    return result["data"]


# Fetch profile counters and contribution history for the configured user.
def fetch_stats():
    data = graphql_request(
        QUERY,
        {"login": USERNAME}
    )

    user = data["user"]

    if user is None:
        raise RuntimeError("GitHub user not found")

    return user


# Aggregate language sizes across all matching repository pages.
def fetch_languages():
    languages = {}

    # A null cursor starts pagination at the first repository page.
    cursor = None

    # Continue until GitHub reports that no repository pages remain.
    while True:
        data = graphql_request(
            LANGUAGES_QUERY,
            {
                "login": USERNAME,
                "cursor": cursor
            }
        )

        user = data["user"]

        if user is None:
            raise RuntimeError("GitHub user not found")

        repositories = user["repositories"]

        for repository in repositories["nodes"]:
            if repository is None:
                continue

            repository_languages = repository["languages"]

            if not repository_languages:
                continue

            # Track the language bytes represented by the returned edges.
            counted_size = 0

            for edge in repository_languages["edges"]:
                name = edge["node"]["name"]
                color = edge["node"]["color"]
                size = edge["size"]

                counted_size += size

                # Initialize each language once and accumulate its size across repositories.
                if name not in languages:
                    languages[name] = {
                        "size": 0,
                        "color": color or MUTED
                    }

                languages[name]["size"] += size

            # Account for languages beyond the query limit.
            remaining = (
                repository_languages["totalSize"]
                - counted_size
            )

            if remaining > 0:
                if "Other" not in languages:
                    languages["Other"] = {
                        "size": 0,
                        "color": MUTED
                    }

                languages["Other"]["size"] += remaining

        # Read pagination metadata before requesting the next page.
        page_info = repositories["pageInfo"]

        if not page_info["hasNextPage"]:
            break

        cursor = page_info["endCursor"]

    return languages


# Shared SVG components
# Build the shared SVG frame, terminal prompt and heading.
def svg_start(height, command, title):
    # Escape dynamic text so it remains valid XML.
    prompt = escape(
        f"{USERNAME.lower()}@github:~$ "
    )

    return f"""
<svg xmlns="http://www.w3.org/2000/svg"
     width="800" height="{height}"
     viewBox="0 0 800 {height}">

  <title>{escape(title)}</title>

  <rect x="1" y="1"
        width="798" height="{height - 2}"
        rx="10"
        fill="{BACKGROUND}"
        stroke="{BORDER}"/>

  <g font-family="Consolas, 'Courier New', monospace"
     font-size="13">

    <text x="26" y="30" fill="{PRIMARY}">{prompt}<tspan fill="{TEXT}">{escape(command)}</tspan></text>

    <path d="M26 45 H774" stroke="{BORDER}"/>
"""


# Append source metadata and close the shared SVG structure.
def svg_end(height, source):
    footer = escape(
        f"{source} / UPDATED: {UPDATED}"
    )

    return f"""
    <text x="26" y="{height - 16}"
          font-size="10"
          fill="{MUTED}">
      {footer}
    </text>

  </g>

</svg>
"""


# Write a generated SVG asset using UTF-8 encoding.
def save_svg(filename, content):
    # Create the output directory if it does not already exist.
    ASSETS.mkdir(
        parents=True,
        exist_ok=True
    )

    output = ASSETS / filename

    output.write_text(
        content.strip() + "\n",
        encoding="utf-8"
    )

    print(f"Generated: {output}")


# Render a reusable metric card at the specified coordinates.
def render_card(x, y, label, value):
    return f"""
    <rect x="{x}" y="{y}"
          width="242" height="78"
          rx="6"
          fill="{CARD_BACKGROUND}"
          stroke="{BORDER}"/>

    <text x="{x + 16}" y="{y + 23}"
          font-size="11"
          fill="{MUTED}">
      {escape(str(label))}
    </text>

    <text x="{x + 16}" y="{y + 58}"
          font-size="28"
          font-weight="bold"
          fill="{PRIMARY}">
      {escape(str(value))}
    </text>
"""


# Activity calculations
# Extract the contribution calendar from the user response.
def get_calendar(user):
    collection = user["contributionsCollection"]

    return collection["contributionCalendar"]


# Flatten weekly calendar entries into a chronological list.
def get_days(calendar):
    days = []

    for week in calendar["weeks"]:
        for day in week["contributionDays"]:
            days.append(day)

    # Sort by ISO date to ensure chronological streak calculations.
    days.sort(
        key=lambda day: day["date"]
    )

    return days


# Return the longest consecutive active-day streak and total active days.
def calculate_streaks(days):
    longest = 0
    current = 0
    active_days = 0
    previous_date = None

    for day in days:
        day_date = date.fromisoformat(day["date"])
        count = day["contributionCount"]

        # A missing calendar date interrupts a consecutive-day streak.
        if previous_date is not None:
            if day_date != previous_date + timedelta(days=1):
                current = 0

        # Count active days and extend the current streak only when contributions exist.
        if count > 0:
            active_days += 1
            current += 1

            longest = max(longest, current)

        else:
            current = 0

        previous_date = day_date

    return longest, active_days


# General statistics
# Render the nine-card profile statistics dashboard.
def generate_stats_svg(user):
    collection = user["contributionsCollection"]
    calendar = get_calendar(user)

    days = get_days(calendar)

    longest, active_days = calculate_streaks(days)

    # Combine annual activity metrics with current profile totals.
    statistics = [
        (
            "CONTRIBUTIONS",
            f'{calendar["totalContributions"]:,}'
        ),
        (
            "COMMITS",
            f'{collection["totalCommitContributions"]:,}'
        ),
        (
            "PULL REQUESTS",
            collection["totalPullRequestContributions"]
        ),
        (
            "ISSUES",
            collection["totalIssueContributions"]
        ),
        (
            "CODE REVIEWS",
            collection["totalPullRequestReviewContributions"]
        ),
        (
            "PUBLIC REPOSITORIES",
            user["repositories"]["totalCount"]
        ),
        (
            "FOLLOWERS",
            user["followers"]["totalCount"]
        ),
        (
            "LONGEST STREAK",
            f"{longest}d"
        ),
        (
            "ACTIVE DAYS",
            active_days
        )
    ]

    height = 375

    svg = svg_start(
        height,
        "git stats --summary",
        "GitHub activity statistics"
    )

    for index, item in enumerate(statistics):
        label, value = item

        # Convert the card index into a three-column grid position.
        column = index % 3
        row = index // 3

        x = 26 + column * 253
        y = 62 + row * 91

        svg += render_card(
            x, y, label, value
        )

    svg += svg_end(
        height,
        "SOURCE: GITHUB API"
    )

    return svg


# Contribution calendar
# Return the theme color for a GitHub contribution level.
def get_activity_color(level):
    # Translate GitHub contribution-level enums into palette indices.
    levels = {
        "NONE": 0,
        "FIRST_QUARTILE": 1,
        "SECOND_QUARTILE": 2,
        "THIRD_QUARTILE": 3,
        "FOURTH_QUARTILE": 4
    }

    index = levels.get(level, 0)

    return ACTIVITY_COLORS[index]


# Render the annual contribution heatmap and intensity legend.
def generate_activity_svg(user):
    calendar = get_calendar(user)
    weeks = calendar["weeks"]

    height = 275

    svg = svg_start(
        height,
        "git activity --year",
        "GitHub contribution calendar"
    )

    total = calendar["totalContributions"]

    svg += f"""
    <text x="26" y="72"
          fill="{TEXT}">
      {total:,} contributions / Past year
    </text>
"""

    start_x = 65
    start_y = 112

    # Fit all returned weeks within the available horizontal space.
    step = min(
        13.4,
        709 / max(len(weeks), 1)
    )

    # Leave a gap between adjacent calendar cells.
    cell_size = step - 3

    # Track month labels to avoid duplicates and overlapping text.
    last_month = None
    last_label_x = -100

    for week_index, week in enumerate(weeks):
        # Each week occupies one column in the calendar.
        x = start_x + week_index * step

        days = week["contributionDays"]

        if not days:
            continue

        first_date = date.fromisoformat(
            days[0]["date"]
        )

        month = first_date.month

        # Draw a month label only when the month changes and enough space remains.
        if month != last_month:
            if x - last_label_x >= 32:
                if x <= 750:
                    svg += f"""
    <text x="{x:.2f}" y="102"
          font-size="10"
          fill="{MUTED}">
      {MONTHS[month - 1]}
    </text>
"""

                    last_label_x = x

            last_month = month

        for day in days:
            weekday = day["weekday"]

            # Use the API weekday index to place Sunday through Saturday vertically.
            y = start_y + weekday * step

            count = day["contributionCount"]
            day_date = day["date"]

            color = get_activity_color(
                day["contributionLevel"]
            )

            # Include the date and contribution count as SVG title metadata.
            tooltip = escape(
                f"{day_date}: {count} contributions"
            )

            svg += f"""
    <rect x="{x:.2f}" y="{y:.2f}"
          width="{cell_size:.2f}"
          height="{cell_size:.2f}"
          rx="2"
          fill="{color}">
      <title>{tooltip}</title>
    </rect>
"""

    # Label alternating weekdays to keep the calendar compact.
    weekday_labels = [
        ("Mon", 1),
        ("Wed", 3),
        ("Fri", 5)
    ]

    for label, weekday in weekday_labels:
        y = start_y + weekday * step + 8

        svg += f"""
    <text x="26" y="{y:.2f}"
          font-size="10"
          fill="{MUTED}">
      {label}
    </text>
"""

    svg += f"""
    <text x="620" y="234"
          font-size="10"
          fill="{MUTED}">
      Less
    </text>
"""

    # Draw the five-level contribution intensity legend.
    for index, color in enumerate(ACTIVITY_COLORS):
        x = 655 + index * 16

        svg += f"""
    <rect x="{x}" y="224"
          width="12" height="12"
          rx="2"
          fill="{color}"/>
"""

    svg += f"""
    <text x="774" y="234"
          font-size="10"
          text-anchor="end"
          fill="{MUTED}">
      More
    </text>
"""

    svg += svg_end(
        height,
        "SOURCE: GITHUB API"
    )

    return svg


# Programming languages
# Render language usage as horizontal percentage bars.
def generate_languages_svg(languages):
    # Use total language bytes as the denominator for percentage calculations.
    total_size = sum(
        item["size"]
        for item in languages.values()
    )

    # Order languages by descending repository byte count.
    sorted_languages = sorted(
        languages.items(),
        key=lambda item: item[1]["size"],
        reverse=True
    )

    # Display the seven most-used languages.
    visible = sorted_languages[:7]

    # Group languages outside the displayed top seven into one row.
    other_size = sum(
        item[1]["size"]
        for item in sorted_languages[7:]
    )

    if other_size > 0:
        visible.append(
            (
                "Remaining",
                {
                    "size": other_size,
                    "color": MUTED
                }
            )
        )

    # Adjust the SVG height to the number of language rows.
    height = max(
        140,
        95 + len(visible) * 32
    )

    svg = svg_start(
        height,
        "git languages --distribution",
        "Programming language distribution"
    )

    # Handle empty repositories without dividing by zero.
    if total_size == 0:
        svg += f"""
    <text x="26" y="85" fill="{MUTED}">
      No language data available.
    </text>
"""

    else:
        for index, item in enumerate(visible):
            name, info = item

            percentage = (
                info["size"] / total_size * 100
            )

            color = info["color"]

            y = 65 + index * 32

            # Scale the filled bar proportionally to the language percentage.
            bar_width = 530 * percentage / 100

            svg += f"""
    <text x="26" y="{y + 13}"
          fill="{TEXT}">
      {escape(name)}
    </text>

    <rect x="180" y="{y}"
          width="530" height="16"
          rx="3"
          fill="#152019"/>

    <rect x="180" y="{y}"
          width="{bar_width:.2f}" height="16"
          rx="3"
          fill="{color}"/>

    <text x="774" y="{y + 13}"
          text-anchor="end"
          fill="{TEXT}">
      {percentage:.1f}%
    </text>
"""

    svg += svg_end(
        height,
        "PUBLIC NON-FORK REPOS / LANGUAGE BYTES"
    )

    return svg


# Entry point
# Fetch data, render all SVG components and save the resulting assets.
def main():
    print(f"Fetching statistics for {USERNAME}...")

    user = fetch_stats()

    print("Fetching programming languages...")

    languages = fetch_languages()

    # Render all components before writing files.
    outputs = {
        "stats.svg": generate_stats_svg(user),
        "activity.svg": generate_activity_svg(user),
        "languages.svg": generate_languages_svg(languages)
    }

    # Write the rendered assets only after all components have been generated.
    for filename, content in outputs.items():
        save_svg(filename, content)

    print("Profile statistics updated successfully.")


# Run the generator only when this module is executed directly.
if __name__ == "__main__":
    main()
