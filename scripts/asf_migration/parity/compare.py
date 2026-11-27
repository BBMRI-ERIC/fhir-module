#!/usr/bin/env python3
"""Field-level comparison of the FHIR produced by a-small-fire and the module.

Both sides are reduced to a small, comparable projection per resource:

* Specimen -> material type, storage temperature, diagnosis, collection date,
  subject (donor) and custodian,
* Patient  -> gender and birthDate,
* Condition -> ICD-10 code, onset date and subject.

Codes are normalised before comparison (ICD-10 periods are dropped, leading
underscores in identifiers are turned into dashes) so purely cosmetic
differences do not show up as mismatches. The script prints a per-resource
report and exits non-zero when anything differs.
"""
import argparse
import json
import sys
from pathlib import Path

SAMPLE_DIAG_EXT = "https://fhir.bbmri.de/StructureDefinition/SampleDiagnosis"
STORAGE_EXT = "https://fhir.bbmri.de/StructureDefinition/StorageTemperature"
CUSTODIAN_EXT = "https://fhir.bbmri.de/StructureDefinition/Custodian"


def normalize_identifier(value: str):
    return (value or "").replace("_", "-")


def normalize_icd(value: str):
    return (value or "").replace(".", "").upper()


def load_resources(paths):
    resources = []
    for path in paths:
        path = Path(path)
        if not path.is_file():
            continue
        data = json.loads(path.read_text(encoding="utf-8"))
        for entry in data.get("entry", []):
            resource = entry.get("resource", entry) if isinstance(entry, dict) else {}
            if isinstance(resource, dict) and "resourceType" in resource:
                resources.append(resource)
    return resources


def extension_of(resource, url):
    for extension in resource.get("extension", []):
        if extension.get("url") == url:
            return extension
    return None


def coding_code(concept):
    if not concept:
        return None
    codings = concept.get("coding") or []
    return codings[0].get("code") if codings else None


def first_identifier(resource):
    identifiers = resource.get("identifier") or []
    return identifiers[0].get("value") if identifiers else None


def reference_tail(resource, field):
    reference = (resource.get(field) or {}).get("reference", "")
    return reference.split("/")[-1]


def specimen_view(resource):
    diagnosis = extension_of(resource, SAMPLE_DIAG_EXT)
    storage = extension_of(resource, STORAGE_EXT)
    custodian = extension_of(resource, CUSTODIAN_EXT)
    return {
        "material": coding_code(resource.get("type")),
        "storage": coding_code(storage.get("valueCodeableConcept")) if storage else None,
        "diagnosis": normalize_icd(coding_code(diagnosis.get("valueCodeableConcept"))) if diagnosis else None,
        "collected": (resource.get("collection") or {}).get("collectedDateTime"),
        "subject": normalize_identifier(reference_tail(resource, "subject")),
        "custodian": (custodian.get("valueReference") or {}).get("reference") if custodian else None,
    }


def specimen_key(resource):
    return first_identifier(resource) or resource.get("id")


def patient_view(resource):
    return {"gender": resource.get("gender"), "birthDate": resource.get("birthDate")}


def patient_key(resource):
    return normalize_identifier(first_identifier(resource) or resource.get("id"))


def condition_view(resource):
    return {
        "code": normalize_icd(coding_code(resource.get("code"))),
        "onset": resource.get("onsetDateTime"),
        "subject": normalize_identifier(reference_tail(resource, "subject")),
    }


def condition_key(resource):
    return (normalize_identifier(reference_tail(resource, "subject")), normalize_icd(coding_code(resource.get("code"))))


def index_by(resources, resource_type, key_fn, detect_dups=False):
    index = {}
    duplicates = 0
    for resource in resources:
        if resource.get("resourceType") != resource_type:
            continue
        key = key_fn(resource)
        if key in index:
            duplicates += 1
            if detect_dups:
                index[key] = None
            # if not detecting dups, silently overwrite? keep old behavior? no wait - original overwrote silently
            # but we need to detect. For backward compat with existing code that expects single values, better to track separately
            continue  # don't overwrite - but we need to know there was dup; easier to use different approach
        else:
            index[key] = resource
    return (index, duplicates) if detect_dups else index


def field_diffs(expected, actual):
    keys = sorted(set(expected) | set(actual))
    return {key: (expected.get(key), actual.get(key)) for key in keys if expected.get(key) != actual.get(key)}


