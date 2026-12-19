"""Runback's read-only loopback API. Start with python -I -B serve.py."""
import http.client
import importlib.util
import json
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from time import monotonic
from urllib.parse import parse_qs, urlsplit

HOST = "127.0.0.1"
PORT = 47863
ENTRY = Path(__file__).resolve().parent / "scripts" / "runback__app.py"
spec = importlib.util.spec_from_file_location("runback", ENTRY)
app = importlib.util.module_from_spec(spec)
spec.loader.exec_module(app)


def query(path):
    url = urlsplit(path)
    if url.scheme or url.netloc or url.fragment or url.path != "/runback" or len(path) > 900:
        raise ValueError
    args = parse_qs(url.query, strict_parsing=True, keep_blank_values=True, max_num_fields=3)
    if set(args) != {"view", "arg", "arg2"} or any(len(v) != 1 for v in args.values()):
        raise ValueError
    words = [args[k][0] for k in ("view", "arg", "arg2")]
    if any(not w.isascii() or not w.isprintable() or len(w) > 160 for w in words):
        raise ValueError
    while words and words[-1] in ("", "-"):
        words.pop()
    return words


def present(rows):
    """Keep the right pane independent of Boltex's extra Back row.

    In 1.0.2 the launcher prepends a navigation item without offsetting the
    preview index. A single, shared push overview also works on newer hosts.
    """
    rows = [r for r in rows if not r.get("nav", {}).get("back")]
    if not rows:
        return [app.notice("No results", "Return to the repository and try again.")]
    if rows[-1].get("pane") == "runs" and rows[-1]["title"] == "Push summary":
        summary = rows.pop()
        timeline = []
        for row in rows[:5]:
            trace = row["extra"].replace(" / ", "  ·  ")
            timeline.append("%s  |  %s" % (row["title"], trace))
        if len(rows) > 5:
            timeline.append("Plus %d more in the list" % (len(rows) - 5))
        intro = summary["subtitle"] + ". Recent results, newest first."
        tip = ("Open a still-failing workflow to compare its last two runs."
               if any("Compare steps" in r["subtitle"] for r in rows) else
               "Open a workflow for jobs and step counts. Push runs only.")
        body = intro + "\n\n" + "\n".join(timeline) + "\n\n" + tip
        for row in rows:
            row.update(headline=summary["headline"], scope=summary["scope"],
                       hint=summary["hint"], extra=summary["extra"], body=body)
    elif len(rows) > 1 and any("/job/" in r.get("open_url", "") for r in rows):
        # One explicitly named focus job for the links. Include the other
        # job outcomes for context, regardless of the selected row index.
        jobs = [r for r in rows if "/job/" in r.get("open_url", "")]
        focus = jobs[0]
        others = ["%s    %s" % (r["title"], r["subtitle"]) for r in jobs[1:6]]
        if len(jobs) > 6:
            others.append("Plus %d more jobs" % (len(jobs) - 6))
        notes = [r["subtitle"] for r in rows if r not in jobs]
        if others:
            notes.append("Other jobs\n" + "\n".join(others))
        focus["body"] += "\n\n" + "\n\n".join(notes)
        if len(focus["badges"]) < 3:
            count = "1 job" if len(jobs) == 1 else "%d jobs" % len(jobs)
            focus["badges"].append({"label": count, "tone": "info"})
        rows = [focus]
    for pos, row in enumerate(rows):
        row["id"] = "runback_%d" % pos
    return rows


def response(words):
    try:
        # The server always uses live reads. Only the independent test runner can load samples.
        rows = app.resolve(words, sample=False)
        rows = present(rows)
        if app.kit.validate_rows(rows, manifest_actions=2):
            raise ValueError("Incompatible result. Check GitHub directly.")
        return rows
    except (OSError, http.client.HTTPException):
        return [app.notice("GitHub unavailable", "Check your connection and try again.")]
    except ValueError as err:
        return [app.notice("Cannot read this selection", str(err))]


class Handler(BaseHTTPRequestHandler):
    server_version = "Runback"
    sys_version = ""
    timeout = 4

    def log_message(self, *args):
        pass  # Never retain launcher input, request headers or response bodies.

    def do_GET(self):
        if (self.headers.get_all("Host") != [f"{HOST}:{self.server.server_port}"] or
                self.headers.get_all("X-Runback") != ["boltex"] or
                any(k in self.headers for k in ("Origin", "Referer", "Sec-Fetch-Site"))):
            self.send_error(403)
            return
        try:
            words = query(self.path)
        except ValueError:
            self.send_error(400)
            return
        self.server.last_read = monotonic()
        data = json.dumps({"rows": response(words)}, ensure_ascii=False).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


class Server(HTTPServer):
    allow_reuse_address = False

    def handle_error(self, request, client_address):
        print("Request interrupted. Retry in Boltex.", flush=True)


def main():
    try:
        server = Server((HOST, PORT), Handler)
    except OSError:
        raise SystemExit(f"Can't listen on port {PORT}. Check for an existing Runback helper.")
    with server:
        server.last_read = monotonic()
        server.timeout = 1
        print("Runback ready. Open =runback in Boltex. Public GitHub repos only.", flush=True)
        print("Ctrl+C to stop. Exits after 30 minutes without a request.", flush=True)
        try:
            while monotonic() - server.last_read < 1800:
                server.handle_request()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
