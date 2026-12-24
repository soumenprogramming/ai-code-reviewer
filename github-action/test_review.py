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
import openai_review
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
            "HAS_OPENAI_KEY": "true",
            "OPENAI_API_KEY": "",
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
        with mock.patch.dict(os.environ, HAS_OPENAI_KEY="false"):
            self.assert_fails(review.prepare, "both are empty")
        with mock.patch.dict(os.environ, HAS_ANTHROPIC_KEY="true"):
            self.assert_fails(review.prepare, "not both")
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

    def prepare_with_head(self, sha):
        details = {"title": "t", "html_url": "u", "base": {"ref": "main"}, "head": {"sha": sha},
                   "changed_files": 0, "additions": 0, "deletions": 0, "body": None}
        get = lambda path: json.dumps([] if "/files" in path else details).encode()
        with mock.patch.object(review.fetch_pr, "get", side_effect=get), \
                mock.patch.object(review, "fetch_rules", return_value=b"{}"):
            review.prepare()

    def test_prepare_refuses_a_diff_from_a_newer_commit(self):
        with redirect_stdout(io.StringIO()):
            self.prepare_with_head("abcdef1234567")
        folder = review.work_dir() / "review"
        self.assertEqual(["diff.txt", "rules.json", "spring-checks.md"], sorted(os.listdir(folder)))
        self.assert_fails(lambda: self.prepare_with_head("newer"), "out of date")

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

    def test_escaped_backticks_and_mismatched_fences_are_not_code(self):
        for text in ("\\`@bob ![x](u)\\`", "````\ncode\n```\n@bob ![x](u)", "``` a`b\n@bob ![x](u)\n```"):
            safe = review.make_safe(text)
            self.assertNotIn("@bob", safe)
            self.assertNotIn("![", safe)
        nested = "````md\n```java\n@Valid\n```\n````"
        self.assertEqual(nested, review.make_safe(nested))

    def test_invalid_budgets_are_refused(self):
        for value in ("0", "-1", "nan", "inf", "", "abc"):
            self.assert_fails(lambda: review.check_budget(value), "max-budget-usd")
        review.check_budget("0.5")

    def test_instructions_only_trust_base_rules(self):
        self.run_with({"subtype": "success", "result": "ok"})
        text = (review.work_dir() / "review" / "instructions.md").read_text()
        self.assertIn("Team rules come only from `review/rules.json`", text)
        self.assertNotIn("exists only in the PR", text)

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

    def test_posts_first_comment_and_ignores_others_using_the_marker(self):
        others = [{"id": 1, "user": {"login": name}, "body": review.MARKER} for name in ("bob", "other[bot]")]
        self.assertEqual(("POST", "/repos/acme/shop/issues/7/comments"), self.publish(others)[:2])

    def test_updates_existing_comment(self):
        bot = {"id": 9, "user": {"login": "github-actions[bot]"}, "body": review.MARKER + "old"}
        self.assertEqual(("PATCH", "/repos/acme/shop/issues/comments/9"), self.publish([bot])[:2])


def reply(*output, status="completed", tokens=1000):
    return {"status": status, "output": list(output),
            "usage": {"input_tokens": tokens, "input_tokens_details": {"cached_tokens": 0}, "output_tokens": 100}}


def call(name, **arguments):
    return {"type": "function_call", "call_id": "c1", "name": name, "arguments": json.dumps(arguments)}


REPORT = {"type": "message", "content": [{"type": "output_text", "text": "**Summary:** fine"}]}


class OpenAiTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.work = Path(temp.name) / "work"
        (self.work / "repo").mkdir(parents=True)
        (self.work / "repo" / "App.java").write_text("class App {\n  int x;\n}\n")
        (Path(temp.name) / "secret.txt").write_text("secret")

    def review(self, *replies, budget=1.0):
        # Copy each request, because the history keeps growing afterwards.
        self.sent, queue = [], list(replies)

        def post(key, body, deadline):
            self.sent.append(json.loads(json.dumps(body)))
            return queue.pop(0)

        with mock.patch.object(openai_review, "post", side_effect=post):
            return openai_review.review("key", "gpt-6.2-sol", budget, "skill", "prompt", self.work)

    def test_tool_result_and_reasoning_are_sent_back(self):
        thinking = {"type": "reasoning", "id": "r1", "encrypted_content": "abc"}
        ask = call("read_file", path="repo/App.java", start_line=2)
        text, cost = self.review(reply(thinking, ask), reply(REPORT))
        self.assertEqual("**Summary:** fine", text)
        self.assertAlmostEqual(0.006, cost)
        second = self.sent[1]["input"]
        self.assertEqual([thinking, ask], second[1:3])
        self.assertEqual("c1", second[3]["call_id"])
        self.assertIn("     2   int x;", second[3]["output"])
        self.assertFalse(self.sent[0]["store"])

    def test_tools_cannot_leave_the_folder(self):
        (self.work / "repo" / "link").symlink_to(self.work.parent / "secret.txt")
        for path in ("../secret.txt", str(self.work.parent / "secret.txt"), "repo/link"):
            for ask in (call("read_file", path=path, start_line=1), call("search", pattern="secret", path=path),
                        call("list_files", path=path)):
                self.assertIn("outside the review folder", openai_review.call_tool(self.work, ask))

    def test_search_list_and_bad_calls(self):
        run = lambda ask: openai_review.call_tool(self.work, ask)
        self.assertEqual("repo/App.java:2:  int x;", run(call("search", pattern="int +x", path="repo")))
        self.assertEqual("(no matches)", run(call("search", pattern="--version", path=".")))
        self.assertEqual("repo/App.java", run(call("list_files", path=".")))
        for bad in (call("search", pattern="(", path="."), call("read_file", path="none", start_line=1),
                    call("shell", command="ls"), call("read_file", wrong=1)):
            self.assertTrue(run(bad).startswith("Error"), run(bad))

    def test_asks_for_report_before_budget_runs_out(self):
        ask = call("list_files", path=".")
        self.review(reply(ask, tokens=350_000), reply(REPORT))
        self.assertEqual(["auto", "none"], [body["tool_choice"] for body in self.sent])

    def test_stops_at_budget_and_on_incomplete_answers(self):
        with self.assertRaisesRegex(openai_review.ReviewError, "limit"):
            self.review(reply(call("list_files", path="."), tokens=600_000))
        with self.assertRaisesRegex(openai_review.ReviewError, "did not finish"):
            self.review(reply(REPORT, status="incomplete"))

    def post_with(self, *results):
        with mock.patch.object(openai_review.OPENER, "open", side_effect=results) as opened, \
                mock.patch.object(openai_review.time, "sleep"):
            try:
                return openai_review.post("k", {}, openai_review.time.monotonic() + 900), opened.call_count
            except openai_review.ReviewError as err:
                return str(err), opened.call_count

    def test_retries_only_temporary_errors(self):
        def error(status, code):
            body = io.BytesIO(json.dumps({"error": {"type": code, "code": code, "message": "m"}}).encode())
            return urllib.error.HTTPError("u", status, "m", {}, body)
        ok = mock.MagicMock()
        ok.__enter__.return_value.read.return_value = b'{"a": 1}'
        self.assertEqual(({"a": 1}, 3), self.post_with(error(429, "rate_limit_exceeded"), error(503, "x"), ok))
        for status, code, text in ((401, "invalid_api_key", "rejected"), (429, "insufficient_quota", "no credit"),
                                   (400, "bad", "refused")):
            message, count = self.post_with(error(status, code))
            self.assertIn(text, message)
            self.assertEqual(1, count)


if __name__ == "__main__":
    unittest.main()
