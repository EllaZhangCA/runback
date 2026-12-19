"""Runback. Read public GitHub Actions metadata, group by workflow and pin job drill-downs.
Row builder adapted from https://github.com/SparcleHQ/bolt-apps (Apache-2.0).
"""
import http.client
import importlib.util
import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlencode

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
FILES = ("runback__config.json", "runback__fixtures.json", "bolt_app_kit.py")
spec = importlib.util.spec_from_file_location("bolt_app_kit", HERE / FILES[-1])
kit = importlib.util.module_from_spec(spec)
sys.modules["bolt_app_kit"] = kit
spec.loader.exec_module(kit)
load = kit.json_loader(str(HERE), "runback__")
CFG = load("config.json")
LIMIT = 40
OWNER = r"[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,37}[a-zA-Z0-9])?"
REPO = re.compile(OWNER + r"/[a-zA-Z0-9_.-]{1,100}")
ERRORS = {"failure", "timed_out", "startup_failure"}
LABELS = {"cancelled": "Cancelled", "action_required": "Approval needed",
          "skipped": "Skipped", "neutral": "Neutral", "stale": "Stale"}


def valid(repo):
    return bool(REPO.fullmatch(repo) and ".." not in repo and not repo.endswith("."))


def number(v):
    return type(v) is int and 0 < v < 10**18


def clean(raw, n=85):
    # Job and step names may contain arbitrary expressions from a workflow.
    s = kit.s(raw, 200)
    if re.search(r"@|://|[\\/]|[a-zA-Z0-9_=-]{32,}|(?i:token|password|secret)\s*[:=]", s):
        return "Name withheld"
    return kit.s(s, n)


def get(path):
    # No credentials, redirects, cookies, proxies, or requests to URLs found in a response.
    conn = http.client.HTTPSConnection("api.github.com", timeout=5)
    try:
        conn.request("GET", path, headers={"User-Agent": "Runback-Boltex/1.0",
                                           "Accept": "application/vnd.github+json"})
        response = conn.getresponse()
        if response.status != 200:
            if response.status in (403, 429):
                reset = response.getheader("X-RateLimit-Reset") or ""
                if response.getheader("X-RateLimit-Remaining") == "0" and re.fullmatch(r"[0-9]{10}", reset):
                    at = datetime.fromtimestamp(int(reset), timezone.utc)
                    raise ValueError("GitHub hourly limit. Retry after %s UTC." % at.strftime("%H:%M:%S"))
                raise ValueError("GitHub limited or refused this read. Try again later.")
            if response.status in (404, 410):
                raise ValueError("Check the public repository or run. It may no longer be available.")
            if 300 <= response.status < 400:
                raise ValueError("Repository moved. Use its current owner/repo.")
            raise ValueError("GitHub returned HTTP %d. Try later." % response.status)
        raw = response.read(4_000_001)
        if len(raw) > 4_000_000:
            raise ValueError("Response too large. Open GitHub for this repository.")
        try:
            data = json.loads(raw)
        except (ValueError, RecursionError):
            raise ValueError("GitHub returned unreadable data.") from None
        if not isinstance(data, list if "/commits?" in path else dict):
            raise ValueError("Unexpected GitHub response.")
        return data
    finally:
        conn.close()


def navkey(repo):
    # GitHub account names contain no dots. The underscore also supports .github.
    return repo.replace("/", "._", 1)


def notice(title, sub, icon="AlertCircle", body=""):
    return kit.row(title, sub, icon=icon, body=body or sub,
                   open_url="", copy=False, headline=title, scope=sub, hint="", extra="")


def back(label):
    return kit.row("Back", label, icon="ArrowLeft", nav={"back": True},
                   body="Return to " + label, open_url="", copy=False,
                   headline="Back to " + label, scope="Press Left to return", hint="", extra="")


