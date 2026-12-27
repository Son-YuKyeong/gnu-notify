import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import notify  # noqa: E402

FIXTURE = (Path(__file__).parent / "fixtures" / "feed.xml").read_text(encoding="utf-8")


def make_feed(items):
    body = "".join(
        f"<item><title>{t}</title><link>http://www.gnu.ac.kr/main/na/ntt/selectNttInfo.do?nttSn={i}&amp;mi=1</link></item>"
        for i, t in items
    )
    return f'<?xml version="1.0" encoding="UTF-8"?><rss version="2.0"><channel>{body}</channel></rss>'


class ParseTests(unittest.TestCase):
    def test_parse_feed_extracts_id_and_https_url(self):
        items = notify.parse_feed(FIXTURE)
        self.assertEqual(len(items), 3)
        first = items[0]
        self.assertEqual(first["id"], "9790601")
        self.assertEqual(first["title"], "2027년 우양재단 신규 장학생(마루·나래·다솜) 모집 안내")
        self.assertEqual(
            first["url"],
            "https://www.gnu.ac.kr/main/na/ntt/selectNttInfo.do?nttSn=9790601&mi=1376",
        )

    def test_parse_feed_tolerates_leading_whitespace(self):
        self.assertEqual(len(notify.parse_feed("\n\n  " + FIXTURE)), 3)

    def test_matches_keywords_and_excludes_학술대회(self):
        self.assertTrue(notify.matches("2027 창업경진대회 참가자 모집"))
        self.assertTrue(notify.matches("청년 지원금 신청 안내"))
        self.assertTrue(notify.matches("AI 해커톤 개최"))
        self.assertFalse(notify.matches("2026 동계학술대회 개최 안내"))
        self.assertFalse(notify.matches("고향사랑기부제 연말 이벤트"))


class RunTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.state = os.path.join(self.tmp.name, "seen.json")
        self.sent = []
        self.boards = [
            {"name": "장학", "mi": "1", "bbsId": "A", "filter": False},
            {"name": "외부기관", "mi": "2", "bbsId": "B", "filter": True},
        ]

    def tearDown(self):
        self.tmp.cleanup()

    def send(self, board_name, item):
        self.sent.append((board_name, item["id"]))

    def run_with(self, feeds, send=None, max_sends=10):
        def fetch(board):
            v = feeds[board["bbsId"]]
            if isinstance(v, Exception):
                raise v
            return v
        return notify.run(self.state, fetch, send or self.send, boards=self.boards, max_sends=max_sends)

    def write_seen(self, ids, seeded=("A", "B")):
        Path(self.state).write_text(
            json.dumps({"seeded": sorted(seeded), "seen": sorted(ids)}), encoding="utf-8")

    def read_state(self):
        return json.loads(Path(self.state).read_text(encoding="utf-8"))

    def read_seen(self):
        return set(self.read_state()["seen"])

    def test_first_run_seeds_without_sending(self):
        feeds = {"A": make_feed([("1", "장학생 모집")]), "B": make_feed([("2", "공모전")])}
        self.assertEqual(self.run_with(feeds).sent, 0)
        self.assertEqual(self.sent, [])
        self.assertEqual(self.read_seen(), {"1", "2"})
        self.assertEqual(set(self.read_state()["seeded"]), {"A", "B"})

    def test_new_posts_sent_and_filtered(self):
        self.write_seen({"1"})
        feeds = {
            "A": make_feed([("1", "old"), ("3", "아무 장학 글")]),
            "B": make_feed([("4", "창업 공모전 안내"), ("5", "고향사랑기부제 이벤트")]),
        }
        self.assertEqual(self.run_with(feeds).sent, 2)
        self.assertEqual(self.sent, [("장학", "3"), ("외부기관", "4")])
        self.assertIn("4", self.read_seen())

    def test_filter_rejected_not_marked_seen(self):
        self.write_seen({"0"})
        self.run_with({"A": make_feed([]), "B": make_feed([("5", "이벤트")])})
        self.assertNotIn("5", self.read_seen())
        # 제목에 키워드가 추가되면 나중에라도 알림
        self.run_with({"A": make_feed([]), "B": make_feed([("5", "이벤트 공모전")])})
        self.assertEqual(self.sent, [("외부기관", "5")])

    def test_dedupe_across_boards(self):
        self.write_seen({"0"})
        feeds = {"A": make_feed([("7", "장학 공모전")]), "B": make_feed([("7", "장학 공모전")])}
        self.run_with(feeds)
        self.assertEqual(self.sent, [("장학", "7")])

    def test_failed_send_not_marked_seen(self):
        self.write_seen({"0"})
        feeds = {"A": make_feed([("8", "장학"), ("9", "장학2")]), "B": make_feed([])}

        def flaky(board_name, item):
            if item["id"] == "8":
                raise OSError("ntfy down")
            self.sent.append((board_name, item["id"]))

        result = self.run_with(feeds, send=flaky)
        seen = self.read_seen()
        self.assertNotIn("8", seen)
        self.assertIn("9", seen)
        self.assertEqual(result.send_failures, 1)
        self.assertFalse(result.ok)

    def test_failed_fetch_keeps_other_boards(self):
        self.write_seen({"0", "old"})
        feeds = {"A": OSError("timeout"), "B": make_feed([("10", "경진대회")])}
        result = self.run_with(feeds)
        self.assertEqual(self.sent, [("외부기관", "10")])
        self.assertEqual(self.read_seen(), {"0", "old", "10"})
        self.assertTrue(result.ok)  # 일부 게시판 실패는 일시적일 수 있으니 OK

    def test_all_fetch_failed_is_not_ok(self):
        self.write_seen({"0"})
        result = self.run_with({"A": OSError("x"), "B": OSError("y")})
        self.assertFalse(result.ok)

    def test_first_run_with_all_fetch_failed_does_not_create_empty_state(self):
        feeds = {"A": OSError("x"), "B": OSError("y")}
        self.run_with(feeds)
        self.assertFalse(os.path.exists(self.state))

    def test_board_failing_on_first_run_is_seeded_later_not_flooded(self):
        # 첫 실행: B 실패
        self.run_with({"A": make_feed([("1", "장학")]), "B": OSError("down")})
        # B 복구: 기존 글은 기록만, 알림 없음
        self.run_with({"A": make_feed([("1", "장학")]),
                       "B": make_feed([("20", "공모전"), ("21", "경진대회")])})
        self.assertEqual(self.sent, [])
        self.assertTrue({"20", "21"} <= self.read_seen())
        # 그다음 새 글은 정상 알림
        self.run_with({"A": make_feed([]), "B": make_feed([("22", "해커톤"), ("20", "공모전")])})
        self.assertEqual(self.sent, [("외부기관", "22")])

    def test_send_cap_marks_overflow_seen_silently(self):
        self.write_seen({"0"})
        feeds = {"A": make_feed([(str(i), f"장학 {i}") for i in range(100, 115)]), "B": make_feed([])}
        result = self.run_with(feeds, max_sends=10)
        self.assertEqual(result.sent, 10)
        self.assertEqual(len(self.sent), 10)
        self.assertTrue({str(i) for i in range(100, 115)} <= self.read_seen())


class NtfyTests(unittest.TestCase):
    def test_send_ntfy_builds_json_payload(self):
        captured = {}

        def opener(req, timeout):
            captured["url"] = req.full_url
            captured["body"] = json.loads(req.data.decode("utf-8"))
            captured["ctype"] = req.headers.get("Content-type")

            class R:
                status = 200
                def __enter__(s): return s
                def __exit__(s, *a): return False
            return R()

        item = {"id": "1", "title": "장학생 모집", "url": "https://x/y?a=1&b=2"}
        notify.send_ntfy("my-topic", "장학", item, opener=opener)
        self.assertEqual(captured["url"], "https://ntfy.sh/")
        self.assertEqual(captured["body"]["topic"], "my-topic")
        self.assertEqual(captured["body"]["title"], "[장학] 장학생 모집")
        self.assertEqual(captured["body"]["click"], "https://x/y?a=1&b=2")
        self.assertEqual(captured["ctype"], "application/json")


if __name__ == "__main__":
    unittest.main()
