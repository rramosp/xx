"""Prompt templates for the question generation pipeline.

All prompts are preserved verbatim from the original notebooks.
Templates use ``{placeholder}`` style formatting.
"""

# ---------------------------------------------------------------------------
# Topic-specific prompt fragments
# ---------------------------------------------------------------------------
_TOPIC_POINTS: dict[str, str] = {
    "water": (
        "   - water management\n"
        "   - water-related disaster management\n"
        "   - water-related climate events such as floods and storms\n"
    ),
    "wildfire": (
        "   - wildfire management\n"
        "   - wildfire-related disaster management\n"
    ),
    "landslide": (
        "   - landslide management\n"
        "   - landslide-related disaster management\n"
        "   - landslide-related climate events such as heavy rainfall and earthquakes\n"
        "   - landslide impact\n"
    ),
}


def get_topic_points(topic: str) -> str:
    """Return the topic-specific bullet points for the generation prompt."""
    if topic not in _TOPIC_POINTS:
        # Fallback for unknown topics
        return (
            f"   - {topic} management\n"
            f"   - {topic}-related disaster management\n"
        )
    return _TOPIC_POINTS[topic]


# ---------------------------------------------------------------------------
# Step 1: Screening prompt (cheap Flash model)
# ---------------------------------------------------------------------------
SCREENING_PROMPT = """\
You are an expert Earth observation scientist. Evaluate whether the following
paper excerpt could be used to generate an Earth observation question that:

1. Addresses {topic} management, {topic}-related disasters, or {topic}-related climate events
2. Is bounded to a specific region in EUROPE with specific dates
3. Can be answered using publicly available satellite/geospatial datasets
4. Has findings that can verify the answer

--- PAPER ---
Title: {title}
Authors: {authors}
Year: {year}
URL: {url}

Excerpt:
{context}
--- END PAPER ---

Respond with ONLY one of these two options:
- SUITABLE: if the paper meets all criteria above
- SKIP: <reason> if the paper does NOT meet the criteria (e.g., not about Europe,
  not water-related, no verifiable EO findings)
"""


def build_screening_prompt(row: dict, topic: str) -> str:
    """Build a screening prompt for a single paper row."""
    return SCREENING_PROMPT.format(
        topic=topic,
        title=row["title"],
        authors=row["authors"],
        year=row["year"],
        url=row["url"],
        context=row["context"],
    )


# ---------------------------------------------------------------------------
# Step 1: Question generation prompt (quality Pro model)
# ---------------------------------------------------------------------------
QUESTION_GENERATION_PROMPT = """\
You are an expert Earth observation scientist. You are given the title, authors,
URL, and an excerpt from a peer-reviewed paper. Your task is to create ONE Earth
observation question that can be solved using publicly available satellite and
geospatial datasets.

The question MUST satisfy ALL of the following constraints:

1. TOPIC: The question must address one of these themes:
{topic_points}

2. REGION & TIME: The question must be bounded to a specific region in Europe
   and to specific dates or time periods.

3. COMPLEXITY: Answering the question should require combining several
   satellite/geospatial datasets, performing calculations between them, and
   obtaining intermediate results.

4. DATASET AGNOSTICISM: The question must NOT explicitly mention Google Earth
   Engine, specific dataset catalogue identifiers, or any particular platform.
   It must read as a scientific question solvable with publicly available EO data.

5. VERIFICATION: The answer to the question must be verifiable from the findings
   of the provided paper. Include a brief explanation of which finding in the
   paper supports the answer.

Note we are not interested in questions relating to the performance of ML models.

If the paper is NOT relevant to {topic} topics in Europe, or its findings cannot
ground a question meeting the above constraints, respond ONLY with:
<SKIP>reason for skipping</SKIP>

Otherwise, respond with the following XML structure:

<QUESTION>The generated Earth observation question</QUESTION>
<TOPIC>Which of the three themes this addresses</TOPIC>
<REGION>The specific European region and time period</REGION>
<DATASETS_HINT>A description of what types of satellite/geospatial datasets
would be needed (e.g. optical imagery, SAR, precipitation, DEM, land cover)
without naming specific catalogue IDs</DATASETS_HINT>
<VERIFICATION>How the paper's findings verify the answer</VERIFICATION>
<CITATION>{{authors}} ({{year}}). {{title}}. {{url}}</CITATION>

--- PAPER ---
Title: {title}
Authors: {authors}
Year: {year}
URL: {url}

Excerpt:
{context}
--- END PAPER ---
"""


def build_generation_prompt(row: dict, topic: str) -> str:
    """Build a question generation prompt for a single paper row."""
    return QUESTION_GENERATION_PROMPT.format(
        topic=topic,
        topic_points=get_topic_points(topic),
        title=row["title"],
        authors=row["authors"],
        year=row["year"],
        url=row["url"],
        context=row["context"],
    )


