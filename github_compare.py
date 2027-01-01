"""Fetch the same GitHub issues through REST and GraphQL, and compare the two.

Prints the 35 newest open issues of psf/requests from each API, with the number
of HTTP requests each side needed. The spec is docs/specs/github_compare.md.

Run as: python github_compare.py
The token comes from the GITHUB_TOKEN environment variable.

Exit codes:
0  Both sides fetched their issues, even if the lists don't match.
1  An API call failed.
2  GITHUB_TOKEN is not set.
"""

import logging
import os
import sys

import requests

REST_URL = "https://api.github.com/repos/psf/requests/issues"
GRAPHQL_URL = "https://api.github.com/graphql"

ISSUE_LIMIT = 35
PAGE_SIZE = 15
TIMEOUT_SECONDS = 10

# $pageSize and $cursor are filled in from the "variables" sent with the query.
# A null cursor means "start from the beginning".
GRAPHQL_QUERY = """
query($pageSize: Int!, $cursor: String) {
  repository(owner: "psf", name: "requests") {
    issues(
      first: $pageSize
      after: $cursor
      states: OPEN
      orderBy: {field: CREATED_AT, direction: DESC}
    ) {
      nodes { number title }
      pageInfo { endCursor hasNextPage }
    }
  }
}
"""


class ApiError(Exception):
    """An API call failed. The text names the side (REST or GraphQL) and the reason."""

    def __init__(self, side, reason):
        super().__init__(f"{side} failed: {reason}")


def error_message(response):
    """Return the API's own explanation of an error response."""
    try:
        return response.json()["message"]
    except (ValueError, KeyError, TypeError):
        # The body isn't JSON, or has no "message". Fall back to the standard
        # text for the status code, such as "Bad Gateway".
        return response.reason


def send(side, method, url, token, **kwargs):
    """Send one request and return the response, or raise ApiError if it fails.

    Both sides use this, so the token, timeout and error handling are the same.
    """
    headers = {"Authorization": f"Bearer {token}"}
    try:
        response = requests.request(
            method, url, headers=headers, timeout=TIMEOUT_SECONDS, **kwargs
        )
    # Timeout must come first: it is a kind of RequestException, so the second
    # "except" would catch it too.
    except requests.Timeout as error:
        raise ApiError(side, f"timeout, no answer within {TIMEOUT_SECONDS} seconds") from error
    except requests.RequestException as error:
        # No usable response: DNS failure, connection refused, TLS certificate error.
        raise ApiError(side, f"connection error: {error}") from error

    if not 200 <= response.status_code < 300:
        raise ApiError(side, f"{response.status_code} {error_message(response)}")
    return response


def fetch_rest(token):
    """Return the newest open issues from REST, and how many requests it took."""
    issues = []
    request_count = 0
    url = REST_URL
    params = {"state": "open", "sort": "created", "direction": "desc", "per_page": PAGE_SIZE}

    # Stop when there is no next page, or when there are enough issues.
    while url and len(issues) < ISSUE_LIMIT:
        response = send("REST", "GET", url, token, params=params)
        request_count += 1
        # The REST list includes pull requests. Only they have a "pull_request" field.
        issues += [item for item in response.json() if "pull_request" not in item]
        # requests reads the Link header into .links. The last page has no "next".
        url = response.links.get("next", {}).get("url")
        # The next URL already contains the parameters, so don't send them twice.
        params = None

    # The last page can take the list past 35, so cut off the extra issues.
    return issues[:ISSUE_LIMIT], request_count


def fetch_graphql(token):
    """Return the newest open issues from GraphQL, and how many requests it took."""
    issues = []
    request_count = 0
    cursor = None
    has_next_page = True

    while has_next_page and len(issues) < ISSUE_LIMIT:
        variables = {"pageSize": PAGE_SIZE, "cursor": cursor}
        body = {"query": GRAPHQL_QUERY, "variables": variables}
        response = send("GraphQL", "POST", GRAPHQL_URL, token, json=body)
        request_count += 1

        result = response.json()
        # GraphQL reports problems in the body, even when the status is 200.
        if result.get("errors"):
            raise ApiError("GraphQL", result["errors"][0]["message"])

        page = result["data"]["repository"]["issues"]
        issues += page["nodes"]
        # The cursor marks the end of this page. The next request starts after it.
        cursor = page["pageInfo"]["endCursor"]
        has_next_page = page["pageInfo"]["hasNextPage"]

    return issues[:ISSUE_LIMIT], request_count


def print_side(name, issues, request_count):
    """Print one side's heading and issues, followed by a blank line."""
    print(f"{name} ({request_count} requests)")
    for issue in issues:
        print(f"#{issue['number']}  {issue['title']}")
    print()


def main():
    """Run the comparison and return the exit code."""
    # Errors and warnings go to stderr through logging. Results go to stdout.
    logging.basicConfig(format="%(levelname)s: %(message)s")
    # Print "?" for a character the output can't show, instead of crashing. This
    # matters on Windows when the output is sent to a file.
    sys.stdout.reconfigure(errors="replace")

    # strip() removes a stray newline or space from pasting. With one left in,
    # requests would raise an error that contains the token.
    token = os.environ.get("GITHUB_TOKEN", "").strip()
    if not token:
        logging.error("GITHUB_TOKEN is not set.")
        return 2

    try:
        # Print REST before starting GraphQL, so it stays on screen if GraphQL fails.
        rest_issues, rest_count = fetch_rest(token)
        print_side("REST", rest_issues, rest_count)
        graphql_issues, graphql_count = fetch_graphql(token)
        print_side("GraphQL", graphql_issues, graphql_count)
    except ApiError as error:
        logging.error(error)
        return 1

    # Compare the issue numbers, in order.
    rest_numbers = [issue["number"] for issue in rest_issues]
    graphql_numbers = [issue["number"] for issue in graphql_issues]
    if rest_numbers == graphql_numbers:
        print("Lists match: yes")
    else:
        logging.warning("The lists differ. This is a warning, not an error.")
        print("Lists match: no")
    return 0


if __name__ == "__main__":
    sys.exit(main())
