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
    LANDSLIDE_KEYWORDS +
    LANDSLIDE_GEOMORPH_KEYWORDS +
    LANDSLIDE_TRIGGER_KEYWORDS +
    LANDSLIDE_RS_KEYWORDS
)