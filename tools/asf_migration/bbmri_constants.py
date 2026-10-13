"""bbmri.de code sets used to validate converted values.

The material-type codes mirror the values "a small fire" emits with the
``https://fhir.bbmri.de/CodeSystem/SampleMaterialType`` system, and the storage temperatures mirror
``model.storage_temperature.StorageTemperature`` in this repository.
"""

BBMRI_MATERIAL_TYPE_CODES = [
    "unknown", "unknown-pathogen", "buffy-coat", "rna", "derivative-other", "dna", "stool-faeces",
    "swab", "liquid-other", "peripheral-blood-cells-vital", "blood-plasma", "saliva", "blood-serum",
    "tissue-frozen", "tissue-ffpe", "tissue-other", "urine", "whole-blood",
]

# model.storage_temperature.StorageTemperature member names
BBMRI_STORAGE_TEMPERATURE_CODES = [
    "TEMPERATURE_2_TO_10",
    "TEMPERATURE_MINUS_18_TO_MINUS_35",
    "TEMPERATURE_MINUS_60_TO_MINUS_85",
    "TEMPERATURE_GN",
    "TEMPERATURE_LN",
    "TEMPERATURE_ROOM",
    "TEMPERATURE_OTHER",
]

FALLBACK_MATERIAL_TYPE = "unknown"
FALLBACK_STORAGE_TEMPERATURE = "TEMPERATURE_OTHER"
