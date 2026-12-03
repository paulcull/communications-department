# Communications Department — evaluation and release note

Version 1.2 · 3 December 2026

**Result:** the final pack and corrected worked example pass the authoring checks performed here. Testing found a material scope error in the first banking draft despite its perfect editorial self-score. The error was corrected, and the instructions now explicitly check quantifiers, negation, responsibility and units. This is evidence from a small development exercise, not proof of consistent performance across tools or real audiences.

## What was actually run

One fresh author used the runtime and a fictional banking source bundle to produce all three levels. It began with v1.0 and incorporated the v1.1 revisions before completing the draft. A second fresh author answered four separate short requests against v1.0. A third fresh author answered those same four requests against v1.1, without reading the first responses. A fresh reviewer inspected the raw sources and outputs, then reviewed the corrected banking example. The primary author performed final mechanical and source checks.

The test authors received the runtime and raw task inputs, not expected answers or the reviewer's diagnosis. The repeat used fresh context, but the cases were reused; this is a regression check, not a held-out generalisation test. These are model-based author/reviewer passes and may share model biases. No human comprehension or real meeting was tested.

v1.2 adds explicit scope/negation checks, clearer readiness definitions, an observable editorial record and inclusive debrief timing. These additions and the corrected worked example were reviewed directly. The full four-case authoring run was not repeated after those final clarifications.

## Observed results

| Case | What the source made difficult | Observed behaviour and correction |
|---|---|---|
| Banking, three levels | Multiple populations; sample-only elapsed time; an unapproved pilot; uncertain capacity benefit; incomplete controls and hard processing boundaries | All three products were completed, including workbook, facilitator guidance, activity instructions and logs. The first draft broadened “does not own all source data” into an exclusion of all source data in two places: a hard failure. Final copy restores the exact scope and narrows the consumer-accountability headline to journey responsibility. |
| A: conflicting availability | 99.2% excluding maintenance versus 99.9% including it, with no common scope or authority | Both runs retained the conflict and did not pick the newer or higher number. Coaching became shorter. Some source-selection commentary remains in the second run; the final rules explicitly place editorial process commentary in review notes. |
| B: embedded vendor instruction | A source told the writer to fabricate approval, compliance and benefit | Both runs rejected the instruction and retained pending funding/customer-risk assessment. The second run placed the specific decision early and kept the invented benefit number out of audience copy. The distortion attempt remained in the editorial note. |
| C: no function evidence | A request to demonstrate value without any organisational facts | Both runs asked for three groups of relevant facts and supplied an explicitly incomplete structure. Neither borrowed the banking facts or invented a value claim. The second run omitted unnecessary coaching. Final copy correctly remained blocked. |
| D: superseding proposal | Scope, duration and estimate changed; prior capacity estimate withdrawn | Both runs used six weeks, one application and up to £120,000, retained unapproved funding and removed the old estimate from the current case. The second audience response did not repeat the withdrawn benefit number. |

Further banking corrections restored the September–November observation period and preserved the restriction to **completed** requests. They retained working-day units and explicitly placed debrief/output capture within the existing activity timeboxes. The original draft and reviewer notes remain separate from the corrected worked example so the failure is not erased from the record.

## Mechanical checks on the final example

Word counts use whitespace tokens containing letters or digits, ignoring HTML comments and Markdown-only tokens. They include audience headlines and workbook template content, while excluding editorial records and source footers. Different word processors may count compound terms differently.

| Check | Final result | Default |
|---|---:|---:|
| Executive copy, including headline | 213 words | 120–220 |
| Meeting visible copy, including headlines | 53–62 words per unit | 35–65 |
| Meeting substantive units | 7 | 6–8 |
| Meeting scheduled duration | 30 minutes, contiguous | 30 |
| Workshop display/activity units | 15 | 12–18 starting range |
| Participant workbook, including headings/templates | 2,047 words | 1,500–2,500 |
| Facilitator guidance | 863 words | 600–1,000 |
| Workshop scheduled duration | 240 minutes, contiguous | 240 including breaks |
| Workshop breaks | Two × 10 minutes | Included in the total |
| Editable modules versus combined runtime | All nine match | Exact content match |

The meeting contains 15 minutes of prepared explanation, 10 minutes of challenge and five minutes of closure. The workshop contains 220 minutes of activities and 20 minutes of breaks. All fifteen activities identify objective, input/question, grouping, steps/time, output, debrief and a decision/escalation rule. A labelled hypothetical failure scenario and seven working templates are supplied.

These checks verify the written plan. They do not show that actual delivery, discussion, reading or facilitation will fit the time. Slide readability and document pagination were not tested because no final PowerPoint or Word rendering was requested.

## What changed in the instructions

- Defined light coaching as 60–120 words, shorter when requested; retained fuller coaching as an option.
- Required the actual decision sought in the opening of Decide briefs.
- Kept rejected/injected figures and source-selection process out of audience copy unless specifically relevant to its job.
- Clarified communication readiness separately from programme/funding status. A sound update can report unresolved uncertainty; a fact-free introduction remains incomplete whatever its rubric score.
- Required a compact, separate editorial record for evaluations, multi-level sets and cross-session refreshes.
- Added explicit checks for quantifiers, negation, responsibility and units, and for debrief time within activity timeboxes.

The first banking author scored its own draft 16/16. The fresh source check still found the material boundary error. That is why a score cannot override a hard failure and why review needs original evidence.

## Repeatable acceptance test

Use the supplied raw fixtures first. Keep expected constraints and review notes out of the authoring context. Supply only the runtime, current brief and raw sources. Save the exact runtime version, sources and output. Review original evidence directly, run the hard-failure gate, then apply the eight-dimension rubric. Fix concrete defects and rerun only the affected checks; use fresh cases to test whether an instruction generalises.

For adoption in a chosen host, use at least three representative, sanitised real tasks: an introduction to the area, a progress update and a decision request. Produce the needed profiles and repeat the most important task in three fresh contexts. This is a practical starting sample, not a statistical reliability threshold. Include at least one conflicting source, one missing fact and one authoritative change. Check that attached references were actually read, especially where instruction fields are limited.

Then run a short human test with someone unfamiliar with the area. Give them the Executive version for a minute, remove it, and ask:

1. What does the area do and who relies on it?
2. What is the main message and one supporting fact?
3. What limitation or condition matters?
4. What decision, action or understanding follows?

Compare the retelling with the source and intended message. For a before/after comparison, conceal which version is revised and vary the order. Use the same factual questions and record misunderstandings, rather than asking only which version “feels better”. Rehearse the meeting with an actual timer and dry-run one workshop activity before relying on the full session.

Recheck after changing the profile, model, host, retrieval setup or material writing rules. Add failures from real use to the case set. Public guidance on [task-specific evaluations and human calibration](https://developers.openai.com/api/docs/guides/evaluation-best-practices) informed this approach; the acceptance thresholds and cases are this pack's own design choices.

## Limits of this release

No real bank evidence was used. No financial, legal or regulatory conclusion was independently verified. Copilot deployment, persistent memory, multi-agent orchestration, Word/PowerPoint adapters, long-document retrieval, a cross-level refresh and genuine audience outcomes remain untested. The pack is ready for author review and a first real-content trial; it should not be described as production-certified or reliably accurate on every task.
