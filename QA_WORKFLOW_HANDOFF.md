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
- The browser verification script and screenshots are in `/private/tmp/fyp-ux.fVpNAg` on this machine. The focused browser check passed. The full Playwright suite was outside this check, and the previously discussed initial-load console warning was intentionally left alone.
- The working tree already contained unrelated documentation edits and untracked files when this branch was created. Keep them out of UX commits.
- The user accesses the dev frontend at `http://localhost:5173`. It proxies API requests to FastAPI at port 8000. Label Studio uses port 8080.

## Resume here

1. Read this handoff and check the current branch, status, and recent commits.
2. Review the redesigned workflow with the user. Start on Inspect, open one inspection, follow the review queue, and check whether the button to open the Label Studio task is obvious. Use an isolated copy for any review writes or training.
3. Refine based on the user's feedback. Keep annotation in Label Studio and retraining on its own page.
4. Run `bash scripts/check.sh` and verify the affected journey in a browser after changes. Update the handoff with the next checkpoint.

## Design references

- [GOV.UK task list](https://design-system.service.gov.uk/components/task-list/) for short status labels that help people resume work.
- [Mobbin web workflows](https://mobbin.com/explore/web/flows/ux-workflow-examples) for examples of action-led steps and handoffs.