def start(repo):
    if not valid(repo) or len(navkey(repo)) > 64:
        return notice("Enter a public owner/repo", "Try cli/cli. No request sent.",
                      "Search", "Use a public repository name up to 63 characters. No URLs or credentials.")
    return kit.row(repo, "Enter to inspect push runs", icon="GitMerge", open_url="",
                   nav={"view": "runs", "arg": navkey(repo)}, copy=False,
                   headline="Did the same step fail before?", scope="Public GitHub Actions",
                   hint="GitHub Actions", extra="Default branch · last 40 push runs",
                   body="Choose a repository or type owner/repo.\n\n"
                        "Open a workflow to check its first failed step against the previous run.")


def outcome(item):
    if item.get("status") == "completed":
        return item.get("conclusion") or "unknown"
    return "pending" if item.get("status") in (
        "queued", "in_progress", "waiting", "requested", "pending") else "unknown"


def classify(now, before):
    if now in ERRORS:
        return (0, "Still failing" if before in ERRORS else "Failed", "danger", "AlertCircle")
    if now == "pending":
        return (1, "Pending", "info", "Clock")
    if now == "success":
        if before in ERRORS:
            return (3, "Recovered", "success", "CheckCircle2")
        return (4, "Passed", "success", "CheckCircle2")
    return (2, LABELS.get(now, "Unclear"), "warn", "CircleSlash")


def shortsha(item):
    sha = item.get("head_sha")
    return sha[:8] if isinstance(sha, str) and re.fullmatch("[a-f0-9]{40,64}", sha) else "unknown"


def utc(item):
    date = item.get("created_at", "")
    if isinstance(date, str) and re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", date):
        return date[:10] + " " + date[11:16] + " UTC"
    return "time unavailable"


def runs(repo, branch, items, head=None):
    groups = {}
    for run in items:
        if not isinstance(run, dict):
            raise ValueError("Unreadable run. Check GitHub directly.")
        if run.get("event") != "push" or run.get("head_branch") != branch:
            continue
        if not all(number(run.get(k)) for k in ("workflow_id", "run_number", "id", "run_attempt")):
            raise ValueError("Incomplete run data. Check GitHub directly.")
        group = groups.setdefault(run["workflow_id"], {})
        key = run["run_number"]
        if key not in group or run["run_attempt"] > group[key]["run_attempt"]:
            group[key] = run
    if not groups:
        return [notice("No push runs found", "No status available for this branch."), back("repositories")]

    ordered = []
    at_head = failures = pending = 0
    for wid, history in groups.items():
        ordered_runs = [history[k] for k in sorted(history, reverse=True)]
        latest = ordered_runs[0]
        states = [outcome(r) for r in ordered_runs]
        rank, label, tone, icon = classify(states[0], states[1] if len(states) > 1 else None)
        # Only a run on this exact commit is evidence about the current tip.
        current = head is not None and head == latest.get("head_sha")
        if current:
            at_head += 1
            failures += int(rank == 0)
            pending += int(rank == 1)
        where = "HEAD" if current else ("Older" if head else "Unverified")
        name = clean(latest.get("name"), 60) or "Workflow %d" % wid
        rid, attempt = latest["id"], latest["run_attempt"]
        token = "%d.%d.%s" % (rid, attempt, navkey(repo))
        paired = None
        if label == "Still failing":
            prior = ordered_runs[1]
            paired = "%d.%d.p%d.%d.%s" % (rid, attempt, prior["id"], prior["run_attempt"], navkey(repo))
            if len(paired) <= 64:
                token = paired
        nav = {"view": "jobs", "arg": token} if len(token) <= 64 else None
        url = "https://github.com/%s/actions/runs/%d/attempts/%d" % (repo, rid, attempt)
        trail = "  /  ".join("fail" if s in ERRORS else "pass" if s == "success"
                            else LABELS.get(s, "pending" if s == "pending" else "unknown").lower()
                            for s in states[:5])
        hint = "Enter for jobs" if nav else "Long name. Open run on GitHub"
        if nav and token == paired:
            hint = "Compare steps"
        markers = [(label, tone if current else "info")]
        if head and not current:
            markers.insert(0, ("Older", "warn"))
        status = "Run #%d, attempt %d. %d of %d observed runs failed." % (
            latest["run_number"], attempt, sum(s in ERRORS for s in states), len(states))
        if nav and token == paired:
            status += "\n\nOpen this workflow to compare the first failed step with run #%d." % prior["run_number"]
        elif nav:
            status += "\n\nPress Enter for jobs and step counts."
        row = kit.row(name, "%s  ·  %s  ·  %s" % (where, shortsha(latest), hint),
                      icon=icon, nav=nav, badges=markers, open_url=url,
                      github_path=url.removeprefix("https://github.com/"),
                      headline=label + "  /  " + name, scope=repo + "  ·  " + clean(branch) + "  ·  " + shortsha(latest),
                      hint=utc(latest), extra=trail, manifest_actions=2,
                      body=status, copy=[repo, where, label + "  " + name, url])
        ordered.append((rank + (5 if head and not current else 0), -rid, row))
    ordered.sort(key=lambda x: x[:2])
    rows = [r for _, _, r in ordered]
    if head:
        stats = "%d failed, %d pending" % (failures, pending)
        coverage = "%d of %d observed workflows on HEAD" % (at_head, len(groups))
        scope = repo + " / " + clean(branch) + " / " + head[:8]
        link = "https://github.com/%s/commit/%s" % (repo, head)
        rows.append(kit.row("Push summary", coverage, icon="FileText",
                            headline=stats if at_head else "No push runs on HEAD", scope=scope,
                            hint=utc(max(items, key=lambda r: r["id"])), extra="%d push runs sampled" % len(items),
                            body=coverage + ". Push workflows only. Other required checks may exist.",
                            copy=[scope, coverage, stats if at_head else "No HEAD results", link],
                            open_url=link, github_path=link.removeprefix("https://github.com/"),
                            manifest_actions=2, pane="runs"))
    return rows + [back("repositories")]


