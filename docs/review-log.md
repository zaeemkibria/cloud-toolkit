# Review log

Problems found while reviewing AI output: what was wrong, how it was found, and what changed.

## 1. The 10-second timeout was only tested on one request

- **Date:** 2027-01-01
- **Tool:** `github_compare.py`
- **File:** `tests/test_github_compare.py`, tests 06 and 10
- **Found:** while reviewing the tests, before the tool was written

**What I asked**

Test 06 covers a REST request that gets no answer. It ends with this check:

```python
assert github.rest_calls[0]["timeout"] == 10
```

I asked whether this proves that the 10-second wait is implemented.

**What the check does and doesn't prove**

- It proves that the tool passes `timeout=10` to `requests`. If the tool left it out or used another number, the test would fail.
- It doesn't prove that anything waits 10 seconds. The fake raises `ReadTimeout` straight away. The waiting is the job of the `requests` library, and a real wait would make every test run 10 seconds slower.

So the line itself was correct, but it proves less than it seems to.

**The problem this led to**

`rest_calls[0]` is only the first REST request. The spec says "Every request has a 10-second timeout". The tool could have left the timeout out of every GraphQL request, or out of later REST pages, and all 11 tests would still have passed.

**Why it matters**

By default, `requests` has no timeout. If a server accepts the connection and never answers, a request without one can hang forever, and so does the tool.

**The fix**

Test 10 makes 3 requests on each side, so it now checks all 6:

```python
for call in github.rest_calls + github.graphql_calls:
    assert call["timeout"] == 10
```

**What to look for next time**

- When the spec says "every", check that the test covers every case and not just the first one. An index such as `[0]` is a clue.
- When something is faked, ask what the test still proves. A fake can show what the tool asked for, but not what the real library or server does with it.
