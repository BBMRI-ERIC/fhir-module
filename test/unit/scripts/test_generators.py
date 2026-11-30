import unittest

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
    build_type_to_collection_map,
    derive_collection_material_types,
)
from test.unit.scripts.asf_migration_test_support import load_biobank, load_crosswalk, load_mapping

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

    def test_invalid_crosswalk_message_names_the_representation(self):
        mapping = AsfMappingConfig(value_mappings={"MATERIAL_TYPE": {"DNA": ["DNA"]}})
        crosswalk = Crosswalk(bbmri_material_type={"DNA": "NotARealCode"})
        report = ConversionReport()
        build_bbmri_material_type_map(mapping, crosswalk, report)
        self.assertTrue(any("not a valid bbmri.de material type code" in warning
                            for warning in report.warnings), report.warnings)
        self.assertFalse(any("MIABIS" in warning for warning in report.warnings))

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



class TestTypeToCollectionMap(unittest.TestCase):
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



if __name__ == "__main__":
    unittest.main()
