"""Tests for github_compare.py, one per acceptance test in docs/specs/github_compare.md.

No test reaches the real GitHub API: FakeGitHub answers every request.

How the file is organised:
1. Helpers that build fake issues, pages and HTTP responses.
2. FakeGitHub, which plays the part of GitHub's REST and GraphQL APIs.
3. The `github` fixture, which swaps the real network for FakeGitHub.
4. Helpers that read what the tool printed.
5. The tests, numbered like the acceptance tests in the spec.

Every test has the same three steps, separated by blank lines:
1. Set up what the fake GitHub will answer.
2. Run the tool by calling main(), and check the exit code it returns.
3. Check what was printed, what was logged, and which requests were sent.

Three pytest fixtures are used. A test gets one by naming it as a parameter:
- monkeypatch: changes something for one test, then puts it back afterwards.
- capsys: captures what is printed to the screen (.out is stdout, .err is stderr).
- caplog: captures what is logged with the logging module.

The tool prints its results and logs its errors and warnings, so the tests look
for results in capsys and for messages in caplog.
"""

import json
import logging
from urllib.parse import parse_qs, urlsplit

import pytest
import requests

import github_compare

# A made-up token. Test 09 searches the output for this exact text.
TOKEN = "test-token-123"

# The address of the first REST request.
REST_URL = "https://api.github.com/repos/psf/requests/issues"
# GitHub's real "next" links use a different path from the first request, so a
# tool that builds its own page URLs instead of following the link fails here.
REST_NEXT_URL = "https://api.github.com/repositories/1362490/issues"
# GraphQL has a single address. The query in the request body says what to fetch.
GRAPHQL_URL = "https://api.github.com/graphql"


# ---------- Building fake data ----------


def make_issues(count, newest=1000):
    """Return `count` issues, newest (highest number) first.

    make_issues(3) gives issues 1000, 999 and 998.
    """
    # range() counts down from `newest` because its step is -1.
    return [{"number": n, "title": f"Issue {n}"} for n in range(newest, newest - count, -1)]


def make_pull_requests(count, newest):
    """Return `count` pull requests as the REST issues list shows them.

    GitHub's REST list mixes pull requests in with issues. The only difference
    that matters here is that a pull request has a "pull_request" field.
    """
    # {**issue, ...} copies the issue's fields and adds one more.
    return [{**issue, "pull_request": {}} for issue in make_issues(count, newest)]


def split_pages(items, size=15):
    """Cut a list into pages of `size` items. 50 items give pages of 15, 15, 15 and 5."""
    return [items[i : i + size] for i in range(0, len(items), size)]


def make_response(status, body, next_url=None):
    """Build a real requests.Response, so .json(), .ok and .links all work.

    `body` is the data to send back as JSON. `next_url` is the address of the
    next REST page, or None if this is the last page.
    """
    response = requests.Response()
    response.status_code = status
    # _content is where requests keeps the raw body. It holds bytes, so the data
    # is turned into JSON text and then encoded.
    response._content = json.dumps(body).encode()
    if next_url:
        # The same format GitHub uses. requests reads this header to fill in .links.
        response.headers["Link"] = f'<{next_url}>; rel="next"'
    return response


# ---------- The fake API ----------


