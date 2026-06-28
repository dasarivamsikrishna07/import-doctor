# Import Doctor — Master Document Set (Canonical 01–20)

**Status:** Draft v1.0
**Last updated:** 2026-06-28

This is the canonical, numbered table of contents for the Import Doctor specification.
Each entry maps to the authoritative document(s) in this suite. The detailed supporting
documents (listed in the Appendix) sit beneath these top-level specs. See also
[README.md](README.md) for the folder-organized view.

| # | Document | Authoritative file(s) |
|---|----------|-----------------------|
| 01 | **Vision** | [00-overview/01-product-vision.md](00-overview/01-product-vision.md) |
| 02 | **PRD** | [00-overview/04-product-requirements-document.md](00-overview/04-product-requirements-document.md) |
| 03 | **Functional Requirements** | [01-requirements/01-functional-requirements.md](01-requirements/01-functional-requirements.md) |
| 04 | **Non-Functional Requirements** | [01-requirements/02-non-functional-requirements.md](01-requirements/02-non-functional-requirements.md) |
| 05 | **Architecture** | [02-architecture/01-architecture-overview.md](02-architecture/01-architecture-overview.md) (+ all of `02-architecture/`) |
| 06 | **Validation Engine** | [03-engine/02-validation-rules-catalog.md](03-engine/02-validation-rules-catalog.md) + [03-engine/04-schema-validation.md](03-engine/04-schema-validation.md) |
| 07 | **Parser Engine** | [03-engine/09-parsers.md](03-engine/09-parsers.md) |
| 08 | **Rule Engine** | [03-engine/01-rule-engine.md](03-engine/01-rule-engine.md) |
| 09 | **Duplicate Detection** | [03-engine/03-duplicate-detection.md](03-engine/03-duplicate-detection.md) |
| 10 | **Diff Engine** | [03-engine/08-diff-engine.md](03-engine/08-diff-engine.md) |
| 11 | **Plugin SDK** | [04-plugins/02-plugin-sdk.md](04-plugins/02-plugin-sdk.md) (+ `04-plugins/01,03,04`) |
| 12 | **UI Specification** | [05-ui-ux/01-ui-architecture.md](05-ui-ux/01-ui-architecture.md) + [05-ui-ux/03-screens-and-layouts.md](05-ui-ux/03-screens-and-layouts.md) |
| 13 | **UX Specification** | [05-ui-ux/07-ux-specification.md](05-ui-ux/07-ux-specification.md) |
| 14 | **Folder Structure** | [06-development/01-folder-structure.md](06-development/01-folder-structure.md) |
| 15 | **Coding Standards** | [06-development/02-coding-standards.md](06-development/02-coding-standards.md) |
| 16 | **Testing Strategy** | [07-quality/01-testing-strategy.md](07-quality/01-testing-strategy.md) |
| 17 | **Release Strategy** | [08-delivery/01-packaging-and-distribution.md](08-delivery/01-packaging-and-distribution.md) (+ `02-auto-update`, `03-licensing`) |
| 18 | **Roadmap** | [08-delivery/04-release-roadmap.md](08-delivery/04-release-roadmap.md) |
| 19 | **ADRs** | [09-adr/](09-adr/) (ADR-001 … ADR-005) |
| 20 | **Claude Development Rules** | [20-claude-development-rules.md](20-claude-development-rules.md) (root summary: [../CLAUDE.md](../CLAUDE.md)) |

---

## Appendix — Supporting documents (deeper detail beneath the canon)

These expand the top-level specs above and are equally binding.

**Overview / requirements:** [Glossary](00-overview/02-glossary.md) ·
[Personas & Use Cases](00-overview/03-personas-and-use-cases.md) ·
[Supported Formats](01-requirements/03-supported-formats.md)

**Architecture (under #05):** [Domain Model](02-architecture/02-domain-model.md) ·
[Application Services](02-architecture/03-application-services.md) ·
[Dependency Injection](02-architecture/04-dependency-injection.md) ·
[Concurrency & Threading](02-architecture/05-concurrency-and-threading.md) ·
[Large File Streaming](02-architecture/06-large-file-streaming.md) ·
[Error Handling & Logging](02-architecture/07-error-handling-and-logging.md) ·
[Crash Recovery](02-architecture/08-crash-recovery.md) ·
[Session Management](02-architecture/09-session-management.md) ·
[Configuration](02-architecture/10-configuration.md) ·
[Security & Privacy](02-architecture/11-security-and-privacy.md)

**Engine (under #06–#10):** [Health Score](03-engine/05-health-score.md) ·
[Fix Engine](03-engine/06-fix-engine.md) ·
[Undo / Redo](03-engine/07-undo-redo.md) ·
[Export Engine](03-engine/10-export-engine.md)

**Plugins (under #11):** [Plugin Architecture](04-plugins/01-plugin-architecture.md) ·
[Plugin Lifecycle & Security](04-plugins/03-plugin-lifecycle-and-security.md) ·
[Example Plugins](04-plugins/04-example-plugins.md)

**UI/UX (under #12–#13):** [Design System & Theming](05-ui-ux/02-design-system-and-theming.md) ·
[Keyboard Shortcuts](05-ui-ux/04-keyboard-shortcuts.md) ·
[Accessibility](05-ui-ux/05-accessibility.md) ·
[Diff Viewer UI](05-ui-ux/06-diff-viewer-ui.md)

**Development / quality (under #14–#16):** [Data Models & Interfaces](06-development/03-data-models-and-interfaces.md) ·
[Performance & Benchmarks](07-quality/02-performance-and-benchmarks.md) ·
[CI / CD](07-quality/03-ci-cd.md)
