# Runback for Boltex

**Did the same step fail before this merge?** Compare recent default-branch pushes per GitHub Actions workflow. Runback checks the exact attempts and puts both job links in one handoff.

## Try it

You need Boltex, Python 3.9+ and an internet connection. No login, API token, pip install or administrator rights.

1. Download the source ZIP and extract it. Review [the helper](serve.py) and [the GitHub reads](scripts/runback__app.py). Open a terminal in the extracted folder and start the helper. On macOS or Linux use `python3`.

   ```sh
   python -I -B serve.py
   ```

2. Leave the terminal open. Check [the pack](Runback-1.1.0.boltpack) against [SHA256SUMS](SHA256SUMS). Drop it on the Boltex launcher. The self-signed pack contains one [YAML file](runback/utilities/runback.yaml). Review the requested permissions before accepting.
3. In Boltex type `=runback`, press Space, then Enter. Review any first-run prompt. Click a public repository, then a workflow. Select **ⓘ** for the run ID and step counts. Press Esc twice to try the other repository. For your own public project, type `owner/repo` directly after the chip, press Enter, then open the matching row.

**Stop** with Ctrl+C in the terminal. The helper also exits after 30 minutes of inactivity. If Boltex cannot connect, check for the “Runback ready” message before retrying. If the port is in use, close your previous copy. Do not send queries to an unknown service.

## What counts

Runback looks at the last 40 default-branch push runs. For each workflow ID it keeps the highest attempt per run number, compares the latest two runs and checks the newest run against the branch tip. Two consecutive failures give **Still failing**. A pass directly after a failure gives **Recovered**. A result for another commit is **Older**.

The right pane summarizes the push and shows up to five workflows, each with its most recent results first. There can be missing workflows, pending jobs or checks triggered only on pull requests. This view cannot certify a release. Results may change between requests. Boltex can retain a recent view for five minutes.

Open a **Still failing** workflow to compare the first failing step of each failed job with its counterpart in the preceding observed run. Runback compares exact job and step names. Seeing the same name twice doesn't establish the cause. Missing or ambiguous evidence never counts as a match. If a long repo name exceeds Boltex's navigation limit, Runback falls back to one attempt or a GitHub link.

## Data and controls

Boltex sends the query to the local helper on 127.0.0.1 port 47863. The helper only listens on loopback and rejects browser-origin requests. Other local programs can still call the endpoint. The helper reads public data from api.github.com. Enter public names only. No credentials, request logs, telemetry, background polling or job logs. A repository lookup uses three GETs. A drill uses one more per attempt (one or two attempts, up to 40 jobs each). GitHub's [anonymous API limit](https://docs.github.com/en/rest/using-the-rest-api/rate-limits-for-the-rest-api) is usually 60 requests per IP per hour.

For multiple jobs, the report puts a failed job first when available and lists up to five other outcomes. **GitHub** opens the featured job. **Handoff** inserts its summary where you are typing. Check workflow and step names before sharing them. The names come from public repositories.

## Verify or rebuild

Place [Bolt Apps at ef14265](https://github.com/SparcleHQ/bolt-apps/tree/ef14265c0bc314514f5bffd8a0f490b27ece7ab7) beside this folder as `../bolt-apps`. Use Node 18+ and Python. On Windows substitute `../bolt-apps/bolt-apps.cmd`. The pack lives in `runback/`; the Python service and its `check.json` live at the repository root.

```sh
python -B -m unittest discover -s tests
../bolt-apps/bolt-apps lint runback --personal --json
../bolt-apps/bolt-apps check .
../bolt-apps/bolt-apps verify runback
../bolt-apps/bolt-apps verify Runback-1.1.0.boltpack
```

The offline checker uses synthetic results. The service always requests live data when you select a repository. To build a personal copy, use the toolkit's `keygen` with a key outside this folder and `pack runback --personal --key <key> --version 1.1.0 --out <new-pack>`.

Based on [local-service-template and script-template](https://github.com/SparcleHQ/bolt-apps/tree/ef14265c0bc314514f5bffd8a0f490b27ece7ab7/kit/examples). The official Python kit is pinned in [the lock file](bolt_app_kit.lock.json). Apache-2.0, see [LICENSE](LICENSE) and [NOTICE](NOTICE). Codex assisted with the implementation, tests and documentation.
