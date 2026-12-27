# Changelog · Registro de cambios

## Unreleased · Sin publicar

- Residents reach streets by the same lot-to-street links as floor area (ADR-0017). Block and zone figures do not change; 10.1% of 2026 residents move to another street. · Los residentes llegan a las calles con las mismas asociaciones entre lotes y calles que el área construida (ADR-0017). Las cifras por manzana y zona no cambian; el 10,1 % de los residentes de 2026 pasa a otra calle.

## v0.1.5 (2026-12-27)

- The two 2018 block layers share one map file, which saves 14 MB. A layer that is not public can never share a file with a public one. No figure changed. · Las dos capas de manzanas de 2018 comparten un archivo y ahorran 14 MB. Una capa que no es pública nunca puede compartir archivo con una pública. Ninguna cifra cambió.

## v0.1.4 (2026-12-27)

- The street step also writes a private table of which streets each census block's people live on, for project work. No published figure changed. · El paso de calles también escribe una tabla privada con las calles donde vive la gente de cada manzana censal, para uso en proyectos. Ninguna cifra publicada cambió.

## v0.1.3 (2026-12-27)

- The zone layers explain why the official projection falls after 2025. · Las capas por zona explican por qué la proyección oficial baja después de 2025.
- ADR-0016 records why we do not use the zone figures published on 15 December 2026: in the far north they contradict the 2018 census. No estimate changed. · El ADR-0016 explica por qué no usamos las cifras por zona publicadas el 15 de diciembre de 2026: en el extremo norte contradicen el censo de 2018. Ninguna estimación cambió.

## v0.1.2 (2026-12-27)

- Only the official 2026 version is public on the map for now. Our estimate from homes built is still made, but kept private until one is chosen. · Por ahora solo la versión oficial de 2026 es pública en el mapa. Nuestra estimación por viviendas construidas se sigue haciendo, pero queda privada hasta elegir una.
- Map texts in Spanish now use "tú". · Los textos del mapa en español ahora usan "tú".
- A test confirms that no value is published for places with fewer than 4 homes. No estimate changed. · Una prueba confirma que no se publica ningún valor donde hay menos de 4 viviendas. Ninguna estimación cambió.

## v0.1.1 (2026-12-27)

- Both 2026 versions are now map layers, each named for what it is: the official projection, and our estimate from homes built. · Las dos versiones de 2026 son ahora capas, cada una con su nombre: la proyección oficial y nuestra estimación por viviendas construidas.
- The street table says which zone each segment belongs to. · La tabla de calles dice a qué zona pertenece cada tramo.
- No estimate changed. · Ninguna estimación cambió.

## v0.1.0 (2026-12-26)

First estimate of residents by block, zone and street. · Primera estimación de residentes por manzana, zona y calle.

**Data · Datos**
- Official projections of people and homes by zone, the older projection made from the 2005 census (for testing only), zone boundaries, strata, and the December 2019 property file. · Proyecciones oficiales de personas y viviendas por zona, la proyección anterior hecha con el censo de 2005 (solo para probar), límites de zonas, estratos y el archivo predial de diciembre de 2019.
- Homes are counted once per property. The property file repeats rows. · Las viviendas se cuentan una vez por predio. El archivo predial repite filas.

**Method · Método**
- 2018 census counts kept as published, then brought to 2026 with homes built. Two versions of the split between zones (ADR-0014). · Conteos de 2018 sin cambios, llevados a 2026 con las viviendas construidas. Dos versiones del reparto entre zonas (ADR-0014).
- Likely ranges measured on hidden census counts and on past projections. · Rangos probables medidos con conteos escondidos del censo y con proyecciones pasadas.
- Residents per street segment (ADR-0015). · Residentes por tramo de calle (ADR-0015).

**Results · Resultados**
- See the [scorecard](docs/validation.md) and the [plain-language guide](docs/methods/population.md). · Ver la [evaluación](docs/validation.md) y la [guía en lenguaje sencillo](docs/methods/population.md).

**Not included yet · Aún no incluye**
- Hexagon (H3) results, and the street-by-street review against satellite images that the plan asks for. · Resultados por hexágono (H3) ni la revisión con imágenes satelitales que pide el plan.
