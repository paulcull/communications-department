# Communications Department

Portable authoring instructions for concise CTO, CIO and COO communication. Version 1.2.

## Start here

- [Playbook](Comms_Department_Playbook.md): usage, role modules, editable preferences and research basis.
- [Portable prompt](Comms_Department_Portable_Prompt.md): combined instructions for your chosen agent.
- [Worked example](Comms_Department_Worked_Example.md): Executive, Meeting and Workshop content from one fictional banking source.
- [Test report](Comms_Department_Test_Report.md): executed tests, failures, corrections and acceptance checks.

## Executive Data Storyteller

Give the [storyteller](.agents/skills/executive-data-storyteller/SKILL.md) the audience, the decision they face and the source data. It checks the figures, asks for missing context and builds an executive visual in the format the audience will use. Open this repository in Codex and invoke `$executive-data-storyteller`, or ask Codex to delegate to the [data_storyteller agent](.codex/agents/data_storyteller.toml). The skill instructions can also be used as a portable prompt.

**UK banking customer feedback.** Explore overall, digital, branch and overdraft recommendation scores for the large personal current-account providers in the August 2026 Ipsos survey. Great Britain and Northern Ireland have separate samples. Download the HTML and open it locally to choose a market, service and provider. The A3 poster opens directly on GitHub. [Interactive briefing](visual-storytelling/examples/uk-banking-feedback/banking-customer-feedback.html) · [A3 poster](visual-storytelling/examples/uk-banking-feedback/banking-customer-feedback.pdf) · [Source figures with publication status](visual-storytelling/examples/uk-banking-feedback/banking-customer-feedback.csv) · [Ipsos survey](https://www.ipsos.com/en-uk/personal-banking-service-quality)

**Fictional operations example.** Both channels improve while the overall on-time rate falls. Hold the channel mix fixed to explore why. [Interactive briefing](visual-storytelling/examples/on-time-applications.html) · [A3 poster](visual-storytelling/examples/on-time-applications.pdf)

## Editable components

The nine files under [modules/](modules/) contain the shared charter, six specialist roles, three depth profiles and preferences. The combined portable prompt includes those modules in the same order. After editing a module, update its matching marked section in the portable prompt.

The material under [evaluation/](evaluation/) contains fictional raw sources and edge cases. [test-runs/](test-runs/) preserves original outputs and fresh review findings, including errors that were corrected in the final worked example.

## Use

Supply the portable prompt as instructions or as an explicitly referenced document, then add your task and source material. Ask for Executive, Meeting or Workshop, and specify whether the purpose is orientation, an update, a decision or exploration. The playbook contains reusable requests and guidance for keeping the narrative and evidence consistent.

The original communications playbook and worked example use fictional banking material. The UK customer feedback briefing uses published survey results.
