"""Build BBMRI-ERIC FHIR Module configuration from ASF site configuration.

Each ``build_*`` function returns a plain Python object that can be serialised to the JSON
files the module expects. A shared :class:`ConversionReport` collects warnings, errors and
placeholder fields so the caller can present a single migration summary.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from scripts.asf_migration import bbmri_constants, miabis_constants
from scripts.asf_migration.asf_config import AsfBiobankConfig, AsfMappingConfig, Crosswalk

PLACEHOLDER_STRING = ""


@dataclass
class ConversionReport:
    """Accumulates everything worth telling the operator about a conversion."""

    site: str = ""
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    placeholders: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    generated_files: dict[str, str] = field(default_factory=dict)
    field_mapping: dict[str, Any] = field(default_factory=dict)

    def error(self, message: str) -> None:
        self.errors.append(message)

    def warn(self, message: str) -> None:
        self.warnings.append(message)

    def problem(self, message: str, strict: bool = False) -> None:
        """Record a recoverable problem as an error under ``strict``, otherwise a warning."""
        (self.error if strict else self.warn)(message)

    def note(self, message: str) -> None:
        self.notes.append(message)

    def placeholder(self, message: str) -> None:
        self.placeholders.append(message)

    @property
    def has_errors(self) -> bool:
        return bool(self.errors)

    def to_dict(self) -> dict:
        return {
            "site": self.site,
            "generated_files": self.generated_files,
            "errors": self.errors,
            "warnings": self.warnings,
            "placeholders": self.placeholders,
            "notes": self.notes,
            "field_mapping": self.field_mapping,
        }

    def to_markdown(self) -> str:
        lines = [f"# a small fire -> FHIR Module migration report: `{self.site}`", ""]
        lines.append("## Generated files")
        if self.generated_files:
            for name, description in self.generated_files.items():
                lines.append(f"- `{name}`: {description}")
        else:
            lines.append("- _none_")

        for title, items in (("Errors", self.errors), ("Warnings", self.warnings),
                             ("Placeholders to fill in", self.placeholders),
                             ("Notes", self.notes)):
            lines += ["", f"## {title}"]
            lines += [f"- {item}" for item in items] or ["- _none_"]

        if self.field_mapping:
            lines += ["", "## Field mapping (ASF CDM field -> input column)"]
            for cdm_field, column in self.field_mapping.items():
                lines.append(f"- `{cdm_field}` -> `{column}`")
        return "\n".join(lines) + "\n"


def _without_empty(mapping: dict) -> dict:
    return {key: value for key, value in mapping.items() if value is not None}


_GENDER_ABBREVIATIONS = {"M", "F", "O", "U"}
_GENDER_ENUM_NAMES = {"MALE", "FEMALE", "OTHER", "UNKNOWN"}


def _module_can_parse_gender(value) -> bool:
    """Whether the module can parse ``value`` directly.

    The module reads donor gender from the raw input column (single-character abbreviation or a
    MIABIS/Module enum name); unlike a small fire it has no gender value map.
    """
    text = str(value).strip()
    if len(text) == 1:
        return text.upper() in _GENDER_ABBREVIATIONS
    return text.upper() in _GENDER_ENUM_NAMES


def build_parsing_map(mapping: AsfMappingConfig, collection_attribute: str | None,
                      report: ConversionReport, strict: bool = False) -> dict:
    """Translate ASF ``field_mappings`` into the module's parsing map."""
    if not mapping.local_column("PATIENT_ID"):
        report.error("Required ASF field 'PATIENT_ID' is not mapped in field_mappings.")
    if not mapping.local_column("SAMPLE_ID"):
        report.error("Required ASF field 'SAMPLE_ID' is not mapped in field_mappings.")

    # a small fire falls back to the sampling date when DIAGNOSIS_DATE is absent; reproduce that.
    sampling_column = mapping.local_column("SAMPLING_DATE")
    diagnosis_date_column = mapping.local_column("DIAGNOSIS_DATE")
    diagnosis_date_defaulted = diagnosis_date_column is None and sampling_column is not None
    if diagnosis_date_defaulted:
        diagnosis_date_column = sampling_column
        report.note(
            "ASF defaults a missing DIAGNOSIS_DATE to SAMPLING_DATE; 'diagnosis_date' is mapped to "
            f"'{sampling_column}' to reproduce that."
        )

    for cdm_field in ("PATIENT_ID", "SEX", "BIRTH_DATE", "SAMPLE_ID", "MATERIAL_TYPE",
                      "DIAGNOSIS", "DIAGNOSIS_DATE", "SAMPLING_DATE", "STORAGE_TEMPERATURE"):
        if mapping.local_column(cdm_field) is None and not (
                cdm_field == "DIAGNOSIS_DATE" and diagnosis_date_column is not None):
            report.warn(f"ASF field '{cdm_field}' has no input column; the value will be absent.")

    if mapping.local_column("DIAGNOSIS2"):
        report.problem(
            "ASF 'DIAGNOSIS2' cannot be migrated: the module extracts multiple ICD-10 codes from "
            "the single 'diagnosis' column but does not read a second diagnosis column. Merge the "
            "codes into the 'diagnosis' column or pre-process the data.",
            strict,
        )

    unparseable_gender = [value for value in mapping.local_values_for("SEX")
                          if not _module_can_parse_gender(value)]
    if unparseable_gender:
        report.problem(
            "ASF value_mappings translate the SEX column, but the module parses gender directly "
            "and has no gender value map; these input values would become UNKNOWN: "
            + ", ".join(repr(value) for value in unparseable_gender)
            + ". Use M/F/O/U or the enum names male/female/other/unknown.",
            strict,
        )

    if mapping.local_column("DIAGNOSIS_DONOR_AGE"):
        report.note(
            "ASF 'DIAGNOSIS_DONOR_AGE' is ignored: MIABIS-on-FHIR 1.4.0 has no age-at-diagnosis slot."
        )

    report.field_mapping = dict(mapping.field_mappings)

    sample_details = {
        "id": mapping.local_column("SAMPLE_ID"),
        "material_type": mapping.local_column("MATERIAL_TYPE"),
        "diagnosis": mapping.local_column("DIAGNOSIS"),
        "storage_temperature": mapping.local_column("STORAGE_TEMPERATURE"),
        "collection_date": mapping.local_column("SAMPLING_DATE"),
        "diagnosis_date": diagnosis_date_column,
        "collection": collection_attribute,
    }
    donor_map = {
        "id": mapping.local_column("PATIENT_ID"),
        "gender": mapping.local_column("SEX"),
        "birthDate": mapping.local_column("BIRTH_DATE"),
    }
    condition_map = {
        "icd-10_code": mapping.local_column("DIAGNOSIS"),
        "patient_id": mapping.local_column("PATIENT_ID"),
        "diagnosis_date": diagnosis_date_column,
    }

    return {
        "donor_map": _without_empty(donor_map),
        "sample_map": {
            "sample_details": _without_empty(sample_details),
            "donor_id": mapping.local_column("PATIENT_ID"),
        },
        "condition_map": _without_empty(condition_map),
    }


