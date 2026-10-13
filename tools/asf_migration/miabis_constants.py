"""Authoritative MIABIS-on-FHIR code sets used to validate converted values.

The lists below are copied from ``miabis-on-fhir==1.4.0`` (``miabis_model.util.constants``
and the ``StorageTemperature`` enum). They are duplicated here so the migration tool can
validate a crosswalk *before* it produces a config, and so a failure is reported with the
source of truth attached rather than silently dropping samples at runtime.
"""

DETAILED_MATERIAL_TYPE_CODES = [
    "AmnioticFluid", "AscitesFluid", "Bile", "BodyCavityFluid", "Bone", "BoneMarrowAspirate",
    "BoneMarrowPlasma", "BoneMarrowWhole", "BreastMilk", "BronchLavage", "BuffyCoat",
    "CancerCellLine", "CerebrospinalFluid", "CordBlood", "DentalPulp", "DNA", "Embryo",
    "EntireOrgan", "Faeces", "FetalTissue", "Fibroblast", "FoodSpecimen", "Gas", "GastricFluid",
    "Hair", "ImmortalizedCellLine", "IsolatedMicrobe", "IsolatedExosome", "IsolatedTumorCell",
    "LiquidBiopsy", "MenstrualBlood", "Nail", "NasalWashing", "Organoid", "Other",
    "PericardialFluid", "PBMC", "Placenta", "Plasma", "PleuralFluid", "PostMortemTissue",
    "PrimaryCells", "Protein", "RedBloodCells", "RNA", "Saliva", "Semen", "Serum",
    "SpecimenEnvironment", "Sputum", "StemCells", "Swab", "Sweat", "SynovialFluid", "Tears",
    "Teeth", "TissueFixed", "TissueFreshFrozen", "UmbilicalCord", "Urine", "UrineSediment",
    "VitreousFluid", "WholeBlood", "WholeBloodDried",
]

DETAILED_MATERIAL_TYPE_TO_COLLECTION_MATERIAL_TYPE_MAP = {
    "AmnioticFluid": "OtherBodyFluid", "AscitesFluid": "OtherBodyFluid", "Bile": "OtherBodyFluid",
    "BodyCavityFluid": "OtherBodyFluid", "Bone": "TissueFrozen", "BoneMarrowAspirate": "OtherBodyFluid",
    "BoneMarrowPlasma": "OtherBodyFluid", "BoneMarrowWhole": "OtherBodyFluid",
    "BreastMilk": "OtherBodyFluid", "BronchLavage": "OtherBodyFluid", "BuffyCoat": "BuffyCoat",
    "CancerCellLine": "CancerCellLine", "CerebrospinalFluid": "OtherBodyFluid",
    "CordBlood": "OtherBodyFluid", "DentalPulp": "OtherBodyFluid", "DNA": "DNA",
    "Embryo": "EmbryoFetal", "EntireOrgan": "EntireOrgan", "Faeces": "Faeces",
    "FetalTissue": "EmbryoFetal", "Fibroblast": "PrimaryCells", "FoodSpecimen": "SpecimenEnvironment",
    "Gas": "Other", "GastricFluid": "OtherBodyFluid", "Hair": "Other",
    "ImmortalizedCellLine": "ImmortalizedCellLine", "IsolatedMicrobe": "IsolatedMicrobe",
    "IsolatedExosome": "Other", "IsolatedTumorCell": "PrimaryCells", "LiquidBiopsy": "Blood",
    "MenstrualBlood": "OtherBodyFluid", "Nail": "Other", "NasalWashing": "OtherBodyFluid",
    "Organoid": "Other", "Other": "Other", "PericardialFluid": "OtherBodyFluid",
    "PBMC": "PrimaryCells", "Placenta": "EntireOrgan", "Plasma": "Plasma",
    "PleuralFluid": "OtherBodyFluid", "PostMortemTissue": "PostMortemTissue",
    "PrimaryCells": "PrimaryCells", "Protein": "Other", "RedBloodCells": "PrimaryCells",
    "RNA": "RNA", "Saliva": "Saliva", "Semen": "OtherBodyFluid", "Serum": "Serum",
    "SpecimenEnvironment": "SpecimenEnvironment", "Sputum": "OtherBodyFluid",
    "StemCells": "ImmortalizedCellLine", "Swab": "Swab", "Sweat": "OtherBodyFluid",
    "SynovialFluid": "OtherBodyFluid", "Tears": "OtherBodyFluid", "Teeth": "EntireOrgan",
    "TissueFixed": "TissueFrozen", "TissueFreshFrozen": "TissueFrozen",
    "UmbilicalCord": "TissueFrozen", "Urine": "Urine", "UrineSediment": "Urine",
    "VitreousFluid": "OtherBodyFluid", "WholeBlood": "Blood", "WholeBloodDried": "Blood",
}

COLLECTION_MATERIAL_TYPE_CODES = [
    "Blood", "BuffyCoat", "CancerCellLine", "DNA", "EntireOrgan", "Faeces", "EmbryoFetal",
    "ImmortalizedCellLine", "IsolatedMicrobe", "OtherBodyFluid", "Plasma", "PrimaryCells",
    "PostMortemTissue", "RNA", "Saliva", "Serum", "SpecimenEnvironment", "Swab",
    "TissueFrozen", "TissueFFPE", "Urine", "Other",
]

# miabis_model.storage_temperature.StorageTemperature member names
STORAGE_TEMPERATURE_CODES = [
    "TEMPERATURE_2_TO_10",
    "TEMPERATURE_MINUS_18_TO_MINUS_35",
    "TEMPERATURE_MINUS_60_TO_MINUS_85",
    "TEMPERATURE_LN",
    "TEMPERATURE_ROOM",
    "TEMPERATURE_OTHER",
]

GENDER_CODES = ["MALE", "FEMALE", "OTHER", "UNKNOWN"]

FALLBACK_MATERIAL_TYPE = "Other"
FALLBACK_STORAGE_TEMPERATURE = "TEMPERATURE_OTHER"