# ---------------------------------------------------------------------------
# Step 2: Refinement prompt (full paper text)
# ---------------------------------------------------------------------------
REFINEMENT_PROMPT = """\
You are an expert Earth observation scientist. You are given the full text of a
peer-reviewed paper and an Earth observation question that was generated from it.

Your task is to refine this question by identifying **numerically verifiable
sub-steps** grounded in the paper's actual findings. Each sub-step must have a
concrete numerical answer that could, in principle, be verified using satellite
or geospatial data.

Instructions:
1. Read the full paper carefully.
2. Identify numerically verifiable sub-steps with concrete values from the paper: percentages, areas, dates, thresholds, counts, rates, indices, or other quantitative results.
3. For each sub-step provide the following:
   - sub-question,
   - expected numerical answer,
   - uncertainty (if appropriate),
   - units,
   - and a direct quote or close paraphrase from the paper as evidence.
4. Provide a final composite Q/A pair for the overall question that references
   the numerical sub-steps.

CRITICAL CONSTRAINT: Each sub-step MUST be independently verifiable using publicly
available satellite or geospatial datasets (e.g. Landsat, Sentinel, MODIS, ERA5,
altimetry grids, DEMs). Do NOT include sub-steps that depend on the paper's
specific methodology, field campaigns, in-situ instruments, or classification
accuracies. For example, "R² from a field regression" or "overall classification
accuracy" or "GSD of a UAV survey" are NOT valid sub-steps because they cannot be
reproduced from satellite archives alone. Valid sub-steps concern observable
geophysical quantities: area changes, elevation thresholds, spectral index values,
sea level trends, precipitation totals, temperature anomalies, dates of events, etc.

Respond with this XML structure:

<STEPS>
<STEP>
<SUB_QUESTION>A specific, numerically answerable sub-question</SUB_QUESTION>
<EXPECTED_ANSWER>The concrete numerical answer from the paper</EXPECTED_ANSWER>
<UNCERTAINTY>The uncertainty or confidence interval around the expected answer, if provided in the paper. If not provided, use N/A.</UNCERTAINTY>
<UNITS>The units of the answer (%, km², dB, year, count, etc.)</UNITS>
<PAPER_EVIDENCE>Direct quote or close paraphrase from the paper supporting this answer</PAPER_EVIDENCE>
</STEP>
</STEPS>
<FINAL_QA>
<QUESTION>The refined overall question, now more specific and numerically grounded</QUESTION>
<ANSWER>The expected answer, referencing the numerical sub-steps above</ANSWER>
</FINAL_QA>

--- ORIGINAL QUESTION ---
{question}
--- END ORIGINAL QUESTION ---

--- PAPER (FULL TEXT) ---
Title: {title}
Authors: {authors}
Year: {year}
URL: {url}

{full_text}
--- END PAPER ---
"""


def build_refinement_prompt(q: dict) -> str:
    """Build a refinement prompt for a single question with full paper text."""
    return REFINEMENT_PROMPT.format(
        question=q["question"],
        title=q["source_paper"]["title"],
        authors=q["source_paper"]["authors"],
        year=q["source_paper"]["year"],
        url=q["source_paper"]["url"],
        full_text=q["full_text"],
    )


