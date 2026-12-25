# Spec: cert_expiry.py

## Problem

When a server's certificate expires, clients such as browsers and programs refuse to connect, which causes an outage. Admins have to track expiry dates by hand for every server, which is tedious and easy to miss. This tool checks a list of servers and flags any certificate expiring within 14 days, so it can be renewed in time.

## Inputs

- Run as: `python cert_expiry.py hosts.txt`. The path is relative to the folder the command is run from.
- One hostname per line. Port 443 only.
- Blank lines and lines starting with `#` are ignored.

## Outputs

- Writes `cert_report.csv` to the folder the command is run from, replacing any earlier copy.
- One row per host, in the same order as `hosts.txt`.
- Columns: `hostname`, `expiry_date`, `days_left`, `status`, `error`.
  - `expiry_date` uses the format `YYYY-MM-DD`, for example `2027-01-20`.
  - `days_left` is whole days from today's date to the expiry date.
  - `status` is one of:
    - `ok`: more than 14 days left.
    - `expiring`: 14 days or fewer.
    - `error`: the host couldn't be checked.
  - `error` is empty unless `status` is `error`.
  - For an `error` row, `expiry_date` and `days_left` are empty.

### Exit codes

| Code | Meaning |
|---|---|
| 0 | Every certificate has more than 14 days left. |
| 1 | At least one certificate expires within 14 days. |
| 2 | At least one host couldn't be checked. This wins over 1. |
| 3 | `hosts.txt` is missing or has no hosts. An error message is shown and no CSV is written. |

## Error cases

A failing host never stops the run. Its row gets `status = error`, the error is logged, and the tool moves on to the next host. Each host gets a 5-second timeout.

| Situation | `error` value |
|---|---|
| Hostname doesn't exist (DNS failure) | `dns failure` |
| No answer within 5 seconds | `timeout` |
| Nothing listening on port 443 | `connection refused` |
| Certificate fails verification (wrong name, self-signed, untrusted) | `invalid certificate` |
| Certificate has already expired | `certificate expired` |

## Acceptance tests

1. Given one host with exactly 14 days left, its row has `status = expiring`, and the exit code is 1.
2. Given one host with 15 days left, its row has `status = ok`, and the exit code is 0.
3. Given only hosts with more than 14 days left, every row has `status = ok`, and the exit code is 0.
4. Given a hostname that doesn't exist, its row has `status = error` and `error = dns failure`, and the exit code is 2.
5. Given a host that doesn't answer within 5 seconds, its row has `status = error` and `error = timeout`, and the exit code is 2.
6. Given a host that refuses the connection, its row has `status = error` and `error = connection refused`, and the exit code is 2.
7. Given a host with an invalid certificate, its row has `status = error` and `error = invalid certificate`, and the exit code is 2.
8. Given a host with an expired certificate, its row has `status = error` and `error = certificate expired`, and the exit code is 2.
9. Given one host with 10 days left and one unreachable host, both rows are in the CSV, and the exit code is 2.
10. Given 3 hosts where the middle one times out, the CSV has 3 rows, and the first and third are checked normally.
11. Given a `hosts.txt` with 2 hosts, a blank line and a `#` comment, the CSV has exactly 2 rows.
12. Given a `hosts.txt` that doesn't exist, an error message is shown, no CSV is written, and the exit code is 3.
13. Given a `hosts.txt` with only blank lines and comments, an error message is shown, no CSV is written, and the exit code is 3.

Tests must not depend on real websites. Network and certificate results are faked.

## Out of scope

- Ports other than 443.
- Alerts by email or Slack.
- Checking hosts in parallel.
- Revocation checks.
- Running on a schedule. That's the admin's job, using cron or Task Scheduler.
- Choosing the threshold on the command line, such as `--days 30`.
