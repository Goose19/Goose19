import json

from pathlib import Path
from datetime import datetime, timezone
from xml.sax.saxutils import escape
from xml.etree import ElementTree

from github_api import (
    USERNAME,
    GitHubAPIError,
    fetch_repository,
    fetch_public_repositories,
    fetch_latest_release,
    fetch_latest_tag,
    fetch_public_activity,
    fetch_workflow_runs,
    fetch_open_issue_count
)



# Configuration
ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "assets"
CONFIG = ROOT / "config" / "projects.json"

NOW = datetime.now(timezone.utc)
UPDATED = NOW.strftime("%Y-%m-%d %H:%M UTC")

PROFILE_REPOSITORY = f"{USERNAME}/{USERNAME}"

WIDTH = 800

BACKGROUND = "#090d0b"
CARD_BACKGROUND = "#0d1510"
BORDER = "#26382c"

PRIMARY = "#39d353"
TEXT = "#b4c6b8"
MUTED = "#799480"

BLUE = "#58a6ff"
YELLOW = "#e3b341"
RED = "#f85149"

FONT = "Consolas, 'Courier New', monospace"

WARNINGS = []

# Project lifecycle colors are independent of GitHub activity.
STAGE_COLORS = {
    "DEVELOPMENT": PRIMARY,
    "MAINTENANCE": YELLOW,
    "TEAM PROJECT": BLUE,
    "RELEASED": PRIMARY,
    "PLANNED": MUTED,
    "ARCHIVED": MUTED
}



# Utility functions
# Escape dynamic text before inserting it into SVG markup.
def xml(value):
    return escape(str(value))


# Limit text length to prevent overflowing SVG elements.
def truncate(value, limit):
    value = str(value or "")

    if len(value) <= limit:
        return value

    return value[:limit - 3] + "..."


# Convert GitHub timestamps to timezone-aware datetime objects.
def parse_date(value):
    if not value:
        return None

    try:
        timestamp = datetime.fromisoformat(
            value.replace("Z", "+00:00")
        )

        if timestamp.tzinfo is None:
            timestamp = timestamp.replace(
                tzinfo=timezone.utc
            )

        return timestamp

    except ValueError:
        return None


# Format a GitHub timestamp for display.
def format_date(value):
    timestamp = parse_date(value)

    if timestamp is None:
        return "N/A"

    return timestamp.strftime("%Y-%m-%d")


# Convert a timestamp into a human-readable activity age.
def relative_date(value):
    timestamp = parse_date(value)

    if timestamp is None:
        return "Unknown"

    seconds = max(
        0,
        int((NOW - timestamp).total_seconds())
    )

    if seconds < 60:
        return "Just now"

    if seconds < 3600:
        return f"{seconds // 60}m ago"

    if seconds < 86400:
        return f"{seconds // 3600}h ago"

    return f"{seconds // 86400}d ago"


# Execute optional API requests without stopping generation.
def safe_request(function, *args, default=None):
    try:
        return function(*args)

    except (GitHubAPIError, ValueError) as error:
        message = f"{function.__name__}: {error}"

        WARNINGS.append(message)

        print(f"[WARN] {message}")

        return default


# Load project configuration.
def load_config():
    with CONFIG.open("r", encoding="utf-8") as file:
        return json.load(file)



# SVG rendering helpers
# Create an SVG document with a terminal background.
def svg_document(height, title):
    return f"""
<svg xmlns="http://www.w3.org/2000/svg"
     width="{WIDTH}"
     height="{height}"
     viewBox="0 0 {WIDTH} {height}">

    <title>{xml(title)}</title>

    <rect x="1" y="1"
          width="{WIDTH - 2}"
          height="{height - 2}"
          rx="10"
          fill="{BACKGROUND}"
          stroke="{BORDER}"/>

    <g font-family="{FONT}"
       font-size="13">
"""


# Create a terminal window with a command header.
def svg_start(height, command, title):
    svg = svg_document(height, title)

    svg += f"""
        <text x="26" y="30" fill="{PRIMARY}">
            {xml(USERNAME.lower())}@github:~$
            <tspan fill="{TEXT}">{xml(command)}</tspan>
        </text>

        <path d="M26 45 H774"
              stroke="{BORDER}"/>
"""

    return svg


