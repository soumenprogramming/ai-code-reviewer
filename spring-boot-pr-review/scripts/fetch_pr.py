#!/usr/bin/env python3
"""Print a GitHub pull request's diff, or one file from it, for review.

Read-only. Uses GITHUB_TOKEN if set and contacts only api.github.com.
"""
import argparse
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request

API = "https://api.github.com"
PR_URL = re.compile(r"https://github\.com/([\w.-]+)/([\w.-]+)/pull/(\d+)(?:[/?#].*)?")
HUNK = re.compile(r"@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@")
MAX_FILES = 3000  # GitHub's limit for this endpoint


class SameHostRedirect(urllib.request.HTTPRedirectHandler):
    """Never forward the token to another host."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not newurl.startswith(API + "/"):
            raise urllib.error.URLError("refused a redirect away from api.github.com")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


OPENER = urllib.request.build_opener(SameHostRedirect)


def get(path, accept="application/vnd.github+json"):
    headers = {
        "Accept": accept,
        "User-Agent": "spring-boot-pr-review",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    token = os.environ.get("GITHUB_TOKEN", "").strip()
    if token:
        headers["Authorization"] = "Bearer " + token
    try:
        with OPENER.open(urllib.request.Request(API + path, headers=headers), timeout=30) as res:
            return res.read()
    except urllib.error.HTTPError as err:
        hints = {
            401: "GITHUB_TOKEN is invalid or expired.",
            403: "Access denied or rate limit reached. Set GITHUB_TOKEN, or check its access.",
            404: "Not found. If the file or PR should exist and the repository is private, set a GITHUB_TOKEN that can read it.",
            429: "Rate limit reached. Try again later.",
        }
        sys.exit("GitHub error %d: %s" % (err.code, hints.get(err.code, "Try again later.")))
    except (urllib.error.URLError, TimeoutError) as err:
        sys.exit("Could not reach GitHub: %s" % getattr(err, "reason", err))


def number_lines(patch):
    """Prefix each line with its line number in the new file."""
    out, line_no = [], 0
    for line in patch.split("\n"):
        hunk = HUNK.match(line)
        if hunk:
            line_no = int(hunk.group(1))
            out.append(line)
        elif line.startswith(("-", "\\")):
            out.append("       " + line)
        else:
            out.append("%6d %s" % (line_no, line))
            line_no += 1
    return "\n".join(out)


def print_file(pr, path, side):
    source = pr[side]
    if not source["repo"]:
        sys.exit("The PR's source repository was deleted, so files can't be read.")
    # The base branch as it is now; the PR at its exact commit.
    ref = source["ref"] if side == "base" else source["sha"]
    raw = get(
        "/repos/%s/contents/%s?ref=%s"
        % (source["repo"]["full_name"], urllib.parse.quote(path), urllib.parse.quote(ref, safe="")),
        "application/vnd.github.raw+json",
    )
    for number, line in enumerate(raw.decode("utf-8", "replace").splitlines(), 1):
        print("%6d %s" % (number, line))


def print_diff(base, pr):
    files, page = [], 1
    while len(files) < MAX_FILES:
        batch = json.loads(get("%s/files?per_page=100&page=%d" % (base, page)))
        files.extend(batch)
        if len(batch) < 100:
            break
        page += 1

    print("PR: %s" % pr["title"])
    print("URL: %s" % pr["html_url"])
    print("Base: %s  Head: %s" % (pr["base"]["ref"], pr["head"]["sha"]))
    print("Files: %d  +%d -%d" % (pr["changed_files"], pr["additions"], pr["deletions"]))
    print("Description:\n%s" % (pr["body"] or "(none)"))

    missing = []
    for item in files:
        name = item["filename"]
        if item.get("previous_filename"):
            name = "%s (was %s)" % (name, item["previous_filename"])
        print("\n--- %s [%s, +%d -%d]" % (name, item["status"], item["additions"], item["deletions"]))
        if item.get("patch"):
            print(number_lines(item["patch"]))
        else:
            print("(no patch: binary, too large, or only renamed)")
            missing.append(item["filename"])

    if missing:
        print("\nWARNING: no patch for: " + ", ".join(missing))
    if len(files) < pr["changed_files"]:
        print("\nWARNING: GitHub returned %d of %d files." % (len(files), pr["changed_files"]))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("url", help="https://github.com/OWNER/REPO/pull/NUMBER")
    parser.add_argument("--file", help="print this whole file as it is in the PR")
    parser.add_argument("--base", action="store_true", help="read --file from the base branch instead")
    args = parser.parse_args()
    if args.base and not args.file:
        parser.error("--base needs --file")

    match = PR_URL.fullmatch(args.url.strip())
    if not match:
        parser.error("expected a URL like https://github.com/OWNER/REPO/pull/123")
    base = "/repos/%s/%s/pulls/%s" % match.groups()
    pr = json.loads(get(base))
    if args.file:
        print_file(pr, args.file, "base" if args.base else "head")
    else:
        print_diff(base, pr)


if __name__ == "__main__":
    main()
