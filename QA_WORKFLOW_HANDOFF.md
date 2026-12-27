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

- Branch: `codex/qa-workflow-ux`. Application baseline: `bdf40e6` on `main`.
- This checkpoint records scope and the next step. UX research, implementation, and verification are pending.
- The working tree already contained unrelated documentation edits and untracked files when this branch was created. Keep them out of UX commits.
- The user accesses the dev frontend at `http://localhost:5173`. It proxies API requests to FastAPI at port 8000. Label Studio uses port 8080.
- The final checks at the baseline passed 41 backend tests, Ruff, generated API types, TypeScript, and frontend lint.

## Resume here

1. Read this handoff and check the current branch, status, and recent commits before changing files.
2. Walk through the current inspection and Label Studio handoff using source code and the running app. Review focused UX references and map the primary QA journey, including the state before and after collection.
3. Build a simple flow that makes the next action clear at each step. Treat an inspection with nothing to review, unfinished Label Studio reviews, and ready-to-collect corrections as distinct user states.
4. Verify the flow in a browser using an isolated database and test records. Test the Label Studio handoff, review progress, collection, the inspection report, and access to the separate Retrain page.
5. Update this handoff at each checkpoint with completed changes, how they were verified, any blockers, and the next runnable step.