# Close the SVG document.
def svg_end():
    return """
    </g>
</svg>
"""


# Render a single SVG text element.
def svg_text(
    x,
    y,
    value,
    color=TEXT,
    size=13,
    weight="normal",
    anchor="start"
):
    return f"""
    <text x="{x}"
          y="{y}"
          fill="{color}"
          font-size="{size}"
          font-weight="{weight}"
          text-anchor="{anchor}">
        {xml(value)}
    </text>
"""


# Render a rectangular terminal card.
def svg_card(x, y, width, height):
    return f"""
    <rect x="{x}"
          y="{y}"
          width="{width}"
          height="{height}"
          rx="6"
          fill="{CARD_BACKGROUND}"
          stroke="{BORDER}"/>
"""


# Render a horizontal separator.
def svg_line(y):
    return f"""
    <path d="M26 {y} H774"
          stroke="{BORDER}"/>
"""


# Render a footer with the snapshot timestamp.
def svg_footer(height, message):
    return (
        svg_line(height - 36)
        + svg_text(
            26,
            height - 15,
            message,
            MUTED,
            11
        )
        + svg_text(
            774,
            height - 15,
            UPDATED,
            MUTED,
            10,
            anchor="end"
        )
    )


# Render an empty or unavailable data state.
def svg_empty(y, message):
    return (
        svg_card(26, y, 748, 48)
        + svg_text(
            42,
            y + 29,
            message,
            MUTED,
            12
        )
    )


# Render a terminal folder icon.
def svg_folder(x, y):
    return f"""
    <g transform="translate({x} {y})"
       stroke="{PRIMARY}"
       stroke-width="1.5"
       stroke-linejoin="round"
       fill="none">

        <path d="M0 7 V0 H11 L16 5 H29 V22 H0 Z"/>

    </g>
"""


# Validate XML before writing an SVG file.
def save_svg(filename, content):
    ElementTree.fromstring(content)

    ASSETS.mkdir(
        parents=True,
        exist_ok=True
    )

    destination = ASSETS / filename

    temporary = destination.with_suffix(
        ".svg.tmp"
    )

    temporary.write_text(
        content.strip() + "\n",
        encoding="utf-8"
    )

    temporary.replace(destination)

    print(f"[OK] Generated {filename}")



# Project activity
# Determine repository activity using the last push timestamp.
def calculate_status(repository, thresholds):
    if repository is None:
        return "UNAVAILABLE", MUTED

    if repository.get("archived"):
        return "ARCHIVED", MUTED

    if repository.get("disabled"):
        return "DISABLED", RED

    timestamp = parse_date(
        repository.get("pushed_at")
    )

    if timestamp is None:
        return "UNKNOWN", MUTED

    days = max(
        0,
        (NOW - timestamp).days
    )

    active_days = thresholds.get(
        "active_days",
        7
    )

    inactive_days = thresholds.get(
        "inactive_days",
        30
    )

    if days < active_days:
        return "ACTIVE", PRIMARY

    if days < inactive_days:
        return "IDLE", BLUE

    return "INACTIVE", YELLOW


# Collect public repository data for configured projects.
def collect_projects(config):
    projects = []

    thresholds = config.get(
        "activity_thresholds",
        {}
    )

    for source in config["projects"]:
        project = dict(source)

        repository_name = project.get("repository")

        repository = None
        release = None
        tag = None

        if repository_name:
            repository = safe_request(
                fetch_repository,
                repository_name
            )

        # Never publish metadata from private repositories.
        if repository is not None:
            if repository.get("private", False):
                repository = None

        # Retrieve release information only for public repositories.
        if repository is not None:
            release = safe_request(
                fetch_latest_release,
                repository_name
            )

            if release is None:
                tag = safe_request(
                    fetch_latest_tag,
                    repository_name
                )

        version = project.get("version")
        version_source = "CONFIG"

        if release:
            version = release.get("tag_name")
            version_source = "RELEASE"

        elif tag:
            version = tag.get("name")
            version_source = "TAG"

        if not version:
            version = "N/A"
            version_source = "NONE"

        status, color = calculate_status(
            repository,
            thresholds
        )

        # Projects without a public repository are not inactive.
        if not repository_name:
            status = "UNMONITORED"
            color = MUTED

        project["repository_data"] = repository
        project["release"] = release
        project["version"] = version
        project["version_source"] = version_source
        project["status"] = status
        project["status_color"] = color

        projects.append(project)

    return projects



