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

OCEANOGRAPHY_KEYWORDS = [
    r"\bmarine\b", r"\bcoral\b", r"\bbathymetr", r"\bsst\b",
]

ALL_WATER_KEYWORDS = (
    WATER_KEYWORDS
    + HYDROLOGY_KEYWORDS
    + WATER_QUALITY_KEYWORDS
    + CRYOSPHERE_KEYWORDS
    + EXTREME_EVENT_KEYWORDS
    # + OCEANOGRAPHY_KEYWORDS
)
