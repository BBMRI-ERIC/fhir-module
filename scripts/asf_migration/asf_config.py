"""Parsing of "a small fire" (ASF) biobank configuration files.

ASF ships two files per site:

* ``mapping_config.yml`` -- ``field_mappings`` (MIABIS-CDM field -> input column)
  and ``value_mappings`` (MIABIS-CDM field -> mapping of CDM value -> input value(s)).
* ``biobank_config.yaml`` -- a flat dict of the site/biobank/collection metadata.

This module only reads and normalises those files; it does not know anything about the
BBMRI-ERIC FHIR Module output format (that lives in :mod:`generators`).
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

# ASF uses "/" (and sometimes empty strings) to mean "this field is not mapped".
ABSENT_MARKERS = {None, "", "/", " "}

# The contact fields the converter reads; they decide which contact block (CONTACT_/DIRECTOR_) is used.
CONTACT_FIELDS = ("GIVEN_NAME", "FAMILY_NAME", "EMAIL")


def _clean(value: Any) -> Any:
    """Return ``None`` for ASF's "not mapped" markers, otherwise the value."""
    if value is None:
        return None
    if isinstance(value, str) and value.strip() in ABSENT_MARKERS:
        return None
    return value


def _as_list(value: Any) -> list:
    """Normalise a scalar-or-list ASF value into a list."""
    value = _clean(value)
    if value is None:
        return []
    if isinstance(value, (list, tuple, set)):
        return [item for item in value if _clean(item) is not None]
    return [value]


def _first(value: Any) -> Any:
    """Return the first element of a list, or the scalar itself, cleaned."""
    items = _as_list(value)
    return items[0] if items else None


@dataclass
class AsfMappingConfig:
    """In-memory view over an ASF ``mapping_config.yml``."""

    field_mappings: dict[str, Any] = field(default_factory=dict)
    value_mappings: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_file(cls, path: str | Path) -> "AsfMappingConfig":
        with open(path, "r", encoding="utf-8") as handle:
            raw = yaml.safe_load(handle) or {}
        return cls(
            field_mappings=raw.get("field_mappings") or {},
            value_mappings=raw.get("value_mappings") or {},
        )

    def local_column(self, cdm_field: str) -> str | None:
        """Return the input column mapped to ``cdm_field`` (or ``None``)."""
        return _clean(self.field_mappings.get(cdm_field))

    def values_for(self, cdm_field: str) -> dict[str, list]:
        """Return ``{cdm_value: [local_value, ...]}`` for ``cdm_field``."""
        raw = self.value_mappings.get(cdm_field) or {}
        if not isinstance(raw, dict):
            return {}
        return {cdm_value: _as_list(local_values) for cdm_value, local_values in raw.items()}

    def local_values_for(self, cdm_field: str) -> list:
        """Return every input value that participates in a value map."""
        seen: list = []
        for local_values in self.values_for(cdm_field).values():
            for value in local_values:
                if value not in seen:
                    seen.append(value)
        return seen


@dataclass
class AsfBiobankConfig:
    """Flat view over an ASF ``biobank_config.yaml``."""

    raw: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_file(cls, path: str | Path) -> "AsfBiobankConfig":
        with open(path, "r", encoding="utf-8") as handle:
            raw = yaml.safe_load(handle) or {}
        return cls(raw=raw)

    def get(self, key: str, default: Any = None) -> Any:
        value = self.raw.get(key, default)
        return _clean(value)

    def first(self, key: str, default: Any = None) -> Any:
        value = _first(self.raw.get(key))
        return default if value is None else value

    def contact_prefix(self) -> str:
        """Prefer the research-contact block, fall back to the director block.

        The block is chosen once, so every contact field comes from the same person: CONTACT_ is
        used if any of its name/email fields is set, otherwise DIRECTOR_.
        """
        for prefix in ("CONTACT_", "DIRECTOR_"):
            if any(self.first(prefix + base) is not None for base in CONTACT_FIELDS):
                return prefix
        return "CONTACT_"

    def get_contact_field(self, base: str) -> Any:
        return self.first(self.contact_prefix() + base)


@dataclass
class Crosswalk:
    """ASF MIABIS-CDM value -> target code crosswalks for MIABIS on FHIR and bbmri.de."""

    miabis_material_type: dict[str, str] = field(default_factory=dict)
    miabis_storage_temperature: dict[str, str] = field(default_factory=dict)
    bbmri_material_type: dict[str, str] = field(default_factory=dict)
    bbmri_storage_temperature: dict[str, str] = field(default_factory=dict)

    @staticmethod
    def _load(path: str | Path) -> dict:
        with open(path, "r", encoding="utf-8") as handle:
            return json.load(handle)

    @classmethod
    def from_files(cls, miabis_path: str | Path | None = None,
                   bbmri_path: str | Path | None = None) -> "Crosswalk":
        miabis = cls._load(miabis_path) if miabis_path else {}
        bbmri = cls._load(bbmri_path) if bbmri_path else {}
        miabis_storage = miabis.get("storage_temperature") or {}
        return cls(
            miabis_material_type=miabis.get("material_type") or {},
            miabis_storage_temperature=miabis_storage,
            bbmri_material_type=bbmri.get("material_type") or {},
            # bbmri.de and MIABIS share the same StorageTemperature member names.
            bbmri_storage_temperature=bbmri.get("storage_temperature") or miabis_storage,
        )