# Project portfolio
# Generate the shared project directory header.
def generate_projects_header_svg(projects):
    height = 88

    svg = svg_start(
        height,
        "ls -lah ~/projects",
        "Developer projects"
    )

    svg += svg_text(
        26,
        70,
        f"total {len(projects)} directories",
        MUTED,
        12
    )

    svg += svg_end()

    return svg


# Generate an independent project card.
def generate_project_card_svg(project):
    height = 116

    stage = project["stage"]

    stage_color = STAGE_COLORS.get(
        stage,
        MUTED
    )

    version = project.get("version")

    has_version = bool(
        version and version != "N/A"
    )

    repository = project.get(
        "repository_data"
    )

    has_repository = repository is not None

    svg = svg_document(
        height,
        project["name"]
    )

    # Main project card.
    svg += svg_card(
        26,
        7,
        748,
        102
    )

    # Folder icon.
    svg += svg_folder(42, 20)

    # Project name.
    svg += svg_text(
        84,
        36,
        truncate(project["name"], 40),
        PRIMARY,
        16,
        "bold"
    )

    # Project category.
    svg += svg_text(
        756,
        33,
        project["category"],
        MUTED,
        10,
        anchor="end"
    )

    # Project description.
    svg += svg_text(
        42,
        60,
        truncate(project["description"], 90),
        TEXT,
        13
    )

    # Technology stack.
    svg += svg_text(
        42,
        81,
        "STACK: " + project["stack"],
        MUTED,
        11
    )

    # Project lifecycle stage.
    svg += svg_text(
        42,
        99,
        stage,
        stage_color,
        11,
        "bold"
    )

    # Do not display missing versions.
    if has_version:
        svg += svg_text(
            756,
            81,
            "VERSION: " + truncate(version, 25),
            BLUE,
            11,
            anchor="end"
        )

    # The entire SVG is linked from README.md.
    if has_repository:
        svg += svg_text(
            756,
            99,
            "[ OPEN REPOSITORY ]",
            PRIMARY,
            11,
            "bold",
            "end"
        )

    svg += svg_end()

    return svg


# Generate the shared project directory footer.
def generate_projects_footer_svg(projects):
    height = 58

    linked = sum(
        project["repository_data"] is not None
        for project in projects
    )

    svg = svg_document(
        height,
        "Project directory summary"
    )

    svg += svg_line(12)

    message = (
        f"[ OK ] {len(projects)} projects indexed"
        f" / {linked} public repositories"
    )

    svg += svg_text(
        26,
        34,
        message,
        MUTED,
        11
    )

    svg += svg_text(
        774,
        34,
        UPDATED,
        MUTED,
        10,
        anchor="end"
    )

    svg += svg_end()

    return svg


# Generate all independent project portfolio assets.
def generate_project_assets(projects):
    assets = {}

    assets["projects-header.svg"] = (
        generate_projects_header_svg(projects)
    )

    for project in projects:
        project_id = project["id"]

        filename = f"project-{project_id}.svg"

        assets[filename] = (
            generate_project_card_svg(project)
        )

    assets["projects-footer.svg"] = (
        generate_projects_footer_svg(projects)
    )

    return assets



