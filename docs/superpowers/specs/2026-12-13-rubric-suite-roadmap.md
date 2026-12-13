# Rubric suite roadmap: one system for rubrics, marking and recording

Date: 2026-12-13. Status: direction agreed with Nathan, nothing scheduled yet.
This sets the direction and the order. It is not a build spec: each step gets its own design (and plan) when it starts.

## Why

Three tools have grown up separately: the Stage 6 rubrics on the Senior Science Site, the Rubric Builder / Rubric Marking Tool (`Marking_Tools` repo), and this database. They have to work together, and the new Physics rubrics expose gaps (below). Most colleagues use computers for set jobs and do not explore or tinker, so every exporting, importing, ID-typing or "assign this outcome" step is a place they will stop.

Nathan's principle: **collect data two levels below what you think you'll need.** At some point something interesting turns up and you want to drill down, and that is only possible if the detail was recorded.

## The decision

**The database becomes the whole suite:** task/rubric making, marking and recording in one app. Teachers mark from Canvas submissions, so they are at a computer anyway; marking straight into the suite removes the export → import → match-student-IDs chain.

**The standalone tools stay, but are generated from the suite.** The Rubric Maker and Rubric Marker screens are written once, as self-contained plain-JavaScript screens. Inside the suite they save to the database. A release script copies the same screens plus the rubric library into standalone "Rubric Maker" and "Rubric Marker" folders that run from a double-click with no server, saving in the browser and to exportable files, as today. There is never a second copy to maintain. These remain shareable with teachers at other schools who do not have the database.

### Approaches considered

- **A. Separate tools, one shared rubric library file.** The website build writes the library; the marking tool and the database both read it. Least work, but keeps the CSV export/import hop that colleagues trip on.
- **B. Separate tools with converters between their own copies.** Closest to today; the copies drift and someone must remember to convert. Rejected.
- **C. Marking inside the database (chosen), with the standalone tools generated from it.** Most work, friendliest for colleagues, and the generated standalones keep what was good about the static tools. The shared library from A is still needed: it is how the suite learns the rubrics.

## Goals

- One master copy of every rubric: the Senior Science Site `rubrics/` files. Website pages, PDFs, the suite and the standalone tools all follow from it.
  - *2026-12-14:* the rubric tool moved to `Marking_Tools/Rubric_Generator`; each course's content folder (`Senior_Science_Site/rubrics`, `DIT_Rubrics`) is now the master for that course.
- Results stored as **outcome → topic → Knowledge/Application**, so a summary can open up to show specific strengths and gaps.
- A **summary page** per student (and class): one row per outcome, expandable to its topics, and further to Knowledge vs Application.
- **New level language on screen:** Emerging, Developing, Competent, Proficient, Mastery, Extending. The 16-point scale stays underneath.
- A **display switch** wherever results are shown, depending on who is looking:
  - **Names** (Emerging … Extending): for students and parents.
  - **Numbers** (1–16): for tracking change and performance.
  - **Grades** for reporting: A–E for Stage 4/5; Bands for Stage 6 (Emerging = Band 2 … Mastery = Band 6). Extending reports as A / Band 6.
- Teachers never create or "assign" outcomes by hand; they come from the library.
- Marking saves as you go, so a half-marked class survives a closed browser.

## Non-goals

- Connecting directly to Canvas (pulling submissions, pushing marks). That needs an API key from school IT. Exporting a rubric to Canvas as CSV stays.
- Recording results per syllabus dot point. The rubric bullets carry dot-point tags, but a teacher gives one level per row, not a tick per bullet. Two levels below the outcome is where recording stops.
- Rewriting the Stage 4/5 rubrics as part of this work (it is a separate content job; see step 8).

## Anti-goals (would be a failure even if it works)

- The standalone tools quietly falling behind the suite, or needing separate fixes.
- Anything a colleague must install, configure or keep a black window open for.
- Losing the Knowledge/Application or topic detail at any point between marking and storage.
- Marks silently duplicated or silently skipped.

## Constraints