def _resolve_crosswalk_target(crosswalk: dict, cdm_value: str, valid_codes: list[str], fallback: str,
                              kind: str, report: ConversionReport, strict: bool) -> str:
    target = crosswalk.get(cdm_value)
    if target is None:
        report.problem(f"No crosswalk entry for {kind} '{cdm_value}'; using '{fallback}'.", strict)
        return fallback
    if target not in valid_codes:
        report.problem(
            f"Crosswalk {kind} '{cdm_value}' -> '{target}' is not a valid {kind} code; using "
            f"'{fallback}'. Valid codes: {', '.join(sorted(valid_codes))}",
            strict,
        )
        return fallback
    return target


def _invert_value_map(mapping: AsfMappingConfig, cdm_field: str, resolve_target, kind: str,
                      empty_message: str, report: ConversionReport, strict: bool = False) -> dict:
    """Invert one ASF CDM value mapping into a ``local value -> target code`` map.

    ``resolve_target`` translates a CDM value (e.g. ``DNA``) to its target code. When several CDM
    values expand to the same local value, the first mapping wins, matching a small fire.
    """
    result: dict[str, str] = {}
    for cdm_value, local_values in mapping.values_for(cdm_field).items():
        target = resolve_target(cdm_value)
        for local_value in local_values:
            if local_value not in result:
                result[local_value] = target
            elif result[local_value] != target:
                report.problem(
                    f"Input {kind} '{local_value}' was mapped to both '{result[local_value]}' "
                    f"and '{target}'; keeping the first "
                    f"('{result[local_value]}') to match a small fire.",
                    strict,
                )
    if not result:
        report.warn(empty_message)
    return result


