"""Run a review with the OpenAI Responses API and three read-only file tools."""
import json
import os
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path

URL = "https://api.openai.com/v1/responses"
DEFAULT_MODEL = "gpt-6.2-sol"
# US dollars per million tokens: input, cached input, output (December 2026).
PRICES = {
    "gpt-6.3-astra": (8.00, 0.40, 40.00),
    "gpt-6.2-sol": (2.00, 0.10, 10.00),
    "gpt-6.1-terra": (1.00, 0.05, 5.00),
    "gpt-6-luna": (0.10, 0.01, 0.50),
    "gpt-5.5": (5.00, 0.50, 30.00),
}
MAX_TURNS = 30
MAX_SECONDS = 900
MAX_TEXT = 60_000


class ReviewError(Exception):
    pass


class NoRedirect(urllib.request.HTTPRedirectHandler):
    """Never forward the API key to another address."""

    def redirect_request(self, *args):
        return None


OPENER = urllib.request.build_opener(NoRedirect)


def tool(name, description, **properties):
    return {
        "type": "function",
        "name": name,
        "description": description,
        "strict": True,
        "parameters": {
            "type": "object",
            "properties": properties,
            "required": list(properties),
            "additionalProperties": False,
        },
    }


PATH = {"type": "string", "description": "Path relative to the review folder, such as repo/src"}
TOOLS = [
    tool("read_file", "Read a text file with line numbers. Long files come in parts.",
         path=PATH, start_line={"type": "integer", "description": "First line to read, from 1"}),
    tool("search", "Search file contents with an extended regular expression (grep -E).",
         pattern={"type": "string"}, path=PATH),
    tool("list_files", "List all files under a folder.", path=PATH),
]


def inside(work, path):
    root = Path(work).resolve()
    target = (root / path).resolve()
    if target != root and root not in target.parents:
        raise ValueError("path is outside the review folder")
    return target


def read_file(work, path, start_line):
    lines = inside(work, path).read_text(encoding="utf-8", errors="replace").splitlines()
    out, size = [], 0
    for number in range(max(start_line, 1), len(lines) + 1):
        line = "%6d %s" % (number, lines[number - 1][:2000])
        size += len(line) + 1
        if size > MAX_TEXT:
            out.append("(more: continue with start_line %d)" % number)
            break
        out.append(line)
    return "\n".join(out) or "(no lines)"


def search(work, pattern, path):
    target = inside(work, path)
    if not target.exists():
        raise ValueError("no such file or folder")
    done = subprocess.run(
        ["grep", "-rnIE", "--exclude-dir=.git", "-e", pattern, "--", str(target.relative_to(Path(work).resolve()))],
        cwd=work, env={"PATH": os.environ.get("PATH", "")}, stdin=subprocess.DEVNULL,
        capture_output=True, text=True, errors="replace", timeout=20,
    )
    if done.returncode > 1:
        raise ValueError(done.stderr[:300])
    lines = done.stdout.splitlines()
    more = "\n(%d more matches)" % (len(lines) - 200) if len(lines) > 200 else ""
    return ("\n".join(line[:400] for line in lines[:200]) or "(no matches)") + more


def list_files(work, path):
    root, found = Path(work).resolve(), []
    for folder, dirs, files in os.walk(inside(work, path)):
        dirs[:] = sorted(d for d in dirs if d != ".git")
        found += [str((Path(folder) / name).relative_to(root)) for name in sorted(files)]
    more = "\n(%d more files: list a smaller folder)" % (len(found) - 1000) if len(found) > 1000 else ""
    return ("\n".join(found[:1000]) or "(no files)") + more


HANDLERS = {"read_file": read_file, "search": search, "list_files": list_files}


def call_tool(work, call):
    try:
        return HANDLERS[call["name"]](work, **json.loads(call["arguments"]))
    except (OSError, ValueError, KeyError, TypeError, subprocess.TimeoutExpired) as err:
        return "Error: %s" % err


