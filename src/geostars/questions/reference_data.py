"""Consolidated reference data for the question complexity analysis pipeline.

Contains EO dataset/mission keyword groupings (``dataset_classes``),
their super-category mapping (``dataset_super_categories``), unit
classification data (``unit_classes``), and a helper function
(``count_datasets``) that scans free text for known dataset mentions.
"""

import re

# ---------------------------------------------------------------------------
# EO dataset / mission keyword groupings
# ---------------------------------------------------------------------------
# Each key is a canonical display name.  The corresponding list contains
# lowercase keyword variants that, when found in question text, count as a
# mention of that dataset/mission.
#
# Patterns that start with ``\b`` are treated as *regex* word-boundary
# patterns (to avoid false positives such as "spot" matching "hotspot").
# All other entries use plain substring matching.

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


# ---------------------------------------------------------------------------
# Super-category mapping
# ---------------------------------------------------------------------------
# Maps each canonical dataset name to a broad type for higher-level
# aggregation.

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


# ---------------------------------------------------------------------------
# Unit classification
# ---------------------------------------------------------------------------

unit_classes = {
    # === Spatial ===
    "length": [
        "length", "mm", "cm", "m", "km", "nm", "µm", "micrometers",
        "meter", "meters", "meters (m)", "millimeters (mm)",
        "m a.s.l.", "m.a.s.l.", "m above sea level", "meters above sea level (m.a.s.l.)",
        "m a.m.s.l.", "m absl", "m above mean sea level", "m below sea level",
        "m nap", "m odn", "m zmps", "m taw", "m dvr90", "m z.h.", "m (seaward)",
        "meters (asl)", "meters (a.m.s.l.)", "river kilometers", "river km",
    ],
    "area": [
        "area", "hectares", "hectares (ha)", "ha", "km²", "m²", "acres",
        "million ha", "million km²", "10^3 km^2",
        "km² and %", "ha and %", "km²; %", "hectares and percentage",
        "hectares and percent", "thousands of hectares",
    ],
    "volume": [
        "volume", "km³", "hm³", "mm³", "gl",
        "million m³", "million cubic meters", "cubic metres",
        "thousand cubic meters", "10⁶ m³", "10^6 m^3",
        "million cubic meters (10^6 m^3)", "mm³ (million cubic meters)",
        "km³ w.e.",
    ],

    # === Time & Date ===
    "time": [
        "time", "utc", "utc hours", "local time (lt)",
        "hours and minutes", "time of day",
        "datetime (utc)", "date/time", "date/time utc", "date/time (utc)",
        "6-hour intervals",
    ],
    "timerange": [
        "timerange", "month", "weeks", "season", "seasons", "decade",
        "season/year", "month/year", "year intervals",
        "reporting periods", "calendar periods", "winter season",
        "days per season", "days per year", "days/year",
        "days per decade", "days per warm season",
        "months per year", "hydrological year", "mass balance year",
        "agricultural years", "years (winters)", "consecutive days",
        "days", "years",
    ],
    "date": [
        "date", "dates", "date range", "date (month year)", "month year",
        "date (day month year)", "date (dd.mm.yyyy)", "date (dd/mm/yyyy)",
        "date (dd month yyyy)", "date (dd-mm-yyyy)", "date (yyyy-mm-dd)",
        "date (month)", "date (yyyymmdd)", "date (month/year)", "date (month yyyy)",
        "date (month day)", "date (utc)", "date (approximate)", "date (season/year)",
        "date (day/month/year)", "date (day month)", "date (iso 8601)", "date (2018)",
        "dates (day month year)", "dates (dd month yyyy)", "dates (day/month)",
        "dates (day month)", "dates (dd month)", "dates (yyyy-mm-dd)",
        "dates (mm/dd/yyyy)", "dates (dd.mm.yyyy)", "dates (dd/mm/yyyy)",
        "dates (month/year)", "dates (months)", "dates (month year)",
        "dates (annual)", "dates (approximate)", "dates (1999)", "dates (2001)",
        "dates in june 2008", "yyyy-mm-dd", "iso date",
        "day of year", "day of year (doy)", "doy", "doy range", "day of year / date",
        "day of month (august 2015)", "day of month (june 2017)",
        "day of october", "day of november", "day",
        "month name", "month (name)", "month (calendar)", "month number (march)",
        "quarter/year", "dates (day month)", "date (dd month yyyy)",
    ],

    # === Core Physical ===
    "temperature": [
        "temperature", "°c", "k", "kelvin", "kelvin (k)", "degrees celsius",
        "degree-days", "degree-days (°c d)", "degree-days (degrees celsius)",
        "gdd (°c day)", "degree days", "°c·d",
    ],
    "pressure": [
        "hpa", "kpa", "mbar", "pa",
        "hpa h⁻¹", "hpa per 100 km", "hpa (per 24 hours)", "hpa per unit index",
    ],
    "mass": [
        "kg", "tonnes", "tons", "gigatonnes", "gt",
        "metric tonnes (mt)", "megatons (mt)",
        "1000 tons", "million tons (10^6 tons)",
        "tgc", "tgc (teragrams of carbon)", "tg c", "pgc",
        "kg/m²", "kg m⁻²", "kg m^-2",
    ],
    "density": [
        "kg m⁻³", "kg m^-3", "g/cm³",
    ],

    # === Percentage / Fraction ===
    "percentage": [
        "%", "% per decade", "% per year", "% yr⁻¹", "% a⁻¹",
        "% °c⁻¹", "% per degree", "% per 100 m", "% per 100m", "% km⁻¹",
        "% per 10 years", "% units per decade",
        "% points", "percentage points", "% (percentage points)", "percentage",
        "% and percentage points", "% probability",
        "% above normal", "% contribution", "% increase", "% (relative change)",
        "% (anomaly percentage)", "% (upper limit)", "% (lower)", "% (coefficient value)",
        "% (coverage)", "% (percentage of total area)", "% of basin area",
        "% of total runoff", "% of total pot days", "% of total vineyard area",
        "% of vegetated pixels", "% of arable area", "% of districts",
        "% of catchments", "% of 1961-1990 average", "% of the daily mean",
        "% of the mean", "% of long-term average",
        "percentage above median", "% day^-1", "% (volumetric)", "%vol", "vol. %",
        "% sic/decade", "% (or factor of 2)", "% year⁻¹",
        "percentage units (absolute albedo)",
        "percentile", "th percentile", "percentile (0-1 range)",
    ],

    # === Rates ===
    "velocity": [
        "length/time", "m/s", "m s⁻¹", "m s^-1",
        "cm/s", "cm s⁻¹", "km/h", "km h⁻¹", "knots", "mm s^-1",
    ],
    "length/time (velocity)": [
        "m a⁻¹", "m/yr", "m yr⁻¹", "m/y", "m y⁻¹", "m year⁻¹",
        "m/day", "m d⁻¹", "m day⁻¹", "m/month",
        "m a^-1", "m yr^-1", "m/a", "meters per year",
        "cm/year", "cm/yr", "cm yr⁻¹", "cm year^-1", "cm per year",
        "cm d⁻¹", "cm per decade", "cm/10 years",
        "mm yr⁻¹", "mm yr^-1", "mm a⁻¹", "mm a-1",
        "mm·year⁻¹", "mm / year", "mm y⁻¹", "mm/y",
        "mm decade⁻¹", "mm per decade", "mm/decade",
        "mm yr⁻¹ per 35 years",
        "m/yr²", "m yr^-2", "m a⁻²", "m a^-1 per year",
        "m a⁻¹ per degree of slope",
    ],
    "precipitation_rate": [
        "mm/day", "mm/h", "mm d⁻¹", "mm h⁻¹", "mm day⁻¹",
        "mm d^-1", "mm h^-1", "mm·day⁻¹", "mm/d", "mm/week",
        "mm/month", "mm month⁻¹", "mm month-1",
        "mm/hr", "mm/3 h", "mm/5 min", "mm/10 min", "mm min⁻¹",
        "mm 24 h⁻¹", "mm per 30 min", "mm per month",
        "mm d⁻¹ km⁻¹", "mm d⁻¹ (20 yr)⁻¹",
        "mm per unit index", "mm per unit nao index",
        "mm/°c", "mm/year²",
        "10^3 mm d^-1",
        "l/m² (mm)", "l/m² (or mm)", "liters per square meter", "l m⁻² day⁻¹",
    ],
    "flow_discharge": [
        "m³/s", "m³ s⁻¹", "m³·s⁻¹", "m^3 s^-1",
        "m³ s⁻¹ km⁻²", "m³ s⁻¹ decade⁻¹",
        "l s⁻¹ km⁻² decade⁻¹", "l/s per decade",
        "m³/year", "m³/annum", "hm³/year",
        "km³ yr⁻¹", "km³/year", "km³ a⁻¹", "km³ yr⁻¹ w.e.",
        "million m³ year⁻¹", "thousand m³/year",
        "million cubic meters per year (10^6 m^3 a^-1)",
        "mcm year⁻¹", "mm³/year", "million m³/year",
        "m³/km²/year", "m³/ha", "m³/ha/year",
        "m³/m²/a", "m³/m/a", "m³/m²", "m³/m", "m³/usd", "m³ t⁻¹",
    ],
    "mass_flux": [
        "gt yr⁻¹", "gt a⁻¹", "gt year⁻¹", "gt/yr",
        "gt a⁻¹ decade⁻¹", "gt yr⁻²",
        "kg m⁻² s⁻¹ yr⁻¹", "kg m⁻² s⁻¹ °c⁻¹",
        "kg m⁻¹ s⁻¹", "kg s⁻¹ m⁻¹", "kg s^-1 m^-1",
        "kg year^-1", "kg ha⁻¹", "mg ha⁻¹",
        "mt yr^-1", "t yr⁻¹", "pg c yr⁻¹", "gt c year⁻¹",
    ],
    "temperature_trend": [
        "°c/decade", "°c per decade", "°c decade⁻¹", "°c dec⁻¹",
        "°c per 10 years", "k/decade", "k per decade",
        "°c/year", "°c yr⁻¹", "°c a^-1",
        "°c/time step (day)", "°c km⁻¹",
        "k (20 yr)⁻¹", "k m⁻¹ d⁻¹", "k m^-1", "k/h",
    ],
    "area_rate": [
        "km² yr⁻¹", "km² decade⁻¹", "km² a⁻¹", "km² per decade",
        "km², km²/yr", "km² increase",
        "10^6 km² per decade", "million km² per decade",
        "10^3 km² yr^-1", "10^3 km^2 decade^-1",
        "ha/year", "ha yr^-1", "ha year⁻¹",
        "m² a⁻¹", "m²/year", "m^2/year",
    ],

    # === Concentration ===
    "concentration": [
        "mg/l", "mg l⁻¹", "mg·l⁻¹", "µg/l", "µg l⁻¹", "µg l-1", "µg l^-1",
        "mg/m³", "mg m⁻³", "mg m^-3", "mg-chl m⁻³",
        "g/m³", "g m^-3", "g l^-1",
        "mg m⁻³ per year", "mg/m³/year", "mg m⁻³ (integrated)",
        "µg l-1 yr-1", "mg l^-1 yr^-1", "mg km⁻² year⁻¹",
        "psu", "dimensionless (psu)",
        "ng g^-1", "ng ml⁻¹", "g kg⁻¹",
        "mmol n m⁻² d⁻¹", "mgp-po4 l-1",
        "%, µg l⁻¹",
    ],

    # === Energy / Radiation ===
    "energy_radiation": [
        "w m⁻²", "w/m²", "w m^-2",
        "mj m⁻² d⁻¹", "mj/m²", "mj m^-2", "kj m^-2",
        "kj/m² mm/h", "j/kg", "j kg⁻¹", "gw",
    ],

    # === Soil / Moisture ===
    "soil_moisture": [
        "m³/m³", "m³ m⁻³", "m³m⁻³", "m^3 m^-3", "m^3/m^3", "m³·m⁻³",
        "cm³/cm³", "cm³ cm⁻³",
        "fraction (0-1)", "fraction (0.0-1.0)",
        "sic fraction (0-1)", "fractional snow cover (0-1)",
    ],

    # === Glaciology ===
    "glaciology": [
        "m w.e.", "m w.e. a⁻¹", "m w.e. year⁻¹", "m w.e. yr⁻¹",
        "m w.e. a^-1", "m w.e. (meters water equivalent)", "m w.eq.",
        "m w.e. a⁻²", "m w.e. a⁻¹ °c⁻¹",
        "mm w.e.", "mm w.e. a⁻¹", "mm w.e. yr⁻¹",
        "mm w.e. (water equivalent)", "mm w.e. °c⁻¹",
        "cm w.e. yr⁻¹", "m ice year⁻¹",
        "gigatonnes per decade",
    ],

    # === Productivity / Carbon ===
    "productivity_carbon": [
        "g c m⁻²", "g c m⁻² yr⁻¹", "gc m⁻² y⁻¹", "g c m^-2 yr^-1",
        "gc m^-2 d^-1", "g c m⁻² per decade",
        "mol c m⁻² y⁻¹", "gg c y⁻¹",
        "g m⁻²", "g m⁻² y⁻¹", "g m⁻² d⁻¹",
        "kg co2 m-2", "kg co2 m^-2 yr^-1",
        "mg co2-eq ha-1 yr-1", "mt co2-eq",
        "µmol co2 m-2 s-1", "micromole co2 m^-2 s^-1",
        "mg m⁻²", "mg ch4 m-2 h-1", "t m⁻²",
    ],

    # === Crop Yield / Erosivity ===
    "crop_yield": [
        "t/ha", "t/ha/year", "t ha⁻¹", "t ha⁻¹ yr⁻¹", "t ha⁻¹ y⁻¹",
        "t ha⁻¹ year⁻¹", "t ha-1 yr-1", "t/ha per year",
        "tonnes/hectare/year", "t/ha/year; ratio", "q/ha",
    ],
    "erosivity": [
        "mj·mm·ha⁻¹·h⁻¹·y⁻¹", "mj·mm·ha⁻¹·h⁻¹·season⁻¹",
        "mj·mm·ha⁻¹·h⁻¹·year⁻¹",
        "mj mm ha⁻¹ h⁻¹ year⁻¹", "mj mm ha⁻¹ h⁻¹ yr⁻¹",
        "mj mm ha^-1 h^-1 yr^-1", "mj mm ha⁻¹ h⁻¹",
        "mj mm ha⁻¹ h⁻¹ month⁻¹", "mj/ha/h", "mj ha⁻¹ h⁻¹",
        "mj mm/ha h yr",
        "t ha h ha⁻¹ mj⁻¹ mm⁻¹", "t ha h mj⁻¹ mm⁻¹", "cm mj⁻¹",
    ],

    # === Dimensionless / Statistical ===
    "dimensionless": [
        "dimensionless", "dimensionless ratio", "unitless",
        "dimensionless (ratio)", "ratio (dimensionless)",
        "dimensionless factor", "dimensionless (factor)",
        "factor", "factor (dimensionless)", "factor (dimensionless ratio)",
        "ratio", "unitless ratio", "fraction", "fraction (dimensionless)",
        "fraction (unitless)", "dimensionless (-)",
        "dimensionless (parameters)", "dimensionless (empirical parameters)",
        "dimensionless constants", "dimensionless coefficient",
        "dimensionless (standardized coefficient)", "dimensionless statistic",
        "factor (ratio)", "factor (multiplier)", "fold", "fold (factor)", "fold reduction",
        "times (ratio)", "times (relative factor)", "times larger (ratio)",
        "reflectance (unitless)", "dimensionless (reflectance)", "dimensionless reflectance",
        "unitless (albedo)", "dimensionless (albedo)",
        "unitless (reflectance)", "unitless (toa reflectance)",
        "standard deviation", "standard deviations",
        "standard deviations (z-score)", "standard deviations (σ)",
        "dimensionless (standard deviations)", "dimensionless (z-score)",
        "standardized units", "standardized units (z-score)",
        "unitless coefficients", "unitless (standardized coefficient)",
        "dimensionless (normalized metric)", "dimensionless (0-100 scale)",
        "dimensionless (sum)", "dimensionless (intensity)",
        "dimensionless (or m implicitly)",
        "unitless factor", "unitless slope", "dimensionless slope",
        "n/a", "model parameters",
    ],
    "index": [
        "index value", "dimensionless index", "dimensionless (index value)",
        "dimensionless index value", "index value (dimensionless)",
        "index value (unitless)", "unitless (index value)", "unitless index value",
        "dimensionless index (0-1)", "dimensionless (index)", "dimensionless (index 0-1)",
        "unitless (index)", "index units (dimensionless)",
        "index value per year", "dimensionless index value per year",
        "change in index value per year", "index value (percentile)",
        "unitless (ndvi)", "ndvi unitless", "ndvi index value", "ndvi (unitless)",
        "ndvi units", "ndvi units (dimensionless)", "ndvi.days",
        "unitless (evi)", "unitless index (ndti)",
        "fapar (dimensionless index)",
        "dimensionless (spi value)", "dimensionless (spi)",
        "dimensionless (spei sum)", "spei units", "spei units (dimensionless)",
        "spei index value / months", "sc-pdsi value", "sri units per year",
        "dimensionless (sti)", "swei",
        "dimensionless (etrf)", "dimensionless (fsc)",
        "dimensionless (sal score)", "dimensionless (di value)",
        "dimensionless (auc)", "dimensionless (euclidean distance score)",
        "dimensionless (rate 0-1)", "dimensionless (skill score)",
        "dimensionless ratio (0-1)", "dimensionless (m²/m²)",
        "forel-ule index value", "fui units (dimensionless index)",
        "tsi units (dimensionless)", "tsi unit",
        "similarity index (dimensionless)", "pdi units",
        "index value (1-4 scale)", "index units (sum of absolute values)",
        "kappa coefficient", "unitless (importance score)",
        "unitless (richness index)", "unitless (evenness index)",
        "unitless (scaled magnitude)", "unitless index",
        "points (tsyganov scale)", "index names", "index number",
    ],
    "correlation": [
        "dimensionless (correlation coefficient)", "dimensionless (r)",
        "dimensionless (r²)", "dimensionless (r-squared)", "dimensionless ($r^2$)",
        "dimensionless (r-value)", "dimensionless (pearson r)",
        "dimensionless (pearson correlation)", "dimensionless correlation coefficient",
        "correlation coefficient", "correlation coefficient (r)",
        "correlation coefficient (unitless)", "pearson correlation coefficient (r)",
        "unitless (correlation coefficient)", "unitless (pearson correlation)",
        "unitless correlation coefficient", "unitless ($r^2$)", "unitless (r²)",
        "r² (dimensionless)", "dimensionless (correlation)",
        "dimensionless (p-value)", "p-value", "probability value",
        "probability", "probability (0-1)",
        "unitless (f1-score)", "unitless (f1 score)", "unitless (f1-score difference)",
        "dimensionless (f1 score)",
        "kendall's tau", "unitless (kendall's tau)",
        "statistical significance", "significance status", "boolean/significance",
    ],
    "count": [
        "count", "events", "images", "scenes", "pixels",
        "stations", "glaciers", "catchments", "municipalities",
        "properties", "landslides", "people", "cells", "samples",
        "records", "buildings", "gauges", "basins", "sub-basins",
        "clusters", "sites", "episodes", "pairs", "observations",
        "measurements", "lakes", "reservoirs", "barriers", "breaches",
        "surges", "cyclones", "storms", "beaches", "salt pans",
        "plots", "nodes", "individuals", "plants", "ships",
        "casualties", "deaths", "rain gauges", "weather stations",
        "stretches", "fire events", "rain events", "flood polygons",
        "housing units", "neighborhoods", "counties", "glacier entities",
        "match-up cases", "dekads", "people (customers)",
        "count (areas)", "count (events)", "count (stations)",
        "count (measurement points)", "count (point features)", "count (pairs)",
        "count (minimum)", "count (counties)", "count (basins)",
        "count (winters)", "count (events) and years",
        "count (events per 30 years)", "count of districts",
        "count per year", "events per year", "events per season",
        "events per decade", "events per year per 1000 km²",
        "events/km²", "storms per year", "flashes per hour",
        "landslides/km²", "ridges/km", "trees/ha",
        "stations per km²", "people/km²", "people per square kilometer",
        "integer", "integer count",
    ],

    # === Direction / Angle ===
    "degrees_angle": [
        "degrees", "degree", "radians",
        "degrees north", "degrees east", "degrees west",
        "degrees longitude", "degrees latitude", "degrees latitude/longitude",
        "degrees (coordinates)", "degrees (wgs84)", "degrees (dms)",
        "degrees/minutes/seconds", "degrees/minutes",
        "degrees minutes seconds", "degrees minutes seconds (dms)",
        "degrees, minutes, seconds", "degrees, minutes, seconds (wgs84)",
        "decimal degrees", "coordinates in decimal degrees",
        "coordinates (latitude/longitude)", "degrees coordinates",
        "degrees latitude, degrees longitude",
        "degrees north, degrees east", "degrees north, degrees west",
        "°n", "° e", "° n",
    ],
    "direction": [
        "cardinal direction", "cardinal directions", "cardinal direction sector",
        "cardinal direction / location", "cardinal direction change",
        "direction", "direction of change", "directional trend",
        "trend direction", "trend direction (text)", "sign (trend direction)",
        "aspect", "phase (circulation direction)", "circulation mode",
        "hydrographic side", "side",
    ],

    # === Instrument / Signal ===
    "decibels": ["db", "dbz", "db/degree", "db (underestimation)"],
    "turbidity": ["fnu", "ftu", "ntu", "ftu decade⁻¹"],
    "frequency": ["ghz", "hz"],

    # === Binary / Sign ===
    "binary_sign": [
        "binary (yes/no)", "boolean (yes/no)", "boolean",
        "presence/absence", "sign", "sign (+/-)", "sign (+)",
        "sign (correlation)", "sign (upwelling index)",
        "binary (positive/negative)", "binary state (past/future)",
        "correlation direction", "bias direction", "deviation direction",
    ],

    # === Categorical / Qualitative ===
    "categorical": [
        "classification", "region name", "region", "region names",
        "location name", "location names", "location", "locations",
        "place name", "site name", "zone name",
        "country name", "country names", "municipality name",
        "geographic feature name", "geographic feature names",
        "geographic names", "geographic sub-regions", "geographic regions",
        "physiographic regions",
        "topographic feature", "topographic classification", "topographic names",
        "river names", "river name", "glacier names",
        "catchment name", "basin identifier",
        "product name", "dataset name", "project name", "name",
        "category", "category name", "variable name", "variable names",
        "land cover class", "land use class", "forest type",
        "crop type", "crop types", "vegetation categories",
        "biome name", "tree species category", "soil texture class",
        "morphological type", "regime type", "landscape classification",
        "classification code", "classification codes", "clc codes", "clc class codes",
        "qualitative comparison", "qualitative state", "qualitative trend",
        "qualitative conclusion", "qualitative relationship",
        "qualitative signal (drought/wet)", "qualitative (direction)",
        "model type", "distribution name", "event type",
        "synoptic class", "synoptic configuration",
        "teleconnection pattern", "meteorological condition",
        "phenological state", "phenological phase",
        "precipitation component", "wind component",
        "tidal condition", "tidal phase", "tidal phases",
        "salinity classification (qualitative)",
        "lithostratigraphic units", "stream order",
        "processing level", "polarization (text)", "polarization (vv or vh)",
        "satellite platform", "season code", "season (jas)", "season (june-august)",
        "regime ids", "dgg node id", "mgrs tile id", "bridge ids",
        "alphanumeric id", "version id", "composite numbers",
        "rank", "rank (ordinal)", "rank (1 = most severe)",
        "rank (1 being wettest)", "rank (wettest)", "rank (count)",
        "mass balance state", "trend status", "status", "condition",
        "cva level classification", "administrative unit", "administrative names",
        "sector", "geographic sector", "spatial zone",
        "storm labels", "scenarios", "classes",
    ],

    # === Catch-all ===
    "other": [
        # mixed/compound units, currency, exotic units, etc.
        "date, meters", "date; mm", "°c, mm", "cm, degrees",
        "days, mm", "mm, year", "mm and m", "m, h",
        "w m⁻² and m s⁻¹", "m s⁻¹; mm h⁻¹",
        "months; % of france area", "months; date",
        "years; degrees", "km²; m a.s.l.",
        "ha, m a.s.l.", "m a.s.l., ha",
        "m⁻¹", "m² m⁻¹", "m²s⁻¹", "m²/s",
        "ohm-m", "pvu", "nm s⁻²",
        "chf", "eur m⁻³ year⁻¹", "million eur year⁻¹", "million euro",
        "permille (%o)", "years b.p.", "year (ce)",
        "days/°c", "days per °c", "days/100 m", "days per 100 m",
        "days/10 years", "days per degree latitude", "days per degree longitude",
        "degrees / km", "km/km²", "m/km",
        "K / (m³m⁻³)", "s/m^(1/3)", "gpm",
        "sr⁻¹", "sr^-1", "mw cm⁻² µm⁻¹ sr⁻¹",
        "cm mbar⁻¹", "points/m²",
        "hours per summer", "hours/decade",
        "band numbers", "bands; meters",
        "wavelength (nm) and index value (dimensionless)",
        "wavelength (µm)", "wavelength in cm; years",
        "m² m⁻²", "m²/m²", "m²/m² (lai)",
        "mmol h₂o m⁻² s⁻¹",
    ],
}


# ---------------------------------------------------------------------------
# Helper function
# ---------------------------------------------------------------------------

def count_datasets(text: str) -> set[str]:
    """Return the set of canonical dataset names mentioned in *text*.

    For each dataset in ``dataset_classes``, check whether any of its
    keywords appear in the (lowercased) text.  Keywords starting with
    ``\\b`` are treated as regex word-boundary patterns; all others use
    plain case-insensitive substring matching.
    """
    text_lower = text.lower()
    found: set[str] = set()
    for name, keywords in dataset_classes.items():
        for kw in keywords:
            if kw.startswith(r"\b"):
                # regex word-boundary pattern
                if re.search(kw, text_lower):
                    found.add(name)
                    break
            else:
                if kw in text_lower:
                    found.add(name)
                    break
    return found
