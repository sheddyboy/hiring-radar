# Docs

How the docs fit together, so any session can pick up where the last one stopped.

| File | Holds | Changes when |
| --- | --- | --- |
| `PLAN.md` | Architecture, conventions, schema, core flows, slice table | A slice changes how the system works, or starts or merges |
| `coverage.md` | Every product requirement with an ID, its status and the slice that closes it | Requirements change, or a slice closes one |
| `roadmap.md` | Upcoming slices grouped by when they can start, open questions | Priorities change, or a slice starts or merges |
| `slices/<id>.md` | Working notes for one slice: plan, decisions, progress, next step | During the slice |

## Starting a session

1. Read this file, then the conventions in `PLAN.md` section 5.
2. Check `git branch` and `git status`. If on a slice branch, read its `slices/<id>.md` and continue from "Next step".
3. Otherwise read `roadmap.md` and take the top `Todo` slice, then read `PLAN.md`.

## Starting a slice

1. Branch off an up-to-date main.
2. Copy `slices/_template.md` to `slices/<id>.md`, fill in the plan and get it approved.
3. Add the slice row to `PLAN.md` section 8 and set it to `In progress` in `roadmap.md`.

## During a slice

- Before ending a session, update the slice file's Progress and Next step, and commit it with the code.
- Record decisions in the slice file as they are made.

## Finishing a slice

1. Move lasting decisions into `PLAN.md` (schema, flows, conventions).
2. Update the `coverage.md` rows it closed.
3. Set the slice to `Done` in `PLAN.md` and `roadmap.md`, and the slice file to `In review`.
4. After the user merges, set the slice file to `Merged`. Keep the file as history.

## When requirements change

1. Add new rows to `coverage.md` with new IDs, written in our own words, and update rows the change affects. Never renumber.
2. Review the code against the new rows and set their status.
3. Group the gaps into slices in `roadmap.md`, and add any open questions.
