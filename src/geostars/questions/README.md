# Question Generation Pipeline

Generates, refines, and classifies Earth observation questions from the [EVE-ESA corpus](https://huggingface.co/datasets/eve-esa/corpus) of peer-reviewed papers.

Each generated question:
- Addresses a specific topic (water, wildfire, or landslide)
- Is bounded to a European region and specific dates
- Requires multiple satellite/EO datasets to solve
- Includes a citation to the source paper that verifies the answer

## Prerequisites

- A `GEMINI_API_KEY` environment variable (or a `.env` file at the project root)
- The EVE-ESA extended corpus as parquet files in `datasets/eve/corpus/`

## Quick Start

```bash
# Run the full pipeline for a topic
python -m geostars.questions run-all --topic water

# Or run each step individually
python -m geostars.questions generate --topic water
python -m geostars.questions refine --topic water
python -m geostars.questions classify --topic water
```

## Pipeline Stages

### Step 1: `generate` — Question Generation

Screens the EVE corpus for topic-relevant papers and generates structured EO questions.

1. Loads the EVE-ESA parquet corpus
2. Filters papers by title using topic-specific keyword patterns
3. Extracts abstracts (with fallback to first 3000 chars)
4. **Screens** each paper with a cheap Flash model (skip/suitable)
5. **Generates** a question from suitable papers with a Pro model
6. Exports results in multiple formats

```bash
python -m geostars.questions generate --topic water --max-papers 50
```

### Step 2: `refine` — Numerical Refinement

Refines each question into numerically verifiable sub-steps using the **full paper text** (not just the abstract).

Each sub-step has:
- A specific sub-question
- An expected numerical answer with units
- Uncertainty (if available in the paper)
- A direct quote from the paper as evidence

```bash
python -m geostars.questions refine --topic water
```

### Step 3: `classify` — Complexity Classification

Classifies each question (and each sub-question) across four dimensions:

| Dimension | Values |
|---|---|
| **Category** | `lookup`, `single_computation`, `temporal_analysis`, `spatial_analysis`, `cross_dataset`, `integrated_analysis` |
| **Reproducibility** | `easy`, `medium`, `hard` |
| **Ambiguity** | `sharp`, `moderate`, `ambiguous` |
| **Domain** | `general_rs`, `specialist` |

```bash
python -m geostars.questions classify --topic water
python -m geostars.questions classify --topic water --skip-sub-questions
```

## Data Layout

All EVE-related data lives under `datasets/eve/`:

```
datasets/
├── eve/
│   ├── corpus/                      # EVE-ESA extended corpus (parquet files)
│   │   ├── full_corpus.parquet      # Single-file version
│   │   └── split/                   # Sharded version (23 files)
│   ├── water_questions/             # Pipeline output for water topic
│   ├── wildfire_questions/          # Pipeline output for wildfire topic
│   └── landslide_questions/         # Pipeline output for landslide topic
├── hanze/                           # HANZE flood data (separate source)
└── ...
```

## Output Directory Structure

All outputs go to `datasets/eve/{topic}_questions/` (overridable with `--output-dir`):

```
datasets/eve/water_questions/
│
├── 01_generate/
│   ├── all_papers.json                 # Full results: questions + skips (resume file)
│   └── questions.jsonl                 # Clean questions only, one JSON per line
│
├── 02_refine/
│   ├── refined_v4.json                 # Full refined results (resume file, incl. thinking)
│   └── refined_v4.jsonl                # Clean refined questions (no thinking traces)
│
├── 03_classify/
│   ├── questions_v1_v4.json            # Question-level complexity classification
│   └── sub_questions_v1_v4.json        # Sub-question-level classification
│
└── questions/
    ├── q0001.json                      # Individual question (GeoQuestion-compatible)
    ├── q0002.json
    └── ...
```

### File Formats

**`questions.jsonl`** — one record per line:
```json
{
  "id": "q0001",
  "question": "What was the total flooded area in...",
  "topic": "water management",
  "region": "Po Valley, Italy, October 2020",
  "datasets_hint": "SAR imagery, precipitation, DEM, land cover",
  "verification": "The paper reports 450 km² of inundation...",
  "citation": "Smith et al. (2021). Flood mapping... https://doi.org/...",
  "source_paper": {"title": "...", "authors": "...", "year": 2021, "url": "..."}
}
```

**`refined_v{N}.json`** — list of refined questions (resume file with thinking traces):
```json
{
  "id": "q0001",
  "original_question": "...",
  "source_paper": {"title": "...", "authors": "...", "year": 2021, "url": "..."},
  "steps": [
    {
      "sub_question": "What was the peak precipitation in mm/day?",
      "expected_answer": "120",
      "uncertainty": "± 15",
      "units": "mm/day",
      "paper_evidence": "Peak rainfall of 120 mm/day was recorded..."
    }
  ],
  "final_qa": {
    "question": "Refined version of the question...",
    "answer": "The answer referencing the sub-steps..."
  }
}
```

**`questions_v{M}_v{N}.json`** — list of classifications:
```json
{
  "id": "q0001",
  "category": "temporal_analysis",
  "reproducibility": "medium",
  "ambiguity": "sharp",
  "domain": "specialist",
  "justification": "Requires multi-temporal SAR change detection..."
}
```

### Version Numbers

Output filenames include version tags to avoid overwriting results when prompts change:

- `v{N}` in refined files = `--question-version` (default: 4)
- `v{M}` in complexity files = `--complexity-version` (default: 1)

## CLI Reference

```
python -m geostars.questions <command> [options]
```

### Common Options (all commands)

| Flag | Description | Default |
|---|---|---|
| `--topic TOPIC` | **Required.** `water`, `wildfire`, or `landslide` | — |
| `--workers N` | Concurrent LLM workers | `9` |
| `--output-dir PATH` | Override output directory | `datasets/eve/{topic}_questions/` |

### `generate` Options

| Flag | Description | Default |
|---|---|---|
| `--corpus-dir PATH` | Path to EVE parquet files | `datasets/eve/corpus/` |
| `--max-papers N` | Limit papers to process (useful for testing) | all |
| `--screen-model MODEL` | Gemini model for screening | `gemini-3.1-flash-lite-preview` |
| `--generate-model MODEL` | Gemini model for generation | `gemini-3.1-pro-preview` |

### `refine` Options

| Flag | Description | Default |
|---|---|---|
| `--corpus-dir PATH` | Path to EVE parquet files | `datasets/eve/corpus/` |
| `--refine-model MODEL` | Gemini model for refinement | `gemini-3-pro-preview` |
| `--question-version N` | Version tag for output files | `4` |

### `classify` Options

| Flag | Description | Default |
|---|---|---|
| `--classify-model MODEL` | Gemini model for classification | `gemini-3.1-pro-preview` |
| `--question-version N` | Version of refined questions to load | `4` |
| `--complexity-version N` | Version tag for classification output | `1` |
| `--skip-sub-questions` | Skip per-sub-step classification | off |

## Programmatic Usage

```python
from geostars.questions import GenerateConfig, generate_questions

config = GenerateConfig.from_topic("water", max_papers=10)
results = generate_questions(config)

# Or refine/classify
from geostars.questions import RefineConfig, refine_questions
config = RefineConfig.from_topic("water")
refined = refine_questions(config)
```

## Resumability

All stages are resumable. If the process is interrupted, rerunning the same command will skip already-processed items and continue from where it left off. Progress is saved after every individual result.

## Adding a New Topic

To add a new topic (e.g., `earthquake`), you need to edit two files:

### 1. Add keywords to `keywords.py`

Add a keyword list and register it:

```python
# At the end of the keyword lists section:
EARTHQUAKE_KEYWORDS = [
    r"\bearthquake", r"\bseismic", r"\btectonic",
    # ... add regex patterns that match paper titles
]

# Add to the registry dict:
_REGISTRY: dict[str, list[str]] = {
    "water": ALL_WATER_KEYWORDS,
    "wildfire": ALL_FIRE_KEYWORDS,
    "landslide": ALL_LANDSLIDE_KEYWORDS,
    "earthquake": EARTHQUAKE_KEYWORDS,  # <-- add this
}
```

### 2. Add topic-specific prompt points to `prompts.py`

Add an entry to the `_TOPIC_POINTS` dict. These are the bullet points injected into
the question generation prompt to guide the LLM on what themes are relevant:

```python
_TOPIC_POINTS: dict[str, str] = {
    # ... existing topics ...
    "earthquake": (
        "   - earthquake impact assessment\n"
        "   - earthquake-related disaster management\n"
        "   - seismic hazard and ground deformation monitoring\n"
    ),
}
```

### 3. Run the pipeline

```bash
python -m geostars.questions run-all --topic earthquake
```

This will create `datasets/eve/earthquake_questions/` with the full directory structure.

No changes are needed to `config.py`, `corpus.py`, `generate.py`, `refine.py`, `classify.py`,
or any other module — they are all topic-agnostic.

## Module Structure

```
src/geostars/questions/
    __init__.py          # Public API
    __main__.py          # python -m entry point
    cli.py               # argparse CLI
    config.py            # Dataclass configs (GenerateConfig, RefineConfig, ClassifyConfig)
    corpus.py            # Corpus loading, filtering, abstract extraction
    prompts.py           # All LLM prompt templates
    parsers.py           # XML response parsing
    keywords.py          # Topic keyword lists and registry
    reference_data.py    # EO dataset/unit classification data
    generate.py          # Step 1: screening + question generation
    refine.py            # Step 2: numerical refinement
    classify.py          # Step 3: complexity classification
    runner.py            # Shared concurrent execution engine
```