# HTOP-inspired project monitor
# Generate the dynamic project process table.
def generate_processes_svg(projects):
    height = 224 + len(projects) * 32

    active = sum(
        project["status"] == "ACTIVE"
        for project in projects
    )

    monitored = sum(
        project["repository_data"] is not None
        for project in projects
    )

    svg = svg_start(
        height,
        "htop --projects",
        "Project process monitor"
    )

    svg += svg_text(
        26,
        70,
        (
            f"Tasks: {len(projects)}"
            f" | Monitored: {monitored}"
            f" | Active: {active}"
        ),
        MUTED
    )

    svg += f"""
    <rect x="26" y="88"
          width="748"
          height="26"
          rx="3"
          fill="{PRIMARY}"/>
"""

    columns = [
        (40, "PID"),
        (98, "PROCESS"),
        (310, "STAGE"),
        (475, "LAST PUSH"),
        (635, "STATUS")
    ]

    for x, label in columns:
        svg += svg_text(
            x,
            105,
            label,
            BACKGROUND,
            11,
            "bold"
        )

    for index, project in enumerate(projects):
        y = 120 + index * 32

        if index % 2 == 0:
            svg += f"""
            <rect x="26"
                  y="{y}"
                  width="748"
                  height="28"
                  rx="2"
                  fill="{CARD_BACKGROUND}"/>
"""

        repository = project["repository_data"]

        pushed_at = None

        if repository:
            pushed_at = repository.get("pushed_at")

        stage_color = STAGE_COLORS.get(
            project["stage"],
            MUTED
        )

        svg += svg_text(
            40,
            y + 18,
            1001 + index,
            MUTED,
            11
        )

        svg += svg_text(
            98,
            y + 18,
            truncate(project["process"], 26),
            TEXT,
            11
        )

        svg += svg_text(
            310,
            y + 18,
            project["stage"],
            stage_color,
            11
        )

        last_push = "-"

        if pushed_at:
            last_push = relative_date(pushed_at)

        svg += svg_text(
            475,
            y + 18,
            last_push,
            MUTED,
            11
        )

        svg += svg_text(
            635,
            y + 18,
            project["status"],
            project["status_color"],
            11,
            "bold"
        )

    # Decorative HTOP function keys.
    keys = [
        "F1 Help",
        "F2 Setup",
        "F3 Search",
        "F5 Tree",
        "F6 Sort",
        "F10 Quit"
    ]

    for index, key in enumerate(keys):
        x = 26 + index * 125
        y = height - 75

        svg += f"""
        <rect x="{x}"
              y="{y}"
              width="119"
              height="23"
              rx="2"
              fill="#12281a"/>
"""

        svg += svg_text(
            x + 59.5,
            y + 15,
            key,
            PRIMARY,
            11,
            anchor="middle"
        )

    svg += svg_footer(
        height,
        "[ OK ] Repository activity snapshot."
    )

    svg += svg_end()

    return svg



# Repository statistics
# Combine public owned repositories with linked projects.
def collect_repositories(projects):
    repositories = safe_request(
        fetch_public_repositories,
        default=None
    )

    index = {}

    if repositories is not None:
        for repository in repositories:
            if repository.get("private", False):
                continue

            full_name = repository["full_name"]

            if full_name.lower() == PROFILE_REPOSITORY.lower():
                continue

            index[full_name.lower()] = repository

    for project in projects:
        repository = project["repository_data"]

        if repository is None:
            continue

        full_name = repository["full_name"]

        if full_name.lower() == PROFILE_REPOSITORY.lower():
            continue

        index[full_name.lower()] = repository

    result = list(index.values())

    result.sort(
        key=lambda repository: (
            repository.get("pushed_at") or ""
        ),
        reverse=True
    )

    return result


# Generate statistics for the eight most recently updated
# public repositories.
def generate_repositories_svg(repositories):
    visible = repositories[:8]

    height = 132 + max(
        1,
        len(visible)
    ) * 58

    svg = svg_start(
        height,
        "gh repo list --stats",
        "Public repository statistics"
    )

    svg += svg_text(
        26,
        68,
        (
            "PUBLIC REPOSITORIES | "
            f"Showing {len(visible)} of {len(repositories)}"
        ),
        MUTED,
        11
    )

    if not visible:
        svg += svg_empty(
            82,
            "No public repository data available."
        )

    for index, repository in enumerate(visible):
        y = 82 + index * 58

        full_name = repository["full_name"]

        issues = None

        if repository.get("has_issues"):
            issues = safe_request(
                fetch_open_issue_count,
                full_name
            )

        if issues is None:
            issues = "N/A"

        stars = repository.get(
            "stargazers_count",
            0
        )

        forks = repository.get(
            "forks_count",
            0
        )

        language = repository.get("language") or "N/A"

        svg += svg_card(
            26,
            y,
            748,
            50
        )

        svg += svg_text(
            42,
            y + 19,
            truncate(full_name, 60),
            PRIMARY,
            12,
            "bold"
        )

        svg += svg_text(
            756,
            y + 19,
            truncate(language, 16),
            BLUE,
            11,
            anchor="end"
        )

        details = (
            f"STARS: {stars}   "
            f"FORKS: {forks}   "
            f"ISSUES: {issues}"
        )

        svg += svg_text(
            42,
            y + 38,
            details,
            MUTED,
            11
        )

        svg += svg_text(
            756,
            y + 38,
            "PUSH: " + format_date(
                repository.get("pushed_at")
            ),
            MUTED,
            11,
            anchor="end"
        )

    svg += svg_footer(
        height,
        "Source: GitHub REST API"
    )

    svg += svg_end()

    return svg



