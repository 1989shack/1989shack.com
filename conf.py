
# Configuration file for the Sphinx documentation builder.

import os
import sys

# -- Project information -----------------------------------------------------

project = "1989SHACK"
copyright = "2026, 1989SHACK"
author = "1989SHACK"

release = "1.0"

# -- General configuration ---------------------------------------------------

extensions = []

templates_path = ["_templates"]

exclude_patterns = [
    "_build",
    "Thumbs.db",
    ".DS_Store",
    ".git",
    ".github",
    "node_modules",
    "venv",
    ".venv",
]

root_doc = "index"

language = "en"

# -- HTML output -------------------------------------------------------------

html_theme = "alabaster"

html_title = "1989SHACK Documentation"

html_static_path = ["_static"]

html_theme_options = {
    "description": "Official technical documentation for 1989SHACK",
}