def build_miabis_material_type_map(mapping: AsfMappingConfig, crosswalk: Crosswalk,
                                   report: ConversionReport, strict: bool = False) -> dict:
    """Invert ASF material-type value mappings and translate to MIABIS-on-FHIR codes."""
    return _invert_value_map(
        mapping, "MATERIAL_TYPE",
        lambda cdm_value: _resolve_crosswalk_target(
            crosswalk.miabis_material_type, cdm_value, miabis_constants.DETAILED_MATERIAL_TYPE_CODES,
            miabis_constants.FALLBACK_MATERIAL_TYPE, "MIABIS sample material type", report, strict),
        "material type",
        "No material type value mappings were found; the MIABIS material type map is empty.",
        report, strict)


def build_bbmri_material_type_map(mapping: AsfMappingConfig, crosswalk: Crosswalk,
                                  report: ConversionReport, strict: bool = False) -> dict:
    """Invert ASF material-type value mappings and translate to bbmri.de codes."""
    return _invert_value_map(
        mapping, "MATERIAL_TYPE",
        lambda cdm_value: _resolve_crosswalk_target(
            crosswalk.bbmri_material_type, cdm_value, bbmri_constants.BBMRI_MATERIAL_TYPE_CODES,
            bbmri_constants.FALLBACK_MATERIAL_TYPE, "bbmri.de material type", report, strict),
        "material type",
        "No material type value mappings were found; the bbmri.de material type map is empty.",
        report, strict)


def build_miabis_storage_temperature_map(mapping: AsfMappingConfig, crosswalk: Crosswalk,
                                         report: ConversionReport, strict: bool = False) -> dict:
    """Invert ASF storage-temperature value mappings and translate to StorageTemperature names."""
    return _invert_value_map(
        mapping, "STORAGE_TEMPERATURE",
        lambda cdm_value: _resolve_crosswalk_target(
            crosswalk.miabis_storage_temperature, cdm_value, miabis_constants.STORAGE_TEMPERATURE_CODES,
            miabis_constants.FALLBACK_STORAGE_TEMPERATURE, "MIABIS storage temperature", report, strict),
        "storage temperature",
        "No storage temperature value mappings were found; the storage temperature map is empty.",
        report, strict)


def build_bbmri_storage_temperature_map(mapping: AsfMappingConfig, crosswalk: Crosswalk,
                                        report: ConversionReport, strict: bool = False) -> dict:
    """Invert ASF storage-temperature value mappings and translate to bbmri.de StorageTemperature names."""
    return _invert_value_map(
        mapping, "STORAGE_TEMPERATURE",
        lambda cdm_value: _resolve_crosswalk_target(
            crosswalk.bbmri_storage_temperature, cdm_value,
            bbmri_constants.BBMRI_STORAGE_TEMPERATURE_CODES, bbmri_constants.FALLBACK_STORAGE_TEMPERATURE,
            "bbmri.de storage temperature", report, strict),
        "storage temperature",
        "No storage temperature value mappings were found; the bbmri.de storage map is empty.",
        report, strict)


