import copy
import json
import os
import tempfile
import unittest
from pathlib import Path

import yaml

from tools.asf_migration.asf_config import AsfBiobankConfig, AsfMappingConfig, Crosswalk
from tools.asf_migration.convert import main
from tools.asf_migration.generators import (
    ConversionReport,
    build_bbmri_material_type_map,
    build_bbmri_storage_temperature_map,
    build_biobank,
    build_collections,
    build_miabis_material_type_map,
    build_miabis_storage_temperature_map,
    build_parsing_map,
    build_type_to_collection_map,
    derive_collection_material_types,
)
from tools.asf_migration.playground.compare import (
    condition_key,
    condition_view,
    index_by,
    patient_key,
    patient_view,
    specimen_key,
    specimen_view,
)
from tools.asf_migration.playground.run_module import build_entries

REPO_ROOT = Path(__file__).resolve().parents[3]
CONFIG_DIR = Path(__file__).resolve().parents[2] / "asf_config_data"
EDGE_DIR = CONFIG_DIR / "edge"
PLAYGROUND_SITES_DIR = REPO_ROOT / "tools" / "asf_migration" / "playground" / "sites"
CROSSWALK_DIR = Path(__file__).resolve().parents[3] / "tools" / "asf_migration"
MIABIS_CROSSWALK_PATH = CROSSWALK_DIR / "miabis_crosswalk.json"
BBMRI_CROSSWALK_PATH = CROSSWALK_DIR / "bbmri_crosswalk.json"


def load_mapping() -> AsfMappingConfig:
    return AsfMappingConfig.from_file(CONFIG_DIR / "mapping_config.yml")


def load_biobank() -> AsfBiobankConfig:
    return AsfBiobankConfig.from_file(CONFIG_DIR / "biobank_config.yaml")


def load_crosswalk() -> Crosswalk:
    return Crosswalk.from_files(MIABIS_CROSSWALK_PATH, BBMRI_CROSSWALK_PATH)


class TestParsingMap(unittest.TestCase):
    def test_translates_columns(self):
        parsing_map = build_parsing_map(load_mapping(), "Sample Type", ConversionReport())
        self.assertEqual(parsing_map["donor_map"]["id"], "Patient_ID")
        self.assertEqual(parsing_map["donor_map"]["gender"], "Gender")
        self.assertEqual(parsing_map["sample_map"]["sample_details"]["material_type"], "Sample Type")
        self.assertEqual(parsing_map["sample_map"]["sample_details"]["collection"], "Sample Type")
        self.assertEqual(parsing_map["condition_map"]["icd-10_code"], "Diagnosis ICD-10")

    def test_absent_diagnosis2_is_not_emitted(self):
        report = ConversionReport()
        parsing_map = build_parsing_map(load_mapping(), "Sample Type", report)
        self.assertNotIn("diagnosis2", parsing_map["sample_map"]["sample_details"])

    def test_mapped_diagnosis2_warns_by_default(self):
        mapping = load_mapping()
        mapping.field_mappings["DIAGNOSIS2"] = "Second Diagnosis"
        report = ConversionReport()
        build_parsing_map(mapping, "Sample Type", report)
        self.assertFalse(report.has_errors)
        self.assertTrue(any("DIAGNOSIS2" in warning for warning in report.warnings))

    def test_mapped_diagnosis2_errors_in_strict_mode(self):
        mapping = load_mapping()
        mapping.field_mappings["DIAGNOSIS2"] = "Second Diagnosis"
        report = ConversionReport()
        build_parsing_map(mapping, "Sample Type", report, strict=True)
        self.assertTrue(report.has_errors)

    def test_unparseable_gender_value_warns_by_default_and_errors_in_strict_mode(self):
        mapping = load_mapping()
        mapping.value_mappings["SEX"] = {"Male": "maennlich", "Female": "weiblich"}
        report = ConversionReport()
        build_parsing_map(mapping, "Sample Type", report)
        self.assertFalse(report.has_errors)
        self.assertTrue(any("gender" in warning for warning in report.warnings))

        strict_report = ConversionReport()
        build_parsing_map(mapping, "Sample Type", report=strict_report, strict=True)
        self.assertTrue(strict_report.has_errors)

    def test_parseable_gender_values_do_not_warn(self):
        mapping = AsfMappingConfig(
            field_mappings={"PATIENT_ID": "pid", "SAMPLE_ID": "sid", "SEX": "sex"},
            value_mappings={"SEX": {"Male": "M", "Female": "female", "Unknown": "unknown"}})
        report = ConversionReport()
        build_parsing_map(mapping, "Sample Type", report)
        self.assertFalse(any("gender" in warning for warning in report.warnings))

    def test_undifferentiated_gender_is_reported_as_unparseable(self):
        mapping = AsfMappingConfig(
            field_mappings={"PATIENT_ID": "pid", "SAMPLE_ID": "sid", "SEX": "sex"},
            value_mappings={"SEX": {"Undifferentiated": "undifferentiated"}})
        report = ConversionReport()
        build_parsing_map(mapping, "Sample Type", report)
        self.assertTrue(any("undifferentiated" in warning for warning in report.warnings))

    def test_missing_diagnosis_date_falls_back_to_sampling_date(self):
        mapping = load_mapping()
        mapping.field_mappings["DIAGNOSIS_DATE"] = "/"
        report = ConversionReport()
        parsing_map = build_parsing_map(mapping, "Sample Type", report)
        self.assertEqual(parsing_map["sample_map"]["sample_details"]["diagnosis_date"], "Sampling Date")
        self.assertEqual(parsing_map["condition_map"]["diagnosis_date"], "Sampling Date")
        self.assertTrue(any("SAMPLING_DATE" in note for note in report.notes))
        self.assertFalse(
            any("DIAGNOSIS_DATE" in warning and "absent" in warning for warning in report.warnings)
        )

    def test_missing_required_field_is_an_error(self):
        mapping = AsfMappingConfig(field_mappings={"PATIENT_ID": "pid"}, value_mappings={})
        report = ConversionReport()
        build_parsing_map(mapping, "Sample Type", report)
        self.assertTrue(report.has_errors)


