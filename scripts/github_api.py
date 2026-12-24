import os
import json
import re
import urllib.request
import urllib.error

from urllib.parse import quote, urlencode


# GitHub REST API configuration.
API_URL = "https://api.github.com"

TOKEN = os.getenv("GITHUB_TOKEN", "")

USERNAME = os.getenv(
    "PROFILE_USERNAME",
    "Goose19"
)


class GitHubAPIError(RuntimeError):
    """Represent an unsuccessful GitHub API request."""

    def __init__(self, status, message):
        self.status = status
        super().__init__(message)


# Send a request to the GitHub REST API.
def api_get(path, params=None):
    url = f"{API_URL}{path}"

    if params:
        url += "?" + urlencode(params)

    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "Goose19-Profile",
        "X-GitHub-Api-Version": "2022-11-28"
    }

    if TOKEN:
        headers["Authorization"] = f"Bearer {TOKEN}"

    request = urllib.request.Request(
        url,
        headers=headers,
        method="GET"
    )

    try:
        with urllib.request.urlopen(
            request,
            timeout=30
        ) as response:
            return json.load(response)

    except urllib.error.HTTPError as error:
        raise GitHubAPIError(
            error.code,
            f"GitHub API returned HTTP {error.code}"
        ) from error

    except (OSError, ValueError) as error:
        raise GitHubAPIError(
            0,
            "GitHub API connection or response error"
        ) from error


# Validate a repository identifier before building an API path.
def repository_path(repository):
    pattern = r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+"

    if not re.fullmatch(pattern, repository):
        raise ValueError("Invalid repository identifier")

    owner, name = repository.split("/")

    owner = quote(owner, safe="")
    name = quote(name, safe="")

    return f"/repos/{owner}/{name}"


# Retrieve repository metadata.
# Private repositories must never be published in profile assets.
def fetch_repository(repository):
    data = api_get(
        repository_path(repository)
    )

    if data.get("private") is not False:
        return None

    if data.get("visibility") != "public":
        return None

    return data


# Retrieve public repositories owned by the profile user.
def fetch_public_repositories():
    repositories = []
    page = 1

    username = quote(USERNAME, safe="")

    while True:
        data = api_get(
            f"/users/{username}/repos",
            {
                "type": "owner",
                "sort": "pushed",
                "direction": "desc",
                "per_page": 100,
                "page": page
            }
        )

        for repository in data:
            if repository.get("private") is not False:
                continue

            if repository.get("fork"):
                continue

            repositories.append(repository)

        if len(data) < 100:
            break

        page += 1

    return repositories


# Retrieve the latest stable published release.
def fetch_latest_release(repository):
    path = repository_path(repository)

    try:
        release = api_get(
            f"{path}/releases/latest"
        )

    except GitHubAPIError as error:
        if error.status == 404:
            return None

        raise

    if release.get("draft"):
        return None

    if release.get("prerelease"):
        return None

    return release


# Retrieve the most recent repository tag.
def fetch_latest_tag(repository):
    path = repository_path(repository)

    tags = api_get(
        f"{path}/tags",
        {
            "per_page": 1
        }
    )

    if not tags:
        return None

    return tags[0]


# Retrieve recent public GitHub events.
def fetch_public_activity():
    username = quote(USERNAME, safe="")

    events = api_get(
        f"/users/{username}/events/public",
        {
            "per_page": 100
        }
    )

    public_events = []

    for event in events:
        if event.get("public") is not True:
            continue

        public_events.append(event)

    return public_events


# Retrieve recent workflow runs from the default branch.
def fetch_workflow_runs(repository, branch=None):
    path = repository_path(repository)

    params = {
        "per_page": 100
    }

    if branch:
        params["branch"] = branch

    data = api_get(
        f"{path}/actions/runs",
        params
    )

    return data.get("workflow_runs", [])


# Count open issues without including pull requests.
def fetch_open_issue_count(repository):
    query = f"repo:{repository} is:issue is:open"

    data = api_get(
        "/search/issues",
        {
            "q": query,
            "per_page": 1
        }
    )

    if data.get("incomplete_results"):
        return None

    return data.get("total_count")