# Recent public activity
# Convert supported GitHub events into displayable entries.
def describe_event(event):
    event_type = event.get("type")

    payload = event.get(
        "payload",
        {}
    )

    if event_type == "PushEvent":
        return (
            "PUSH",
            "Repository updated",
            PRIMARY
        )

    if event_type == "PullRequestEvent":
        action = payload.get(
            "action",
            "updated"
        )

        number = payload.get("number", "")

        return (
            "PULL REQUEST",
            f"PR #{number} {action}",
            BLUE
        )

    if event_type == "IssuesEvent":
        issue = payload.get("issue", {})

        number = issue.get("number", "")

        action = payload.get(
            "action",
            "updated"
        )

        return (
            "ISSUE",
            f"Issue #{number} {action}",
            YELLOW
        )

    if event_type == "IssueCommentEvent":
        return (
            "COMMENT",
            "Issue or pull request comment",
            MUTED
        )

    if event_type == "ReleaseEvent":
        release = payload.get("release", {})

        tag = release.get("tag_name", "")

        return (
            "RELEASE",
            f"Release {tag}",
            PRIMARY
        )

    if event_type == "CreateEvent":
        ref_type = payload.get(
            "ref_type",
            "reference"
        )

        return (
            "CREATE",
            f"Created {ref_type}",
            BLUE
        )

    if event_type == "ForkEvent":
        return (
            "FORK",
            "Repository forked",
            BLUE
        )

    if event_type == "WatchEvent":
        return (
            "STAR",
            "Repository starred",
            YELLOW
        )

    if event_type == "PullRequestReviewEvent":
        return (
            "REVIEW",
            "Pull request review",
            BLUE
        )

    return None


# Generate the recent public GitHub activity log.
def generate_recent_activity_svg():
    events = safe_request(
        fetch_public_activity,
        default=None
    )

    entries = []

    if events is not None:
        for event in events:
            if event.get("public") is False:
                continue

            repository = event.get(
                "repo",
                {}
            ).get("name", "")

            # Exclude profile automation activity.
            if repository.lower() == PROFILE_REPOSITORY.lower():
                continue

            description = describe_event(event)

            if description is None:
                continue

            label, details, color = description

            entries.append({
                "label": label,
                "details": details,
                "color": color,
                "repository": repository,
                "created_at": event.get("created_at")
            })

            if len(entries) >= 6:
                break

    height = 132 + max(
        1,
        len(entries)
    ) * 60

    svg = svg_start(
        height,
        "git log --recent",
        "Recent public GitHub activity"
    )

    svg += svg_text(
        26,
        68,
        "RECENT PUBLIC GITHUB EVENTS",
        MUTED,
        11
    )

    if not entries:
        message = "No recent public events."

        if events is None:
            message = "GitHub activity API unavailable."

        svg += svg_empty(
            82,
            message
        )

    for index, entry in enumerate(entries):
        y = 82 + index * 60

        svg += svg_card(
            26,
            y,
            748,
            52
        )

        svg += f"""
        <circle cx="43"
                cy="{y + 17}"
                r="4"
                fill="{entry['color']}"/>
"""

        svg += svg_text(
            56,
            y + 21,
            entry["label"],
            entry["color"],
            11,
            "bold"
        )

        svg += svg_text(
            756,
            y + 21,
            relative_date(entry["created_at"]),
            MUTED,
            11,
            anchor="end"
        )

        details = (
            entry["repository"]
            + " / "
            + entry["details"]
        )

        svg += svg_text(
            56,
            y + 40,
            truncate(details, 95),
            TEXT,
            11
        )

    svg += svg_footer(
        height,
        "Public events only"
    )

    svg += svg_end()

    return svg



