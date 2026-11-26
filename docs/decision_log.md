# Decision log
Record each material decision when it happens: date, decision, alternatives, reason, linked issue.

| Date | Decision | Alternatives | Reason | Issue |
|---|---|---|---|---|
| 2026-11-13 | Validate counts so absent/null = missing, 0 = genuine zero | Treat absent as 0 | Module Leader requirement (approval email, items 1 and 3) | (link) |
| 2026-11-13 | Subject label = classification-code SHARE (LCC/DDC, >=60%), tags only veto fiction for Science/Technology; ambiguous works excluded | Trust `subject` tags / `subject_key` | Real record OL362427W (Romeo and Juliet) carries tags Science, History and Literature because work-level tags are unioned over editions; subject_key has the same exact "science" slug | (link) |
| 2026-11-15 | Technology = DDC 004-006, 620-629, 660-699 and LCC T plus QA 71-76; medicine, agriculture and business not mapped | Dewey 600s as a block | Dewey 658 (management) and QA76 (computing) were misclassified in feasibility data | #1 |

## 2026-11-15 Pre-freeze decisions (before any assessed snapshot)
- TREND group = highest want-to-read counts among classification-matched candidates, not Open Library's trending sort. Report calls it "most-wanted". Module Leader not yet informed in writing; to be raised by written message and/or at the seminar.
- Persistent grower = g > 0 on >= 60% of valid day-pairs AND net relative change >= 2% (replaces absolute net change of 5). Reason: absolute change mostly measures subject size. Module Leader not yet informed in writing.
- Games-Howell used without an extra Holm step.
- Schedule: 03:17 UTC. Day 1 (16 Nov) is a manual run after the freeze.
- Workflow tested on GitHub Actions with the preview cohort (feasibility/actions_test): 600/600 valid, all 12 batch ID audits clean. Test data is not assessed data.
- Defect found and fixed: first Actions run failed (wrong cohort path left at default); commit step now skips when no output folder exists.
- Correction: the earlier version of this entry (commit 4d7f937) stated that the Module Leader had been informed by email on 15 Nov. That was not yet true. This entry replaces it.

- 2026-11-26: Module Leader informed about the TREND wording and the relative persistent-grower rule by email on 16 Nov 2026; reply on 17 Nov 2026: approved. Reply kept in docs/approval/module_leader_approval_2026-11-17.pdf.
