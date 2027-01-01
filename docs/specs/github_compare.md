# Spec: github_compare.py

## Problem

REST and GraphQL can fetch the same data, but they get it in different ways: different endpoints, a different number of requests, and different pagination. This tool fetches the same list from the GitHub REST API and the GitHub GraphQL API, side by side, so the difference can be seen and measured. It is the worked example behind my REST vs GraphQL comparison.

## Inputs

- Run as: `python github_compare.py`. No arguments.
- The repo is always `psf/requests` (public).
- The token comes from the environment variable `GITHUB_TOKEN`, set in PowerShell before running: `$env:GITHUB_TOKEN = "..."`. No `.env` loader and no new packages.
- Both sides send the token, so both get the same rate limit (5000 requests an hour).

## What each side fetches

- The **35 newest open issues**, newest first by **created date**.
- **15 per page**, so each side must page through the results and stop partway through the last page.
- **Pull requests are excluded.** The REST issues list includes PRs (items with a `pull_request` field); they are skipped and don't count towards the 35. GraphQL `issues` returns issues only.
- REST pagination follows the `rel="next"` URL in the `Link` header. It stops when it has 35 issues or there is no `next` link.
- GraphQL pagination uses `pageInfo { endCursor hasNextPage }` and `after:`. It stops when it has 35 issues or `hasNextPage` is false.
- If the repo has fewer than 35 open issues, each side returns all of them.

## Outputs

Printed to the screen, REST first, then GraphQL:

```
REST (3 requests)
#7701  Title of the newest issue
#7698  Title of the next one
...

GraphQL (3 requests)
#7701  Title of the newest issue
...

Lists match: yes
```

- One line per issue: the issue number and title, newest first.
- The heading of each side shows how many HTTP requests that side made.
- The last line is `Lists match: yes` or `Lists match: no`, comparing the two lists of issue numbers in order. A mismatch is a warning, not an error.
- The token is never printed or logged.

### Exit codes

| Code | Meaning |
|---|---|
| 0 | Both sides fetched their issues (even if the lists don't match). |
| 1 | An API call failed on either side. A message says which side failed and why. |
| 2 | `GITHUB_TOKEN` is not set. A message says so, and no API call is made. |

## Error cases

No retries. Every request has a 10-second timeout. The first failure stops the run with exit code 1, and the message names the side (REST or GraphQL) and the reason.

| Situation | Message includes |
|---|---|
| Bad or expired token (401) | the side, `401`, and the API's `message` |
| Rate limit hit (403 or 429) | the side, the status code, and the API's `message` |
| Any other non-2xx status | the side, the status code, and the API's `message` |
| No answer within 10 seconds | the side and `timeout` |
| Connection fails (DNS failure, refused, TLS certificate error) | the side and the reason |
| GraphQL response contains an `errors` array (even with status 200) | `GraphQL` and the first error's `message` |

## Acceptance tests

1. Given `GITHUB_TOKEN` is not set, a message says so, no request is sent on either side, and the exit code is 2.
2. Given the REST side gets a 401, the message names REST, `401` and the API's `message`, GraphQL is never called, and the exit code is 1.
3. Given the GraphQL side gets status 200 with an `errors` array in the body, the message names GraphQL and the first error's `message`, the REST list stays on screen, no `Lists match` line is printed, and the exit code is 1.
4. Given the two sides return different lists, it prints `Lists match: no` and a warning that this is not an error, and the exit code is 0.
5. Given the REST side gets a 500, the message names REST and `500`, GraphQL is never called, and the exit code is 1.
6. Given the REST side doesn't answer within 10 seconds, the message names REST and `timeout`, no more requests are sent, and the exit code is 1.
7. Given 4 fake REST pages of 15 items, each with 5 PRs, the REST list has exactly 35 issues, none of them PRs, and the heading shows `REST (4 requests)`.
8. Given only 20 open issues exist (no `next` link on REST, `hasNextPage: false` on GraphQL), each side prints all 20 issues, and the exit code is 0.
9. Given the fake token `test-token-123`, that text never appears in the output, on a successful run or a failed one.
10. Given both sides have the same 50 open issues available, in pages of 15, each side prints the 35 newest, the heading shows `GraphQL (3 requests)`, it prints `Lists match: yes`, and the exit code is 0.
11. Given the REST side's connection fails (for example, a TLS certificate error), the message names REST and the reason, GraphQL is never called, and the exit code is 1.

Tests must not depend on the real GitHub API. All HTTP responses are faked.

## Out of scope

- Other repos, or choosing the repo on the command line.
- Closed issues.
- Saving the results to a file.
- Retries and backoff (that's the separate retry client).
