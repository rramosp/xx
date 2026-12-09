"""Topic keyword lists for filtering papers from the EVE-ESA corpus.

Each topic has a list of regex patterns matched against paper titles.
Adding a new topic requires adding a keyword list and a registry entry.
"""

# ---------------------------------------------------------------------------
# Water keywords
# ---------------------------------------------------------------------------
WATER_KEYWORDS = [
    r"\bflood", r"\bdrought", r"\bprecipitat", r"\bhydrolog",
    r"\bwater\b", r"\bwatershed", r"\briver\b", r"\brain\b",
    r"\brainfall", r"\bocean", r"\blake\b", r"\bsea.level",
    r"\bwetland", r"\bsnow\b", r"\bglacier", r"\bcoastal\b",
    r"\binundation", r"\brunoff", r"\baquifer", r"\bgroundwater",
    r"\bmoisture", r"\bevapotranspir", r"\bstorm\b", r"\btyphoon",
    r"\bhurricane", r"\bcyclone", r"\btidal\b", r"\bestuar",
    r"\bsediment", r"\berosion", r"\bice\b", r"\bpermafrost",
    r"\bmangrove", r"\btide\b",
]

HYDROLOGY_KEYWORDS = [
    r"\bstreamflow", r"\bbaseflow", r"\breservoir", r"\bdam\b",
    r"\bpond\b", r"\blagoon", r"\bmarsh", r"\bswamp",
    r"\briparian", r"\bfluvial", r"\bcanal\b", r"\bdelta\b",
]

WATER_QUALITY_KEYWORDS = [
    r"\bturbidity", r"\beutrophic", r"\bsalinity",
    r"\birrigation", r"\bdesalinat", r"\bwastewater",
]

CRYOSPHERE_KEYWORDS = [
    r"\bsnowmelt", r"\bsnowpack", r"\biceberg",
    r"\bcryosphere", r"\bice.sheet", r"\bglacial\b", r"\bavalanche",
]

EXTREME_EVENT_KEYWORDS = [
    r"\btsunami", r"\bsurge\b", r"\bmonsoon",
    r"\bwaterlog", r"\bsubmerg", r"\blevee",
]

ALL_WATER_KEYWORDS = (
    WATER_KEYWORDS
    + HYDROLOGY_KEYWORDS
    + WATER_QUALITY_KEYWORDS
    + CRYOSPHERE_KEYWORDS
    + EXTREME_EVENT_KEYWORDS
)

# ---------------------------------------------------------------------------
# Wildfire keywords
# ---------------------------------------------------------------------------
FIRE_KEYWORDS = [
    r"\bwildfire", r"\bfire\b", r"\bburn\b", r"\bburned\b", r"\bburnt\b",
    r"\bblaze\b", r"\bcombustion",
]

FIRE_ECOLOGY_KEYWORDS = [
    r"\bfire.scar", r"\bburn.sever", r"\bfire.regime",
    r"\bpost.fire", r"\bfire.spread", r"\bfire.risk",
    r"\bfire.prone", r"\bfire.weather", r"\bfire.danger",
]

FIRE_REMOTE_SENSING_KEYWORDS = [
    r"\bburn.area", r"\bactive.fire", r"\bfire.detect",
    r"\bfire.radiat", r"\bsmoke.plume", r"\bfire.emission",
    r"\bchar\b", r"\bpyro",
]

FIRE_LAND_KEYWORDS = [
    r"\bdeforest.*fire", r"\bfire.*deforest",
    r"\bfire.*vegetation", r"\bvegetation.*fire",
    r"\bfire.*forest", r"\bforest.*fire",
]

ALL_FIRE_KEYWORDS = (
    FIRE_KEYWORDS
    + FIRE_ECOLOGY_KEYWORDS
    + FIRE_REMOTE_SENSING_KEYWORDS
    + FIRE_LAND_KEYWORDS
)

# ---------------------------------------------------------------------------
# Landslide keywords
# ---------------------------------------------------------------------------
LANDSLIDE_KEYWORDS = [
    r"\blandslide", r"\blandslip", r"\bmudslide", r"\bmudflow",
    r"\brockfall", r"\brockslide", r"\bdebris.flow", r"\bdebris.slide",
    r"\bslope.fail", r"\bslope.stabil", r"\bslope.instabil",
    r"\bmass.movement", r"\bmass.wasting",
]

LANDSLIDE_GEOMORPH_KEYWORDS = [
    r"\bscarp\b", r"\bslump\b", r"\bsolifluc",
    r"\bcreep\b", r"\bearth.flow", r"\brock.avalanche",
    r"\blateral.spread", r"\bsubsidence", r"\bcolluvium",
]

LANDSLIDE_TRIGGER_KEYWORDS = [
    r"\bslope.deform", r"\bground.deform",
    r"\bterrain.deform", r"\bsurface.displace",
    r"\bground.displace",
]

LANDSLIDE_RS_KEYWORDS = [
    r"\binsar.*slope", r"\binsar.*landslide",
    r"\blandslide.*susceptib", r"\blandslide.*hazard",
    r"\blandslide.*inventory", r"\blandslide.*map",
    r"\blandslide.*detect", r"\blandslide.*risk",
]

ALL_LANDSLIDE_KEYWORDS = (
    LANDSLIDE_KEYWORDS
    + LANDSLIDE_GEOMORPH_KEYWORDS
    + LANDSLIDE_TRIGGER_KEYWORDS
    + LANDSLIDE_RS_KEYWORDS
)

# ---------------------------------------------------------------------------
# Registry
# ---------------------------------------------------------------------------
_REGISTRY: dict[str, list[str]] = {
    "water": ALL_WATER_KEYWORDS,
    "wildfire": ALL_FIRE_KEYWORDS,
    "landslide": ALL_LANDSLIDE_KEYWORDS,
}


def get_keywords(topic: str) -> list[str]:
    """Return the keyword list for *topic*.

    Raises ``ValueError`` if the topic is not registered.
    """
    if topic not in _REGISTRY:
        raise ValueError(
            f"Unknown topic: {topic!r}. Available: {list(_REGISTRY.keys())}"
        )
    return _REGISTRY[topic]


def available_topics() -> list[str]:
    """Return all registered topic names."""
    return list(_REGISTRY.keys())
