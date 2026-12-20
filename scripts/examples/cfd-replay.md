# Recheck CFD examples

Run from the Toolbox checkout with Python 3.10 or later. Keep the selected
Toolbox tree, solver tag, launcher revision, book registry and data revisions
together. The generated plan contains the fpp argument list and Girder archive
ID for each Fluid study. A scanned CFG alone does not qualify as a runnable study.

## Before a release or after a solver, mesh, MPI or image change

1. Run the offline tests on every change. They check the catalog, links and
   comparison code without access to the cluster.
2. On the target platform, check the full list and all the launch previews.
   Review the required memory, mesh size, driver, command and time horizon
   before allocating resources. Preview success establishes command resolution only.
3. Refresh the reference cache with an empty directory when testing public
   availability. Reuse an existing cache to check integrity offline.
4. Start with one steady case and one short transient per changed method.
   Expand to the remaining variants after these pass. Keep failed jobs and
   diagnoses separate from accepted results. Do not retry unchanged solver failures.
5. Check numerical agreement and the scientific claims separately. A job exit
   code or an identical plot cannot establish either on its own.

```sh
catalog=toolboxes/modules/ROOT/attachments/fpp/v0.112.0/catalog.json
registry=../book.feelpp.org/scripts/figures/results.json
session=$(mktemp -d)
uv run --offline python -m unittest discover -s scripts/examples -p 'test_cfd*.py'
fpp list fluid --catalog "$catalog" > "$session/list.txt"
uv run --offline python scripts/examples/cfd_plan.py --book-results "$registry" \
  --listing "$session/list.txt" --preflight > "$session/plan.json"
uv run --offline python scripts/examples/cfd_archives.py "$session/cache" --download
uv run --offline python scripts/examples/cfd_archives.py "$session/cache"
```

Only the explicit download step contacts Girder. The script checks the external
studies, figures, recipes, archives and present field ZIPs. To restrict this step,
append `--study lid-driven-cavity`. It checks full SHA-256 digests, exact solver
inputs, archive entries and field dimensions. It never runs downloaded code.
The two packaged cylinder studies use the book registry. Without it their
reference fields are null. Cache those archives separately under their file IDs.
Record the actual installed inputs with `--installed-inputs DIR` when comparing
a packaged run that does not stage them locally.

## Check quantities of interest before repeating a study

The two duct examples include local catalogs in their downloadable ZIPs.
They are separate from the Girder study inventory. Extract each package
into an empty directory, check the hashes and follow its README.

| Study | Reproduce and inspect | Independent check |
|---|---|---|
| Straight channel | `python3 check_channel.py --profile` and `python3 check_fields.py --plot` | Compare the three velocity profiles with the exact parabola. Check the signed flow integrals, derived speed, cell curl, boundary traction and pressure means against the analytic solution. |
| Helical tube | `python verify_coil.py --render figures` | Check the dimensions, rim nodes, inlet trace, signed flux on each boundary and area means reconstructed from the volume export. The pressure difference is a single-mesh regression value. |
| Cylinder and bar | Run `flow_history.py cfd3-start.csv` in the CFD attachments directory under `TurekHron` | Check physical times and the common window before computing pressure differences, mean forces and impulse. The saved field only covers the final instant. |

Use the raw spatial measurements for integration. Compare a displayed
curve or slice against a quantitative probe and explain any change of
space or representation. Preserve original data for regression. Replace
obsolete displays in current pages with checked outputs from the selected
run. Keep an unresolved claim out of the results until its inputs,
measurements and provenance agree.

## One fresh run

Here the steady unit cavity uses one rank and one thread. Use a fresh shared
directory on the cluster. The preview below does not start the solver. To run
the reviewed example, repeat the same command without `--dry-run`. The Slurm
wrapper in this launcher requests one task. Do not set more ranks indirectly.

```sh
export OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 BLIS_NUM_THREADS=1
export SBATCH_MEM_PER_NODE=16384 SBATCH_CPUS_PER_TASK=1
work=$(mktemp -d "$PWD/cfd-check.XXXXXXXX")
fpp run fluid cavity-100 --catalog "$catalog" --runtime native --profile noble \
  --output "$work/cavity" --slurm sbatch --time 00:04:00 --dry-run
```

Record the fpp and solver versions, binary and mesh generator versions, geometry
and input digests, mesh counts, MPI library, scheduler ID, CPU and task layout,
peak memory, time limit and elapsed time. Check completion, convergence reason,
true residual when available, export times and finite samples. A timeout is
inconclusive. For a retry, change only one factor and use a new directory.

```sh
uv run --offline python scripts/examples/cfd_compare.py cavity-100 \
  "$session/cache" "$work/cavity" > "$session/comparison.json"
```

The comparator expects a single-rank `np_1/fluid.measures` directory and unchanged
inputs. It checks all raw tables present in the archive. Times and probe coordinates
must match exactly. Other columns use `|new - reference| ≤ absolute + relative × |reference|`.
The default is exact numerical equality at CSV precision. For a different platform,
set tolerances *before* running, by column name in `--tolerances FILE`, as pairs
`[absolute, relative]`. Derive the absolute part in the quantity's units from
export precision or a measured roundoff floor and use the relative part away
from zero. Record the justification. A new grid, remeshing history, equation,
time window or rank count calls for a separate comparison.

| Family | Additional independent check |
| --- | --- |
| Cavity | Interpolate onto the published centreline points. Compare only settled states with steady references. |
| Oscillating plate | Compare phase and amplitude at the five probe heights, including start-up where applicable. |
| Backward-facing steps | Separate wall shear reversal from the near-wall velocity crossings. Use the same height, normalization and Reynolds definition. |
| Cyclone | Compare pressure loss, flux balance and the same sampling times. Keep short starts distinct from developed flow. |
| Cylinder and bar | Check signed drag, lift and pressure difference. A start-up trace cannot give a periodic shedding frequency. |

## When a case fails

Keep Girder revisions immutable. Before proposing a new revision, reproduce
the difference, inspect the inputs and raw measurements, and check mesh or
time-step dependence. Report a physical inconsistency even if it matches an
older file. A new reference needs independent review.

The scan includes the dynamic body inputs under `moving_body`,
`TurekHron/moving_body` and the manual's `sedimentation`. The published CFD
catalog skips them pending the Fluid interface checks. The draft is outside
the Antora component under `drafts/cfd`. To reinstate these cases, first check
the named body and material lookup, then the imposed and actual mesh motion,
interface continuity, rigid motion, signed cell areas and the trajectory.
Keep fixed obstacles and prescribed mesh tests separate.
