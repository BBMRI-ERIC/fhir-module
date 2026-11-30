# asf_vs_module parity harness

A small, self-contained harness that answers the question:

> If I migrate an existing "a small fire" (ASF) site to the FHIR module with
> `scripts.asf_migration.convert`, do both converters produce the same FHIR?

For each synthetic site it converts the ASF configuration with the migration
tool, runs **both** converters over that site's *same* checked-in dataset, and
then compares the resulting `Patient`, `Condition` and `Specimen` resources
field by field.

For the converter itself and the configuration it produces, see
[Migrating from "a small fire" to the FHIR Module](../../../docs/MIGRATION_A_SMALL_FIRE.md).

```
test/asf_parity_sites/<site>/ ─┬─▶ a small fire   ──▶ build/<site>/asf_fhir/*.json          ─┐
                              │     (one image)                                           │
                              └─▶ FHIR module    ──▶ build/<site>/module_fhir/resources.json ┼─▶ compare.py
                                    (another image)                                        ─┘
```

Everything runs in Docker, so **Docker is the only prerequisite** — no local
clone and no local Python environment.

## Why two images?

a-small-fire pins `fhirclient==4.1.0` while the module's `miabis-on-fhir==1.4.0`
requires `fhirclient>=4.2.1`, so the two tools cannot share one Python
environment. They therefore live in two small images:

| Image | Built from | Context | Contents |
| --- | --- | --- | --- |
| `fhir-module-asf-parity` | `Dockerfile.asf` | this directory | Python 3.11 + a pinned a-small-fire checkout and its deps |
| `fhir-module-parity` | `Dockerfile.module` | repo root | Python 3.11 + the module's `requirements.txt` |

Both are built automatically on first use; the module code itself is
bind-mounted, so local edits take effect without rebuilding (only a change to
`requirements.txt` needs `MODULE_REBUILD=1`).

## Layout

Each site is a self-contained directory under [`test/asf_parity_sites/`](../../../test/asf_parity_sites/)
(kept with the rest of the repository's test data); the harness files live in this directory:

| Path | What it is |
| --- | --- |
| `test/asf_parity_sites/<site>/records.csv` | The checked-in dataset (local columns + local values) |
| `test/asf_parity_sites/<site>/mapping_config.yml` | ASF value/field mapping (CDM field -> local column) |
| `test/asf_parity_sites/<site>/biobank_config.yaml` | Biobank/collection metadata |
| `test/asf_parity_sites/<site>/site.env` | Optional per-site knobs (see below) |
| `build_xlsx.py` | Turns `records.csv` into `medical_data.xlsx` (the ASF input) |
| `run_asf.sh` | Runs a-small-fire in the `Dockerfile.asf` image for one site |
| `run_module.py` | Runs the FHIR module conversion in-process (no Blaze needed) |
| `compare.py` | Field-level comparison + exit code |
| `run_parity.sh` | Orchestrates all of the above over one or more sites |

`run_module.py` and `compare.py` are executed inside the module image; each
site's `records.csv`, `mapping_config.yml` and `biobank_config.yaml` are read
directly from `test/asf_parity_sites/<site>/`. All generated output is written under
`build/<site>/`, which is git-ignored.

### `site.env` (all keys optional)

| Key | Default | Meaning |
| --- | --- | --- |
| `CSV_SEPARATOR` | `;` | Field separator of `records.csv` |
| `RECORDS_FILE_TYPE` | `csv` | `RECORDS_FILE_TYPE` written to `shared_config.json` |
| `CONVERT_ARGS` | *(empty)* | Extra flags for `scripts.asf_migration.convert` |

## Quick start

```shell
cd scripts/asf_migration/parity
bash run_parity.sh            # run every site under test/asf_parity_sites/
bash run_parity.sh synthetic_site synthetic_site_large   # run selected sites
bash run_parity.sh --list     # list available sites
```

For each site the expected tail is:

```
== Specimens: 12/12 identical ==
== Patients: 10/10 identical ==
== Conditions: 10/10 identical ==

PASS: all resources match
PASS: <site>
```

A per-site `PASS`/`DIFF` line is also appended to `build/summary.txt`, and the
command exits non-zero if any site differs.

To exercise only the module legs (skip a-small-fire), run:

```shell
bash run_parity.sh --no-asf
```

## The site corpus

| Site | What it exercises |
| --- | --- |
| `synthetic_site` | Baseline: 12 rows, `;`-separated, single collection |
| `synthetic_site_reordered` | Same data/mapping with the CSV columns physically permuted (both tools are header-driven) |
| `synthetic_site_commas` | Same data, comma-separated (`CSV_SEPARATOR=,`) |
| `synthetic_site_localnames` | Different local column names and value vocabulary (German-ish), adapted `mapping_config.yml` |
| `synthetic_site_large` | 500 samples / 100 patients, baseline layout |

The datasets use each site's *local* column names and values (e.g. material type
`FFPE`, storage temperature `-80`). Genders must remain values the module can
parse directly (single-character `M`/`F`/`O`/`U` or enum names such as
`male`/`female`/`unknown`) because the migration does not generate a gender
value map: the converter warns about any `SEX` value it cannot parse (and fails
under `--strict`). The same applies to a mapped `DIAGNOSIS2`, which the module
cannot read.

## What each step does

