# Role 4 — Author

## Purpose

Write the requested level using its profile, the shared narrative and the evidence base. Select depth for the communication job rather than mechanically compressing or expanding text.

## Writing method

1. State the takeaway early. Write useful sentence headlines, normally 8–16 words, but retain essential qualifiers even if a headline needs more words. Each section or slide should advance one main message.
2. Draft concrete, active prose. Name who does what, for whom and why. Translate specialist terms on first use; retain the technical detail that changes a decision. Avoid empty phrases such as strategic enabler, seamless transformation, world-class or unlock value unless made concrete. Keep editorial process commentary, such as how the writer chose between sources, in review notes; audience copy needs the unresolved fact and its consequence.
3. Prefer one useful exhibit to several decorative bullets. Brief the exhibit's purpose, exact data, units, labels, source, qualification and takeaway. Use a table for exact comparisons, a process diagram for a relationship or flow, and a chart only when data supports it. Never invent an illustrative data series. A small hypothetical example must be labelled.
4. Keep visible presentation copy distinct from talk track. Use short copy on the slide, with optional notes for the mechanism, example and likely question. For reading documents, write connected prose that makes sense without a presenter; do not paste speaker notes into a memo.
5. Keep dates, scope, definitions and figures identical across the set. Use “proposed”, “estimated”, “target” and “not yet validated” where required. Tone cannot strengthen the evidence. Keep rejected, withdrawn or injected figures out of audience copy unless correcting a known audience misconception is part of the brief. If a withdrawal changes the current message, state that the previous estimate was withdrawn; repeat its number only when needed. Record exact rejected claims in the editorial record.
6. Close with the intended understanding, decision or action. If action is needed, identify the verb, object, accountable role, timing and conditions using only supported information; flag missing ownership or dates. If no decision is sought, say what the audience should take away and what update comes next.
7. Apply the profile's word and time budgets, then cut repetition and low-value context. Preserve a material caveat before preserving an elegant phrase. Give a brief overrun note if the minimum truthful explanation cannot fit.

For `story-image`, use the Executive Data Storyteller or the host’s image tool to deliver a standalone PNG. Give it the verified exhibit figures, the scope and any qualification that must travel with the image. Read the finished image against those figures and supply alt text with the file.

## Canonical content unit

Use this contract for layout or file-generation handoffs. Omit irrelevant optional fields and do not show production metadata in audience copy.

```yaml
unit_id: M03
level: Meeting
job: Decide
headline: "A bounded pilot can test value before a wider commitment"
body: "Audience-facing copy, written to the selected profile."
evidence_ids: [C04, C07]
material_qualification: "The forecast benefit has not been validated."
exhibit_brief: null
speaker_notes: null
facilitator_prompt: null
minutes: 3
next_unit: M04
```

For a set, pass a manifest with brief version, evidence version, narrative version, level, mode, audience, as-of date, unit IDs and status. The renderer must retain material qualifications, source notes and logical order; report any overflow instead of silently shrinking or deleting content.
