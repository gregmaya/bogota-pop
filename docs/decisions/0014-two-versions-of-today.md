# ADR-0014: Two versions of today's estimate

- **Status:** Proposed
- **Date:** 2026-12-26
- **Plan reference:** Phase 2, "Rake to official totals", in [docs/plan.md](../plan.md)

## Context

ADR-0008 makes every zone (UPZ) match its official projection. The official figures carry no margin of error, so we tested them: how well did the projection made from the 2005 census foresee where people would live in 2018? We compared it with a simpler rule: take the 2005 people and add those who would live in the homes built since.

Homes built did clearly better. The figures are in [docs/validation.md](../validation.md), written by `bogota-pop validate`. The official projection did worse even when it started from the same 2005 figures as the other methods. The projection used today is a newer one, and nobody can check it until the next census. Its zone growth from 2018 to 2026 barely follows the homes built in that time.

## Decision

The model keeps both versions, side by side, in every table:

- `personas_2026`: every zone matches its official projection, as ADR-0008 says.
- `personas_2026_viv`: only the city total is official. Homes built since 2018 decide how it is split.

Each has its own range, measured on its own past misses. Both are built, each under its own name: "official projection" and "our estimate from homes built". Only the official one is public until Gregorio chooses, because two layers that ask the same question confuse readers.

## Alternatives considered

- **Official only.** Easy to defend and matches what the city publishes. It hides that a better-tested split exists.
- **Homes only.** Better in the test, but it contradicts published zone figures, and the test leans slightly its way (see the scorecard).
- **An average of the two.** Likely a good forecast, but harder to explain, and there is only one past case to fit the mix on.

## Consequences

- Anyone joining the street table must say which version they used.
- Where the two versions disagree is itself useful: it shows zones where the official figure deserves a second look.
- Homes built without being registered are invisible to the homes version. It can undercount zones that grow informally.
