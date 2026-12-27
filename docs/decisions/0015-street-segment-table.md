# ADR-0015: Residents by street segment

- **Status:** Proposed
- **Date:** 2026-12-26
- **Plan reference:** extends "Public granularity", ADR-0006, in [docs/plan.md](../plan.md)

## Context

The atlas compares several subjects street by street, so population needs a figure per street segment that joins to the network in `bogota-syntax`. ADR-0006 allows public results by block and by hexagon only. A short street can have one or two houses.

Version 3 of that network adds streets from OpenStreetMap, nearly all outside the city. OpenStreetMap's licence (ODbL) asks that databases built on it be shared under the same terms. Version 2 holds only city data under CC BY 4.0. Segments keep the same id and length in both.

## Decision

1. `segments_pop.parquet` has one row per segment, keyed by `segment_id`, with residents, homes, a low and a high value, and how each was obtained. `segments_pop.json` explains every column in both languages.
2. Street lines come from network version 2. Ids are those of version 3. Urban segments that exist only in version 3 are listed with no data, never with zero.
3. A lot goes to its nearest street. A large lot is shared among the streets around it, because we do not know where its doors are.
4. Street figures may be shown in public when they rest on at least 4 homes, rounded to the nearest 5. `publicable` marks them. The full table stays out of public releases.

## Alternatives considered

- **Use version 3 lines.** Covers the missing segments, but would bring the ODbL terms to every table built on it.
- **Share each block's people by street length alone.** Simpler, but gives a tower and an empty lot the same weight.
- **Residents within walking distance of each street.** A useful measure, and a different one. It can be built from this table.

## Consequences

- Other repos join by `segment_id` without knowing how lots were assigned.
- No count of residents by street exists, so the range borrows the error of blocks of similar size. That is a stand-in, not a test.
- If segment ids change in a new network version, this table must be rebuilt.