def step_comparison(repo, job, step, previous):
    """Compare exact, untruncated names only. Never infer a root cause."""
    if not previous or not step:
        return None
    old_id, old_jobs = previous
    if old_jobs is None:
        return ("Previous run unavailable", "")
    matches = [j for j in old_jobs if j.get("name") == job.get("name")]
    if len(matches) != 1:
        return ("No unique job match on the previous run", "")
    old = matches[0]
    if (not job.get("name") or clean(job["name"]) != job["name"] or outcome(old) not in ERRORS
            or old_id != old.get("run_id") or not number(old.get("id"))):
        return ("No comparable failure on the previous run", "")
    other = next((s.get("name") for s in old.get("steps") or [] if s.get("conclusion") in ERRORS), "")
    if not other or clean(other) != other or clean(step) != step:
        return ("Previous step comparison unavailable", "")
    same = other == step
    phrase = "Same first failed step" if same else "Different step, previously " + other
    sha = shortsha(old)
    context = " on " + sha if sha != "unknown" else " in run " + str(old_id)
    url = "https://github.com/%s/actions/runs/%d/job/%d" % (repo, old_id, old["id"])
    return (phrase + context, url)


def jobs(repo, run_id, attempt, items, total, previous=None):
    if type(total) is not int or total < len(items) or (not items and total):
        raise ValueError("Incomplete job data. Open the run on GitHub.")
    url = "https://github.com/%s/actions/runs/%d/attempts/%d" % (repo, run_id, attempt)
    out = []
    for job in items:
        if not isinstance(job, dict) or not number(job.get("id")):
            raise ValueError("Unreadable job. Open the run on GitHub.")
        if job.get("run_id", run_id) != run_id or job.get("run_attempt", attempt) != attempt:
            raise ValueError("GitHub returned a different run or attempt. Reload the workflow.")
        name = clean(job.get("name")) or "Job %d" % job["id"]
        rank, label, tone, icon = classify(outcome(job), None)
        steps = job.get("steps") or []
        if not isinstance(steps, list) or not all(isinstance(s, dict) for s in steps):
            raise ValueError("Unexpected job steps. Open the run on GitHub.")
        fails = [s for s in steps if s.get("conclusion") in ERRORS]
        problem = clean(fails[0].get("name")) if fails else ""
        stage = problem or ("No failed step reported" if rank == 0 else label)
        job_url = "https://github.com/%s/actions/runs/%d/job/%d" % (repo, run_id, job["id"])
        summary = "%s · %s · %s" % (repo, shortsha(job), label)
        detail = "First failed step: " + stage if fails else stage
        text = name + " at " + shortsha(job) + ". Use Handoff for the result and job link."
        lines = [summary, name + (" / " + detail if fails else ""), job_url]
        badges = [(label, tone)]
        if rank == 0 and fails and previous:
            unique = total == len(items) and sum(j.get("name") == job.get("name") for j in items
                                                if isinstance(j, dict)) == 1
            comparison = step_comparison(repo, job, fails[0].get("name"), previous) if unique else None
            if comparison:
                phrase, previous_url = comparison
                text = name + " failed on " + shortsha(job) + ".\n" + phrase + "."
                if previous_url:
                    badges.append(("Same step" if phrase.startswith("Same") else "Step changed", "warn"))
                    lines.extend([phrase, previous_url])
                    text += "\n\nHandoff includes both job links."
        out.append((rank, kit.row(name, stage, icon=icon, open_url=job_url, manifest_actions=2,
                                  github_path=job_url.removeprefix("https://github.com/"),
                                  badges=badges, headline=detail, scope=repo,
                                  hint="#%d  ·  attempt %d" % (run_id, attempt),
                                  extra="%d of %d steps failed" % (len(fails), len(steps)) if steps else "Steps unavailable",
                                  body=text, copy=lines)))
    rows = [r for _, r in sorted(out, key=lambda t: t[0])]
    if total > len(items):
        rows.insert(0, notice("Partial job list", "Showing %d of %d jobs. Check the rest on GitHub." % (len(items), total)))
    if not rows:
        rows.append(notice("No jobs reported", "This attempt may be waiting or skipped.", body=url))
    return rows + [back("workflows")]


