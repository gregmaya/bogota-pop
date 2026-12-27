# ADR-0017: Lots reach streets by the same links as floor area

- **Status:** Accepted (Greg, 2026-12-27)
- **Date:** 2026-12-27
- **Plan reference:** replaces point 3 of [ADR-0015](0015-street-segment-table.md)

## Context

ADR-0015 sent each small lot whole to its nearest street. The land use table shares the same lots by the metres they have on each street. The two tables disagreed on whether 8,958 of 104,796 urban streets have homes. In two samples of those streets read on aerial photos, this repo's published table was right on 3 of 11 and on 0 of 8.

## Decision

Use the lot-to-street shares of `bogota-landuse` (its ADR-0007). A corner lot is shared by its metres of front, and a gated estate by where its buildings look. Shapes without a link there, 460 of 777,215, keep the rule of ADR-0015. `calles.enlaces` in `config/model.yaml` can be set to null to run without that repo.

## Consequences

- Block, zone and city figures do not change. Only the split between streets does: comparing street totals, 10.1% of 2026 residents are now on a different street.
- 94,402 urban streets have residents, against 89,049 before.
- More streets rest on fewer than 4 homes and stay unpublished: 16,150, against 13,293. Corner lots now leave part of a home on their side street.
- The streets around gated estates are the least certain.
