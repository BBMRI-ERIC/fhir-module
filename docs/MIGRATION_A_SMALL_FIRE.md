# Migrating from "a small fire" to the FHIR Module

["a small fire" (ASF)](https://github.com/bbdataeng/a-small-fire) converts a biobank's tabular data into
BBMRI.de FHIR. This repository converts tabular data into both BBMRI.de and **MIABIS on FHIR**. The
`scripts/asf_migration` command line tool reads an ASF site's `mapping_config.yml` and `biobank_config.yaml`
and writes the JSON configuration this module expects, so an existing ASF deployment can be pointed at the
FHIR Module with minimal manual work.

## What the tool produces

Given the two ASF config files, the tool writes into `--output-dir`:

| File | Purpose |
| --- | --- |
| `parsing_map.json` | `PARSING_MAP_PATH` -- maps input columns to module fields (shared by both representations) |
| `miabis_material_type_map.json` | `MIABIS_MATERIAL_TYPE_MAP_PATH` -- input value -> MIABIS sample material type |
| `miabis_storage_temp_map.json` | `MIABIS_STORAGE_TEMP_MAP_PATH` -- input value -> MIABIS `StorageTemperature` name |
| `material_type_map.json` | `MATERIAL_TYPE_MAP_PATH` -- input value -> bbmri.de `SampleMaterialType` code |
| `storage_temp_map.json` | `STORAGE_TEMP_MAP_PATH` -- input value -> bbmri.de `StorageTemperature` name |
| `type_to_collection_map.json` | `TYPE_TO_COLLECTION_MAP_PATH` -- input value -> the ASF collection (replaces the module's `util/default_type_to_collection_map.json`) |
| `default_sample_collection.json` | `SAMPLE_COLLECTIONS_PATH` -- collection metadata (shared) |
| `default_biobank.json` | `BIOBANK_PATH` -- biobank metadata (shared) |
| `shared_config.json` | ready-to-use loader config with absolute paths to the files above |
| `conversion_report.{json,md}` | errors, warnings, placeholders and the field mapping |

By default the tool generates configuration for **both** representations. Use `--targets miabis` or
`--targets bbmri` to produce only one; the parsing, collection and biobank files are shared either way.
The bbmri.de value maps reproduce exactly what ASF itself emitted (see
[Value crosswalk](#value-crosswalk)).

## Usage

```shell
python -m scripts.asf_migration.convert \
    --mapping-config /path/to/mapping_config.yml \
    --biobank-config /path/to/biobank_config.yaml \
    --output-dir ./site_configs/IT_1234
```

**a small fire has a single collection.** Its `biobank_config.yaml` names one `COLLECTION_DIRECTORY_ID`
and ASF assigns every sample to it. The tool mirrors that exactly: `type_to_collection_map.json` maps
every input material-type value to that one collection id, and `default_sample_collection.json` holds
that one collection. (The module is able to assign each sample its own collection, but ASF has no way to
express that, so the migration does not use the capability.)

The module already consumes a file of exactly this shape for the same purpose
(`TYPE_TO_COLLECTION_MAP_PATH`, default
[`util/default_type_to_collection_map.json`](../util/default_type_to_collection_map.json)): a flat
`{"input value": "collection identifier"}` object. The generated `type_to_collection_map.json` replaces
that default, and `shared_config.json` points `TYPE_TO_COLLECTION_MAP_PATH` at it.

Other options:

- `--targets both|miabis|bbmri` selects which representation(s) to generate (default `both`).
- `--collection-id` overrides the single collection identifier.
- `--crosswalk` points at an alternative MIABIS value crosswalk (defaults to
  [`scripts/asf_migration/miabis_crosswalk.json`](../scripts/asf_migration/miabis_crosswalk.json)).
- `--bbmri-crosswalk` points at an alternative bbmri.de value crosswalk (defaults to
  [`scripts/asf_migration/bbmri_crosswalk.json`](../scripts/asf_migration/bbmri_crosswalk.json)).
- `--config-root` sets the directory in which the module will see the generated files (for example a
  directory inside its container). `shared_config.json` then points at `<config-root>/<file>`. Without
  it, `shared_config.json` contains plain file names, which the module resolves against its `util/`
  directory (`/opt/fhir-module/util` in the image); see [Deploying the result](#deploying-the-result).
- `--strict` also turns unmapped or invalid values into errors, and skips writing the config files when
  there are errors, so a bad mapping cannot silently reach the module. This also covers the cases the
  module cannot represent exactly like ASF: a mapped `DIAGNOSIS2`, an unparseable gender value, and a
  local value mapped to two different CDM values.
- `--csv-separator` / `--records-file-type` are copied into `shared_config.json`.

Exit codes: `0` success, `1` fatal (e.g. missing input file), `2` the conversion found errors (for
example a missing `PATIENT_ID`, `SAMPLE_ID`, `MATERIAL_TYPE` or collection id). Without `--strict` the
files are still written in that case, but the configuration will not work as is; read
`conversion_report.md` before deploying it.

## Field mapping

ASF's `field_mappings` are translated directly:

| ASF CDM field | Module field |
| --- | --- |
| `SAMPLE_ID` | `sample_map.sample_details.id` |
| `PATIENT_ID` | `donor_map.id`, `sample_map.donor_id`, `condition_map.patient_id` |
| `SEX` | `donor_map.gender` |
| `BIRTH_DATE` | `donor_map.birthDate` |
| `DIAGNOSIS` | `sample_details.diagnosis`, `condition_map.icd-10_code` |
| `DIAGNOSIS_DATE` | `sample_details.diagnosis_date`, `condition_map.diagnosis_date` (falls back to the `SAMPLING_DATE` column when absent, matching ASF) |
| `SAMPLING_DATE` | `sample_details.collection_date` |
| `MATERIAL_TYPE` | `sample_details.material_type` and `sample_details.collection` (single mode) |
| `STORAGE_TEMPERATURE` | `sample_details.storage_temperature` |
| `DIAGNOSIS2` | not migrated: the module extracts multiple ICD-10 codes from one column only, so a mapped `DIAGNOSIS2` is reported (warning, or an error under `--strict`) |
| `DIAGNOSIS_DONOR_AGE` | ignored (no age-at-diagnosis slot in MIABIS on FHIR 1.4.0) |

Fields configured as `/` or empty in ASF are treated as absent.

## Value crosswalk

ASF's `value_mappings` are inverted (ASF maps *CDM value -> local value*, the module maps
*local value -> standardised code*) and translated through two crosswalks:

- [**`miabis_crosswalk.json`**](../scripts/asf_migration/miabis_crosswalk.json) produces MIABIS on FHIR
  codes. It deliberately uses `TissueFixed` for `Tissue (paraffin preserved)` / `Tissue (stained
  sections/slides)` and `ImmortalizedCellLine` for `Cell lines`, because `miabis-on-fhir==1.4.0` defines
  **no FFPE-specific or generic `Cells` sample material type** (`TissueFFPE` is a collection-level code;
  valid alternatives are `CancerCellLine`, `PrimaryCells`, ...). `Buffy Coat` uses `BuffyCoat`, not
  `PBMC`, because focus's MIABIS flavour maps the Lens code `buffy-coat` to `BuffyCoat`, so both
  representations of a site land in the same Lens category. Every target is validated
  against the MIABIS code sets in [`miabis_constants.py`](../scripts/asf_migration/miabis_constants.py);
  an invalid target is reported and (unless `--strict`) falls back to `Other`.
- [**`bbmri_crosswalk.json`**](../scripts/asf_migration/bbmri_crosswalk.json) produces bbmri.de codes.
  These mirror ASF's own `fhir_converter/normalization.py`, so a migrated site emits the same
  `SampleMaterialType` codes ASF did (`dna`, `tissue-ffpe`, `whole-blood`, ...). Targets are validated
  against [`bbmri_constants.py`](../scripts/asf_migration/bbmri_constants.py), falling back to `unknown`.

Collection-level `material_types` are derived from the MIABIS sample-level codes actually used, also
when only the bbmri.de representation is generated (`--targets bbmri`).

If one local value is listed under two different CDM values, ASF keeps the first one; the inverted map
keeps the first too and reports the collision (a warning, or an error under `--strict`).

## Limitations and manual steps

- **Metadata placeholders.** The generated collection/biobank files only contain what ASF carries.
  Capability lists, `url`, `dataset_type`, `sample_source`, `sample_collection_setting`,
  `collection_design` and `use_and_access_conditions` are emitted empty and must be filled in. The
  report lists every placeholder.
- **Both representations share the parsing map.** The biobank, collection and `type_to_collection`
  files serve both targets; only the material-type and storage-temperature value maps differ per
  representation.
- **Values not seen in the config.** `type_to_collection_map.json` and the value maps are built from
  `value_mappings`; if a CSV contains values that are not listed there they will be unmapped at
  runtime. For material types this has a further consequence: the module assigns a sample to the
  collection by its material-type value, so **a sample whose material type is not listed in
  `value_mappings.MATERIAL_TYPE` is uploaded without a custodian and without a collection**, whereas
  ASF puts every sample into its collection. List every material-type value that occurs in the data;
  the report names the values that are covered. A site with no `MATERIAL_TYPE` column or no
  `MATERIAL_TYPE` value mappings is reported as an error.
- **"Other" material types are not searchable by sample type.** The MIABIS crosswalk maps ASF's
  `Other` to the MIABIS-on-FHIR code `Other`, which is
  the closest valid code. focus's MIABIS flavour maps `Other` to `Unknown` in the sample-type
  stratifier, and no Lens filter selects `Unknown`. A migrated site's "Other" samples therefore move
  from `liquid-other` (a-small-fire, bbmri.de) to `Unknown`: no sample-type filter finds them, but
  they still count in unfiltered totals.
- **Gender.** The module parses donor gender directly from the input column (single-character
  `M`/`F`/`O`/`U`, or enum names such as `male`/`female`/`other`/`unknown`) and, unlike ASF, has no
  gender value map. If a site's `value_mappings.SEX` contains values the module cannot parse (for
  example localised terms such as `weiblich`), those donors become `UNKNOWN`; the migration reports
  this as a warning, or as an error under `--strict`.
- **`use_and_Acess_conditions` typo.** The collection JSON repository reads the key
  `use_and_Acess_conditions` (capital A), while the shipped default and this tool use the canonical
  `use_and_access_conditions`. The value is therefore ignored by the current repository.
- **A single collection only.** ASF has one collection (`COLLECTION_DIRECTORY_ID`), so every sample is
  assigned to it. The module's per-row collection support is not exercised; if you need it, edit
  `type_to_collection_map.json` (and `default_sample_collection.json`) by hand after migrating.
  `type_to_collection_map.json` (and `default_sample_collection.json`) by hand after migrating.
- **`Other`, `Any`, `Not available` and `Pathogen` have no searchable MIABIS sample type.** All four map
  to the MIABIS sample type `Other`, which is the honest target; mapping them to a specific code such as
  `LiquidBiopsy` would write wrong data. focus's MIABIS flavour has no Lens category for `Other`: its
  sample-type stratifier reports these samples as `Unknown` and no sample-type filter selects them,
  although they still count in unfiltered totals. For `Other` this is a visible change, because the
  bbmri.de representation (like ASF) puts those samples under `liquid-other`. Closing the gap needs a
  Lens sample-type category for "other".

## Deploying the result

1. Generate (or copy) a config directory per site, e.g. `./site_configs/IT_1234`.
2. Make the files visible to the module, and make sure the paths in `shared_config.json` are valid
   where the module runs, not where the converter ran:
   - by default `shared_config.json` uses plain file names, which the module resolves against its
     `util/` directory, so mount the generated files into `/opt/fhir-module/util/` next to
     `shared_config.json` (see [DEPLOYMENT.md](DEPLOYMENT.md));
   - or mount the directory somewhere else, e.g. `/opt/site-config`, and generate with
     `--config-root /opt/site-config`.
3. Export each site's data as CSV (the module reads CSV, XML and JSON; ASF sites already export CSV)
   with the same separator as `--csv-separator`.
4. Enable the representation(s) you generated -- the bbmri.de path is the default, and the MIABIS path
   is enabled with the environment variable `MIABIS_ON_FHIR=true`. Run the module once in validation
   mode before syncing.

## Verifying a migration against a small fire

[`scripts/asf_migration/parity/`](../scripts/asf_migration/parity/README.md) is a runnable
harness that migrates the synthetic ASF sites in [`test/asf_parity_sites/`](../test/asf_parity_sites/) with this tool, runs both a small fire and this module over
each site's checked-in data, and compares the resulting `Patient`, `Condition` and `Specimen` resources
field by field. It is the quickest way to confirm that a converted config yields the same FHIR as the
original ASF deployment. See the README for how to run it, the `--no-asf` module-only mode, and the
comparison's boundaries.

## Tests

`test/unit/scripts/test_generators.py` and `test/unit/scripts/test_convert.py` cover the mapping logic for
both representations, an end-to-end run against the fixtures in `test/asf_config_data/`, `--targets`
selection, and a matrix of realistic site shapes (minimal config, scalar and list value maps, absent
markers, unmapped values). Validity tests feed the generated output into `miabis_model` and into the
module's bbmri.de `Sample`/`StorageTemperature` models to confirm the produced codes are accepted.

```shell
python -m pytest test/unit/scripts
```
