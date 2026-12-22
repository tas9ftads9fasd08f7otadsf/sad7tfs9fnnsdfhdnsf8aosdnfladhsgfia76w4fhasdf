# What Mapy.com shows on each zoom

An audit of Mapy.com outdoor, zoom by zoom, beside our default map (`svetla`, `turisticka`), from
2026-12-21. [mapy-style.md](mapy-style.md) says how each element looks; this page says when it
appears. Zooms are **Mapy's**: our style zoom is one less.

Compared side by side: Bratislava, Senec, Plavecké Podhradie, Pezinok, Malé Karpaty, the Danube at
Rusovce and the airport, z8 to z18. z5 to z7 were read off Mapy's tiles alone. The deployed viewer
holds only Bratislavský kraj, so high mountains (rock, scree, ski, via ferratas) were not compared
again; their rows in `mapy-style.md` stand. Its tiles are from 2026-12-16, before the CHKO band
(709 to 715), so a missing band there is no finding.

## Zoom by zoom

What is new on each zoom; what a zoom shows stays on the next unless said.

| Mapy | New on Mapy | Ours before this audit | Ticket |
|---|---|---|---|
| z5, z6 | relief in natural colours, sea depths, state borders, countries in bold capitals, capitals with a ring; no roads, no forests | not compared | |
| z7 | forests and pale land; motorways green with a dark edge, first-class roads as thin orange-red lines; cities with a ring | roads hairline-thin, no edge | 739 |
| z8 | edges on first-class roads; E-road numbers; mountain ranges written along their arc; large rivers named | first-class roads 0.4 px, motorways without an edge; railways drawn already | 739 |
| z9 | D and R numbers; towns; main peaks; national parks with a band | the same, towns bold where Mapy's are regular | 753 |
| z10 | second-class roads in yellow with an olive edge; built-up areas | second-class roads 0.7 px without an edge; villages named, one zoom early | 739, 753 |
| z11 | villages; railways; third-class roads in white; numbers of first- and second-class roads; motorway exits; CHKO names; military districts with a band and range letters; runways | railways from z8; no exits; a CHKO unnamed; airports, airstrips and river islands named; a range labelled `992003` | 739, 740, 744 |
| z12 | hiking and cycle routes, town main streets, streams, minor peaks, river islands | suburbs named, one zoom early; islands in large capitals | 741, 744 |
| z13 | contours; every street; quarters and suburbs; airports; exits with a sign; cycle route numbers | one or two quarters; caves named, one zoom early; `2;61` in one shield | 740, 741, 743, 744 |
| z14 | paths and tracks dashed; heights on contours; valleys; caves; CHKO name along the band; reserves ticked | springs named; paths follow | 744 |
| z15 | localities; every track of a rail yard; galleries, palaces and churches named; the city's name no longer bold; closed paths | fountains named, one zoom early; city bold; one line for a rail yard | 741, 744, to do |
| z16 | trams as two thin rails; street and square names; fences; fountains; one-way arrows; memorials as small dark icons | trams as a wide railway band from z15; one-way arrows from z17 | 742, to do |
| z17 | traffic lights; schools and faculties named | no traffic lights | to do |
| z18 | house numbers; shops and restaurants | the same | |

## Still different

Not booked; the next work, the most visible first.

| Mapy zooms | Mapy | Ours | Needs |
|---|---|---|---|
| z8 to z13 | one range name, `Malé Karpaty`, in spaced serif letters along its arc | each part of the range in upright capitals (Biele hory, Pezinské Karpaty) | a line per range in the names package |
| z11, z12 | second-class roads numbered, third-class roads drawn from z11 | numbers from z13, third-class roads from z12 | the base tiles, which carry them a zoom late |
| z15 up | every siding of a rail yard | the main tracks | the base tiles or the rail package |
| z15 up | many buildings named in brown, without an icon | fewer, with an icon | more names in the settlements package |
| z7 to z10 | a small ring by each town; the largest towns bold from z9 (Trnava) | no ring; every town regular to z10 | style; first check where the ring's label goes |
| z14 up | a square's name in the middle of it | along the road | an area name in the tiles |
| z15 up | educational-trail signs (`C`) and a cycle icon along routes | marks from z17 | style |
| z17 | traffic lights | none | a point in the features package |
| z16 | one-way arrows | from z17 | style |
| z13 up | a military district's name along its band (Záhorie) | none close up | a name line in `military_border`, as `park_border` has |
| z15 up | an educational trail's name along it (Náučný chodník Prírodné klenoty Šúru) | none | first check the trails package has the name |

We keep on purpose: street names a fifth larger, to be read on a bike, so fewer fit; drinking water and springs for hikers, peaks with a triangle and a sans-serif
italic, English names for a reader whose browser asks for them.