1. **Migrate the config** — `python -m scripts.asf_migration.convert` reads the two
   config files in `test/asf_parity_sites/<site>/` and writes `build/<site>/module_config/`
   (parsing map, value maps for both MIABIS and bbmri.de, `shared_config.json`,
   ...), with `--config-root` set to that directory's path inside the container
   so the paths in `shared_config.json` resolve there. `site.env` controls the separator, file type and any extra flags.
2. **Run a-small-fire** — `run_asf.sh` builds the a-small-fire image on first use,
   then converts `records.csv` into an XLSX (so both tools read identical data)
   and runs ASF over it. Output lands in `build/<site>/asf_fhir/`.
3. **Run the module** — `run_module.py` points the module's `ConfigLoader` at
   the migrated `shared_config.json`, reads the same rows with the module's own
   CSV repositories, and serialises the bbmri.de `Patient`/`Condition`/`Specimen`
   models to `build/<site>/module_fhir/resources.json`. Like the real upload,
   a Specimen's custodian comes from the collection the generated
   `type_to_collection_map.json` assigns it to: samples assigned to the
   collection get the collection's `COLLECTION_ID` (`--custodian-id`, which
   stands in for the FHIR id of its Organization), and samples the map does
   not cover get no custodian, so a gap in the map shows up as a custodian
   difference. As in the real sync, each (patient, ICD-10 code) yields one
   Condition. No Blaze server is involved.
4. **Compare** — `compare.py` projects both sides onto a small comparable shape
   and reports differences.

## Running the pieces by hand

```shell
cd scripts/asf_migration/parity

# build the module image once (context is the repository root)
docker build -f Dockerfile.module -t fhir-module-parity ../../..

# run any module-side step inside it (host paths are under /module)
docker run --rm -v "$(cd ../../.. && pwd)":/module -w /module --user "$(id -u):$(id -g)" \
    fhir-module-parity python /module/scripts/asf_migration/parity/run_module.py \
    --module-config /module/scripts/asf_migration/parity/build/synthetic_site/module_config/shared_config.json \
    --data-dir /module/test/asf_parity_sites/synthetic_site \
    --custodian-id NND \
    --output /module/scripts/asf_migration/parity/build/synthetic_site/module_fhir/resources.json

# a-small-fire for one site (builds its own image on first use)
SITE=synthetic_site ./run_asf.sh
```

`compare.py --selftest` runs an internal sanity check of the comparator without
any input.

## How the comparison works

For each resource the comparator keeps only the fields both converters are
expected to agree on:

| Resource | Compared fields |
| --- | --- |
| `Specimen` | material type code, storage-temperature code, ICD-10 diagnosis, collection date, subject (donor), custodian |
| `Patient` | gender, birthDate |
| `Condition` | ICD-10 code, onset date, subject |

Before comparing, ICD-10 codes are normalised by removing the period
(`C18.2` -> `C182`) and leading underscores in identifiers are turned into dashes
(ASF changes `PAT_1` to `PAT-1`). Resources are matched by sample id / donor id.
The process exits `0` when everything matches, `1` when a field differs, and `2`
when one of the two outputs is missing.

## Notes and limitations

- **a-small-fire needs Python 3.10/3.11.** Its `pydantic==1.10.13` pin does not
  work on 3.13+ (deferred annotations / PEP 649), which is why the ASF leg runs
  in the `Dockerfile.asf` image.
- **a-small-fire uses its default branch by default.** For a reproducible
  comparison, pin a tag or commit: `ASF_REF=<sha> ./run_asf.sh`. Set
  `ASF_REBUILD=1` after changing `ASF_REPO`/`ASF_REF`, `MODULE_REBUILD=1` after
  changing `requirements.txt`.
- **Organizations are not compared.** ASF builds the biobank/collection
  `Organization` resources from `biobank_config.yaml`; the module builds them
  from its JSON collection/biobank files. The parity harness focuses on the clinical
  resources derived from the record data.
- **`Specimen.status`** is set to `available` by a-small-fire and omitted by the
  module; it is treated as a known cosmetic difference and not compared.
- **Single collection only.** Both converters assign every sample to ASF's one
  collection, so `type_to_collection_map.json` maps every material-type value to
  the same collection id.
- The bbmri.de representation is compared. The migration tool also emits a MIABIS
  value map, but a-small-fire's default output is bbmri.de, so the MIABIS leg is
  not part of this comparison.

## Using your own data

To run a real ASF site (or a user-supplied dataset) without committing it here,
point `SITES_DIR` at a directory of site folders:

```shell
SITES_DIR=/path/to/my-sites bash run_parity.sh --no-asf
```

Each subdirectory must look like a corpus site (`records.csv`,
`mapping_config.yml`, `biobank_config.yaml`, optional `site.env`); paths are
resolved against `SITES_DIR` on the host and mounted read-only at `/sites` in
the containers. Use `--no-asf` when there is no a-small-fire baseline to compare
against — the module legs still run and write `build/<site>/`. Directories named
`test/asf_parity_sites/local-*/` are git-ignored if you prefer to keep ad-hoc data in the repo.

## Adding a site

Copy an existing directory under `test/asf_parity_sites/` (e.g. `synthetic_site`) and adapt
`records.csv` (its header must match the local columns named in
`mapping_config.yml`), `mapping_config.yml` and `biobank_config.yaml`; add a
`site.env` only if the site needs a different separator, file type or extra
convert flags. `bash run_parity.sh <name>` then picks it up; no code changes
are required.
