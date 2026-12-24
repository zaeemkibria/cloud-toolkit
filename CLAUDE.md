# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this repo is

Zaeem's public practice repo for his upskilling plan. It holds small Python operations tools, built with an AI agent: Zaeem writes the spec, approves the plan, reviews every diff and explain every line. The first tool is `cert_expiry.py`: it reads hostnames from a file, writes each TLS certificate's expiry date and days left to a CSV, and exits non-zero if any certificate expires within 14 days.

## Layout

- `docs/specs/<tool>.md`: the spec for each change, written by Zaeem before any code. Build against the spec; if it is unclear or missing, ask instead of guessing.
- `docs/review-log.md`: Zaeem's log of problems he caught in AI output. Don't edit it unless he asks.
- `tests/`: pytest tests. They are agreed before the code is written.
- Tools sit at the repo root as `<tool>.py`.

## Commands

Windows, Python 3.12, PowerShell.

- Run all tests: `python -m pytest`
- Run one test: `python -m pytest tests/test_cert_expiry.py::test_name`

## Conventions

- Python 3, standard library first. Use `requests` for HTTP.
- Use `logging`, not `print`, for diagnostics.
- Secrets come only from environment variables (a `.env` file that is git-ignored). Never hard-code them, including in tests or sample configs.
- Never swallow errors (`except Exception: pass`). Handle or log each failure path the spec lists.

## Rules

- Never delete, skip, loosen or rewrite a test to make it pass. If a test looks wrong, say so and stop.
- Ask before adding any dependency.
- Keep each change small, one change per branch, and only touch files the task needs.
- Don't merge pull requests. Zaeem reviews and merges them.
- Don't read `.env`.

## Local gotcha

Avast HTTPS scanning on this PC intercepts TLS. As a result, `requests`/pip can fail with `CERTIFICATE_VERIFY_FAILED`, and certificate checks may see Avast's certificate rather than the real site's. If TLS results look wrong, suspect this first.
