# GNU 공지 알림 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Every 10 min, read GNU board RSS feeds, push new matching posts to ntfy with a click-through link.

**Architecture:** One stdlib-only Python script (`notify.py`) run by a GitHub Actions cron; state in `seen.json` committed back to the repo.

**Tech Stack:** Python 3.11+ stdlib (urllib, xml.etree, json), pytest for tests, GitHub Actions, ntfy.sh.

**Spec:** `docs/design.md`

## Global Constraints
- No third-party runtime dependencies (stdlib only).
- Boards/keywords exactly as in spec table; keywords `장학, 대회, 공모, 경진, 해커톤, 챌린지, 지원금, 지원사업, 상금`, exclude `학술대회`.
- ntfy topic from env `NTFY_TOPIC`; never hard-coded.
- First run (no seen.json) sends nothing.

## Review Focus
1. One board's feed fails (timeout / HTML error page) → other boards still processed, script doesn't wipe seen state.
2. Same post appears in two boards → notified once (dedupe by nttSn).
3. ntfy POST fails for one post → that post is NOT marked seen (retried next run).
4. Feed link uses `http://` and `&amp;` → Click URL is `https://...` with plain `&`.
5. Korean title in ntfy header → sent via body/`Title` header encoded safely (use JSON publish API, not raw headers).

---

### Task 1: notify.py core

**Files:** Create `notify.py`, `tests/test_notify.py`, `tests/fixtures/feed.xml` (trimmed copy of real 장학 RSS, 3 items)

**Interfaces (Produces):**
- `BOARDS: list[dict]` — `{"name","mi","bbsId","filter":bool}`
- `parse_feed(xml_text: str) -> list[dict]` — items `{"id": str nttSn, "title", "url" (https)}`
- `matches(title: str) -> bool`
- `select_new(items, seen: set[str]) -> list[dict]`
- `send_ntfy(topic, board_name, item, post=urllib) -> None` — POST JSON to `https://ntfy.sh/` `{"topic","title":board_name,"message":item title,"click":url,"tags":["bell"]}`
- `run(topic, state_path, fetch, send) -> int` (count sent)

- [ ] Write tests: `test_parse_feed_extracts_id_and_https_url`, `test_matches_keywords_and_excludes_학술대회`, `test_first_run_seeds_without_sending`, `test_dedupe_across_boards`, `test_failed_send_not_marked_seen`, `test_failed_fetch_keeps_other_boards`
- [ ] Run `pytest -q` → FAIL
- [ ] Implement
- [ ] Run `pytest -q` → PASS

### Task 2: Workflow + guide

**Files:** Create `.github/workflows/notify.yml`, `README.md` (Korean setup guide)

- [ ] Workflow: `schedule: cron "*/10 * * * *"` + `workflow_dispatch`, `permissions: contents: write`, concurrency group, run `python notify.py` with `NTFY_TOPIC: ${{ secrets.NTFY_TOPIC }}`, commit `seen.json` if changed.
- [ ] Live check: `python notify.py --dry-run` against real site prints matched items.
- [ ] README: install ntfy, pick topic, create repo, add secret, run workflow manually, send test.
