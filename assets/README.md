# assets

Layer asset sets (`.laysets`, skifahrer/schemas' `laysets.schema.json`) published from here: a
layer of Riki Maps imports one by its address or as a file and takes its pictures into the layer's
assets.

| Set | Address | Made by |
|---|---|---|
| `eaws-pictograms.laysets` | `https://raw.githubusercontent.com/tas9ftads9fasd08f7otadsf/sad7tfs9fnnsdfhdnsf8aosdnfladhsgfia76w4fhasdf/master/assets/eaws-pictograms.laysets/laysets.json` | `workers/assets/eaws-pictograms.py` |

`eaws-pictograms.laysets` holds the EAWS's avalanche pictograms the bulletin layer draws (danger
levels dry and wet, problems in colour and grey), each as SVG, PNG and lossless WebP at 3x, named
as maps-core's `AvalancheIcons` names them. The script takes them from the EAWS's zips, pinned by
sha256 (`--zips` for zips already downloaded, `--svgs assets/eaws-pictograms.laysets/assets` to
redraw the bitmaps alone), and `--check`, which the unit tests run, fails a set that differs from
its `laysets.json`. One file for the Files app: `aa archive -d eaws-pictograms.laysets -o
eaws-pictograms.laysetsaar` on a Mac.

Pictograms: EAWS - European Avalanche Warning Services (avalanches.org), Creative Commons.