# ---------------------------------------------------------------------------
# Step 3: Complexity classification prompt
# ---------------------------------------------------------------------------
CLASSIFICATION_PROMPT = """\
You are an expert Earth observation scientist. Analyse the following question
and provide assessments across four dimensions.

## 1. COMPLEXITY CATEGORY
Classify into exactly ONE category based on the **primary analytical workflow**
the question demands. Choose the category that best describes the *core operation*,
even if the question also touches on other aspects.

IMPORTANT: Classify by workflow type, NOT by difficulty. A temporal analysis that
requires specialist domain knowledge is still `temporal_analysis`. Difficulty is
captured separately by the reproducibility and domain axes below.

- lookup: Extract a known value, date, parameter, or metadata directly from a
  dataset or published literature. No significant geospatial computation needed.
  Example: "What is the spatial resolution of the SRTM DEM?"
  Example: "On what date was the Sentinel-2 image acquired over Lake Garda?"

- single_computation: Compute a single derived quantity from one dataset for a
  specific location and time window. One main processing step.
  Example: "What was the mean NDVI for the Danube floodplain in July 2020?"
  Example: "Calculate the total glacier surface area from a 2019 classification."

- temporal_analysis: Compare, track, or detect trends/anomalies across two or more
  time periods. The core question is about *change over time*.
  Example: "How did glacier area change between 2000 and 2020?"
  Example: "Identify the year of maximum NDVI anomaly in the 20-year time series."
  NOTE: Even if domain expertise is needed to interpret the change, classify as
  temporal_analysis if the core operation is a temporal comparison or trend.

- spatial_analysis: Characterise spatial distributions, gradients, regional
  variability, or spatial relationships. The core question is about *where* and
  *how values vary across space*.
  Example: "Map the shoreline retreat rates along a 45 km coastal stretch."
  Example: "Calculate the spatial density of water bodies per km² across a region."
  NOTE: A question can involve time (e.g., averaged over years) but still be
  spatial_analysis if the primary result is a spatial pattern or map.

- cross_dataset: Compare, validate, or fuse measurements from different sensors,
  satellite products, reanalysis datasets, or ground-truth observations. The core
  question is about agreement or discrepancy *between data sources*.
  Example: "Compare GSMaP precipitation estimates against radar composites."
  Example: "Validate SMOS soil moisture retrievals against ISMN ground stations."

- integrated_analysis: Combine multiple distinct analytical dimensions (temporal +
  spatial + multi-source) into a composite result that genuinely cannot be reduced
  to any single category above. Reserve this for questions that chain together
  fundamentally different types of analysis.
  Example: "Integrate 20 years of Landsat imagery with DEM data to quantify
  land-use driven erosion risk across a watershed."
  Example: "Correlate SAR backscatter time series with precipitation records
  to identify the meteorological driver of soil moisture variations."

### Disambiguation rules
- If a question involves temporal change AND spatial characterisation, ask: is the
  primary result a *trend/change value* or a *spatial map/pattern*? Choose accordingly.
- If a question uses multiple datasets but the core aim is temporal change detection,
  classify as temporal_analysis (not cross_dataset or integrated_analysis).
- Only use integrated_analysis when the question truly requires chaining at least
  two distinct workflow types (e.g., temporal + spatial + cross-sensor) and the
  result cannot be described as primarily one type.

## 2. REPRODUCIBILITY
How hard would it be to verify this answer using Google Earth Engine or
similar public satellite archives?
- easy: Standard dataset, straightforward index/area calculation
- medium: Requires multi-step processing, careful parameter choices, or less common datasets
- hard: Needs specialised algorithms, proprietary data, or extensive domain calibration

## 3. ANSWER AMBIGUITY
How ambiguous and methodology-independent is the expected answer?
- sharp: Single definitive number (e.g., area in km², a specific date)
- moderate: Answer depends somewhat on methodology choices (e.g., cloud mask, threshold)
- ambiguous: Answer varies significantly with methodology, making verification difficult

## 4. DOMAIN EXPERTISE
What level of domain knowledge is needed beyond general remote sensing skills?
- general_rs: Answerable with standard remote sensing knowledge (indices, area calc, change detection)
- specialist: Requires domain-specific expertise (hydrology, glaciology, atmospheric science, etc.)

Respond with this XML:
<CATEGORY>one of: lookup, single_computation, temporal_analysis, spatial_analysis, cross_dataset, integrated_analysis</CATEGORY>
<REPRODUCIBILITY>one of: easy, medium, hard</REPRODUCIBILITY>
<AMBIGUITY>one of: sharp, moderate, ambiguous</AMBIGUITY>
<DOMAIN>one of: general_rs, specialist</DOMAIN>
<JUSTIFICATION>One sentence explaining the overall assessment.</JUSTIFICATION>

--- QUESTION ---
{question}

--- REFINED QUESTION ---
{refined_question}

--- SUB-STEPS ---
{sub_steps}
"""

VALID_CATEGORIES = [
    "lookup",
    "single_computation",
    "temporal_analysis",
    "spatial_analysis",
    "cross_dataset",
    "integrated_analysis",
]
VALID_REPRODUCIBILITY = ["easy", "medium", "hard"]
VALID_AMBIGUITY = ["sharp", "moderate", "ambiguous"]
VALID_DOMAIN = ["general_rs", "specialist"]


def build_classification_prompt(r: dict) -> str:
    """Build a classification prompt for a refined question record."""
    sub_steps = "\n".join(
        f"{i}. {s['sub_question']} -> {s['expected_answer']} {s['units']}"
        for i, s in enumerate(r["steps"], 1)
    ) or "(no sub-steps extracted)"

    return CLASSIFICATION_PROMPT.format(
        question=r["original_question"],
        refined_question=r["final_qa"]["question"] or "N/A",
        sub_steps=sub_steps,
    )


def build_sub_classification_prompt(
    parent_question: str, step: dict, step_idx: int
) -> str:
    """Build a classification prompt for a single sub-question."""
    return CLASSIFICATION_PROMPT.format(
        question=parent_question,
        refined_question=step["sub_question"],
        sub_steps=f"1. {step['sub_question']} -> {step['expected_answer']} {step.get('units', '')}",
    )