class TestValueMaps(unittest.TestCase):
    def test_material_type_map_inverts_and_expands_lists(self):
        material_map = build_miabis_material_type_map(load_mapping(), load_crosswalk(), ConversionReport())
        self.assertEqual(material_map["DNA"], "DNA")
        self.assertEqual(material_map["GDNA"], "DNA")
        self.assertEqual(material_map["Blood"], "WholeBlood")
        self.assertEqual(material_map["FFPE"], "TissueFixed")
        self.assertEqual(material_map["Feces"], "Faeces")
        self.assertEqual(material_map["CELL"], "ImmortalizedCellLine")

    def test_storage_temperature_map_inverts_and_expands_lists(self):
        storage_map = build_miabis_storage_temperature_map(load_mapping(), load_crosswalk(), ConversionReport())
        self.assertEqual(storage_map["-85"], "TEMPERATURE_MINUS_60_TO_MINUS_85")
        self.assertEqual(storage_map["-80"], "TEMPERATURE_MINUS_60_TO_MINUS_85")
        self.assertEqual(storage_map["-20"], "TEMPERATURE_MINUS_18_TO_MINUS_35")
        self.assertEqual(storage_map["RT"], "TEMPERATURE_ROOM")
        self.assertEqual(storage_map["LN"], "TEMPERATURE_LN")

    def test_invalid_crosswalk_target_falls_back_with_warning(self):
        mapping = AsfMappingConfig(value_mappings={"MATERIAL_TYPE": {"DNA": ["DNA"]}})
        crosswalk = Crosswalk(miabis_material_type={"DNA": "Cells"})
        report = ConversionReport()
        material_map = build_miabis_material_type_map(mapping, crosswalk, report, strict=False)
        self.assertEqual(material_map["DNA"], "Other")
        self.assertTrue(report.warnings)
        self.assertFalse(report.has_errors)

    def test_invalid_crosswalk_target_fails_in_strict_mode(self):
        mapping = AsfMappingConfig(value_mappings={"MATERIAL_TYPE": {"DNA": ["DNA"]}})
        crosswalk = Crosswalk(miabis_material_type={"DNA": "NotARealCode"})
        report = ConversionReport()
        material_map = build_miabis_material_type_map(mapping, crosswalk, report, strict=True)
        self.assertEqual(material_map["DNA"], "Other")
        self.assertTrue(report.has_errors)

    def test_local_value_mapped_to_two_cdm_values_keeps_the_first(self):
        mapping = AsfMappingConfig(
            value_mappings={"MATERIAL_TYPE": {"DNA": ["SHARED"], "RNA": ["SHARED"]}})
        report = ConversionReport()
        material_map = build_miabis_material_type_map(mapping, load_crosswalk(), report)
        self.assertEqual(material_map["SHARED"], "DNA")
        self.assertTrue(any("SHARED" in warning for warning in report.warnings))
        self.assertFalse(report.has_errors)

    def test_local_value_mapped_to_two_cdm_values_errors_in_strict_mode(self):
        mapping = AsfMappingConfig(
            value_mappings={"MATERIAL_TYPE": {"DNA": ["SHARED"], "RNA": ["SHARED"]}})
        report = ConversionReport()
        build_miabis_material_type_map(mapping, load_crosswalk(), report, strict=True)
        self.assertTrue(report.has_errors)


