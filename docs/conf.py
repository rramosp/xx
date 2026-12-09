"""Sphinx configuration for GeoSTARS documentation."""

import os
import sys

sys.path.insert(
    0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "src"))
)

project = "GeoSTARS"
author = "FDL ESL"
release = "0.0.1"

extensions = [
    "sphinx.ext.autodoc",
    "sphinx.ext.napoleon",
    "sphinx.ext.viewcode",
    "sphinx_autodoc_typehints",
]

html_theme = "furo"

autodoc_member_order = "bysource"
napoleon_google_docstrings = True
napoleon_numpy_docstrings = True

exclude_patterns = ["_build", "Thumbs.db", ".DS_Store"]
