"""경상국립대 공지 새 글 → ntfy 푸시 알림.

사용법:
  NTFY_TOPIC=내토픽 python notify.py      # 실제 실행
  python notify.py --dry-run               # 알림/저장 없이 걸리는 글만 출력
"""
import json
import os
import sys
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path
from urllib.parse import parse_qs, urlparse

# ── 설정: 여기만 고치면 됩니다 ─────────────────────────────
BOARDS = [
    {"name": "장학", "mi": "1376", "bbsId": "1075", "filter": False},
    {"name": "교내공지", "mi": "1126", "bbsId": "1028", "filter": True},
    {"name": "학술/행사", "mi": "1131", "bbsId": "1032", "filter": True},
    {"name": "외부기관", "mi": "1132", "bbsId": "1033", "filter": True},
]
KEYWORDS = ["장학", "대회", "공모", "경진", "해커톤", "챌린지", "지원금", "지원사업", "상금"]
EXCLUDE = ["학술대회"]
# ────────────────────────────────────────────────────────────

RSS_URL = "https://www.gnu.ac.kr/main/na/ntt/selectRssFeed.do?mi={mi}&bbsId={bbsId}"
STATE_PATH = Path(__file__).resolve().parent / "seen.json"
UA = "Mozilla/5.0 (gnu-notice-notifier)"


def parse_feed(xml_text):
    root = ET.fromstring(xml_text.strip())
    items = []
    for it in root.iter("item"):
        title = (it.findtext("title") or "").strip()
        link = (it.findtext("link") or "").strip()
        ntt = parse_qs(urlparse(link).query).get("nttSn", [None])[0]
        if not ntt:
            continue
        if link.startswith("http://"):
            link = "https://" + link[len("http://"):]
        items.append({"id": ntt, "title": title, "url": link})
    return items


def matches(title):
    t = title
    for ex in EXCLUDE:
        t = t.replace(ex, "")
    return any(k in t for k in KEYWORDS)


def fetch_board(board):
    req = urllib.request.Request(RSS_URL.format(**board), headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=20) as r:
        return r.read().decode("utf-8", errors="replace")


def send_ntfy(topic, board_name, item, opener=urllib.request.urlopen):
    payload = {
        "topic": topic,
        "title": f"[{board_name}] {item['title']}",
        "message": "눌러서 공지 보기",
        "click": item["url"],
        "tags": ["mortar_board"],
    }
    req = urllib.request.Request(
        "https://ntfy.sh/",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with opener(req, timeout=20) as r:
        if getattr(r, "status", 200) >= 300:
            raise OSError(f"ntfy HTTP {r.status}")


MAX_SENDS_PER_RUN = 10  # 혹시 모를 알림 폭탄 방지


class Result:
    def __init__(self, sent, send_failures, fetched, total_boards):
        self.sent = sent
        self.send_failures = send_failures
        self.fetched = fetched
        self.total_boards = total_boards

    @property
    def ok(self):
        """게시판을 하나도 못 가져왔거나 알림 전송이 실패하면 False (GitHub에서 빨간 X)."""
        return self.fetched > 0 and self.send_failures == 0


def load_state(path):
    p = Path(path)
    if not p.exists():
        return None
    data = json.loads(p.read_text(encoding="utf-8"))
    return {"seeded": set(data.get("seeded", [])), "seen": set(data.get("seen", []))}


def save_state(path, state):
    data = {
        "seeded": sorted(state["seeded"]),
        "seen": sorted(state["seen"], key=lambda s: (len(s), s)),
    }
    Path(path).write_text(json.dumps(data, ensure_ascii=False, indent=0) + "\n", encoding="utf-8")


def run(state_path, fetch, send, boards=BOARDS, max_sends=MAX_SENDS_PER_RUN):
    """새 글을 찾아 send(board_name, item) 호출. Result 반환."""
    state = load_state(state_path) or {"seeded": set(), "seen": set()}
    seen = state["seen"]
    sent = send_failures = fetched = 0
    handled = set()  # 이번 실행에서 이미 처리한 글 (게시판 중복 방지)

    for board in boards:
        try:
            items = parse_feed(fetch(board))
        except Exception as e:  # 한 게시판 실패해도 나머지는 계속
            print(f"[경고] {board['name']} 가져오기 실패: {e}", file=sys.stderr)
            continue
        fetched += 1

        if board["bbsId"] not in state["seeded"]:
            # 처음 보는 게시판: 기존 글은 기록만 하고 알림 없음
            seen.update(i["id"] for i in items)
            state["seeded"].add(board["bbsId"])
            print(f"{board['name']}: 기존 글 {len(items)}개 기록 (알림 없음)")
            continue

        for item in items:
            if item["id"] in seen or item["id"] in handled:
                continue
            if board["filter"] and not matches(item["title"]):
                continue
            handled.add(item["id"])
            if sent >= max_sends:
                seen.add(item["id"])  # 한도 초과분은 조용히 기록만
                print(f"[한도 초과, 생략] {item['title']}", file=sys.stderr)
                continue
            try:
                send(board["name"], item)
            except Exception as e:  # 실패한 글은 다음 실행 때 재시도
                send_failures += 1
                print(f"[경고] 알림 실패 {item['id']}: {e}", file=sys.stderr)
                continue
            seen.add(item["id"])
            sent += 1
            print(f"알림: [{board['name']}] {item['title']}")

    if fetched:
        save_state(state_path, state)
    return Result(sent, send_failures, fetched, len(boards))


def main():
    if "--dry-run" in sys.argv:
        for board in BOARDS:
            items = parse_feed(fetch_board(board))
            hits = [i for i in items if not board["filter"] or matches(i["title"])]
            print(f"== {board['name']}: {len(items)}개 중 {len(hits)}개 해당")
            for i in hits[:5]:
                print("  ", i["title"], "→", i["url"])
        return
    topic = os.environ.get("NTFY_TOPIC")
    if not topic:
        sys.exit("NTFY_TOPIC 환경변수가 필요합니다")
    r = run(STATE_PATH, fetch_board, lambda b, i: send_ntfy(topic, b, i))
    print(f"완료: 알림 {r.sent}개, 게시판 {r.fetched}/{r.total_boards}개 확인, 전송 실패 {r.send_failures}개")
    if not r.ok:
        sys.exit(1)


if __name__ == "__main__":
    main()