def resolve(words, sample=False):
    view = words[0] if words else "overview"
    if view in ("overview", "runs", "jobs") and len(words) <= 1:
        return [start(url.removeprefix("https://github.com/")) for url in CFG["repos"]]
    if view == "overview" and len(words) == 2:
        return [start(words[1])]
    if view not in ("runs", "jobs") or len(words) != 2:
        return [start(view if len(words) == 1 else "")]
    token = words[1]
    if len(token) > 64:
        raise ValueError("Selection too long.")
    if view == "jobs":
        hit = re.fullmatch(r"([1-9][0-9]{0,17})\.([1-9][0-9]{0,17})\."
                           r"(?:p([1-9][0-9]{0,17})\.([1-9][0-9]{0,17})\.)?(.+)", token)
        if not hit:
            raise ValueError("Select a run to see jobs.")
        rid, attempt, old_id, old_attempt, token = hit.groups()
    repo = token.replace("._", "/", 1)
    if not valid(repo) or "/" in token:
        raise ValueError("Use a public owner/repo.")
    prefix = "/repos/" + repo
    if sample:
        data = load("fixtures.json")
        def read(path):
            if path not in data:
                raise ValueError("No sample for this selection.")
            return data[path]
    else:
        read = get
    if view == "jobs":
        result = read(prefix + "/actions/runs/%s/attempts/%s/jobs?per_page=40" % (rid, attempt))
        if not isinstance(result.get("jobs"), list):
            raise ValueError("Missing job list.")
        previous = None
        if old_id and old_id != rid:
            old_jobs = None
            try:
                prior = read(prefix + "/actions/runs/%s/attempts/%s/jobs?per_page=40" % (old_id, old_attempt))
                if isinstance(prior, dict) and isinstance(prior.get("jobs"), list):
                    # Check the attempt, job ids, step shapes and page completeness first.
                    jobs(repo, int(old_id), int(old_attempt), prior["jobs"], prior.get("total_count"))
                    if len(prior["jobs"]) == prior["total_count"]:
                        old_jobs = prior["jobs"]
            except (ValueError, OSError, http.client.HTTPException):
                pass  # A failed comparison must not hide the current job.
            previous = (int(old_id), old_jobs)
        return jobs(repo, int(rid), int(attempt), result["jobs"], result.get("total_count"), previous)
    branch = read(prefix).get("default_branch")
    if not isinstance(branch, str) or not 0 < len(branch) <= 255:
        raise ValueError("Default branch unavailable.")
    query = urlencode({"branch": branch, "event": "push", "per_page": LIMIT})
    result = read(prefix + "/actions/runs?" + query)
    if not isinstance(result.get("workflow_runs"), list):
        raise ValueError("Missing workflow list.")
    tip = read(prefix + "/commits?" + urlencode({"sha": branch, "per_page": 1}))
    if not isinstance(tip, list) or not tip or not isinstance(tip[0], dict) or not isinstance(
            tip[0].get("sha"), str) or not re.fullmatch(r"[0-9a-f]{40,64}", tip[0]["sha"]):
        raise ValueError("Branch tip unavailable. Cannot match runs to HEAD.")
    return runs(repo, branch, result["workflow_runs"], tip[0]["sha"])


