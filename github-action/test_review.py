import io
import json
import os
import sys
import tempfile
import unittest
import urllib.error
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parent))
import review


def pr(head="acme/shop"):
    return {
        "repository": {"full_name": "acme/shop"},
        "pull_request": {
            "number": 7,
            "head": {"sha": "abcdef1234567", "repo": head and {"full_name": head}},
            "base": {"ref": "main"},
        },
    }


class ReviewTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.event(pr())
        env = {
            "GITHUB_WORKSPACE": temp.name,
            "GITHUB_EVENT_PATH": str(self.root / "event.json"),
            "GITHUB_EVENT_NAME": "pull_request",
            "GITHUB_TOKEN": "gh-token",
            "HAS_API_KEY": "true",
        }
        patcher = mock.patch.dict(os.environ, env)
        patcher.start()
        self.addCleanup(patcher.stop)

    def event(self, data):
        (self.root / "event.json").write_text(json.dumps(data))

    def assert_fails(self, step, text):
        out = io.StringIO()
        with redirect_stdout(out), self.assertRaises(SystemExit):
            step()
        self.assertIn(text, out.getvalue())

    def test_refuses_forks_other_events_and_missing_key(self):
        self.event(pr("stranger/shop"))
        self.assert_fails(review.prepare, "forks")
        self.event(pr(None))
        self.assert_fails(review.prepare, "forks")
        self.event(pr())
        with mock.patch.dict(os.environ, HAS_API_KEY="false"):
            self.assert_fails(review.prepare, "ANTHROPIC_API_KEY")
        with mock.patch.dict(os.environ, GITHUB_EVENT_NAME="pull_request_target"):
            self.assert_fails(review.prepare, "pull_request event")

    def test_rules_come_from_base_and_only_404_means_none(self):
        with mock.patch.object(review, "api", return_value=b"{}") as api:
            review.fetch_rules("acme/shop", "release/1")
            self.assertIn("ref=release%2F1", api.call_args[0][1])
        error = lambda code: urllib.error.HTTPError("u", code, "m", {}, None)
        with mock.patch.object(review, "api", side_effect=error(404)):
            self.assertIsNone(review.fetch_rules("acme/shop", "main"))
        with mock.patch.object(review, "api", side_effect=error(500)):
            with self.assertRaises(urllib.error.HTTPError):
                review.fetch_rules("acme/shop", "main")

    def test_symlinks_are_removed(self):
        repo = self.root / "repo"
        repo.mkdir()
        (repo / "real.txt").write_text("x")
        (repo / "file").symlink_to("/etc/hosts")
        (repo / "dir").symlink_to("/etc")
        review.remove_symlinks(repo)
        self.assertEqual(["real.txt"], os.listdir(repo))

    def run_with(self, result, **env):
        (review.work_dir() / "review").mkdir(parents=True, exist_ok=True)
        settings = dict(CLAUDE_BIN="claude", REVIEW_MODEL="m", REVIEW_BUDGET="1", ANTHROPIC_API_KEY="sk-secret", **env)
        done = mock.Mock(stdout=json.dumps(result), stderr="")
        with mock.patch.dict(os.environ, settings), mock.patch.object(review.subprocess, "run", return_value=done) as call:
            with redirect_stdout(io.StringIO()):
                review.run()
        return call

    def test_model_never_gets_github_token(self):
        call = self.run_with({"subtype": "success", "result": "ok"})
        self.assertNotIn("GITHUB_TOKEN", call.call_args[1]["env"])
        self.assertIn("--restricted", call.call_args[0][0])

    def test_failed_or_leaking_review_is_not_saved(self):
        for bad in (
            {"subtype": "error_max_budget_usd"},
            {"subtype": "success", "is_error": True, "result": "bad key"},
            {"subtype": "success", "result": "key is sk-secret"},
        ):
            with self.assertRaises(SystemExit):
                self.run_with(bad)
            self.assertFalse((review.work_dir() / "review" / "result.md").exists())

    def test_text_is_made_safe_but_code_is_kept(self):
        text = "Hi @bob ![x](http://e) <img> `@Valid List<A>`\n```java\n@Entity Set<B>\n```\n@amy"
        safe = review.make_safe(text)
        self.assertNotIn("@bob", safe)
        self.assertNotIn("@amy", safe)
        self.assertNotIn("![", safe)
        self.assertNotIn("<img", safe)
        self.assertIn("`@Valid List<A>`", safe)
        self.assertIn("@Entity Set<B>", safe)

    def test_long_comment_is_cut(self):
        self.assertLess(len(review.build_comment("a" * 100_000, "abcdef1234567", True)), 65_536)

    def publish(self, comments):
        folder = review.work_dir() / "review"
        folder.mkdir(parents=True)
        (folder / "result.md").write_text("**Summary:** fine")
        with mock.patch.object(review, "api", return_value=json.dumps(comments).encode()) as api:
            with redirect_stdout(io.StringIO()):
                review.publish()
        return api.call_args[0]

    def test_posts_first_comment_and_ignores_people_copying_the_marker(self):
        person = {"id": 1, "user": {"type": "User"}, "body": review.MARKER}
        self.assertEqual(("POST", "/repos/acme/shop/issues/7/comments"), self.publish([person])[:2])

    def test_updates_existing_comment(self):
        bot = {"id": 9, "user": {"type": "Bot"}, "body": review.MARKER + "old"}
        self.assertEqual(("PATCH", "/repos/acme/shop/issues/comments/9"), self.publish([bot])[:2])


if __name__ == "__main__":
    unittest.main()
