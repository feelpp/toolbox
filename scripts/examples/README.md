# Maintain the Toolbox example catalog

The catalog is committed AsciiDoc. Antora can publish both editions of the book
and the standalone manual without fetching a solver checkout or running a case.

## Regenerate the conduction diagrams

The Electric, Heat, Thermo-Electric and Heat & Fluid guides use analytical profiles and boundary maps.
Keep the normal pointing out of the domain. Label heat inputs positive inward,
electric current positive outward and archived measurements in their recorded
direction. The wall curves compare positive magnitudes of supply and loss.

Run the following command at the repository root to compare the SVG files
with the reference rendering. Omit `--check` to regenerate all the diagrams.

```bash
uv run --no-project --python 3.12 --with matplotlib==3.11.2 --with numpy==2.5.5 \
  python scripts/examples/plot_conduction.py --check
python3 -m unittest discover -s scripts/examples -p test_conduction.py
python3 -m unittest discover -s scripts/examples -p test_couplings.py
python3 -m unittest discover -s scripts/examples -p test_hl31.py
python3 -m unittest discover -s scripts/examples -p test_cooled_conductors.py
```

Site builds use the committed SVG files. The offline tests check the physical
signs, JSON examples, surface balance and links without installing Matplotlib.

For the water-cooled sector, run `python3 radial.py` from
`toolboxes/modules/thermoelectric/attachments/quarterturn/` to regenerate the two
temperature curves in `radial.csv`. The script checks the closed form, the
temperature-dependent radial solution and grid refinement. The offline test
independently integrates the power on the exported radii. These values are
references for comparison with three-dimensional simulations.

The HL-31 checks read the marker inventory and the six study models locally.
Only the three-dimensional runs need to retrieve the two meshes from Girder.
The single helix uses the same mesh in Electric and Thermo-Electric. Keep the
two fixed electrical conductivities distinct when comparing currents.

The six three-dimensional conductor runs have a separate `v0.112.1` catalog.
Run `python3 scripts/examples/fpp_catalog.py` to check both releases. Follow
the isolated launcher setup in `toolboxes/modules/ROOT/pages/fpp-studies.adoc`
before using the new catalog. The older examples keep their 0.112.0 profile.
Each run ZIP contains its own catalog and replay instructions. Compare the
recomputed fields with the stored measurements before updating the figures.
The coupled `fields.json` indexes pair the two material laws. The sector's
`profiles.json` reuses those same scenes with one radial probe at a time.
Keep the sample checksums and the displayed error in millikelvins in sync
when regenerating the CSV files.

To reproduce the quarter-turn geometry and power comparison, use an environment
with `feelpp.results` installed. Download the ZIP identified by
`electric-quarter-turn.archive` in `physics.json`, then run
`python scripts/examples/electric_bend.py quarter-turn.zip`. The script checks
the SHA-256 digest and regenerates `electric/attachments/quarterturn/power.csv`.

The Electric studies add six square runs, two straight conductors and two
refinements of the same packaged bend. Use the ZIP and JSON for one run and
the Python package versions listed in its recipe. For example, place the
two downloads in `data/` and run the following from the repository root.

```bash
python scripts/examples/electric_results.py data/electric-square-p2-8.zip data/electric-square-p2-8.json rebuilt
python3 -m unittest discover -s scripts/examples -p test_electric_studies.py
```

Compare the reconstructed CSV files with `derived/` in the archive and check
the PNG and VTK.js digests in the recipe. For the square, keep native solver
norms separate from linearly interpolated EnSight values. For the busbars the
table reports totals for the stated depth. For the bend, each run includes
the signed outward currents and the power integrated on the polygon.
The `refinements` entries of `physics.json` reuse the original profile schema.
`plot_physics.py` combines all three meshes in the original viewer index.

## Maintain the fpp studies

The manual publishes a separate release directory under
`toolboxes/modules/ROOT/attachments/fpp/`. Use one folder per toolbox and
case, with one CFG and its sibling JSON and geometry files. Start with a
verified run. Preserve its input bytes and the global CFG directory.
Use a new selector when the problem or the numerical parameters change.
The launcher determines the driver, packages and images. The catalog
cannot supply a program or command-line flags.

From the repository root, regenerate the manifest and check the new command.

```bash
python3 scripts/examples/fpp_catalog.py --write
python3 -m unittest discover -s scripts/examples -p test_fpp_catalog.py
catalog=toolboxes/modules/ROOT/attachments/fpp/v0.112.0/catalog.json
fpp list fluid --catalog "$catalog"
fpp run fluid stokes-layer --catalog "$catalog" --dry-run
```

