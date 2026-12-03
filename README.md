# Communications Department

Portable authoring instructions for concise CTO, CIO and COO communication, extended with a persistent local SME knowledge library. Authoring pack v1.3; context-store application v0.1.0.

## Local SME context store

**Default: local-only, with no LLM, embedding model, Ollama or Docker requirement.** Index documents in place, search text, curate a sourced graph and export cited context for the communications roles. The catalogue, extracted evidence, graph and review history persist in local SQLite.

```sh
git switch feature/local-sme-context-store
python3 -m sme_context doctor
python3 -m sme_context --data "$HOME/.sme-context" ingest "/path/to/your/documents"
python3 -m sme_context --data "$HOME/.sme-context" search "customer data services"
python3 -m sme_context --data "$HOME/.sme-context" bundle "What is the area's contribution?" --output context.md
python3 -m sme_context --data "$HOME/.sme-context" serve --port 8765
```

Requires Python 3.11+. PDF extraction also needs Poppler `pdftotext` or the optional pypdf extra. `.pptx`, `.docx`, `.xlsx`, PDF, Markdown and text are supported; legacy `.ppt/.doc/.xls` are reported for conversion. The processing/search UI is at `http://127.0.0.1:8765`.

- [Web processing controls: queue, pause, resume and errors](docs/PROCESSING_UI.md)
- [Local setup, ingestion, graph curation and backup/restore](docs/LOCAL_KNOWLEDGE.md)
- [Apple Silicon and optional native Metal-accelerated models](docs/APPLE_SILICON.md)
- [Architecture and persistent graph model](docs/ARCHITECTURE.md)
- [Authoring integration contract](knowledge/AGENT_GUIDE.md)
- [Validation and capacity limits](docs/VALIDATION.md)

The ingestion/retrieval design supports incremental work towards a 50 GB source library. Actual 50 GB capacity, real-corpus extraction quality and optional Metal/Qdrant integration are not validated here. Source text, databases and model files stay outside Git; the included examples are fictional.

Run checks with `python3 -m unittest discover -s tests -v`. A reproducible small synthetic benchmark is available with `python3 scripts/benchmark_store.py --documents 1000`.

## Start here

- [Playbook](Comms_Department_Playbook.md): usage, role modules, editable preferences and research basis.
- [Portable prompt](Comms_Department_Portable_Prompt.md): combined instructions for your chosen agent.
- [Worked example](Comms_Department_Worked_Example.md): Executive, Meeting and Workshop content from one fictional banking source.
- [Test report](Comms_Department_Test_Report.md): executed tests, failures, corrections and acceptance checks.

## Editable components

The nine files under [modules/](modules/) contain the shared charter, six specialist roles, three depth profiles and preferences. The combined portable prompt includes those modules in the same order. After editing a module, update its matching marked section in the portable prompt.

The material under [evaluation/](evaluation/) contains fictional raw sources and edge cases. [test-runs/](test-runs/) preserves original outputs and fresh review findings, including errors that were corrected in the final worked example.

## Use

Supply the portable prompt as instructions or as an explicitly referenced document, then add your task and source material. Ask for Executive, Meeting or Workshop, and specify whether the purpose is orientation, an update, a decision or exploration. The playbook contains reusable requests and guidance for keeping the narrative and evidence consistent.

These files author content and structural briefs. They do not automatically install an agent, render a presentation or publish anything. All banking examples are fictional.