def build_type_to_collection_map(mapping: AsfMappingConfig, collection_id: str | None,
                                 report: ConversionReport) -> dict:
    """Build the map the module uses to attach samples to ASF's single collection.

    ``a small fire`` assigns every sample to the one collection named by
    ``COLLECTION_DIRECTORY_ID``, so every input material-type value maps to that same id.

    The module looks each sample's collection up by its material-type value, so a value that is
    not a key of this map leaves the sample without a collection (no custodian, no MIABIS
    collection). ASF never does that, so a map that cannot cover the data is an error.
    """
    if not collection_id:
        report.error("A collection identifier is required "
                     "(ASF COLLECTION_DIRECTORY_ID or --collection-id).")
    local_values = mapping.local_values_for("MATERIAL_TYPE")
    if mapping.local_column("MATERIAL_TYPE") is None:
        report.error(
            "ASF field 'MATERIAL_TYPE' has no input column. The module assigns samples to the "
            "collection by their material-type value, so no sample would be assigned to a "
            "collection (no custodian, no MIABIS collection). Map MATERIAL_TYPE in field_mappings.")
    elif not local_values:
        report.error(
            "value_mappings.MATERIAL_TYPE is empty. The module assigns samples to the collection "
            "by their material-type value, so no sample would be assigned to a collection (no "
            "custodian, no MIABIS collection). List every material-type value used in the data.")
    else:
        report.note(
            "Only the material-type values listed in value_mappings.MATERIAL_TYPE are assigned to "
            f"the collection ({', '.join(repr(value) for value in local_values)}). A sample with any "
            "other value is uploaded without a collection, unlike ASF, so list every value that "
            "occurs in the data.")
    return {value: collection_id for value in local_values}


def derive_collection_material_types(material_type_map: dict) -> list[str]:
    """Map the sample-level material types actually used up to collection-level codes."""
    collection_types: list[str] = []
    for detailed in material_type_map.values():
        collection_type = miabis_constants.DETAILED_MATERIAL_TYPE_TO_COLLECTION_MATERIAL_TYPE_MAP.get(
            detailed, "Other")
        if collection_type not in collection_types:
            collection_types.append(collection_type)
    return collection_types or ["Other"]


def _required_string(config: AsfBiobankConfig, key: str, report: ConversionReport, label: str) -> str:
    value = config.get(key)
    if value is None:
        report.placeholder(f"Missing required field '{label}' ({key}); emitted as an empty string.")
        return PLACEHOLDER_STRING
    return value


def build_biobank(config: AsfBiobankConfig, report: ConversionReport) -> dict:
    """Build ``default_biobank.json`` content."""
    report.placeholder(
        "Biobank capability fields (infrastructural/organisational/bioprocessing/quality management) "
        "are emitted empty and must be filled in from the BBMRI-ERIC directory."
    )
    return {
        "identifier": _required_string(config, "BIOBANK_DIRECTORY_ID", report, "biobank identifier"),
        "name": _required_string(config, "BIOBANK_NAME", report, "biobank name"),
        "alias": config.first("BIOBANK_ALIAS"),
        "country": _required_string(config, "BIOBANK_COUNTRY", report, "biobank country"),
        "contact_name": config.get_contact_field("GIVEN_NAME") or PLACEHOLDER_STRING,
        "contact_surname": config.get_contact_field("FAMILY_NAME") or PLACEHOLDER_STRING,
        "contact_email": config.get_contact_field("EMAIL") or PLACEHOLDER_STRING,
        "infrastructural_capabilities": [],
        "organisational_capabilities": [],
        "bioprocessing_and_analysis_capabilities": [],
        "quality_management_standards": [],
        "juristic_person": config.get("BIOBANK_JURIDICALPERSON") or PLACEHOLDER_STRING,
        "description": config.get("BIOBANK_DESCRIPTION") or PLACEHOLDER_STRING,
    }