Add the command to the study page and `modules/ROOT/pages/fpp-studies.adoc`
under `toolboxes/`. Compare the hashes to the run record before committing.
The check in CI regenerates the data in memory and rejects a mismatch.
Antora publishes the manifest and its inputs at the same relative paths.
After deployment, verify `fpp list --online` and the command without
`--catalog`. A successful preview checks the launch plan only.

## Replay a Fluid study

Use the [CFD verification guide](cfd-replay.md) to check the release inputs, cache
the public reference files by ID and compare new solver output at the recorded
coordinates and times. The default checks do not submit jobs.

## Check the coefficient form PDE studies

The CFPDE gallery links 23 studies to the input inventory. Keep each card,
its entry under `cfpdes/nav.adoc` and the topic in `topics.py` together.
Add the study once under the relevant subject heading at level three.
Open its card and check that the breadcrumb shows the gallery, subject and
study. On small screens use the gallery link in the article to return.
The offline tests in `test_fpp_catalog.py` check the local figures,
the external commands, the measurements and their input hashes.
Keep Girder identifiers and SHA-256 digests in `cfpdes-results.json`.
Record new outputs in a new revision before updating a published study.

Check the hash before extracting each archive. For oblique transport,
the rotating hill, Taylor–Green and the two spinodal runs, follow the
instructions below. For the remaining archives,
run `python replay.py`
inside the extracted directory with NumPy and VTK installed. It reads
the saved EnSight fields or the bridge probe table. For Bratu and
Franca–Valentin advection, follow the separate instructions in the unit-square study.

The population viewer reads only the selected ZIP and checks its SHA-256
before decompression. Keep the four CSV tables next to the viewer.
Use the same time and fixed color ranges when comparing the meshes.
To test, serve the built site on localhost. Select the population card,
drag the slider to time 50, then switch between all four runs. Check that
the frame time stays at 50 and both means agree with the table.

Use `python scripts/examples/plot_phase.py` with Matplotlib to regenerate
the sine-wave chart from `attachments/gallery/phase.csv`.

### Reproduce the oblique transport comparison

Keep the three methods on the same triangles for each target size.
Compare the geometry hashes in the recipes. The two discontinuous
boundary junctions are reported separately. Use the steady EnSight
solution and solver statistics from each run ZIP. From the extracted
directory, run the following with NumPy, VTK and Matplotlib installed.

```bash
python skew_profile.py . replay
python plot_skew.py . skew.png
```

Compare the two CSV files with the archived profile and metrics. Keep
the original extrema even when the map saturates. If the vertical cut
crosses 0.5 downwards more than once, leave the width and position blank.
The notebook next to the study regenerates the comparison figure from
the two selected archives. The viewer reads the local profiles and
verifies the two VTK.js scenes before showing either field.

Run `python -m unittest discover -s scripts/examples -p test_skew_profile.py`
from the repository root with NumPy to test the cut and P1 integrals.
The catalog tests use only the standard library.

### Use the shared field viewer

