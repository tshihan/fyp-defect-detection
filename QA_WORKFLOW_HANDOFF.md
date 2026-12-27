# QA workflow redesign handoff

## Goal

Make the FYP's inspection → manual correction → retraining workflow easy to follow for a QA engineer using the app for the first time. The Steel demo inspected 22 images, then showed how easy it is to lose track of review, collection, and retraining across screens.

## Agreed scope

- The QA engineer runs inspections, reviews flagged results, and completes the review. The model owner decides when to retrain. For the FYP, a single person can do both tasks.
- The FYP app owns inspection, guidance through the review handoff, correction collection, and retraining. Label Studio remains the only place users draw, edit, or submit annotations. Keep its editor and existing behavior.
- Workflow, navigation, page layouts, colors, and typography can change. Use a restrained, professional interface that makes the next action easy to find.
- Small backend changes are approved where they support the handoff, such as opening a specific Label Studio task and identifying reviews ready to collect.
- Keep retraining separate from day-to-day review. Use judgment on where existing features belong in the navigation. Preserve access to PDF reports, inspection history, audit views, the conveyor demo, and retraining.
- Preserve existing data, model behavior, annotation formats, and the rule that held-out test images stay out of training.
- Mobbin, Dribbble, and Awwwards may be used for UX references. The design should suit this QA workflow and the existing app's capabilities.

## Current checkpoint

- Branch: `codex/qa-workflow-ux`. Application baseline: `bdf40e6` on `main`. The first redesign pass is implemented on the UX branch.
- The QA workflow is visible as Inspect → Choose images → Review & collect. Inspect has explicit source choices and optional settings. The results page points to the next step, including an optional spot check when no detections are flagged. Review progress is scoped to the inspection when reached from its results or queue.
- The handoff shows the next pending Label Studio task, saves corrections only for the selected inspection, and keeps a product-wide review view. Retrain stays under Model tools. The navigation works on narrow screens.
- Checks passed: 42 backend tests, Ruff, generated API types, TypeScript, and frontend lint. Isolated Chromium verification used real inference and Label Studio. It checked a no-detection run, an exact task link, saving two dataset annotations, collecting one inspection while leaving the other ready to collect, the inspection PDF, and access to Retrain from the mobile menu.
- First-pass Chromium verification and screenshots are in `/private/tmp/fyp-ux.fVpNAg` on this machine.
- Follow-up QA covered the rest of the planned verification without application changes. Full Chromium smoke against the built app returned 8 passed and 19 failed. All 19 failures were clean-console assertions for the known React Router `HydrateFallback` warning. The upload, inspection result, and lightbox assertions passed before that warning failed their test. The warning remains explicitly out of scope.
- Focused Firefox and WebKit checks passed for selecting image input, opening review progress, and navigating to Reports. Additional Chromium checks passed for all-skipped review, resending from a later inspection without duplicating the task, clearing inspection scope when switching product, and the offline review recovery screen. These ran with copied data and a separate Label Studio database.
- Follow-up logs, Playwright JSON and traces, and focused browser scripts are in `/private/tmp/fyp-ux-check.VCBSXa` on this machine.
- The working tree already contained unrelated documentation edits and untracked files when this branch was created. Keep them out of UX commits.
- The user accesses the dev frontend at `http://localhost:5173`. It proxies API requests to FastAPI at port 8000. Label Studio uses port 8080.

## Review navigation follow-up

- QA feedback: the sidebar and the inspection button both led to similar-looking review screens, so it was hard to tell whether collection covered the project or the current inspection.
- The sidebar now opens the Review inbox, a list with one row per inspection and pending or ready counts. An inbox row and Open inspection review from results or the queue reach the same inspection detail. That detail shows the inspection identity, opens its exact Label Studio task, and collects only its corrections.
- Project-wide tools sit behind a separate expandable section in the inbox. This keeps bulk collection and access to legacy tasks without an inspection link available.
- Verification: real Chromium sessions opened both entry paths with two Steel inspections, collected one while the other remained ready, checked project-wide tools, and checked both views at 390 px. The inbox also opened on the local dev app at port 5173.
- `bash scripts/check.sh` passed against the copied baseline fixtures (42 backend tests plus lint and type checks). Two pre-existing fixture-sensitive tests failed against the live workspace's newest one-image steel run and passed on the baseline records. The workspace data was kept intact.
- Evidence and the browser verification script are in `/private/tmp/fyp-inbox.FTRBWj` on this machine.

## One-click Label Studio handoff

- From the inspection queue, Send & open in Label Studio sends the selected images and opens the first pending task for that inspection in a new tab. The FYP tab moves directly to that inspection's review page.
- Send only keeps the existing confirmation and stays in the queue. If a popup is blocked, the inspection review page still offers the exact Label Studio task link. If sending fails, the waiting tab closes and the queue displays the error.
- Verified in isolated Chromium and WebKit against real Label Studio, including both send actions, an injected job failure, and a blocked popup. Frontend type checks, lint, and production build passed. Evidence: `/private/tmp/fyp-inbox.FTRBWj/one-click.log` and `/private/tmp/fyp-inbox.FTRBWj/one-click-webkit.log`.

## Steel demo reset command

Run `.venv/bin/python scripts/reset_steel_demo.py` from the project root to preview. Add `--apply` to permanently delete Steel Label Studio tasks after ID 78 and move post-cutoff Steel inspection and upload folders into `data/reset_backups/`. The cutoff is inclusive through 18 November 2026. Protected task IDs, older records, and folders referenced by retained records are preserved. The live preview found task 79 and no folders to remove. The apply and repeat runs were verified on isolated Label Studio with synthetic records. No live deletion was performed.

## Resume here

1. Read this handoff and check the current branch, status, and recent commits.
2. Walk through both review entrances with the user. The sidebar should make inspection selection obvious, and the results button should go directly to its inspection. Use an isolated copy for any review writes or training.
3. Preserve the current UI until the user explicitly requests a change. Keep annotation in Label Studio and retraining on its own page.
4. Run `bash scripts/check.sh` and verify the affected journey in a browser after changes. Update the handoff with the next checkpoint.

## Design references

- [GOV.UK task list](https://design-system.service.gov.uk/components/task-list/) for short status labels that help people resume work.
- [Mobbin web workflows](https://mobbin.com/explore/web/flows/ux-workflow-examples) for examples of action-led steps and handoffs.