- Dependency-light: the existing small Flask app and one SQLite file, shipped with embeddable Python. No new installs for staff.
- Stage 1 deployment: each PC runs the app locally against one shared database file on the work drive. Stage 2: hosted by school IT with Microsoft sign-in, if a demo wins approval. See the foundations spec (2026-09-26).
- The shared screens (maker, marker) must never depend on the database being present, and must work from `file://`. So the rubric library is shipped as a `.js` file (as today's `datasets/*.js`), not JSON fetched at runtime. A JSON copy can sit beside it for other uses.
- **Library keys are permanent.** Stored marks point at outcome + topic keys (e.g. `PY-11-01` + `kinematics`). Once marks exist, a topic key must never be renamed; if one has to change, the library carries the old key as an alias.

## Shape of the data

```
Course (e.g. Physics Year 11; Science Stage 4)
└─ Outcome            PY-11-01  analyses motion and events using scientific laws and models
   └─ Topic           kinematics, forces-and-motion, ... (one rubric sheet each)
      └─ Component    Knowledge | Application
         └─ Level     Emerging ... Extending, each with its "I can" bullets
```

- Working scientifically is one shared rubric across Stage 6 sciences; its skills are topics under the WS outcomes.
- The level ladder (names, grades, bands) travels in the library, per course, so Stage 4/5 and Stage 6 can differ if they ever need to.
- Each stored score records outcome, topic and component. Knowledge vs Application is kept per score (today it is a single flag per outcome, which loses it). It is hidden unless asked for.
- 16-point scale, as now: Emerging 1–3, Developing 4–6, Competent 7–9, Proficient 10–12, Mastery 13–15 (level = middle value, −/+ = one point either side), Extending 16.
- Existing marks (Stage 4/5, one rubric per outcome) migrate with topic = "whole outcome" and component unknown. Old marks stay at outcome level after the Stage 4/5 rewrite.

## Order of work

1. **Finish the Stage 6 rubrics** (Senior Science Site; in progress).
2. **Rubric library export** (Senior Science Site). `build_site.py` (or a sibling) also writes one library file per course in the shape above, with the ladder and stable keys. The existing Stage 4/5 datasets are converted once into the same shape so they keep working until the rewrite.
3. **Database structure and fixes.**
   - Outcome → topic → component storage, plus migration of existing marks.
   - An "Update rubrics" button that loads a library file. This replaces the planned bulk outcome CSV import.
   - A duplicate check on import ("this looks like a repeat of *Prac Report 1*") with a preview and Confirm step.
   - New level names on screen.
   - Delete `udl/grade_scale.py`: unused, and its letters disagree with the marking tool (score 3 is "D-" there, "E+" in the tool).
4. **Backups** (already planned in the foundations work). This must land before many teachers write to one file while marking. Re-check the version under the lock in `migrate()` (carried over from plan 1).
5. **Maker and marker inside the suite.**
   - Assessments become a thing in their own right: class + title + date + chosen topics/components, then export the rubric to Canvas.
   - The marker screen is ported from the Rubric Marking Tool: level buttons with −/+, evidence notes, the comment builder, Copy AI prompt.
   - It reads the class list from the database (no typing student IDs) and saves each mark as it is clicked, so each write is tiny.
   - Built behind a small "where marks are saved" layer so the same screen can save to the browser in the standalone build.
6. **Results.**
   - The expandable summary page (outcome → topic → Knowledge/Application).
   - The names / numbers / grades switch.
   - The year-group heatmap already requested (year + subject, all classes combined).
7. **Teacher-first layout and logins** (the planned auth and editing work).
   - "My classes → Mark / Results"; admin pages are hidden from teachers.
   - Plain labels instead of database words like "attempts", "Unassigned" and "Scale Average".
   - Score entry on the remaining manual pages as level + −/+, not typing 1–16.
   - No black console window; a "Close the app" button instead.
   - Editing marks with a change log.
8. **Generated standalone tools.**
   - A release script builds the Rubric Maker and Rubric Marker zips from the suite's screens and library.
   - The Advanced AI add-on attaches to the shared marker screen.
   - The `Marking_Tools` repo stays as it is until then, and afterwards becomes where standalone releases are posted.
9. **Stage 4/5 rubric rewrite** into the site's rubric files, in the Stage 6 language and published on the website. This content job happens once Stage 6 is complete. It flows into the suite and the standalone tools through step 2 with nothing else to build. Units with several separate sections (e.g. Change, SC4-CHG-01) get one topic each.

Steps 2–3 can start as soon as step 1 settles; 8 could move earlier if colleagues need Stage 6 rubrics in the standalone marker before the suite is ready.

## Small cleanups (any time)

- `Marking_Tools` has `.claude/worktrees/` committed to the public repo; remove it from git and ignore it.

## Risks

- **Several teachers writing to one SQLite file on a shared drive.** Marking writes far more often than importing does. Mitigations: one small transaction per click, a busy timeout, and backups (step 4). This needs re-checking once it is known whether the work drive is a real file server or SharePoint-WebDAV (still unconfirmed).
- **Porting the marker screen** is the largest single piece; the comment builder still has the known template issues listed for the Marking Tool, so fix those as part of the port rather than copying them across.

## Left for each step's own design

- Exact library file layout and field names.
- How an assessment that spans several topics is shown while marking (one row per topic and component is the default).
- Summary-page look (mockups at that stage).
- Whether the grade view also needs a Stage 4/5 course-level grade (an overall A–E) or only per outcome.
