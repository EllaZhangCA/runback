# Runback

Find the first failed step in a public repository's latest push. See which workflows are still failing, recovered, pending or last ran on a different commit.

Start the helper from the source repository with `python -I -B serve.py` (use `python3` on macOS and Linux). Keep it open. In Boltex, run `=runback`, choose a repository and press Enter. Select a workflow for its exact run attempt. Handoff inserts a short summary and job link.

Only the helper contacts GitHub. The launcher sends your selection to port 47863 on this computer. The helper requests public GitHub metadata without an account or token. Use public repository names only. It never downloads job logs. Results cover the latest 40 default-branch push runs. Pull requests and merge rules are outside that scope.

Based on the Apache-2.0 [Bolt Apps templates](https://github.com/SparcleHQ/bolt-apps/tree/main/kit/examples). See the repository for setup, tests, LICENSE and NOTICE.