def build_collection(config: AsfBiobankConfig, material_types: list[str], report: ConversionReport,
                     identifier: str | None = None) -> dict:
    """Build a single entry of ``default_sample_collection.json``."""
    name = _required_string(config, "COLLECTION_NAME", report, "collection name")

    return {
        "identifier": identifier or _required_string(
            config, "COLLECTION_DIRECTORY_ID", report, "collection identifier"),
        "managing_biobank_id": config.get("BIOBANK_DIRECTORY_ID") or PLACEHOLDER_STRING,
        "name": name,
        "contact_name": config.get_contact_field("GIVEN_NAME") or PLACEHOLDER_STRING,
        "contact_surname": config.get_contact_field("FAMILY_NAME") or PLACEHOLDER_STRING,
        "contact_email": config.get_contact_field("EMAIL") or PLACEHOLDER_STRING,
        "country": config.get("BIOBANK_COUNTRY") or PLACEHOLDER_STRING,
        "alias": config.get("COLLECTION_ALIAS"),
        "url": None,
        "description": config.get("COLLECTION_DESCRIPTION") or PLACEHOLDER_STRING,
        "dataset_type": None,
        "sample_source": None,
        "sample_collection_setting": None,
        "collection_design": None,
        "use_and_access_conditions": None,
        "publications": None,
        "material_types": material_types,
    }


def build_collections(config: AsfBiobankConfig, material_types: list[str], report: ConversionReport,
                      identifier: str | None = None) -> list[dict]:
    """Build the full ``default_sample_collection.json`` list: ASF's single collection.

    ``identifier`` must be the same resolved collection id used for ``type_to_collection_map.json``
    (i.e. honouring ``--collection-id``); when omitted the ASF ``COLLECTION_DIRECTORY_ID`` is used.
    """
    primary_id = identifier or config.get("COLLECTION_DIRECTORY_ID")
    return [build_collection(config, material_types, report, identifier=primary_id)]


def build_shared_config(report: ConversionReport, records_file_type: str = "csv",
                        csv_separator: str = ";", targets: str = "both",
                        config_root: str | None = None) -> dict:
    """Build ``shared_config.json`` pointing at the generated files.

    Without ``config_root`` the paths are plain file names, which the module's ``ConfigLoader``
    resolves against its own ``util/`` directory (where ``shared_config.json`` is mounted). With
    ``config_root`` they are ``<config_root>/<file>``: the directory the files will have where the
    module runs (e.g. inside its container), not where the converter ran.

    ``targets`` is one of ``both``, ``miabis`` or ``bbmri`` and controls which value-map paths are
    written. The parsing/collection/biobank paths are shared by both representations.
    """
    if config_root:
        # Joined with "/" on purpose: the root is a path on the module's (Linux) host or container,
        # which may differ from the machine running the converter.
        root = config_root.rstrip("/\\")
        report.note(f"shared_config.json points at the generated files under '{root}/'.")
    else:
        root = None
        report.note(
            "shared_config.json uses plain file names, which the module resolves against its util/ "
            "directory (/opt/fhir-module/util in the image). Mount the generated files there next "
            "to shared_config.json, or rerun with --config-root <directory where the module sees them>.")

    def generated(name: str) -> str:
        return f"{root}/{name}" if root else name

    shared_config = {
        "RECORDS_FILE_TYPE": records_file_type,
        "CSV_SEPARATOR": csv_separator,
        "PARSING_MAP_PATH": generated("parsing_map.json"),
        "TYPE_TO_COLLECTION_MAP_PATH": generated("type_to_collection_map.json"),
        "SAMPLE_COLLECTIONS_PATH": generated("default_sample_collection.json"),
        "BIOBANK_PATH": generated("default_biobank.json"),
    }
    if targets in ("both", "miabis"):
        report.note("MIABIS-on-FHIR output is enabled at runtime with the environment variable MIABIS_ON_FHIR=true.")
        shared_config["MIABIS_MATERIAL_TYPE_MAP_PATH"] = generated("miabis_material_type_map.json")
        shared_config["MIABIS_STORAGE_TEMP_MAP_PATH"] = generated("miabis_storage_temp_map.json")
    if targets in ("both", "bbmri"):
        shared_config["MATERIAL_TYPE_MAP_PATH"] = generated("material_type_map.json")
        shared_config["STORAGE_TEMP_MAP_PATH"] = generated("storage_temp_map.json")
    return shared_config
