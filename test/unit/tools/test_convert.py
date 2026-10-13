import copy
import json
import tempfile
import unittest
from pathlib import Path

from tools.asf_migration.convert import main
from tools.asf_migration.playground.compare import (
    condition_key,
    condition_view,
    index_by,
    patient_key,
    patient_view,
    specimen_key,
    specimen_view,
)
from test.unit.tools.asf_migration_test_support import (
    BASE_MAPPING,
    CONFIG_DIR,
    EDGE_DIR,
    PLAYGROUND_SITES_DIR,
    build_module_entries,
    run_site,
)

class TestSiteConfigurations(unittest.TestCase):
    """Exercise a matrix of realistic site config shapes, not just the shipped sample."""

    def test_minimal_site_with_only_required_fields(self):
        mapping = {
            "field_mappings": {"SAMPLE_ID": "Sample_ID", "PATIENT_ID": "Patient_ID"},
            "value_mappings": {},
        }
        biobank = {"BIOBANK_DIRECTORY_ID": "bbmri-eric:ID:XX_2", "BIOBANK_NAME": "Minimal",
                   "BIOBANK_COUNTRY": "XX", "COLLECTION_DIRECTORY_ID": "bbmri-eric:ID:XX_2:c:1"}
        with tempfile.TemporaryDirectory() as output_dir:
            self.assertEqual(run_site(output_dir, mapping, biobank), 0)
            parsing_map = json.loads((Path(output_dir) / "parsing_map.json").read_text(encoding="utf-8"))
            self.assertEqual(parsing_map["sample_map"]["sample_details"], {"id": "Sample_ID"})
            collections = json.loads((Path(output_dir) / "default_sample_collection.json").read_text(encoding="utf-8"))
            self.assertEqual(collections[0]["material_types"], ["Other"])
            report = json.loads((Path(output_dir) / "conversion_report.json").read_text(encoding="utf-8"))
            self.assertTrue(report["placeholders"])

    def test_scalar_and_list_value_maps_are_both_inverted(self):
        with tempfile.TemporaryDirectory() as output_dir:
            run_site(output_dir)
            material_map = json.loads((Path(output_dir) / "miabis_material_type_map.json").read_text(encoding="utf-8"))
            storage_map = json.loads((Path(output_dir) / "miabis_storage_temp_map.json").read_text(encoding="utf-8"))
            self.assertEqual(material_map["any"], "Other")
            self.assertEqual(material_map["GDNA"], "DNA")
            self.assertEqual(storage_map["RT"], "TEMPERATURE_ROOM")
            self.assertEqual(storage_map["-80"], "TEMPERATURE_MINUS_60_TO_MINUS_85")

    def test_absent_markers_are_dropped(self):
        mapping = copy.deepcopy(BASE_MAPPING)
        mapping["field_mappings"]["DIAGNOSIS2"] = "/"
        mapping["field_mappings"]["SAMPLING_DATE"] = ""
        with tempfile.TemporaryDirectory() as output_dir:
            run_site(output_dir, mapping)
            parsing_map = json.loads((Path(output_dir) / "parsing_map.json").read_text(encoding="utf-8"))
            self.assertNotIn("diagnosis2", parsing_map["sample_map"]["sample_details"])
            self.assertNotIn("collection_date", parsing_map["sample_map"]["sample_details"])

    def test_unmapped_material_value_falls_back_to_other(self):
        mapping = copy.deepcopy(BASE_MAPPING)
        mapping["value_mappings"]["MATERIAL_TYPE"] = {"SomeNewType": "WEIRD"}
        with tempfile.TemporaryDirectory() as output_dir:
            run_site(output_dir, mapping)
            material_map = json.loads((Path(output_dir) / "miabis_material_type_map.json").read_text(encoding="utf-8"))
            self.assertEqual(material_map["WEIRD"], "Other")
            report = json.loads((Path(output_dir) / "conversion_report.json").read_text(encoding="utf-8"))
            self.assertTrue(report["warnings"])

    def test_generated_config_is_accepted_by_miabis_model(self):
        from miabis_model import Biobank
        from miabis_model.storage_temperature import parse_storage_temp_from_code
        from model.miabis.collection_miabis import CollectionMiabis
        from model.miabis.sample_miabis import SampleMiabis

        with tempfile.TemporaryDirectory() as output_dir:
            run_site(output_dir)
            biobank_json = json.loads((Path(output_dir) / "default_biobank.json").read_text(encoding="utf-8"))
            Biobank(identifier=biobank_json["identifier"], name=biobank_json["name"],
                    alias=biobank_json.get("alias"), country=biobank_json["country"],
                    contact_name=biobank_json["contact_name"], contact_surname=biobank_json["contact_surname"],
                    contact_email=biobank_json["contact_email"],
                    infrastructural_capabilities=biobank_json.get("infrastructural_capabilities"),
                    organisational_capabilities=biobank_json.get("organisational_capabilities"),
                    bioprocessing_and_analysis_capabilities=biobank_json.get("bioprocessing_and_analysis_capabilities"),
                    quality__management_standards=biobank_json.get("quality_management_standards"),
                    juristic_person=biobank_json.get("juristic_person"), description=biobank_json.get("description"))

            for collection_json in json.loads(
                    (Path(output_dir) / "default_sample_collection.json").read_text(encoding="utf-8")):
                CollectionMiabis(identifier=collection_json["identifier"], name=collection_json["name"],
                                 managing_biobank_id=collection_json["managing_biobank_id"],
                                 contact_name=collection_json["contact_name"],
                                 contact_surname=collection_json["contact_surname"],
                                 contact_email=collection_json["contact_email"],
                                 country=collection_json["country"], alias=collection_json.get("alias"),
                                 url=collection_json.get("url"), description=collection_json.get("description"),
                                 dataset_type=collection_json.get("dataset_type"),
                                 sample_source=collection_json.get("sample_source"),
                                 sample_collection_setting=collection_json.get("sample_collection_setting"),
                                 collection_design=collection_json.get("collection_design"),
                                 use_and_access_conditions=collection_json.get("use_and_access_conditions"),
                                 publications=collection_json.get("publications"),
                                 material_types=collection_json.get("material_types", ["Other"]))

            storage_map = json.loads((Path(output_dir) / "miabis_storage_temp_map.json").read_text(encoding="utf-8"))
            for code in json.loads(
                    (Path(output_dir) / "miabis_material_type_map.json").read_text(encoding="utf-8")).values():
                SampleMiabis(identifier="S", donor_id="D", diagnoses_with_observed_datetime=[],
                             material_type=code, sample_collection_id="C")
            for local_value in storage_map:
                self.assertIsNotNone(parse_storage_temp_from_code(storage_map, local_value), local_value)



