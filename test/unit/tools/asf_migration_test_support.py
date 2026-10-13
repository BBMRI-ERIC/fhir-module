"""Shared fixtures and helpers for the a-small-fire migration tests.

This module is intentionally not collected by pytest (it does not match ``test_*.py``); the
focused ``test_generators.py`` and ``test_convert.py`` modules import from it.
"""
import copy
import os
import tempfile
from pathlib import Path

import yaml

from tools.asf_migration.asf_config import AsfBiobankConfig, AsfMappingConfig, Crosswalk
from tools.asf_migration.convert import main
from tools.asf_migration.playground.run_module import build_entries

REPO_ROOT = Path(__file__).resolve().parents[3]
CONFIG_DIR = Path(__file__).resolve().parents[2] / "asf_config_data"
EDGE_DIR = CONFIG_DIR / "edge"
PLAYGROUND_SITES_DIR = REPO_ROOT / "tools" / "asf_migration" / "playground" / "sites"
CROSSWALK_DIR = REPO_ROOT / "tools" / "asf_migration"
MIABIS_CROSSWALK_PATH = CROSSWALK_DIR / "miabis_crosswalk.json"
BBMRI_CROSSWALK_PATH = CROSSWALK_DIR / "bbmri_crosswalk.json"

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


def load_mapping() -> AsfMappingConfig:
    return AsfMappingConfig.from_file(CONFIG_DIR / "mapping_config.yml")


def load_biobank() -> AsfBiobankConfig:
    return AsfBiobankConfig.from_file(CONFIG_DIR / "biobank_config.yaml")


def load_crosswalk() -> Crosswalk:
    return Crosswalk.from_files(MIABIS_CROSSWALK_PATH, BBMRI_CROSSWALK_PATH)


def write_site_configs(directory, mapping=None, biobank=None):
    """Write a mapping/biobank config pair into ``directory`` and return their paths."""
    mapping_path = Path(directory) / "mapping_config.yml"
    biobank_path = Path(directory) / "biobank_config.yaml"
    mapping_path.write_text(yaml.safe_dump(mapping or copy.deepcopy(BASE_MAPPING)), encoding="utf-8")
    biobank_path.write_text(yaml.safe_dump(biobank or copy.deepcopy(BASE_BIOBANK)), encoding="utf-8")
    return mapping_path, biobank_path


def run_site(output_dir, mapping=None, biobank=None, extra_args=()):
    """Run the converter for an ad-hoc site built from ``BASE_MAPPING``/``BASE_BIOBANK``."""
    with tempfile.TemporaryDirectory() as config_dir:
        mapping_path, biobank_path = write_site_configs(config_dir, mapping, biobank)
        return main([
            "--mapping-config", str(mapping_path),
            "--biobank-config", str(biobank_path),
            "--output-dir", str(output_dir),
            "--quiet",
            *extra_args,
        ])


def build_module_entries(shared_config_path, data_dir, custodian_id):
    """Run the playground's module leg in-process, restoring process globals afterwards.

    ``run_module.build_entries`` sets the module-wide ``DIR_PATH`` environment variable and the
    ``util.config`` loader, which are process globals; snapshot and restore them so this helper
    does not disturb any other test.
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