def post(key, body, deadline):
    request = urllib.request.Request(URL, method="POST", data=json.dumps(body).encode(), headers={
        "Authorization": "Bearer " + key, "Content-Type": "application/json"})
    for attempt in range(4):
        wait = 2 ** (attempt + 1)
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            break
        try:
            with OPENER.open(request, timeout=min(remaining, 600)) as response:
                return json.loads(response.read())
        except urllib.error.HTTPError as err:
            try:
                error = json.loads(err.read()).get("error") or {}
            except ValueError:
                error = {}
            details = "%s %s" % (error.get("type"), error.get("code"))
            if err.code == 401:
                raise ReviewError("OpenAI rejected the API key. Check the OPENAI_API_KEY secret.")
            if any(word in details for word in ("quota", "credit_balance", "limit_exceeded")) and "rate_limit" not in details:
                raise ReviewError("The OpenAI account has no credit left or reached its spending limit.")
            if err.code != 429 and err.code < 500:
                raise ReviewError("OpenAI refused the request (%d): %s" % (err.code, str(error.get("message"))[:300]))
            problem = "OpenAI returned error %d" % err.code
            retry_after = err.headers.get("Retry-After", "") if err.headers else ""
            if retry_after.isdigit():
                wait = int(retry_after)
        except (urllib.error.URLError, OSError) as err:
            # A timed-out request may still be billed, so don't send it again.
            raise ReviewError("Could not get an answer from OpenAI: %s" % err)
        if attempt == 3 or time.monotonic() + wait > deadline:
            raise ReviewError(problem + " repeatedly. Try again later.")
        time.sleep(wait)
    raise ReviewError("The review took longer than 15 minutes.")


def price_of(model, usage):
    new, cached, output = PRICES.get(model, PRICES["gpt-6.3-astra"])  # unknown: assume the highest
    hits = (usage.get("input_tokens_details") or {}).get("cached_tokens", 0)
    return ((usage["input_tokens"] - hits) * new + hits * cached + usage["output_tokens"] * output) / 1e6


def review(key, model, budget, instructions, prompt, work):
    """Return the report and its estimated cost."""
    if model not in PRICES:
        print("No price is known for %s, so the cost estimate assumes the highest price." % model)
    history = [{"role": "user", "content": prompt}]
    deadline = time.monotonic() + MAX_SECONDS
    spent = 0.0
    for turn in range(1, MAX_TURNS + 1):
        # Keep part of the budget for writing the report.
        finish = spent > budget * 0.6 or turn == MAX_TURNS
        if finish:
            history.append({"role": "user", "content":
                            "Stop reading and write the report now. List what you could not check as not reviewed."})
        response = post(key, {
            "model": model,
            "instructions": instructions,
            "input": history,
            "tools": TOOLS,
            "tool_choice": "none" if finish else "auto",
            "max_output_tokens": 25_000,
            "store": False,
            "include": ["reasoning.encrypted_content"],
        }, deadline)
        spent += price_of(model, response["usage"])
        if response.get("status") != "completed":
            reason = (response.get("incomplete_details") or {}).get("reason") or response.get("status")
            raise ReviewError("The review did not finish (%s). Estimated cost: $%.2f" % (reason, spent))
        history += response["output"]
        calls = [item for item in response["output"] if item["type"] == "function_call"]
        if not calls:
            text = "".join(
                part.get("text", "")
                for item in response["output"] if item["type"] == "message"
                for part in item["content"] if part["type"] == "output_text"
            )
            if not text.strip():
                raise ReviewError("OpenAI returned an empty review.")
            return text, spent
        if spent >= budget:
            break
        history += [{"type": "function_call_output", "call_id": call["call_id"], "output": call_tool(work, call)}
                    for call in calls]
    raise ReviewError("The review reached its limit. Estimated cost: $%.2f" % spent)