class FakeGitHub:
    """Stands in for requests.Session.request and records every call.

    A test sets rest_pages and graphql_pages to choose what each side returns,
    or rest_failure / graphql_failure to make a side fail. Afterwards it reads
    rest_calls and graphql_calls to see which requests the tool sent.
    """

    def __init__(self):
        # A list of pages, where each page is a list of issues.
        # [[]] means one page with nothing on it.
        self.rest_pages = [[]]
        self.graphql_pages = [[]]
        # Set one of these to a response or an exception to make that side fail.
        self.rest_failure = None
        self.graphql_failure = None
        # One entry per request: its keyword arguments, such as headers and timeout.
        self.rest_calls = []
        self.graphql_calls = []

    def request(self, method, url, **kwargs):
        """Answer one request. This runs whenever the tool uses requests.get or .post."""
        # Drop anything after "?", so page 2 is recognised as the same address.
        base_url = url.split("?")[0]
        # REST reads data with GET.
        if method.upper() == "GET" and base_url in (REST_URL, REST_NEXT_URL):
            self.rest_calls.append(kwargs)
            return self._reply(self.rest_failure, self._rest_page(url))
        # GraphQL sends its query in the body of a POST, even when only reading.
        if method.upper() == "POST" and base_url == GRAPHQL_URL:
            self.graphql_calls.append(kwargs)
            return self._reply(self.graphql_failure, self._graphql_page(kwargs["json"]))
        # Anything else is a mistake in the tool, so fail the test.
        raise AssertionError(f"Unexpected request: {method} {url}")

    def _reply(self, failure, page):
        """Return the normal page, unless the test asked for a failure."""
        # An exception means no response arrived at all, such as a timeout.
        if isinstance(failure, Exception):
            raise failure
        # "is None", not "or": a 4xx or 5xx Response counts as false.
        return page if failure is None else failure

    def _rest_page(self, url):
        """Return the REST page that the URL asks for."""
        # Read the number from "?page=2". The first request has none, so use "1".
        # parse_qs gives a list for each name, which is why [0] is needed.
        page = int(parse_qs(urlsplit(url).query).get("page", ["1"])[0])
        # Every page except the last one links to the page after it.
        has_next = page < len(self.rest_pages)
        next_url = f"{REST_NEXT_URL}?page={page + 1}" if has_next else None
        # Pages count from 1 but list positions count from 0, so subtract 1.
        return make_response(200, self.rest_pages[page - 1], next_url)

    def _graphql_page(self, body):
        """Return the GraphQL page that comes after the cursor in the request body."""
        # A cursor is a bookmark. The tool sends back the last one it was given,
        # to ask for the issues that come after it.
        # "cursor-1" is the end of page 1, so asking for what comes after it means page 2.
        # Searching the whole body as text means the tool can name its variable anything.
        sent = json.dumps(body)
        # No cursor in the body means this is the first request.
        page = 1
        for number in range(1, len(self.graphql_pages)):
            if f"cursor-{number}" in sent:
                page = number + 1
        issues = {
            "nodes": self.graphql_pages[page - 1],
            "pageInfo": {
                "endCursor": f"cursor-{page}",
                "hasNextPage": page < len(self.graphql_pages),
            },
        }
        # GraphQL nests its answer in the same shape as the query:
        # data, then repository, then issues.
        return make_response(200, {"data": {"repository": {"issues": issues}}})


@pytest.fixture
def github(monkeypatch):
    """Replace the network with a FakeGitHub and set a fake token.

    Any test with a `github` parameter gets this set up before it runs.
    """
    fake = FakeGitHub()
    # requests.get and requests.post both end up calling Session.request, so
    # replacing that one method catches every request the tool makes.
    monkeypatch.setattr(requests.Session, "request", fake.request)
    monkeypatch.setenv("GITHUB_TOKEN", TOKEN)
    return fake


# ---------- Reading the output ----------


def listed_numbers(output, heading):
    """Return the issue numbers printed under `heading`, up to the next blank line.

    If the exact heading isn't there, lines.index() raises an error and the test
    fails. So this also checks the request count in "REST (4 requests)".
    """
    lines = output.splitlines()
    numbers = []
    # Start on the line after the heading.
    for line in lines[lines.index(heading) + 1 :]:
        # A blank line marks the end of this side's list.
        if not line:
            break
        # "#1000  Issue 1000" -> "#1000" -> "1000" -> 1000
        numbers.append(int(line.split()[0].lstrip("#")))
    return numbers


def numbers_of(issues):
    """Return just the numbers, to compare with what listed_numbers() found."""
    return [issue["number"] for issue in issues]


# ---------- Acceptance tests ----------