# Project versions and releases
# Generate a list of known project versions and releases.
def generate_releases_svg(projects):
    visible = []

    # Do not display projects without version information.
    for project in projects:
        version = project.get("version")

        if not version or version == "N/A":
            continue

        visible.append(project)

    height = 132 + max(
        1,
        len(visible)
    ) * 68

    svg = svg_start(
        height,
        "gh release list",
        "Project releases and versions"
    )

    svg += svg_text(
        26,
        68,
        "LATEST STABLE RELEASES / VERSION TAGS",
        MUTED,
        11
    )

    if not visible:
        svg += svg_empty(
            82,
            "No published versions available."
        )

    for index, project in enumerate(visible):
        y = 82 + index * 68

        release = project.get("release")

        version = project["version"]
        source = project["version_source"]

        svg += svg_card(
            26,
            y,
            748,
            60
        )

        svg += svg_text(
            42,
            y + 22,
            truncate(project["name"], 50),
            PRIMARY,
            13,
            "bold"
        )

        svg += svg_text(
            756,
            y + 22,
            truncate(version, 28),
            BLUE,
            13,
            "bold",
            "end"
        )

        if release:
            name = release.get("name") or version

            published = format_date(
                release.get("published_at")
            )

            details = truncate(name, 60)

            metadata = f"RELEASE / {published}"

        elif source == "TAG":
            details = "Repository tag"
            metadata = "TAG"

        elif source == "CONFIG":
            details = "Manually configured version"
            metadata = "LOCAL"

        else:
            details = "Project version"
            metadata = "VERSION"

        svg += svg_text(
            42,
            y + 44,
            details,
            MUTED,
            11
        )

        svg += svg_text(
            756,
            y + 44,
            metadata,
            MUTED,
            10,
            anchor="end"
        )

    svg += svg_footer(
        height,
        "Release and version monitor"
    )

    svg += svg_end()

    return svg



# CI/CD monitoring
# Convert GitHub workflow states into terminal status labels.
def workflow_status(run):
    status = run.get("status")
    conclusion = run.get("conclusion")

    if status == "in_progress":
        return "RUNNING", YELLOW

    if status in (
        "queued",
        "requested",
        "waiting",
        "pending"
    ):
        return "QUEUED", BLUE

    if conclusion == "success":
        return "SUCCESS", PRIMARY

    if conclusion in (
        "failure",
        "timed_out",
        "startup_failure",
        "action_required"
    ):
        return "FAILED", RED

    if conclusion == "cancelled":
        return "CANCELLED", YELLOW

    if conclusion == "skipped":
        return "SKIPPED", MUTED

    if conclusion == "neutral":
        return "NEUTRAL", MUTED

    return "UNKNOWN", MUTED


# Collect the latest workflow run for each observed workflow.
def collect_ci_status(projects):
    entries = []

    for project in projects:
        repository = project["repository_data"]

        # Projects without public repositories are not monitored.
        if repository is None:
            continue

        full_name = repository["full_name"]

        branch = repository.get("default_branch")

        runs = safe_request(
            fetch_workflow_runs,
            full_name,
            branch,
            default=None
        )

        # Do not generate placeholder rows for unavailable data.
        if runs is None:
            continue

        if not runs:
            continue

        # Keep only the newest run of each workflow.
        runs.sort(
            key=lambda run: (
                run.get("created_at") or "",
                run.get("run_attempt") or 0
            ),
            reverse=True
        )

        latest = {}

        for run in runs:
            workflow_id = run.get("workflow_id")

            if workflow_id is None:
                continue

            if workflow_id not in latest:
                latest[workflow_id] = run

        # Limit the number of rows per project.
        for run in list(latest.values())[:3]:
            status, color = workflow_status(run)

            entries.append({
                "project": project["name"],
                "workflow": run.get("name", "Workflow"),
                "status": status,
                "color": color
            })

    return entries


