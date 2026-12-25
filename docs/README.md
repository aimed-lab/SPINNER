# SPINNER documentation

**network SPINNER** — *Seeded Protein Interaction Network Neighborhood Expansion
& Ranking* — a map-first explorer for weighted biomolecular interaction networks.

Live app: <https://spinner.aimed-lab.org>

## Start here

| If you want to… | Read |
|---|---|
| **Use the app** — every tool, concept, and step | [User guide](USER_GUIDE.md) |
| Look up a term | [Glossary](GLOSSARY.md) |
| Understand the science, the data contract, and limitations | [Methods](METHODS.md) |
| Embed SPINNER, deep-link a network, or call the API | [Integration & API](INTEGRATION.md) |
| Read the scientific-integrity audit in full | [Scientific integrity report](SCIENTIFIC_INTEGRITY_REPORT.md) |
| See what changed, by version | [Changelog](../CHANGELOG.md) |
| Deploy or self-host | [Deploy](../DEPLOY.md) |
| Cite SPINNER | [CITATION.cff](../CITATION.cff) · [License](../LICENSE) |

## The one rule to remember

Edge weights are **interaction probabilities, strictly between 0 and 1**
(`0 < w < 1`). Threshold your PPI data by confidence **before** analysis and
report the threshold. Details:
[Methods → data contract](METHODS.md#data-contract-edge-weights).

## The pipeline

**Build → Score → Explore → Export.** SPINNER runs three published AIMED Lab
engines and shows their real output (missing values are shown as missing, never
invented):

- **WIPER1 / WIPER2** rank the **edges** (Yue et al. 2019).
- **WINNER** ranks the **nodes** (Nguyen et al. 2022).
- **DEMA** lays out the map (Weng et al. 2022).

Full references and machine-readable citation:
[User guide → References](USER_GUIDE.md#references) · [CITATION.cff](../CITATION.cff).