def test_01_missing_token_sends_nothing_and_exits_2(github, monkeypatch, caplog):
    """Without GITHUB_TOKEN, the tool says so and stops before sending anything."""
    # The github fixture set a token, so remove it again.
    monkeypatch.delenv("GITHUB_TOKEN")

    assert github_compare.main() == 2

    # caplog.messages is a list, so join it into one string to search.
    assert "GITHUB_TOKEN" in " ".join(caplog.messages)
    # Empty lists mean neither side was called.
    assert github.rest_calls == []
    assert github.graphql_calls == []


def test_02_rest_401_exits_1_and_skips_graphql(github, caplog):
    """A bad token on the REST side stops the run with a clear message."""
    github.rest_failure = make_response(401, {"message": "Bad credentials"})

    assert github_compare.main() == 1

    # The message must name the side, the status code and GitHub's own explanation.
    message = " ".join(caplog.messages)
    assert "REST" in message
    assert "401" in message
    assert "Bad credentials" in message
    # The first failure stops the run, so GraphQL is never tried.
    assert github.graphql_calls == []


def test_03_graphql_errors_with_status_200_exits_1(github, capsys, caplog):
    """GraphQL can fail with status 200, so the tool must look inside the body."""
    # REST works and returns 3 issues on one page.
    issues = make_issues(3)
    github.rest_pages = [issues]
    # GraphQL answers 200 (success), but the body has an "errors" list. A tool
    # that only checks the status code would miss this.
    github.graphql_failure = make_response(
        200, {"errors": [{"message": "First problem"}, {"message": "Second problem"}]}
    )

    assert github_compare.main() == 1

    # The message must name the side and give the first error.
    message = " ".join(caplog.messages)
    assert "GraphQL" in message
    assert "First problem" in message
    # Agreed while planning: the REST list that was already fetched stays on screen.
    output = capsys.readouterr().out
    assert listed_numbers(output, "REST (1 requests)") == numbers_of(issues)
    # With only one list there is nothing to compare.
    assert "Lists match" not in output


def test_04_different_lists_warn_but_exit_0(github, capsys, caplog):
    """If the two lists differ, the tool warns, but the run still succeeds."""
    # REST returns 1000, 999, 998 and GraphQL returns 1001, 1000, 999. This could
    # really happen if someone opens an issue between the two fetches.
    github.rest_pages = [make_issues(3, newest=1000)]
    github.graphql_pages = [make_issues(3, newest=1001)]

    assert github_compare.main() == 0

    # [-1] is the last line printed.
    assert capsys.readouterr().out.splitlines()[-1] == "Lists match: no"
    # Keep only the WARNING messages: there must be exactly one, and it must say
    # that a mismatch is not an error.
    warnings = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]
    assert len(warnings) == 1
    assert "not an error" in warnings[0]


def test_05_rest_500_exits_1_and_skips_graphql(github, caplog):
    """A server error on the REST side stops the run, like the 401 in test 02."""
    github.rest_failure = make_response(500, {"message": "Server Error"})

    assert github_compare.main() == 1

    message = " ".join(caplog.messages)
    assert "REST" in message
    assert "500" in message
    assert github.graphql_calls == []


def test_06_rest_timeout_exits_1_and_stops(github, caplog):
    """If REST doesn't answer in time, the tool gives up without retrying."""
    # requests raises ReadTimeout when the server takes too long. Raising it here
    # means the test doesn't have to wait 10 seconds. Its text avoids the word
    # "timeout", so finding that word below proves the tool wrote it.
    github.rest_failure = requests.ReadTimeout("no answer")

    assert github_compare.main() == 1

    message = " ".join(caplog.messages)
    assert "REST" in message
    assert "timeout" in message
    # Exactly one call means there was no retry.
    assert len(github.rest_calls) == 1
    # The fake never really waits, so check that the tool asked for 10 seconds.
    assert github.rest_calls[0]["timeout"] == 10
    assert github.graphql_calls == []


