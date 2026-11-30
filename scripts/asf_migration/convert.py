"""Command line converter: "a small fire" site configuration -> BBMRI-ERIC FHIR Module config.

Usage::

    python -m scripts.asf_migration.convert \
        --mapping-config /path/to/mapping_config.yml \
        --biobank-config /path/to/biobank_config.yaml \
        --output-dir ./out \
        [--collection-id ID] [--targets both|miabis|bbmri] \
        [--config-root DIR] [--strict] [--csv-separator ';']

Exit codes: 0 success, 1 fatal (e.g. missing input file), 2 the conversion found errors.

The tool reads ASF's ``mapping_config.yml`` and ``biobank_config.yaml`` and writes the JSON
configuration files the FHIR Module expects, plus a machine- and human-readable report.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from scripts.asf_migration.asf_config import AsfBiobankConfig, AsfMappingConfig, Crosswalk
from scripts.asf_migration.generators import (
    ConversionReport,
    build_bbmri_material_type_map,
    build_bbmri_storage_temperature_map,
    build_biobank,
    build_collections,
    build_miabis_material_type_map,
    build_miabis_storage_temperature_map,
    build_parsing_map,
    build_shared_config,
    build_type_to_collection_map,
    derive_collection_material_types,
)

DEFAULT_MIABIS_CROSSWALK = Path(__file__).resolve().parent / "miabis_crosswalk.json"
DEFAULT_BBMRI_CROSSWALK = Path(__file__).resolve().parent / "bbmri_crosswalk.json"

GENERATED_FILES = {
    "parsing_map.json": "Input column mapping consumed by the CSV repositories.",
    "miabis_material_type_map.json": "Input material type -> MIABIS-on-FHIR sample material type.",
    "miabis_storage_temp_map.json": "Input storage temperature -> MIABIS StorageTemperature name.",
    "material_type_map.json": "Input material type -> bbmri.de SampleMaterialType code.",
    "storage_temp_map.json": "Input storage temperature -> bbmri.de StorageTemperature name.",
    "type_to_collection_map.json": "Input value -> BBMRI-ERIC sample collection identifier.",
    "default_sample_collection.json": "Sample collection metadata (MIABIS-collection).",
    "default_biobank.json": "Biobank metadata (MIABIS-biobank).",
    "shared_config.json": "Config loader file pointing at the generated maps.",
}


def _write_json(path: Path, content) -> None:
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(content, handle, indent=2, ensure_ascii=False)
        handle.write("\n")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="asf-migration",
        description="Convert a small fire biobank configuration to BBMRI-ERIC FHIR Module config.",
    )
    parser.add_argument("--mapping-config", required=True, help="Path to ASF mapping_config.yml")
    parser.add_argument("--biobank-config", required=True, help="Path to ASF biobank_config.yaml")
    parser.add_argument("--output-dir", required=True, help="Directory to write generated config into")
    parser.add_argument("--crosswalk", default=str(DEFAULT_MIABIS_CROSSWALK),
                        help="Path to the MIABIS value crosswalk JSON (defaults to the bundled file)")
    parser.add_argument("--bbmri-crosswalk", default=str(DEFAULT_BBMRI_CROSSWALK),
                        help="Path to the bbmri.de value crosswalk JSON (defaults to the bundled file)")
    parser.add_argument("--targets", choices=("both", "miabis", "bbmri"), default="both",
                        help="Which representation(s) to generate configuration for (default: both)")
    parser.add_argument("--collection-id", help="Override the single collection identifier")
    parser.add_argument("--records-file-type", default="csv", help="RECORDS_FILE_TYPE for shared_config.json")
    parser.add_argument("--csv-separator", default=";", help="CSV_SEPARATOR for shared_config.json")
    parser.add_argument("--site-name", help="Label used in the report")
    parser.add_argument("--config-root",
                        help="Directory where the module will see the generated files (e.g. inside its "
                             "container); shared_config.json then uses <config-root>/<file>. By default "
                             "it uses plain file names, resolved against the module's util/ directory.")
    parser.add_argument("--strict", action="store_true",
                        help="Also treat unmapped or invalid values as errors, and do not write config "
                             "files when there are errors.")
    parser.add_argument("--quiet", action="store_true", help="Do not print the report to stdout")
    return parser


def run(args: argparse.Namespace) -> int:
    mapping_config = AsfMappingConfig.from_file(args.mapping_config)
    biobank_config = AsfBiobankConfig.from_file(args.biobank_config)
    crosswalk = Crosswalk.from_files(args.crosswalk, args.bbmri_crosswalk)
    generate_miabis = args.targets in ("both", "miabis")
    generate_bbmri = args.targets in ("both", "bbmri")

    report = ConversionReport(site=args.site_name or biobank_config.get("BIOBANK_NAME")
                              or Path(args.biobank_config).stem)

    # "a small fire" has exactly one collection (COLLECTION_DIRECTORY_ID); every sample belongs to it.
    collection_attribute = mapping_config.local_column("MATERIAL_TYPE")
    collection_id = args.collection_id or biobank_config.get("COLLECTION_DIRECTORY_ID")

    parsing_map = build_parsing_map(mapping_config, collection_attribute, report, args.strict)
    type_to_collection_map = build_type_to_collection_map(mapping_config, collection_id, report)
    biobank = build_biobank(biobank_config, report)

    generated = {
        "parsing_map.json": parsing_map,
        "type_to_collection_map.json": type_to_collection_map,
        "default_biobank.json": biobank,
    }
    if generate_miabis:
        miabis_material_type_map = build_miabis_material_type_map(mapping_config, crosswalk, report, args.strict)
        generated["miabis_material_type_map.json"] = miabis_material_type_map
        generated["miabis_storage_temp_map.json"] = build_miabis_storage_temperature_map(
            mapping_config, crosswalk, report, args.strict)
    else:
        # The collection's material_types are MIABIS collection codes whatever the target, so
        # derive them from the MIABIS crosswalk anyway. Its findings are not reported, because
        # no MIABIS map is written.
        miabis_material_type_map = build_miabis_material_type_map(mapping_config, crosswalk, ConversionReport())
    if generate_bbmri:
        generated["material_type_map.json"] = build_bbmri_material_type_map(
            mapping_config, crosswalk, report, args.strict)
        generated["storage_temp_map.json"] = build_bbmri_storage_temperature_map(
            mapping_config, crosswalk, report, args.strict)

    collection_material_types = derive_collection_material_types(miabis_material_type_map)
    collections = build_collections(biobank_config, collection_material_types, report,
                                    identifier=collection_id)
    shared_config = build_shared_config(report, args.records_file_type, args.csv_separator,
                                        args.targets, args.config_root)
    generated["default_sample_collection.json"] = collections
    generated["shared_config.json"] = shared_config

    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    if args.strict and report.has_errors:
        report.warn("Strict mode: not writing configuration files because errors were found.")
    else:
        for name, content in generated.items():
            _write_json(output_dir / name, content)
            report.generated_files[name] = GENERATED_FILES[name]

    _write_json(output_dir / "conversion_report.json", report.to_dict())
    with open(output_dir / "conversion_report.md", "w", encoding="utf-8") as handle:
        handle.write(report.to_markdown())

    if not args.quiet:
        print(report.to_markdown())

    if report.has_errors:
        written = "" if args.strict else " The configuration was written but will not work as is."
        print(f"Completed with {len(report.errors)} error(s); see conversion_report.md.{written}",
              file=sys.stderr)
        return 2
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return run(args)
    except FileNotFoundError as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