# Generate the CI/CD status dashboard.
def generate_ci_svg(entries):
    height = 132 + max(
        1,
        len(entries)
    ) * 54

    svg = svg_start(
        height,
        "gh run list",
        "CI/CD workflow monitor"
    )

    svg += svg_text(
        26,
        68,
        "LATEST OBSERVED DEFAULT-BRANCH WORKFLOWS",
        MUTED,
        11
    )

    if not entries:
        svg += svg_empty(
            82,
            "No public workflow runs available."
        )

    for index, entry in enumerate(entries):
        y = 82 + index * 54

        svg += svg_card(
            26,
            y,
            748,
            46
        )

        svg += svg_text(
            42,
            y + 18,
            truncate(entry["project"], 60),
            TEXT,
            12,
            "bold"
        )

        svg += svg_text(
            42,
            y + 35,
            truncate(entry["workflow"], 75),
            MUTED,
            11
        )

        svg += f"""
        <circle cx="641"
                cy="{y + 23}"
                r="4"
                fill="{entry['color']}"/>
"""

        svg += svg_text(
            756,
            y + 27,
            entry["status"],
            entry["color"],
            12,
            "bold",
            "end"
        )

    svg += svg_footer(
        height,
        "GitHub Actions snapshot"
    )

    svg += svg_end()

    return svg



# Animated terminal status
# Generate an animated terminal status indicator.
def generate_live_status_svg(projects, repositories):
    height = 180

    active = sum(
        project["status"] == "ACTIVE"
        for project in projects
    )

    linked = sum(
        project["repository_data"] is not None
        for project in projects
    )

    if WARNINGS:
        state = "PARTIAL DATA"
        color = YELLOW

    else:
        state = "SYNC COMPLETE"
        color = PRIMARY

    svg = svg_start(
        height,
        "systemctl status profile-monitor",
        "Profile monitor status"
    )

    # Animated status indicator.
    svg += f"""
    <circle cx="36"
            cy="70"
            r="5"
            fill="{color}">

        <animate attributeName="opacity"
                 values="1;0.35;1"
                 dur="2s"
                 repeatCount="indefinite"/>
    </circle>

    <circle cx="36"
            cy="70"
            r="5"
            fill="none"
            stroke="{color}">

        <animate attributeName="r"
                 values="5;11"
                 dur="2s"
                 repeatCount="indefinite"/>

        <animate attributeName="opacity"
                 values="0.7;0"
                 dur="2s"
                 repeatCount="indefinite"/>
    </circle>
"""

    svg += svg_text(
        54,
        75,
        state,
        color,
        14,
        "bold"
    )

    counters = [
        ("PROJECTS", len(projects)),
        ("MONITORED", linked),
        ("ACTIVE", active),
        ("PUBLIC REPOS", len(repositories))
    ]

    for index, counter in enumerate(counters):
        label, value = counter

        x = 26 + index * 190

        svg += svg_card(
            x,
            91,
            178,
            43
        )

        svg += svg_text(
            x + 12,
            108,
            label,
            MUTED,
            10
        )

        svg += svg_text(
            x + 166,
            124,
            value,
            PRIMARY,
            19,
            "bold",
            "end"
        )

    svg += svg_footer(
        height,
        "Scheduled snapshot / 24h"
    )

    svg += svg_end()

    return svg



# Application entry point
def main():
    print("[INFO] Starting Live Terminal generator")

    config = load_config()

    print("[INFO] Collecting project metadata")

    projects = collect_projects(config)

    print("[INFO] Collecting public repositories")

    repositories = collect_repositories(
        projects
    )

    print("[INFO] Collecting CI/CD data")

    ci_entries = collect_ci_status(
        projects
    )

    print("[INFO] Rendering SVG assets")

    # Generate independent project portfolio cards.
    assets = generate_project_assets(projects)

    # Generate the remaining Live Terminal components.
    assets.update({
        "processes.svg": generate_processes_svg(
            projects
        ),

        "repositories.svg": generate_repositories_svg(
            repositories
        ),

        "recent-activity.svg": generate_recent_activity_svg(),

        "releases.svg": generate_releases_svg(
            projects
        ),

        "ci-status.svg": generate_ci_svg(
            ci_entries
        )
    })

    # Generate the status indicator last so that it includes
    # warnings produced by the other API requests.
    assets["live-status.svg"] = generate_live_status_svg(
        projects,
        repositories
    )

    # Validate all SVG documents before replacing any assets.
    for content in assets.values():
        ElementTree.fromstring(content)

    # Save validated SVG documents.
    for filename, content in assets.items():
        save_svg(
            filename,
            content
        )

    print(
        f"[INFO] Generated {len(assets)} SVG assets"
    )

    print(
        f"[INFO] API warnings: {len(WARNINGS)}"
    )

    print("[OK] Live Terminal generation completed")


if __name__ == "__main__":
    main()