class TestBbmriValueMaps(unittest.TestCase):
    def test_bbmri_material_type_uses_asf_codes(self):
        material_map = build_bbmri_material_type_map(load_mapping(), load_crosswalk(), ConversionReport())
        self.assertEqual(material_map["GDNA"], "dna")
        self.assertEqual(material_map["FFPE"], "tissue-ffpe")
        self.assertEqual(material_map["Blood"], "whole-blood")
        self.assertEqual(material_map["CELL"], "derivative-other")
        self.assertEqual(material_map["Feces"], "stool-faeces")
        self.assertEqual(material_map["Tissue"], "tissue-frozen")

    def test_bbmri_storage_temperature_map(self):
        storage_map = build_bbmri_storage_temperature_map(load_mapping(), load_crosswalk(), ConversionReport())
        self.assertEqual(storage_map["-85"], "TEMPERATURE_MINUS_60_TO_MINUS_85")
        self.assertEqual(storage_map["-20"], "TEMPERATURE_MINUS_18_TO_MINUS_35")
        self.assertEqual(storage_map["RT"], "TEMPERATURE_ROOM")
        self.assertEqual(storage_map["LN"], "TEMPERATURE_LN")

    def test_invalid_bbmri_target_falls_back(self):
        mapping = AsfMappingConfig(value_mappings={"MATERIAL_TYPE": {"DNA": ["DNA"]}})
        crosswalk = Crosswalk(bbmri_material_type={"DNA": "not-a-code"})
        report = ConversionReport()
        material_map = build_bbmri_material_type_map(mapping, crosswalk, report, strict=False)
        self.assertEqual(material_map["DNA"], "unknown")
        self.assertTrue(report.warnings)
    def test_maps_every_value_to_the_single_collection(self):
        collection_map = build_type_to_collection_map(load_mapping(), "bbmri-eric:ID:X", ConversionReport())
        self.assertEqual(collection_map["DNA"], "bbmri-eric:ID:X")
        self.assertEqual(collection_map["FFPE"], "bbmri-eric:ID:X")
        self.assertEqual(len(set(collection_map.values())), 1)

    def test_missing_collection_id_is_an_error(self):
        report = ConversionReport()
        build_type_to_collection_map(load_mapping(), None, report)
        self.assertTrue(report.errors)

    def test_derive_collection_material_types(self):
        self.assertEqual(derive_collection_material_types({"a": "WholeBlood", "b": "TissueFixed"}),
                         ["Blood", "TissueFrozen"])
        self.assertEqual(derive_collection_material_types({}), ["Other"])


class TestBiobankAndCollection(unittest.TestCase):
    def test_biobank_fields(self):
        biobank = build_biobank(load_biobank(), ConversionReport())
        self.assertEqual(biobank["identifier"], "bbmri-eric:ID:IT_1234")
        self.assertEqual(biobank["name"], "Biobanca Di Ricerca X")
        self.assertEqual(biobank["alias"], "BB-X")
        self.assertEqual(biobank["country"], "IT")
        self.assertEqual(biobank["contact_name"], "Nome")
        self.assertEqual(biobank["contact_email"], "nome.cognome@x.net")
        self.assertEqual(biobank["juristic_person"], "IRCCS Ospedale X")

    def test_collection_fields_and_material_types(self):
        collections = build_collections(load_biobank(), ["Blood", "TissueFrozen"], ConversionReport())
        self.assertEqual(len(collections), 1)
        collection = collections[0]
        self.assertEqual(collection["identifier"], "bbmri-eric:ID:IT_1234:collection:0000")
        self.assertEqual(collection["managing_biobank_id"], "bbmri-eric:ID:IT_1234")
        self.assertEqual(collection["name"], "Neurodegenerative and Neuromuscular Diseases")
        self.assertEqual(collection["material_types"], ["Blood", "TissueFrozen"])

    def test_missing_field_is_placeholder(self):
        report = ConversionReport()
        biobank = build_biobank(AsfBiobankConfig(raw={}), report)
        self.assertEqual(biobank["identifier"], "")
        self.assertTrue(report.placeholders)