class TestTargets(unittest.TestCase):
    def test_both_targets_generate_all_maps(self):
        with tempfile.TemporaryDirectory() as output_dir:
            self.assertEqual(run_site(output_dir), 0)
            for name in ("miabis_material_type_map.json", "miabis_storage_temp_map.json",
                         "material_type_map.json", "storage_temp_map.json"):
                self.assertTrue((Path(output_dir) / name).exists(), name)
            shared_config = json.loads((Path(output_dir) / "shared_config.json").read_text(encoding="utf-8"))
            self.assertIn("MIABIS_MATERIAL_TYPE_MAP_PATH", shared_config)
            self.assertIn("MATERIAL_TYPE_MAP_PATH", shared_config)

    def test_miabis_only_target_skips_bbmri_maps(self):
        with tempfile.TemporaryDirectory() as output_dir:
            self.assertEqual(run_site(output_dir, extra_args=["--targets", "miabis"]), 0)
            self.assertTrue((Path(output_dir) / "miabis_material_type_map.json").exists())
            self.assertFalse((Path(output_dir) / "material_type_map.json").exists())
            shared_config = json.loads((Path(output_dir) / "shared_config.json").read_text(encoding="utf-8"))
            self.assertNotIn("MATERIAL_TYPE_MAP_PATH", shared_config)

    def test_bbmri_only_target_skips_miabis_maps(self):
        with tempfile.TemporaryDirectory() as output_dir:
            self.assertEqual(run_site(output_dir, extra_args=["--targets", "bbmri"]), 0)
            self.assertTrue((Path(output_dir) / "material_type_map.json").exists())
            self.assertFalse((Path(output_dir) / "miabis_material_type_map.json").exists())
            shared_config = json.loads((Path(output_dir) / "shared_config.json").read_text(encoding="utf-8"))
            self.assertNotIn("MIABIS_MATERIAL_TYPE_MAP_PATH", shared_config)
            self.assertIn("MATERIAL_TYPE_MAP_PATH", shared_config)

    def test_generated_bbmri_maps_are_valid(self):
        from model.sample import Sample
        from model.storage_temperature import StorageTemperature
        from tools.asf_migration import bbmri_constants
        from util.enums_util import parse_storage_temp_from_code

        with tempfile.TemporaryDirectory() as output_dir:
            run_site(output_dir)
            material_map = json.loads(
                (Path(output_dir) / "material_type_map.json").read_text(encoding="utf-8"))
            storage_map = json.loads(
                (Path(output_dir) / "storage_temp_map.json").read_text(encoding="utf-8"))
            for code in material_map.values():
                self.assertIn(code, bbmri_constants.BBMRI_MATERIAL_TYPE_CODES)
                Sample(identifier="S", donor_id="D", material_type=code)
            for local_value, name in storage_map.items():
                self.assertIn(name, StorageTemperature.list())
                self.assertIsNotNone(parse_storage_temp_from_code(storage_map, local_value), local_value)