The isothermal step, oscillating plate and Cahn–Hilliard studies use the
[Antora UI field viewer](https://feelpp.github.io/antora-ui/feelpp-antora-ui/simulation-fields.html).
Link the study's `datasets.json` in its own paragraph. Keep the static plots,
measurements and direct downloads available without WebGL.

```asciidoc
xref:attachment$phase/datasets.json[Cahn–Hilliard data index (JSON),role=study-view]
```

The first entry opens by default. Give each field archive its Girder
`file_id`, size in bytes and SHA-256 digest under `scene`. The two CFD
pages use their existing data indexes. Only `stokes-layer` has a field
series. The other five plate entries offer a run archive.

Declare optional tools in the run's [`view` object](https://feelpp.github.io/antora-ui/feelpp-antora-ui/simulation-fields.html#_choose_the_tools_for_each_run)
alongside `scene`. Keep the archive metadata intact. For example, the step
colors the mesh by pressure, traces the velocity vector and offers the zero
contour of the normalized axial velocity. A positive inlet `mean` is required
for this last field. Seed positions use step heights.

The plate and the two square phase runs use isolines. The cube uses an
isosurface of concentration colored by chemical potential. Choose levels in
physical field units before applying a color scale. Check the first and last
time, a frame where the level crosses the field and the behavior when it
does not. Keep controls and geometry in the shared UI.

### Reproduce a phase separation study

Each fields ZIP stores one fixed simplex mesh, the nodal arrays for c
and mu, and the time history. The 3D cutaway uses horizontal faces of
the layered tetrahedral mesh. Match the `scene` entry for each run in
`cfpdes/attachments/phase/datasets.json` to its `files.fields` record in
`cfpdes-results.json`.

Extract the run ZIP. From its root, set `scripts` to the absolute path of
this directory. Use Python 3.11 with NumPy 2.1, VTK 9.3 and Matplotlib 3.9.
For the cube, run the following outside the Antora build.

```bash
python "$scripts/phase_series.py" export/Export.case replay --strength 10 --penalty 0.01
python "$scripts/plot_spinodal.py" replay/fields.zip spinodal-3d.png
```

For the new square, use strength 100 and penalty 0.01. For the shipped
sine wave, use strength 100 and penalty 0.00001 and keep its existing
figure. Check the exact saved times against the case file. Compare mass,
both energy contributions and extrema with the CSV under
`cfpdes/attachments/phase/<name>/history.csv`. The P1 integration test
uses analytic fields on a unit triangle and tetrahedron. Run it from the repository root with NumPy installed.

```bash
python -m unittest discover -s scripts/examples -p test_phase_series.py
```

The lightweight catalog tests read the CSV files and input references offline.

### Replay a rotating Gaussian hill

Use the run ZIP for a single target size and time step. From its root,
rebuild the 158 DG frames and the figure with the scripts in that archive.

```bash
uv run --python 3.11 --with numpy==2.1.1 --with vtk==9.3.1 python hill_series.py . replay
uv run --python 3.11 --with numpy==2.1.1 --with matplotlib==3.9.2 python plot_hill.py replay/fields.zip hill.png
```

Compare `replay/history.csv` with `history.csv` and the matching file in
`cfpdes/attachments/rotation`. The time grid spans 0 to 6.28 at intervals
of 0.04. A solver statistic at 6.29 has no matching frame. The element mean
and both gradients reconstruct three separate values per triangle. Merging
vertices loses jumps and changes extrema. Check the mass, squared norm and
squared error against the statistics before publishing the two ZIP files.

Run `test_hill_series.py` with NumPy to check a discontinuous field on two
triangles, an analytical Gaussian integral and the time join. In the gallery,
switch between mesh sizes at the final time and check the signed error view.
The viewer checks the field ZIP against `rotation/datasets.json` before decoding it.

### Reproduce the Taylor–Green comparison

The square uses P2 concentration and the cube uses P1. Use the solver
statistics in `values.csv` for the integrated quantities. The vertex samples
in EnSight cannot recover the quadratic field in the square. Pair every
fifth statistics row with the corresponding field by time. Preserve
negative vertex values so readers can see the effect of refinement.

Extract a run ZIP and use Python 3.11, NumPy 2.1, VTK 9.3 and Matplotlib 3.9.
For the full cube at Pe 30, run from the extracted directory.

```bash
python taylor_series.py . replay
cmp history.csv replay/history.csv
python plot_taylor.py 3 cube.png --run 30 replay/fields.zip
```

To regenerate a comparison, extract the three full runs of one dimension
into directories named `pe10`, `pe30` and `pe50`. Repeat the extraction of
the fields above in each one. From their parent directory, set `scripts`
to the absolute path of this directory and run

```bash
python "$scripts/plot_taylor.py" 3 transport-3d.png \
  --run 10 pe10/replay/fields.zip --run 30 pe30/replay/fields.zip \
  --run 50 pe50/replay/fields.zip
```

For the square, use `2 transport-2d.png` and the three square archives.
The finer cube only covers the first five frames. Keep it separate from
the full sweeps. Match the replay CSV with `attachments/transport/<name>.csv`
in the CFPDE module. Check the fields ZIP against the corresponding
digest in `transport/datasets.json`. In the viewer, switch dimensions at a common
time, change the slice height, then select the mesh check and verify that
the slider stops at 0.2. To check the measurements offline, run the
downloadable notebook in the directory containing the seven CSV files.

### Verify the shared viewer

Each study links its local `datasets.json` with the study-view role.
Keep the SHA-256 digest and byte size from the archived field file. Check
the profile CSV digests after any change to the reference data. The six
study pages use the same time and colour controls as the three pilots.

The standalone pages for the oscillating cylinder, Turek–Hron and the
Elman–Tuminaro step import VTK primitives from the site UI. Check their
module URLs under the site prefix in both the manual and the book.
No additional JavaScript bundle is needed in the attachments.

## Rebuild and check

From the Toolbox repository, use Python 3.10 or later and a local Feel++ clone
with the solver tag and the launcher commit in `sources.py`. The current
Toolbox clone also needs the pinned study commit. Use a full clone for these checks.

```sh
python3 scripts/examples/catalog.py --feelpp ../feelpp
python3 scripts/examples/catalog.py --feelpp ../feelpp --check
python3 -m unittest discover -s scripts/examples
```

The generator reads Git objects locally. It never follows filesystem symlinks,
runs a solver, executes a generator or downloads a scene. The unit tests work
without a solver clone. Review the generated diff and build both the standalone
manual and the book before publishing.

For Electric, Heat Transfer, Thermo-Electric and Heat & Fluid, list each study
once in `topics.py` and regenerate its input catalog. Give the card a local
`:tags: case, <topic>` attribute. The book uses `:page-tags:` to generate
additional navigation entries, which would duplicate the authored menu.
Keep the topic and card order in `nav.adoc` aligned with the gallery. Use the
card label to distinguish specifications and incomplete inputs from verified
field studies. Link back to the gallery in the page introduction.

The `topic_catalogs` unit test checks study coverage without a solver clone.
After building the site, `npm run check:search` checks each card against the
menu, Pagefind, the breadcrumb and the link in the article.

## Solid studies

The tagged cases live under `toolboxes/solid/cases/` in Feel++. The other
inputs are in the current manual's `toolboxes/modules/csm/examples/`.
Pin the latter with `SOLID_STUDIES` for source links and `SOLID_TREE`
for offline validation. Obtain the tree with
`git rev-parse HEAD:toolboxes/modules/csm/examples` after committing the
reviewed inputs. The tree survives a squash. The original `STUDIES` pin
still identifies the other modules and the unchanged historical copies.

The launcher has 19 Solid commands for 18 configurations. The T9
geometries share one CFG. Keep the point-load diagnostic separate until
a loaded displacement and a force balance have been verified.

Use the launcher revision from `sources.py` to check the discovery keys
against both checkouts. From the root of the manual, run

```sh
fpp scan solid --feelpp ../feelpp --toolbox . --json
fpp solid scan --online --json
fpp list solid
```

Compare the CFG path, source and fingerprint before adding a bookmark.
Use the complete source-qualified key in each study. A saved path does
not provide a run command. Verify a run separately against the input
hashes, effective options and output directory of its reference recipe.
The generator checks the driver, CFG path, options and archive identifiers
against the pinned launcher. It verifies the local files by SHA-256.
Preview both T9 commands and check that the geometry and output paths differ.

For each new native result, record the case, exact overrides, Girder revision,
file IDs and SHA-256 digests in `solid-results.json`. Check the archive
and scene by anonymous download before updating the record. The tests
match the committed figure, links, effective options and sampled time
window without downloading anything.

The Solid catalog uses the responsive Antora UI grid. The title opens the
study and the figure opens the corresponding results. Reuse the study PNG
and its alternative text. By default the generator uses the page title,
description and `[[results]]` anchor. For multiple results on one page, add
a distinct anchor to each result and a `PREVIEWS` entry in `topics.py`
keyed by the figure stem. A second geometry can link to its own command
without repeating the CFG anchor. Keep diagnostics without a verified
result in the catalog as text only.

Use seconds in a scene only for physical time. For a load sweep keep the
step-to-load mapping in the archive and label the final load in the scene
title. Omit the scene's `time` key. For transient runs retain every CSV
sample, the last frame and the limits of the recorded interval. Distinguish
point probes and spatial statistics from extrema over exported mesh nodes.

## Add a case

1. Inspect the tracked CFG and its dependencies in the intended revision.
   The solver scope is `toolboxes/` in Feel++. The documentation scope is
   `toolboxes/modules/*/examples/` here. Keep the historical `examples/modules`
   component separate. Count aliases, templates and solver option files as
   paths. Do not equate these counts with completed simulations.
2. Add the directory, study page and a question about the physical result to
   the appropriate topic in `topics.py`. Directories include all descendants.
   Assign each configuration once. A study without a CFG can stand alone.
   Use `RELATED` for notebooks, tests and other drivers outside the two case
   collections. The generator checks their paths but does not execute them.
3. Review the CFG links in order. The scanner follows literal `$cfgdir` paths
   to JSON, GEO and MSH files. An absent local file may need to be generated
   or obtained separately. Review nested model references, markers, plugins,
   solver defaults, remeshing events and command overrides by hand.
4. After a reference run, record a Solid study in `solid-results.json` or
   a result embedded in a model manual in `RUNS`. Match the
   installed input path, model layers, driver, numerical settings and time
   interval to the launcher. Place the command, measurements, run resources,
   interactive scene and reproduction archive under its anchor in the manual.
   Validate the data and scene with the book's figure checks.
5. Regenerate and review the catalog. Check the index, the module card and the
   result link on mobile. Recheck sample values, units and the time window.
   An outline, a test input and a reference result need different labels.

When updating revisions, verify the release tag against the launcher manifest.
If a documentation input changes, pin a commit containing the reviewed files
before regenerating. Recheck aliases and archived copies at that revision.
A matching CFG name alone never establishes that two runs are equivalent.