BASE_MAPPING = {
    "field_mappings": {
        "SAMPLE_ID": "Sample_ID",
        "PATIENT_ID": "Patient_ID",
        "SEX": "Gender",
        "BIRTH_DATE": "Donor Birth Date",
        "DIAGNOSIS": "Diagnosis ICD-10",
        "DIAGNOSIS_DATE": "Date of Diagnosis",
        "SAMPLING_DATE": "Sampling Date",
        "MATERIAL_TYPE": "Sample Type",
        "STORAGE_TEMPERATURE": "Storage Temperature",
    },
    "value_mappings": {
        "SEX": {"Male": "M", "Female": "F", "Unknown": "unknown"},
        "MATERIAL_TYPE": {"Any": "any", "DNA": ["DNA", "GDNA"], "Cell lines": ["CELLS", "CELL"]},
        "STORAGE_TEMPERATURE": {"Room temperature": "RT", "-60°C to -80°C": ["-85", "-80"]},
    },
}

BASE_BIOBANK = {
    "BIOBANK_DIRECTORY_ID": "bbmri-eric:ID:XX_1",
    "BIOBANK_NAME": "Site X",
    "BIOBANK_COUNTRY": "XX",
    "COLLECTION_DIRECTORY_ID": "bbmri-eric:ID:XX_1:collection:1",
    "COLLECTION_NAME": "Collection 1",
}


def write_site_configs(directory, mapping=None, biobank=None):
    """Write a site's two ASF config files into ``directory`` and return their paths."""
    mapping_path = Path(directory) / "mapping_config.yml"
    biobank_path = Path(directory) / "biobank_config.yaml"
    mapping_path.write_text(yaml.safe_dump(mapping or copy.deepcopy(BASE_MAPPING)), encoding="utf-8")
    biobank_path.write_text(yaml.safe_dump(biobank or copy.deepcopy(BASE_BIOBANK)), encoding="utf-8")
    return mapping_path, biobank_path


def run_site(output_dir, mapping=None, biobank=None, extra_args=()):
    with tempfile.TemporaryDirectory() as config_dir:
        mapping_path, biobank_path = write_site_configs(config_dir, mapping, biobank)
        return main([
            "--mapping-config", str(mapping_path),
            "--biobank-config", str(biobank_path),
            "--output-dir", str(output_dir),
            "--quiet",
            *extra_args,
        ])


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
        from tools.asf_migration import bbmri_constants as BC
        from util.enums_util import parse_storage_temp_from_code

        with tempfile.TemporaryDirectory() as output_dir:
            run_site(output_dir)
            material_map = json.loads(
                (Path(output_dir) / "material_type_map.json").read_text(encoding="utf-8"))
            storage_map = json.loads(
                (Path(output_dir) / "storage_temp_map.json").read_text(encoding="utf-8"))
            for code in material_map.values():
                self.assertIn(code, BC.BBMRI_MATERIAL_TYPE_CODES)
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


def build_module_entries(shared_config_path, data_dir, custodian_id):
    """Run the playground's module leg in-process, restoring process globals afterwards.

    ``run_module.build_entries`` sets the module-wide ``DIR_PATH`` environment variable and the
    ``util.config`` loader, which are process globals; snapshot and restore them so this test does
    not disturb any other test.
    """
    import util.config as config_module

    previous_config = config_module._config
    previous_dir_path = os.environ.get("DIR_PATH")
    try:
        return build_entries(shared_config_path, data_dir, custodian_id)
    finally:
        config_module._config = previous_config
        if previous_dir_path is None:
            os.environ.pop("DIR_PATH", None)
        else:
            os.environ["DIR_PATH"] = previous_dir_path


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
