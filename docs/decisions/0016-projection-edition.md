# 0016. Which edition of the official projection we use for zones

Status: Proposed, 27 December 2026. Gregorio can change it.

## Context

The model uses the March 2025 edition. DANE updated its city totals in August 2025, and the planning office published the matching zone figures on 15 December 2026 ([page](https://www.sdp.gov.co/gestion-estudios-estrategicos/informacion-estadisticas/censo-2018-act-agosto2025/proyecciones-de-poblacion)).

City totals, urban area:

| Year | March 2025 edition | August 2025 edition |
| --- | --- | --- |
| 2018 | 7,387,400 | 7,366,187 |
| 2025 | 7,905,282 (peak) | 7,912,359 |
| 2026 | 7,902,685 | 7,914,911 (peak) |
| 2035 | 7,768,475 | 7,781,000 |

The city totals almost agree. The split between zones does not. In the three far-north zones (Paseo de los Libertadores, La Academia and Guaymaral):

| | People |
| --- | --- |
| Counted by the 2018 census in blocks | 8,413 |
| 2018, March 2025 edition | 8,692 |
| 2018, August 2025 edition | 46,743 |
| 2026, March 2025 edition | 13,139 |
| 2026, our estimate from homes built (13,460 registered homes) | 19,397 |
| 2026, August 2025 edition | 149,689 |

The new method shares out larger areas among pieces of zones. We think this is where the far north gains people, but the document does not say so.

## Decision

Keep the March 2025 edition for zones. The new one contradicts the census count for 2018 in the far north, and there are too few registered homes there for its 2026 figure.

## What this means

- The city total is 0.15% below the newest official figure for 2026.
- The older edition may be too low where building is recent, in the far north above all.
- Look again when the planning office corrects or explains the zone figures.
