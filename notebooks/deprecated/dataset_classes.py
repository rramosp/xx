"""
EO dataset / mission keyword groupings for question analysis.

Each key in ``dataset_classes`` is a canonical display name.  The
corresponding list contains lowercase keyword variants that, when found
in question text, count as a mention of that dataset/mission.

Patterns that start with ``\\b`` are treated as *regex* word-boundary
patterns (to avoid false positives such as "spot" matching "hotspot").
All other entries use plain substring matching.

``dataset_super_categories`` maps each canonical name to a broad type
for higher-level aggregation.
"""

dataset_classes = {
    # === Satellite Missions (Optical / Multispectral) ===
    "Landsat": ["landsat"],
    "Sentinel-2": ["sentinel-2", "sentinel 2"],
    "Sentinel-3": ["sentinel-3", "sentinel 3"],
    "MODIS": ["modis"],
    "VIIRS": ["viirs"],
    "AVHRR": ["avhrr"],
    "SPOT": [r"\bspot[\s-]\d", r"\bspot\b(?!\w)"],  # SPOT-5, SPOT 6, but not "hotspot"
    "WorldView": ["worldview"],
    "Pleiades": ["pleiades", "pléiades"],

    # === Satellite Missions (Radar / SAR) ===
    "Sentinel-1": ["sentinel-1", "sentinel 1"],
    "TerraSAR-X / TanDEM-X": ["terrasar", "tandem-x", "tandem x"],
    "COSMO-SkyMed": ["cosmo-skymed", "cosmo skymed"],
    "ALOS / PALSAR": ["alos", "palsar"],
    "Envisat": ["envisat"],
    "ERS": [r"\bers[\s-]?\d\b", r"\bers\b"],
    "RADARSAT": ["radarsat"],

    # === Elevation / Topography ===
    "SRTM": ["srtm"],
    "ASTER DEM": [r"\baster\b"],
    "LiDAR": ["lidar"],
    "CryoSat": ["cryosat"],

    # === Climate Reanalysis ===
    "ERA5": ["era5", "era-5"],
    "MERRA": ["merra"],
    "GLDAS": ["gldas"],

    # === Precipitation ===
    "GPM / IMERG": [r"\bgpm\b", "imerg"],
    "CHIRPS": ["chirps"],
    "GSMaP": ["gsmap"],
    "TRMM": ["trmm"],
    "CMORPH": ["cmorph"],

    # === Gravity / Hydrology ===
    "GRACE": ["grace"],
    "HydroSHEDS": ["hydrosheds", "hydroatlas"],

    # === Soil Moisture ===
    "SMAP": [r"\bsmap\b"],
    "SMOS": [r"\bsmos\b"],
    "ASCAT": ["ascat"],

    # === Atmospheric ===
    "Sentinel-5P": ["sentinel-5", "sentinel 5p"],

    # === Copernicus Services ===
    "Copernicus (generic)": ["copernicus"],

    # === Generic Observation Types ===
    "SAR (generic)": [r"\bsar\b"],
    "InSAR": ["insar", "interferometric sar", "interferogram"],
    "DEM (generic)": [r"\bdem\b", r"\bdtm\b"],
    "Altimetry": ["altimetry"],
}


dataset_super_categories = {
    # Optical / Multispectral missions
    "Landsat": "Optical Missions",
    "Sentinel-2": "Optical Missions",
    "Sentinel-3": "Optical Missions",
    "MODIS": "Optical Missions",
    "VIIRS": "Optical Missions",
    "AVHRR": "Optical Missions",
    "SPOT": "Optical Missions",
    "WorldView": "Optical Missions",
    "Pleiades": "Optical Missions",

    # Radar / SAR missions
    "Sentinel-1": "Radar / SAR Missions",
    "TerraSAR-X / TanDEM-X": "Radar / SAR Missions",
    "COSMO-SkyMed": "Radar / SAR Missions",
    "ALOS / PALSAR": "Radar / SAR Missions",
    "Envisat": "Radar / SAR Missions",
    "ERS": "Radar / SAR Missions",
    "RADARSAT": "Radar / SAR Missions",

    # Elevation / Topography
    "SRTM": "Elevation / Topography",
    "ASTER DEM": "Elevation / Topography",
    "LiDAR": "Elevation / Topography",
    "CryoSat": "Elevation / Topography",

    # Climate Reanalysis
    "ERA5": "Climate Reanalysis",
    "MERRA": "Climate Reanalysis",
    "GLDAS": "Climate Reanalysis",

    # Precipitation
    "GPM / IMERG": "Precipitation",
    "CHIRPS": "Precipitation",
    "GSMaP": "Precipitation",
    "TRMM": "Precipitation",
    "CMORPH": "Precipitation",

    # Gravity / Hydrology
    "GRACE": "Gravity / Hydrology",
    "HydroSHEDS": "Gravity / Hydrology",

    # Soil Moisture
    "SMAP": "Soil Moisture",
    "SMOS": "Soil Moisture",
    "ASCAT": "Soil Moisture",

    # Atmospheric
    "Sentinel-5P": "Atmospheric",

    # Copernicus Services
    "Copernicus (generic)": "Copernicus Services",

    # Generic Observation Types
    "SAR (generic)": "Generic Obs. Types",
    "InSAR": "Generic Obs. Types",
    "DEM (generic)": "Generic Obs. Types",
    "Altimetry": "Generic Obs. Types",
}