def pane(labels):
    lines = ['kind: entity_preview', 'mode: selected_row', 'bind:',
             '  title: "{{row.headline}}"', '  subtitle: "{{row.scope}}"', '  fields:']
    for field, label in zip(("hint", "extra"), labels):
        lines.append('    - { label: "%s", value: "{{row.%s}}" }' % (label, field))
    return lines + ['  body: "{{row.body}}"']


def emit_yaml():
    head = """# Runback. Generated with python scripts/runback__app.py --emit-yaml
schema_version: 1
runtime: http_local
id: runback
chip: runback
title: "Runback | GitHub Actions"
icon: Activity
description: "Which checks are still failing? Start the Runback helper, then choose a public repository."
placeholder_examples: ["cli/cli", "rust-lang/rust"]
emits: Generic
args:
  - { name: view, from: "query.word(0)", default: overview }
  - { name: arg, from: "query.word(1)", default: "-" }
  - { name: arg2, from: "query.word(2)", default: "-" }
http:
  host: 127.0.0.1
  port: 47863
  request: { method: GET, path: "/runback?view={{view}}&arg={{arg}}&arg2={{arg2}}" }
  headers: { X-Runback: boltex }
  parse: json
  rows_path: rows
  timeout_seconds: 19
presentation:
  widget: list
  title_field: title
  subtitle_field: subtitle
  view_arg: view""".splitlines()
    home = pane(("Source", "Scope"))
    views = {"overview": home, "runs": pane(("Started", "Newest first")),
             "jobs": pane(("Run", "Steps")) + ["  actions: [open, copy]"]}
    return kit.bridge_yaml(head, home, views, [
        '  - { id: open, kind: url, target: row, label: GitHub, url_template: "https://github.com/{{row.github_path}}" }',
        '  - { id: copy, kind: composer, target: row, label: Handoff, insert: "{{row.copy_text}}" }'])


def main(argv):
    if argv[1:] == ["--emit-yaml"]:
        print(emit_yaml(), end="")
        return
    sample = kit.fixture_mode(os.environ.get("BOLT_APP_FIXTURE"), False)
    try:
        result = resolve(kit.split_args(argv, FILES), sample)
    except (OSError, http.client.HTTPException):
        result = [notice("GitHub unavailable", "Check your network and try again."), back("previous view")]
    except ValueError as err:
        result = [notice("Cannot read this selection", str(err)), back("previous view")]
    if sample:
        result.insert(0, notice("Sample data", "Offline check only", "FileText"))
    kit.emit(result)


if __name__ == "__main__":
    kit.run_guarded(main, sys.argv)
