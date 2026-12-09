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

