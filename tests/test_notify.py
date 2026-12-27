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

    def run_with(self, feeds, send=None):
        def fetch(board):
            v = feeds[board["bbsId"]]
            if isinstance(v, Exception):
                raise v
            return v
        return notify.run(self.state, fetch, send or self.send, boards=self.boards)

    def write_seen(self, ids):
        Path(self.state).write_text(json.dumps(sorted(ids)), encoding="utf-8")

    def read_seen(self):
        return set(json.loads(Path(self.state).read_text(encoding="utf-8")))

    def test_first_run_seeds_without_sending(self):
        feeds = {"A": make_feed([("1", "장학생 모집")]), "B": make_feed([("2", "공모전")])}
        self.assertEqual(self.run_with(feeds), 0)
        self.assertEqual(self.sent, [])
        self.assertEqual(self.read_seen(), {"1", "2"})

    def test_new_posts_sent_and_filtered(self):
        self.write_seen({"1"})
        feeds = {
            "A": make_feed([("1", "old"), ("3", "아무 장학 글")]),
            "B": make_feed([("4", "창업 공모전 안내"), ("5", "고향사랑기부제 이벤트")]),
        }
        self.assertEqual(self.run_with(feeds), 2)
        self.assertEqual(self.sent, [("장학", "3"), ("외부기관", "4")])
        self.assertIn("4", self.read_seen())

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

        self.run_with(feeds, send=flaky)
        seen = self.read_seen()
        self.assertNotIn("8", seen)
        self.assertIn("9", seen)

    def test_failed_fetch_keeps_other_boards(self):
        self.write_seen({"0", "old"})
        feeds = {"A": OSError("timeout"), "B": make_feed([("10", "경진대회")])}
        self.run_with(feeds)
        self.assertEqual(self.sent, [("외부기관", "10")])
        self.assertEqual(self.read_seen(), {"0", "old", "10"})

    def test_first_run_with_all_fetch_failed_does_not_create_empty_state(self):
        feeds = {"A": OSError("x"), "B": OSError("y")}
        self.run_with(feeds)
        self.assertFalse(os.path.exists(self.state))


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
