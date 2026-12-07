# Demo script (4 minutes)

The demo shows the actual system on real data: a recorded test-split run replayed side by side, then the real
framework running live on a harder SWE-bench bug in its official Docker image, and the official SWE-bench tests
scoring the patch it just wrote. Spoken text is about 470 words; the rest of the time is clicking and watching.

## Before the slot (15 minutes, on the presenting laptop)

1. Update the code and install it with the SWE-bench harness. Docker Desktop must be running.

   ```bash
   git pull && pip install -e ".[eval]"
   ```

2. Download the official test image of the harder showcase bug once (4.2 GB; do it the day before):

   ```bash
   docker pull --platform linux/amd64 swebench/sweb.eval.x86_64.django_1776_django-11532:latest
   ```

   If the pull prints nothing for a minute, Docker's keychain helper is stuck. Pull without it (the image is public):

   ```bash
   mkdir -p /tmp/dcfg && echo '{}' > /tmp/dcfg/config.json && DOCKER_CONFIG=/tmp/dcfg docker pull --platform linux/amd64 swebench/sweb.eval.x86_64.django_1776_django-11532:latest
   ```

3. Check that the demo works on this machine (about 15 seconds):

   ```bash
   python -m pytest -q tests/test_demo.py
   ```

4. Start the viewer and open <http://127.0.0.1:8765> in a full-screen browser window, zoomed to about 110%:

   ```bash
   python -m mabench.demo
   ```

5. Warm up with one full pass: press **Run live** (about 40 seconds), then **Check this patch with the official
   tests now** in the improved column. It must end with "Resolved: 1 of 1 tests for the bug now pass, 148 of 148
   existing tests still pass" (about 30 seconds on an M-series Mac, which runs the x86 image under emulation).
   This also caches the dataset, so both steps then work without internet.
6. Reload the page, select the first showcase bug (django-14122, 400k) and set the speed to **2×**.
7. Record a backup: one full pass through this script with the screen recorder. Name the file
   `demo_backup_recording.mov` so it is clearly marked as a recording.

## Script

**0:00 · What the tool is** (on the first showcase bug, before pressing anything)

> This is the tool we built to see where a coding team spends its budget. It is meant for people who build
> multi-agent systems and need to know why a team fails, not only that it fails. We pick one real Django bug and
> watch the single agent, the baseline team and our improved team work on it with the same 400 thousand tokens.
> Each column is one system. The bar is its budget, colored by role, and the list shows every action it takes.
> This first one is a replay of our recorded test runs, read straight from the trace files.

**0:30 · Replay django-14122** (press **Replay**, speed 2×)

> On the left, the single agent searches and reads. In the middle, the baseline Architect is doing the same thing,
> and its bar only has one color: the Coder never gets a turn.

Press **Space** to pause when the improved column shows "Framework hands off" (around 170k on the clock).

> Here is the key moment. On the right, the improved Architect has used its 140 thousand token share, so the
> framework hands the task to the Coder, together with the code lines the Architect found.

Press **Space** to resume. When the clock stops:

> The Coder makes a one-line fix and the Tester runs 248 tests. Only the improved team produced a patch; both
> others ran out of budget with an empty patch.

**1:30 · Live: a harder bug, django-11532** (press **Run live**)

> Now a harder bug, run live. Django crashes when it sends an email from a computer whose name has non-ASCII
> characters, and the reference fix touches five files. What runs now is our real framework, inside the official
> Docker image of this issue: every search, file edit and test command happens on this laptop right now. Only the
> model is replaced. Each call returns the reply the model gave in our recorded run, so there is no API cost and no
> network risk.

While it runs (about 40 seconds), point at the improved column:

> The Architect uses its share and hands off. The Coder fixes one file. The Tester catches that the fix is
> incomplete and sends it back, and the Coder fixes the second file. The baseline Architect again explores until the
> budget is gone.

When all three columns finish, press **Check this patch with the official tests now** in the improved column:

> This patch was just written by the live run. Now the official SWE-bench harness checks it: the test written for
> this bug must pass, and the existing tests must still pass.

After about 30 seconds:

> One of one bug test passes and 148 of 148 existing tests still pass, so the issue is resolved.

**2:55 · A failure: django-12406** (choose the third showcase bug, press **E**)

> We also want to show where our system fails. Here the improved team changed one of the two files that needed a
> fix. Its Tester ran 606 existing tests, they all passed, and it reported the fix as verified. The official tests
> still fail, because the Tester checks with tests that do not cover the bug.

**3:30 · Close**

> The page is one command, and every number on it comes from the run files; the line at the bottom is our main
> result, 24 of 50 for the improved team. The viewer, the runs and its tests are in the repository. Thank you.

## If something goes wrong

| Problem | What to do |
|---|---|
| **Run live** or the check says Docker, the image or the harness is missing | Say: "Docker is not available here, so here is the same run recorded." Choose **A harder bug** (django-11532, the recorded run), press **E**, or play the backup recording from 1:30. |
| The check is still running after 60 seconds | Go on with the failure case (django-12406); then choose **Live now: django-11532** again and press **E**: the check is still followed and its result shows. |
| No internet in the room | Start the viewer with `HF_HUB_OFFLINE=1 python -m mabench.demo`; the warm-up cached everything the check needs. |
| The page does not load | Restart `python -m mabench.demo`; if it still fails, play the backup recording and say it is a recording. |
| Port 8765 is in use | `python -m mabench.demo --port 8770` and open that port. |
| Running out of time | Skip the failure case (2:55) and go straight to the close. |

## Questions we may get

- **Is the live run real?** The framework is: budget ledger, role shares, handoffs, case file, locks and every
  tool call run now in the official image, and they produce the same 218 events, token counts and patch as the
  recorded run. The model is not: its replies are read from the recorded run (`mabench/replay.py`). A few long
  scratch scripts of the baseline were stored shortened in the trace, so they print a SyntaxError in the replay;
  they are the agent's own throwaway scripts and do not change the run.
- **Is the replay real?** Yes. Each column reads the trace that the run wrote during the test split (code tag
  `v3-frozen`, Gemini 3.8 Flash); the verdicts come from the official SWE-bench harness (`demo/runs/resolved.json`),
  and the live check reproduces the verdict for django-11532.
- **Why not call the real model live?** A real run takes about 5 minutes and costs about 50 cents, and the model
  would not give the same answer twice. It can be started with `python -m mabench.run` into `results/live` and
  watched in this viewer with `python -m mabench.demo demo/runs results/live`.
- **Can you check another patch live?** Yes, any recorded patch, once the issue's Docker image has been pulled; the
  first check of a new issue downloads about 4 GB.
- **How reliable is it?** 131 automated tests, including smoke tests of the server, the live run, the replay and the
  official check; the 315 recorded runs had 8 failures from API rate limits, which the runner retries and the analysis
  excludes.
