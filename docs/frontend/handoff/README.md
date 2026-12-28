> Design input received on 2026-12-28, kept as a reference. [ADR-026](../../adr/ADR-026.md) overrides it on two points: Phosphor instead of `lucide-react`, and npm instead of pnpm. Backend enums and the real OpenAPI win over any name or number here. Real API gaps are in [api-gaps.md](../api-gaps.md).

# CareEvidence — Frontend Design Handoff

**For Claude Code | H9 frontend addendum | 2026-12-28**

This package replaces only the visual/interaction direction of the existing CareEvidence AI master roadmap (§14 and H9). It does not replace domain, data, model, security, infrastructure, or evaluation decisions.

## Start here

1. Read the repository's AGENTS.md, docs/STATE.md, existing ADRs and current API/OpenAPI. Do not regenerate existing architecture or skip upstream phase gates.
2. Read [CareEvidence_Frontend_Implementation.md](CareEvidence_Frontend_Implementation.md).
3. Read [screens.yaml](contracts/screens.yaml), [components.yaml](contracts/components.yaml), [motion.yaml](contracts/motion.yaml) and [events.yaml](contracts/events.yaml). YAML is a design contract, not an executable config or a promise of existing endpoints.
4. Inspect all eight [visual references](design/prints/). The prints were resized, reduced to at most 80 colors, and masked where they showed names, contact details or personal initials. The interactive HTML concept from the original package is not in this repository.
5. Integrate in the existing frontend/ directory. Write FE milestone plans in the existing harness, record actual API gaps, and deliver independently verifiable vertical slices.

The original approved green/ivory editorial design is the source of visual truth. The new live-run, routing and permissions illustrations extend that style. The screenshots are design renders, not production evidence. Some screen labels, dates, numbers, controls and fixture states differ between illustrations; canonical fixtures, authoritative permissions and actual API semantics take precedence. In particular, unresolved mandatory conflicts block an eligible review; no design render can override that rule. The interactive concept is for interaction/style exploration, not a reusable production state machine.

Public GitHub default: original implementations of agent-native interaction patterns, with verified MIT primitives where useful. Do not import or redistribute affectUI Pro source without verified rights. No purchase or cloud provisioning is authorized by this handoff.

## Contents

- Implementation specification with architecture, libraries, responsive layouts, screen flows, motion, safety, phased delivery and tests.
- Four machine-readable YAML contracts.
- Eight high-resolution PNG design references.
- The offline clickable concept was left out on purpose.
