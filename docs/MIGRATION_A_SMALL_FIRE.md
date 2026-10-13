# Migrating from "a small fire" to the FHIR Module

["a small fire" (ASF)](https://github.com/bbdataeng/a-small-fire) converts a biobank's tabular data into
BBMRI.de FHIR. This repository converts tabular data into both BBMRI.de and **MIABIS on FHIR**. The
`tools/asf_migration` command line tool reads an ASF site's `mapping_config.yml` and `biobank_config.yaml`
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
python -m tools.asf_migration.convert \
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
  [`tools/asf_migration/miabis_crosswalk.json`](../tools/asf_migration/miabis_crosswalk.json)).
- `--bbmri-crosswalk` points at an alternative bbmri.de value crosswalk (defaults to
  [`tools/asf_migration/bbmri_crosswalk.json`](../tools/asf_migration/bbmri_crosswalk.json)).
- `--strict` turns unmapped or invalid values into errors and skips writing the config files, so a bad
  mapping cannot silently reach the module. This also covers the cases the module cannot represent
  exactly like ASF: a mapped `DIAGNOSIS2`, an unparseable gender value, and a local value mapped to two
  different CDM values.
- `--csv-separator` / `--records-file-type` are copied into `shared_config.json`.

Exit codes: `0` success, `1` fatal (e.g. missing input file), `2` strict mode with errors.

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

- [**`miabis_crosswalk.json`**](../tools/asf_migration/miabis_crosswalk.json) produces MIABIS on FHIR
  codes. It deliberately uses `TissueFixed` for `Tissue (paraffin preserved)` / `Tissue (stained
  sections/slides)` and `ImmortalizedCellLine` for `Cell lines`, because `miabis-on-fhir==1.4.0` defines
  **no FFPE-specific or generic `Cells` sample material type** (`TissueFFPE` is a collection-level code;
  valid alternatives are `CancerCellLine`, `PrimaryCells`, `BuffyCoat`, ...). Every target is validated
  against the MIABIS code sets in [`miabis_constants.py`](../tools/asf_migration/miabis_constants.py);
  an invalid target is reported and (unless `--strict`) falls back to `Other`.
- [**`bbmri_crosswalk.json`**](../tools/asf_migration/bbmri_crosswalk.json) produces bbmri.de codes.
  These mirror ASF's own `fhir_converter/normalization.py`, so a migrated site emits the same
  `SampleMaterialType` codes ASF did (`dna`, `tissue-ffpe`, `whole-blood`, ...). Targets are validated
  against [`bbmri_constants.py`](../tools/asf_migration/bbmri_constants.py), falling back to `unknown`.

Collection-level `material_types` are derived from the MIABIS sample-level codes actually used.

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
  runtime.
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

## Deploying the result

1. Generate (or copy) a config directory per site, e.g. `./site_configs/IT_1234`.
2. Point the module at it, either with the environment variable
   `PARSING_MAP_PATH=.../parsing_map.json` and friends, or by using the generated `shared_config.json`
   as described in [DEPLOYMENT.md](DEPLOYMENT.md).
3. Export each site's data as CSV (the module reads CSV, XML and JSON; ASF sites already export CSV)
   with the same separator as `--csv-separator`.
4. Enable the representation(s) you generated -- the bbmri.de path is the default, and the MIABIS path
   is enabled with the environment variable `MIABIS_ON_FHIR=true`. Run the module once in validation
   mode before syncing.

## Verifying a migration against a small fire

[`tools/asf_migration/playground/`](../tools/asf_migration/playground/README.md) is a runnable
harness that migrates synthetic ASF sites with this tool, runs both a small fire and this module over
each site's checked-in data, and compares the resulting `Patient`, `Condition` and `Specimen` resources
field by field. It is the quickest way to confirm that a converted config yields the same FHIR as the
original ASF deployment. A small corpus under `playground/sites/` covers different column layouts,
value mappings, separators and dataset sizes.

```shell
cd tools/asf_migration/playground
bash run_playground.sh                       # all sites
bash run_playground.sh synthetic_site_large  # one site
```

The whole harness runs in Docker (two small images: one for a small fire, whose pydantic v1 pin needs
Python 3.10/3.11, and one for the module, whose `fhirclient` requirement conflicts with ASF's), so Docker
is the only prerequisite; `--no-asf` exercises only the module legs.

## Tests

`test/unit/tools/test_generators.py` and `test/unit/tools/test_convert.py` cover the mapping logic for
both representations, an end-to-end run against the fixtures in `test/asf_config_data/`, `--targets`
selection, and a matrix of realistic site shapes (minimal config, scalar and list value maps, absent
markers, unmapped values). Validity tests feed the generated output into `miabis_model` and into the
module's bbmri.de `Sample`/`StorageTemperature` models to confirm the produced codes are accepted.

```shell
python -m pytest test/unit/tools
```