def compare_collection(asf_index, module_index, view_fn):
    # Unpack if tuple (index, duplicates)
    asf_duplicates = 0
    mod_duplicates = 0
    if isinstance(asf_index, tuple):
        asf_index, asf_duplicates = asf_index
        module_index, mod_duplicates = module_index if isinstance(module_index, tuple) else (module_index, 0)
    keys = sorted(set(asf_index) | set(module_index), key=str)
    failures = 0
    lines = []

    if asf_duplicates or mod_duplicates:
        failures += (asf_duplicates + mod_duplicates)
        lines.append(f"  [ERROR] Duplicate keys detected: asf_duplicates={asf_duplicates} module_duplicates={mod_duplicates}")
    for key in keys:
        if key not in asf_index or asf_index[key] is None:
            lines.append(f"  {key}: only in module or ambiguous (duplicate)")
            failures += 1
            continue
        if key not in module_index or module_index[key] is None:
            lines.append(f"  {key}: only in a-small-fire or ambiguous (duplicate)")
            failures += 1
            continue
        diffs = field_diffs(view_fn(asf_index[key]), view_fn(module_index[key]))
        if diffs:
            failures += 1
            lines.append(f"  {key}: DIFF")
            for field, (asf_value, module_value) in diffs.items():
                lines.append(f"      {field}: a-small-fire={asf_value!r} module={module_value!r}")
        else:
            lines.append(f"  {key}: ok")
    return lines, failures, len(keys)


def run_selftest():
    asf_specimen = {
        "resourceType": "Specimen",
        "id": "S1",
        "type": {"coding": [{"code": "whole-blood"}]},
        "extension": [
            {"url": SAMPLE_DIAG_EXT, "valueCodeableConcept": {"coding": [{"code": "C18.2"}]}},
            {"url": STORAGE_EXT, "valueCodeableConcept": {"coding": [{"code": "temperature2to10"}]}},
            {"url": CUSTODIAN_EXT, "valueReference": {"reference": "Organization/NND"}},
        ],
        "collection": {"collectedDateTime": "2020-01-01"},
        "subject": {"reference": "Patient/P1"},
    }
    module_specimen = json.loads(json.dumps(asf_specimen))
    module_specimen.pop("id")
    module_specimen["identifier"] = [{"value": "S1"}]
    asf = {"entry": [{"resource": asf_specimen}]}
    module = {"entry": [{"resource": module_specimen}]}

    asf_view = specimen_view(asf["entry"][0]["resource"])
    module_view = specimen_view(module["entry"][0]["resource"])
    assert field_diffs(asf_view, module_view) == {}, "selftest: identical specimens should not differ"

    module_view["material"] = "buffy-coat"
    assert "material" in field_diffs(asf_view, module_view), "selftest: material difference not detected"

    print("selftest: PASS")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--asf-dir", help="Directory with a-small-fire JSON bundles")
    parser.add_argument("--module-file", help="Bundle JSON produced by run_module.py")
    parser.add_argument("--selftest", action="store_true", help="Run an internal sanity check and exit")
    args = parser.parse_args()

    if args.selftest:
        return run_selftest()
    if not args.asf_dir or not args.module_file:
        parser.error("--asf-dir and --module-file are required (or use --selftest)")

    asf_resources = load_resources(sorted(Path(args.asf_dir).glob("*.json")))
    module_resources = load_resources([args.module_file])

    if not asf_resources:
        print(f"No a-small-fire output found in {args.asf_dir} (did run_asf.sh succeed?)", file=sys.stderr)
        return 2
    if not module_resources:
        print(f"No module output found in {args.module_file}", file=sys.stderr)
        return 2

    report = []
    total_failures = 0
    for title, resource_type, key_fn, view_fn in (
        ("Specimens", "Specimen", specimen_key, specimen_view),
        ("Patients", "Patient", patient_key, patient_view),
        ("Conditions", "Condition", condition_key, condition_view),
    ):
        asf_index = index_by(asf_resources, resource_type, key_fn, detect_dups=True)
        module_index = index_by(module_resources, resource_type, key_fn, detect_dups=True)
        lines, failures, total = compare_collection(asf_index, module_index, view_fn)
        report.append(f"== {title}: {total - failures}/{total} identical ==")
        report.extend(lines)
        report.append("")
        total_failures += failures

    print("\n".join(report).rstrip())
    if total_failures:
        print(f"\nFAIL: {total_failures} resource(s) differ")
        return 1
    print("\nPASS: all resources match")
    return 0


if __name__ == "__main__":
    sys.exit(main())