def test_07_rest_skips_pull_requests(github, capsys):
    """Pull requests in the REST list are skipped and don't count towards the 35."""
    issues = make_issues(40)
    # Numbered from 2000 down, so they can't be confused with the issues.
    pull_requests = make_pull_requests(20, newest=2000)
    # 4 pages of 15 items: 5 pull requests, then 10 issues.
    # For page i, the slices take the next 5 pull requests and the next 10 issues.
    github.rest_pages = [
        pull_requests[i * 5 : i * 5 + 5] + issues[i * 10 : i * 10 + 10] for i in range(4)
    ]
    # GraphQL never returns pull requests, so it gets the issues alone.
    github.graphql_pages = split_pages(issues)

    assert github_compare.main() == 0

    # Each page has 10 issues, so 3 pages give 30 and a 4th is needed to reach 35.
    # The tool must then stop partway through page 4, leaving 5 issues unused.
    output = capsys.readouterr().out
    assert listed_numbers(output, "REST (4 requests)") == numbers_of(issues[:35])


def test_08_fewer_than_35_issues_returns_them_all(github, capsys):
    """If the repo has only 20 open issues, each side prints all 20 and stops."""
    # 20 issues make 2 pages: 15 and 5. The fake marks page 2 as the last one, with
    # no "next" link on REST and hasNextPage false on GraphQL.
    issues = make_issues(20)
    github.rest_pages = split_pages(issues)
    github.graphql_pages = split_pages(issues)

    assert github_compare.main() == 0

    output = capsys.readouterr().out
    assert listed_numbers(output, "REST (2 requests)") == numbers_of(issues)
    assert listed_numbers(output, "GraphQL (2 requests)") == numbers_of(issues)


def test_09_token_never_appears_in_output(github, capsys, caplog):
    """The token is a secret, so it must not be printed or logged."""
    # Capture every log level, so a leak in a debug message is caught too.
    caplog.set_level(logging.DEBUG)

    # First, a run that succeeds.
    assert github_compare.main() == 0
    # Both sides did send the token, so there was something to leak.
    assert TOKEN in github.rest_calls[0]["headers"]["Authorization"]
    assert TOKEN in github.graphql_calls[0]["headers"]["Authorization"]

    # Then a run that fails, because error messages are an easy place to leak it.
    github.rest_failure = make_response(401, {"message": "Bad credentials"})
    assert github_compare.main() == 1

    # Nothing has been read from capsys or caplog yet, so this covers both runs.
    captured = capsys.readouterr()
    assert TOKEN not in captured.out
    assert TOKEN not in captured.err
    assert TOKEN not in caplog.text


def test_10_both_sides_print_the_35_newest_and_match(github, capsys):
    """The normal case: both sides find the same 35 issues and the lists match."""
    # 50 issues are available in pages of 15, so the tool needs 3 pages (45 issues)
    # and must stop partway through the third.
    issues = make_issues(50)
    github.rest_pages = split_pages(issues)
    github.graphql_pages = split_pages(issues)

    assert github_compare.main() == 0

    # The whole output, to pin the format shown in the spec.
    issue_lines = [f"#{issue['number']}  {issue['title']}" for issue in issues[:35]]
    # *issue_lines puts all 35 lines into this list, and "" is a blank line.
    assert capsys.readouterr().out.splitlines() == [
        "REST (3 requests)",
        *issue_lines,
        "",
        "GraphQL (3 requests)",
        *issue_lines,
        "",
        "Lists match: yes",
    ]

    # Every request on both sides must ask for the 10-second timeout. Test 06 only
    # checks the first REST request, so a missing timeout on GraphQL, or on a later
    # page, would be missed without this.
    for call in github.rest_calls + github.graphql_calls:
        assert call["timeout"] == 10


def test_11_rest_connection_failure_exits_1(github, caplog):
    """If the connection itself fails, the tool reports it instead of crashing."""
    # Agreed while planning. This is the error Avast causes on this PC: requests
    # doesn't trust the certificate, so no response ever arrives.
    github.rest_failure = requests.exceptions.SSLError("certificate verify failed")

    assert github_compare.main() == 1

    # The message must name the side and pass on the reason.
    message = " ".join(caplog.messages)
    assert "REST" in message
    assert "certificate verify failed" in message
    assert github.graphql_calls == []