class TestEndToEnd(unittest.TestCase):
    def test_cli_writes_all_files(self):
        with tempfile.TemporaryDirectory() as output_dir:
            exit_code = main([
                "--mapping-config", str(CONFIG_DIR / "mapping_config.yml"),
                "--biobank-config", str(CONFIG_DIR / "biobank_config.yaml"),
                "--output-dir", output_dir,
                "--quiet",
            ])
            self.assertEqual(exit_code, 0)
            for name in ("parsing_map.json", "miabis_material_type_map.json",
                         "miabis_storage_temp_map.json", "type_to_collection_map.json",
                         "default_sample_collection.json", "default_biobank.json",
                         "shared_config.json", "conversion_report.json", "conversion_report.md"):
                self.assertTrue((Path(output_dir) / name).exists(), name)

            with open(Path(output_dir) / "parsing_map.json") as handle:
                self.assertEqual(json.load(handle)["sample_map"]["donor_id"], "Patient_ID")
            with open(Path(output_dir) / "type_to_collection_map.json") as handle:
                self.assertEqual(json.load(handle)["FFPE"], "bbmri-eric:ID:IT_1234:collection:0000")
            with open(Path(output_dir) / "shared_config.json") as handle:
                shared_config = json.load(handle)
                self.assertIn("PARSING_MAP_PATH", shared_config)

    def test_strict_mode_does_not_write_config_on_error(self):
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as crosswalk_file:
            json.dump({"material_type": {"DNA": "NotARealCode"}, "storage_temperature": {}}, crosswalk_file)
            crosswalk_path = crosswalk_file.name
        try:
            with tempfile.TemporaryDirectory() as output_dir:
                exit_code = main([
                    "--mapping-config", str(CONFIG_DIR / "mapping_config.yml"),
                    "--biobank-config", str(CONFIG_DIR / "biobank_config.yaml"),
                    "--output-dir", output_dir,
                    "--crosswalk", crosswalk_path,
                    "--strict",
                    "--quiet",
                ])
                self.assertEqual(exit_code, 2)
                self.assertFalse((Path(output_dir) / "parsing_map.json").exists())
                self.assertTrue((Path(output_dir) / "conversion_report.json").exists())
        finally:
            Path(crosswalk_path).unlink(missing_ok=True)



class TestEdgeSite(unittest.TestCase):
    """The checked-in edge fixture combines shapes the synthetic sites deliberately avoid."""

    def convert(self, output_dir, extra_args=()):
        return main([
            "--mapping-config", str(EDGE_DIR / "mapping_config.yml"),
            "--biobank-config", str(EDGE_DIR / "biobank_config.yaml"),
            "--output-dir", output_dir,
            "--quiet",
            *extra_args,
        ])

    def test_edge_site_warns_about_unrepresentable_shapes(self):
        with tempfile.TemporaryDirectory() as output_dir:
            self.assertEqual(self.convert(output_dir), 0)
            report = json.loads((Path(output_dir) / "conversion_report.json").read_text(encoding="utf-8"))
            self.assertTrue(any("DIAGNOSIS2" in warning for warning in report["warnings"]))
            self.assertTrue(any("weiblich" in warning for warning in report["warnings"]))
            self.assertTrue(any("SAMPLING_DATE" in note for note in report["notes"]))

    def test_edge_site_falls_back_to_sampling_date_and_keeps_first_mapping(self):
        with tempfile.TemporaryDirectory() as output_dir:
            self.convert(output_dir)
            parsing_map = json.loads((Path(output_dir) / "parsing_map.json").read_text(encoding="utf-8"))
            self.assertEqual(parsing_map["condition_map"]["diagnosis_date"], "Entnahme")
            self.assertEqual(parsing_map["sample_map"]["sample_details"]["diagnosis_date"], "Entnahme")
            material_map = json.loads(
                (Path(output_dir) / "miabis_material_type_map.json").read_text(encoding="utf-8"))
            self.assertEqual(material_map["GEMEINSAM"], "DNA")

    def test_edge_site_fails_in_strict_mode_without_writing_config(self):
        with tempfile.TemporaryDirectory() as output_dir:
            self.assertEqual(self.convert(output_dir, ["--strict"]), 2)
            self.assertFalse((Path(output_dir) / "parsing_map.json").exists())

    def test_collection_id_override_keeps_collection_and_type_map_consistent(self):
        override = "bbmri-eric:ID:EDGE:collection:override"
        with tempfile.TemporaryDirectory() as output_dir:
            self.convert(output_dir, ["--collection-id", override])
            type_map = json.loads(
                (Path(output_dir) / "type_to_collection_map.json").read_text(encoding="utf-8"))
            self.assertEqual(set(type_map.values()), {override})
            collections = json.loads(
                (Path(output_dir) / "default_sample_collection.json").read_text(encoding="utf-8"))
            self.assertEqual(collections[0]["identifier"], override)



