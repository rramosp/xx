# GeoSTARS

## Installation

### Prerequisites

Install [Miniconda](https://docs.conda.io/en/latest/miniconda.html) and
[Poetry](https://python-poetry.org/docs/#installation).

### Setup

Create and activate the conda environment (provides Python 3.13 and
system-level dependencies):

```bash
conda env create -f environment.yaml
conda activate geostars
```

Install all Python dependencies with Poetry:

```bash
poetry install
```

To include development dependencies (linting, coverage, etc.):

```bash
poetry install --with dev
```

### Jupyter kernel

Register the environment as a Jupyter kernel (run inside the `geostars`
conda environment):

```bash
python -m ipykernel install --name geostars --user
```

### Environment variables

The MCP server and agent require credentials for Google Earth Engine and
(optionally) the Gemini API. Create a `.env` file in the project root:

```bash
# Path to a GEE service account JSON key file
export GEE_SERVICE_ACCOUNT_KEY=/path/to/your/gee-service-account-key.json

# Gemini API key (required for analyze_metadata and the ADK agent)
export GEMINI_API_KEY=your-gemini-api-key-here
```

See `.env.example` for a template.

Alternatively, if you are authenticated via `gcloud` Application Default
Credentials you can set `GEE_PROJECT` instead of a key file (see
`src/geostars/gee/auth.py` for the full auth cascade).

### Optional

Install [pre-commit](https://pre-commit.com/) by running the following command to automatically run code formatting and linting before each commit:

```bash
pre-commit install
```

If using pre-commit, each time you commit, your code will be formatted, linted, checked for imports, merge conflicts, and more. If any of these checks fail, the commit will be aborted.

## Adding a new package

Use Poetry to add dependencies:

```bash
poetry add <package>           # runtime dependency
poetry add --group dev <package>  # dev-only dependency
```

This updates `pyproject.toml` and `poetry.lock` automatically.
