# Our map after Mapy.com

What each element looks like on Mapy.com outdoor, from which zoom, and whether ours follows it.
The reference is the outdoor map's `256@2x` tile at Mapy zoom `z`; our style draws the same
area at style zoom `z − 1` (the app shows style zoom). Zooms below are **Mapy's**; the style
column is ours.

What Mapy shows on each zoom, from the overview to the street: [mapy-zooms.md](mapy-zooms.md).

How to compare: `.claude/skills/mapy-restyle/SKILL.md`. Colours alone: [coloring.md](coloring.md).

## Places to compare

| Place | lat, lon | What is there |
|---|---|---|
| Plavecké Podhradie | 48.46239, 17.26048 | CHKO Malé Karpaty border, NPR Roštún, forest edges, a village |
| Záhorie, Plavecký Mikuláš | 48.476, 17.268 | military district, CHA, Ramsar site, Rudava |
| Bratislava, Staré Mesto | 48.1437, 17.1077 | town centre, streets, buildings, tram |

## Elements

| Element | Mapy.com | Style | Ours | Ticket |
|---|---|---|---|---|
| CHKO, national park | a band inside the border with crisp edges and smooth, rounded bends, ~19 px at z13, ~18 px at z15, ~12 px at z17.5: a strong green next to the border, then a paler one, multiplied into the land, so light over a field (`#9ab972`, `#ccd8b4` on `#f0efe4`) and darker over forest (`#739352`, `#97b27d` on `#b5cc9b`) | `park`, `park-fade` from z12, one green `#3c7800` at 50 → 43 % and 21 → 30 % from z12 to z13, the nearest a translucent line gets to multiplying, no blur, miter joins; `area-borders.py` names a border by the title its area's name starts with, since Planetiler calls a CHKO `conservation`, and rounds a banded area's every bend to 12 px, so the band never overlaps itself in a dark wedge | follows | 564, 574, 701, 709, 715 |
| CHKO name | from z14 "CHKO Malé Karpaty" in green italics along the band, the title shortened | `park-band-name` from z13 along a smoothed copy of the border (`label: 1` in `park_border`, which carries the area's names), since the true border is too jagged to write on; `park-area-name` leaves those areas alone | follows | 711 |
| Reserves (NPR, PR, PP, CHA) | from z14 a 2.5–4 px line `#90b862` with short ticks pointing inside, one every ~13 px at z14 and ~22 px at z16 | `park-outline`, `park-outline-teeth` from z13 | follows | 564 |
| Natura 2000, buffer zones | not drawn | — | not drawn | 544 |
| Protected-area name | `CHKO …` in green italics along the area | `park-name`, `park-area-name` | follows | |
| Rock wall outline | angular wedges and straight-edged slabs along the walls, sharp corners, no rounding | `rock-area` from the slope outline simplified by 1.5 m and not rounded (`ROCK_SIMPLIFY`, `ROCK_SMOOTH` in `dem-layers.yml`) | follows once a region is rebuilt | 725 |
| Rock walls, scree far out | grey rock and pale scree at every zoom, never the forest's green | `rock-area`, `landcover-rock` below style z12 take their z13 colours | follows | 701 |
| Scree | a near-white `#f8f9f4` ground with solid warm grey `#b4b09c` stones at 0.5 from z13: hooks, commas, bars, dots and three-legged stones of mixed size, about 29 % of the ground; Mapy's at Veľký Rozsutec is median 187, ours 178 (171 before) under our darker hillshade, spread evenly over a 78 px tile (bare rock 120 px) so its repeat is not seen from afar | `landcover-rock` and its `stones` pattern | lighter; the rest is the hillshade | 719, 724, 727 |
| Bare rock | `natural=bare_rock` apart from scree: the same near-white ground with thin splinters running up and down, notched at the sides, and specks, about 23 % of the ground at 0.6 from z13 (Veľký Rozsutec under the summit), spread evenly over a 120 px tile | `landcover-bare-rock` and its `rock-flecks` pattern, a twin of `landcover-rock` | follows | 726, 727 |
| Cycle route signs | from z14 beside the line: a 14 px square in the route's colour with a light edge and a white disc holding a "C", then a thin magenta bicycle; a route with no colour has the bicycle alone | `trail-bicycle-mark` from style z13 with the `mark-cycle-*` images, kept upright since a merged route has no direction | follows; hiking marks stay from z17 | 748 |
| Mountain-bike trails | each trail dotted in its own colour (black, red, orange, blue), its name in that colour, no sign, a small bicycle in the colour; one-way ways carry arrows, cycle routes too | `trail-mtb*` take the route's colour (palette magenta-purple without one), `trail-mtb-arrow` and `trail-bicycle-arrow` from style z13 by the tiles' `oneway`, names tried every 40 px and bent up to 110° | colours follow; arrows after a trails rebuild; the "!!" difficulty and arrow shape differ | 761 |
| Valley names | from z14, once along the valley, lower-case italics in dark brown `#453833`, letters well apart, bending with the valley | `names-valley-line` (`line-center`), `names-valley` for points, from z13 | follows; the names package keeps a valley's line 128 px past each tile edge | 566 |
| Caves, springs | caves from z14, springs hardly at all | `feature-point` caves from z13 (`CAVE_NAME_Z`), `water-pkg-point-name` from z14 | caves follow; springs kept for hikers from z15 | 744 |
| Airports | named from z13, airstrips never | `aerodrome-label` from z12, `other` and `private` from z14 | follows | 744 |
| Islands | river islands from z12 in small dark italics (Kopáč, Starohájsky ostrov) | `place-islet` for rank 5 and up, larger ones in `place-geo` | follows | 744 |
| Fountains | named from z16 | `WATER_NAME_HA`: under 0.5 ha from z15 | follows | 744 |
| Lake names | far fewer than lakes: a reservoir from z11 (Oravská priehrada), Zlaté piesky (52 ha) from z13, Rovinka (36 ha) and ponds from z14 | `WATER_NAME_HA`: 300 ha from z10, 40 ha from z12, 0.5 ha from z13 | follows; Czech ponds Mapy names a zoom earlier | 751 |
| Shooting ranges | the letter, or the name where the range has none (Turecký vrch) | `military-range-name`; a `ref` over two characters is a register number | follows | 744 |
| CHKO name far out | from z11 in green italics ~14 px in the middle of the area | `park-name` from z10 | follows, regular weight; moves aside for a peak | 744 |
| Reserve names | from z14 with their kind before the name (NPR Šúr, CHA Lesné diely); no buffer zone, Ramsar or Natura site | `park-area-name` from z13; the class is read as `Prírodná rezervácia` or `prírodná_rezervácia` | follows; a reserve the tiles class only `wildlife_refuge` (Rudava) has no kind | 750 |
| Military district | no fill: the land shows; a light grey wash to z13; a grey translucent band inside the border, 7 px at z12, 20 px at z14, 30 px at z16 (2×); shooting ranges paler grey with a letter | `landuse-military` to z12, `military-band` | follows; the district's name and the range letters too (568) | 567 |
| Contours | from z13 a faint line every 10 m, ~10 % darker than the land, every 50 m a thin one ~17 % darker, named in bold dark green-grey, its top uphill; no 5 m lines | `contour-minor` from z12 (20 % opacity from z13), `contour-major` (32 %, 1 px at z16), `contour-label` from z13 | follows; old archives keep upright heights (`contour-label-upright`) | 570, 708 |
| Contour heights | bold far out; from z15 a plain `#5e6656` number with half the ink, on most index lines close up | `contour-label` font steps to regular at style z14, `CONTOUR_LABEL_SPACING_NEAR`; lines as faint as Mapy's (708) | follows | 607, 708 |
| Hill shading | strong far out, light close up: forest 10th/25th percentile of luminance 150/169 at z13, 166/182 at z14, 184/198 at z15, 192/201 at z16, 198/204 at z17 | `hillshade` exaggeration 0.9 → 0.55 → 0.45 → 0.4 at style z12–z16, shadow `#1f2e19d9` | follows within ~3 levels from z14; median 10 darker at z13 | 571, 588, 593 |
| Railway | grey `#717170` band with white dashes in its middle, dash = gap ≈ 4× dash width; ~4 px at z12, ~2.5 px per track at z14, ~4.5 px at z16 | `rail-bg`, `rail-hatch` (dash `rail-centre`) | follows | 575 |
| Trams | none to z15; from z16 two thin dark `#5b5b5b` rails ~2.5 px apart in all with short ties every ~7 px | `tram`, `tram-ties` from z15 | follows | 742 |
| Road numbers | motorways and first- and second-class roads numbered; third-class roads (four digits) never | `road-shield-*`; hiking map gates `tertiary` off | follows | 576 |
| Road-number shields | first- and second-class roads alike: blue `#4a7fc1` box, white ring, darker rim, white number, ~25 × 16 px around "503" at z15; from z12 | `route-shield-*` `sk:primary`, `sk:regional`, `SHIELD_PADDING` | follows from z13; to do: our tiles name these roads only from style z12 (Mapy's z13) | 597 |
| A road with two numbers | one number per shield, never both (2 and 61 on Petržalka's D1) | `FIRST_REF`: the first of OSM's `2;61` | follows | 743 |
| Slip roads of an ordinary road | the road's blue number (127, 120), never red | `PLAIN_TRUNK`: a trunk with a bare number and no network goes to `road-shield-primary` | follows | 754 |
| E-road numbers | green `E 575` between the national numbers along the same road, never on top of them | `road-shield-euro`, placed after the national ones, `EURO_SHIELD_SPACING` | follows; on a short stretch only the national number fits | 605 |
| Motorway exits | the exit's number in white on a dark grey `#585858` pill from z11, one per exit; from z13 a flatter box with an exit sign before the number | `road-shield-exit` from z10, pill `EXIT_SHIELD` baked by `shields.mjs` | follows, without the sign | 740 |
| Scrub, heath, dwarf pine | the forest's colour at every zoom, `#cee5b2` on flat ground and darker only under the hill shading | `landcover-scrub` `#8db46a` below style z12, then `#93bb6e`, `#99c272`, `#a0ca77` and from z15 `#a2cc78`; at night `#0d1f10` | differs on purpose: skifahrer wants scrub darker than the forest at every zoom; alpine meadows (`fell`, `tundra`) keep their own shades | 560, 736, 807 |
| Vineyards | pale green with small vine icons about 20 px apart from z13 | `landcover-vineyard-icons` from z12, pattern tile 20 px | follows | 577 |
| Town points of interest | restaurants, shops, offices, companies, toilets only from z18; huts, water, churches, museums earlier | `TOWN_CLASSES` gated to style z17 | follows; drinking water kept for hikers | 592 |
| Fences | from z16 a grey `#858585` line, ~1.4 px, with a 3.4 px tick on its left every 17 px, leaning forward | `feature-fence`, `feature-fence-ticks` from z15 | follows; our ticks stand square, and we draw every garden fence OSM has | 591, 657 |
| Intermittent streams | dashed blue, dashes twice their gaps | `waterway-minor-intermittent` | follows | 594 |
| Locality names | from z15 in plain grey `#585858` (Hubalová, Šingráben) | `names-locality` from z14, names package layer `area`, class `locality`, from z13 | follows once the names package is rebuilt | 595 |
| Town quarters | from z13 a town's quarters (Koliba, Nivy, Dvory) in regular dark letters ~12 px, larger at z14; suburbs from z13 too, none before | `names-quarter` from the names package at z12–z13, `place-neighbourhood` from the base tiles after; `place-suburb` from z12 | follows; at z14 Mapy sets quarters larger | 741 |
| City name close up | bold capitals to z14, regular from z15 | `place-city`, `CITY_LIGHT_Z` | follows | 741 |
| Towns far out | regular to z10, bold from z11; no village before z11; a capital 20.6 px in capitals at z9 and z10, other cities ~16 px in small letters until z11 (Košice, NITRA) | `TOWN_BOLD_Z`, `IS_CAPITAL` in `place-city` | follows, without the ring; Mapy sets the largest towns bold a zoom earlier (Trnava) | 753 |
| Quarters close up | ~15 px at z14, ~21 px from z15, dark; a neighbourhood (Nové pálenisko) 14 px and grey | `QUARTER_TEXT_SIZE`, `names-quarter` | follows | 753 |
| State border | opaque light grey `#d1d4c3` band ~11 px at z14 with a dark `#64655b` dash-dot line ~1.5 px | `boundary-country`, `boundary-country-line` | follows | 596 |
| Road edges far out | from z12 secondary roads edged olive `#ccbf35`, tertiary roads grey-brown `#b5ab92`, from z13 town streets `#c2b79b`, ~1 px a side; a secondary road 3.5 px of yellow at z13 | `ROAD_CASING_FAR`, `ROAD_CASING_EDGE_FAR`, `road-*-casing` colours | follows | 599 |
| Main roads on the overview | motorways from z8 4.9 px in all, a 1.3 px green run between dark edges, 6 px at z11; first-class roads 3.5 px at z8, 5.5 px at z11; second-class ones from z10 3.6 px with the olive edge | `ROAD_DEFS` stops from z7, `ROAD_OVERVIEW_EDGE`, `ROAD_CASING_FAR` | follows | 739 |
| Railways on the overview | none below z11 | `rail-bg`, `rail-hatch` from z10 (`RAIL_MIN_Z`) | follows | 739 |
| Paths, tracks, local trails | from z12 | road and trail layers | follows | |
| Climbing routes, alpine paths | from z15 a grey `#8a8566` dotted line (dots ~1.5 px, ~4 px apart) for `climbing=route`, alpine `sac_scale` and poor `trail_visibility`; named in grey along it close up (Martinovka on Gerlach); crags, ice falls and boulders not drawn | `path-alpine`, `path-alpine-halo`, `path-alpine-name` from the paths package | follows; a light halo hides the base map's dashes | 603 |
| Ladders and chains on paths | from z16 one upright dark grey `#585858` sign ~11 px with a white ladder in the middle of each section with `ladder=yes`, `safety_rope=yes` or `highway=ladder` (Veľký Rozsutec); signs a few metres apart become one | `path-ladder-sign` from the paths package | follows | 718 |
| Closed paths and tracks | from z15 small red `×` with a white halo along a path or track with `access=no` (NPR Roštún) | `road-closed-mark` | follows | 602 |
| Peaks | named with height, or a height alone ("501"); nothing where the label doesn't fit | `mountain-peak` | follows; Mapy's serif italic needs a serif font we don't serve | 602, 605 |
| Low hills | none under 300 m to z12; ~240 m from z13 (Šibeniční vrch), the lowland's knolls from z14 (Vŕšok 157, Krzyżanka 136) | `PEAK_MIN_ELE` | follows | 752 |
| Stream names in forests | serif blue italic along winding forest streams, before a reserve's name | `water-pkg-waterway-name`, reserve names placed below it | names more streams (Sološnický potok); to do: Parná in NPR Roštún still unnamed | 602 |
| Route names | a hiking route's name in its colour along it from z14, never its number; a cycle route's number before its name ("047 Štefánikova cyklomagistrála"), on the other side of the line | `trail-*-label` offset by the kind's side, `trail-hiking-ref` hidden on the hiking map, `TRAIL_REF_WITH_NAME` | follows; to do: cycle numbers alone (8032) seldom fit our 10° bend limit | 608 |
| Via ferratas | from z14 red `#c90000` dots ~2.5 px along each section, a square red badge with a ladder and the grade (A, B, B+, C from `via_ferrata_scale` 1, 2, 2+, 3); where badges crowd the hardest stays | `feature-via-ferrata`, `feature-via-ferrata-grade` from the features package | follows, without the ladder | 601 |
| Climbing crags and routes | not drawn, even at z17 (Plavecké Podhradie quarry) | — | not drawn | 601 |
| Paved tracks | z15 a solid brown `#9d9377` line ~1.5 px; from z16 a light `#ececf1` lane between brown `#9e9477` edges, ~3.5 px in all | `road-track__var1` (`surface=paved`) and its outline | follows | 598 |
| Buildings | roofs `#dfd3b9`, walls a soft `#bfb8a9` edge at z17–z18; no dark band | `building-3d` `#d8ccb1` under a 0.15 light (`BUILDING_LIGHT`) | follows | 604 |
| Garden colonies | the residential land's colour, `#e1d4b6` far out and `#efe6d4` close up (Malá Osada, Studený Dolec) | `landcover-garden` variant `allotments` | follows | 604 |
| Building names | palaces, galleries, chapels named from z15 (Mirbachov palác, Galéria HIT) | `building-pkg-name` from z16, POI | to do: Mapy names many more buildings | |
| Viewpoints, sights | no camera mark and no name; a few sights are named as plain places | POI of class `attraction`: the camera icon stays, unnamed | names follow | 841 |
| Memorials, graves | none at z15 | POI | follows | |

Add a row for each element you compare, followed or not; "to do" rows are the next work.