class TestRepositoryRoundTrip(unittest.TestCase):
    """Feed the generated configuration through the module's real CSV repositories.

    This closes the gap the config-only tests leave open: the generated maps are not just
    well-formed, they actually drive the module's repositories to the expected FHIR.
    """

    def collect_resources(self, config_dir, data_dir, custodian_id):
        with tempfile.TemporaryDirectory() as output_dir:
            exit_code = main([
                "--mapping-config", str(config_dir / "mapping_config.yml"),
                "--biobank-config", str(config_dir / "biobank_config.yaml"),
                "--output-dir", output_dir,
                "--quiet",
            ])
            self.assertEqual(exit_code, 0)
            entries = build_module_entries(Path(output_dir) / "shared_config.json", data_dir, custodian_id)
        return [entry["resource"] for entry in entries]

    def test_playground_site_round_trips_through_repositories(self):
        site = PLAYGROUND_SITES_DIR / "synthetic_site"
        resources = self.collect_resources(site, site, "NND")
        specimens = index_by(resources, "Specimen", specimen_key)
        patients = index_by(resources, "Patient", patient_key)
        conditions = index_by(resources, "Condition", condition_key)

        self.assertEqual(len(specimens), 12)
        self.assertEqual(len(patients), 10)
        # Conditions are keyed by (subject, code) like compare.py; P0002 contributes the same
        # C34.9 diagnosis twice, so 12 samples yield 10 distinct conditions.
        self.assertEqual(len(conditions), 10)

        sample = specimen_view(specimens["S0001"])
        self.assertEqual(sample["material"], "whole-blood")
        # The module parses the generated map value into its StorageTemperature enum, whose
        # bbmri.de FHIR code is the dashed form below (a small fire emits the same code).
        self.assertEqual(sample["storage"], "temperature-60to-85")
        self.assertEqual(sample["diagnosis"], "C182")
        self.assertEqual(sample["collected"], "2018-04-01")
        self.assertEqual(sample["subject"], "P0001")
        self.assertTrue(sample["custodian"].endswith("NND"))

        self.assertEqual(patient_view(patients["P0001"]), {"gender": "female", "birthDate": "1970-07-04"})
        self.assertEqual(condition_view(conditions[("P0001", "C182")])["onset"], "2018-03-01")

    def test_edge_site_round_trips_and_exposes_divergence(self):
        resources = self.collect_resources(EDGE_DIR, EDGE_DIR, "EDGE")
        patients = index_by(resources, "Patient", patient_key)
        specimens = index_by(resources, "Specimen", specimen_key)
        conditions = index_by(resources, "Condition", condition_key)

        # "m" parses as male, but the localised "weiblich" cannot be parsed (no gender value map).
        self.assertEqual(patient_view(patients["D1"])["gender"], "male")
        self.assertEqual(patient_view(patients["D2"])["gender"], "unknown")

        self.assertEqual(specimen_view(specimens["S1"])["material"], "whole-blood")
        # DIAGNOSIS_DATE is absent, so onset falls back to the sampling date, as a small fire does.
        self.assertEqual(condition_view(conditions[("D1", "C182")])["onset"], "2018-04-01")



if __name__ == "__main__":
    unittest.main()
