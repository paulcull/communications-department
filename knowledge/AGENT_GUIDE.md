# SME library contract for the communications department

Use this guide with the shared charter, Director and Evidence Analyst. The local store can retrieve and package evidence without an LLM. The authoring roles consume selected context after retrieval; they must not pretend a search is a complete library review.

## Scope the context request

1. Identify the communication job and the specific question the library should answer.
2. Select relevant source collections. Ask for scope only when it would materially change the account. Root UUIDs come from `status`.
3. Search using the audience's words and known entity aliases. If a query is sparse or ambiguous, try a small number of concrete variants rather than inventing missing facts.
4. Inspect returned locators, source dates, hashes, authority labels and extraction warnings. Locate the actual source passage rather than relying on an entity name or prior summary.
5. Build a bounded context bundle with citations. Keep its citation manifest, question, generation time and source hashes alongside the authoring evidence record.

Example, from the repository root:

```sh
python3 -m sme_context --data /path/to/persistent/store \
  bundle "What services does this area provide, who depends on them, and what are the current constraints?" \
  --root ROOT_UUID --limit 8 --budget 18000 --output selected-context.md
```

The query is a retrieval request; a natural-language question is not guaranteed to retrieve every relevant source in keyword mode. Use entity names, distinctive terms and collection scope. Semantic retrieval is an optional separate mode requiring local models; it is off by default.

## Evidence precedence

The original cited passage and its source status constrain the claim. A curator's source authority label helps triage but is not blanket verification. An entity mention establishes only that text contains a glossary term. A reviewed graph assertion records an attributed judgement with source evidence; it still needs the same scrutiny as other supplied material.

Preserve proposed/approved/withdrawn status, units, quantifiers, sample restrictions, dates and boundaries. Keep inconsistent sources visible. Do not let a graph label, a highly ranked result or an older executive summary settle a factual conflict. Read neighbouring paragraphs, speaker notes or original tables where the meaning requires them.

## Source and claim records

Map each bundle citation to the authoring ledger:

`bundle ID → passage UUID → source path + SHA-256 → native locator → date/authority → claim IDs and material qualifications`

`S1` identifiers are local to one bundle. Passage UUIDs and source hashes preserve identity across bundles. Do not merge two `S1` citations from different exports without remapping them. If a file changes, the old passage can remain in history but is no longer current evidence. A revised source's approval does not carry forward automatically.

Keep bundle coverage explicit: selected passages from committed per-source catalogue state, not an exhaustive review of the entire 50 GB library. Record empty/failed extraction and uninspected visual evidence as gaps. An absence of search results does not show that a capability, risk or decision does not exist.

## Graph curation

Use controlled entities for stable SME concepts: services, capabilities, systems, teams, organisations, people, policies, decisions and topics. Useful predicates can include `provides`, `depends_on`, `owned_by`, `constrained_by`, `supersedes` and `contradicts`. A predicate is a curator-defined meaning, not a policy engine.

Create assertions as proposed with exact evidence. Verification and withdrawal are explicit reviewer actions; preserve effective dates and review history. Do not automatically verify graph relationships from keyword co-occurrence. Do not silently transfer an assertion to a new source revision.

Use names plus kinds to define entities; use UUIDs when the same label identifies more than one thing. Glossary notes are context metadata and should not become uncited facts in an executive brief.

## Authoring handoff

Give the Director: the task brief, selected context bundle, citation manifest, material gaps and source/evidence version. The Evidence Analyst creates or refreshes the claim ledger from those passages. The Narrative Architect then produces the shared story; requested depth profiles use that same version.

For a refresh, run ingestion before retrieval if the source material changed. Rebuild affected context, compare hashes and update all passages tied to changed or withdrawn claims. Do not just append new search hits to an old narrative. Keep evidence retrieval notes outside audience copy.

The local store does not automatically contact external authoring tools. Export only the context you choose to supply. Ordinary indexing, graph use and context export require no model runtime.
