"""Shared helper functions for the EVE MCP server."""

import logging
import os
from typing import Optional
import json

from eve_api import EVEClient
import re 

from .constants import DEFAULT_BASE_URL
from .constants import DEFAULT_COLLECTION, DEFAULT_K, DEFAULT_STREAM_TIMEOUT

logger = logging.getLogger(__name__)

class NoTagFoundError(Exception):
    pass

def extract_xml_tag(text, tag):
    p1 = text.find(f'<{tag}>')
    p2 = text.find(f'</{tag}>')

    if p2<=p1:
        raise NoTagFoundError(f'no {tag} found in genai response')

    return text[p1+len(tag)+2:p2]

def extract_tag(text, tag):
    # extract the graph
    pattern = r'```{tag}(.*)```'.format(tag=tag) 
    match = re.search(pattern, text, flags=re.DOTALL)
    if match:
        # extract the graph definition
        content = match.group(1)
        return content

    else:
        raise NoTagFoundError(f'no {tag} found in genai response')


# ------------------------------------------------------------------
# Module-level singleton
# ------------------------------------------------------------------
_eve_client: Optional[EVEClient] = None


async def get_eve_client() -> EVEClient:
    """Return (and lazily initialise) the module-level EVEClient.

    On the first call the client is created, the HTTP transport is
    opened, and login is performed using ``EVE_EMAIL`` /
    ``EVE_PASSWORD`` from the environment.  Subsequent calls return
    the cached instance.

    Returns:
        An authenticated :class:`EVEClient`.

    Raises:
        RuntimeError: If ``EVE_EMAIL`` or ``EVE_PASSWORD`` are unset.
        eve_api.AuthenticationError: If login fails.
    """
    global _eve_client  # pylint: disable=global-statement

    if _eve_client is not None and _eve_client.is_authenticated():
        return _eve_client

    email = os.getenv("EVE_EMAIL")
    password = os.getenv("EVE_PASSWORD")
    base_url = os.getenv("EVE_BASE_URL", DEFAULT_BASE_URL)

    if not email or not password:
        raise RuntimeError(
            "EVE_EMAIL and EVE_PASSWORD must be set in the "
            "environment to use EVE tools."
        )

    logger.info("Initialising EVE client (base_url=%s)", base_url)
    client = EVEClient(base_url=base_url)
    await client._ensure_http_client()  # pylint: disable=protected-access
    await client.login(email, password)
    logger.info("EVE client authenticated as %s", email)

    _eve_client = client
    return _eve_client


async def ensure_logged_in() -> EVEClient:
    """Return an authenticated EVEClient, refreshing if needed.

    Wraps :func:`get_eve_client` and additionally calls
    ``auth.ensure_authenticated()`` to refresh the token when it
    is close to expiry.
    """
    client = await get_eve_client()
    await client.auth.ensure_authenticated()
    return client



async def _query_eve(
    question: str,
    collections: str = DEFAULT_COLLECTION,
    k: int = DEFAULT_K,
) -> str:
    """Query the EVE RAG system and return the assembled answer.

    Creates a temporary conversation, streams the full response,
    then deletes the conversation to avoid state accumulation.

    Args:
        question: The question to ask EVE.
        collections: Comma-separated collection names to search
            (default: ``eve-public``).
        k: Number of retrieval chunks (default: 5).

    Returns:
        JSON string with keys ``answer``, ``sources``, and
        ``conversation_id``.
    """
    client = await ensure_logged_in()

    # Create a temporary conversation
    collection_list = [c.strip() for c in collections.split(",") if c.strip()]
    logger.info(
        "query_eve: question=%r, collections=%s, k=%d",
        question[:80],
        collection_list,
        k,
    )

    conv = await client.post(
        "/conversations",
        json={"name": "mcp-query", "collections": collection_list},
    )
    conv_id: str = conv["id"]
    logger.info("Created conversation %s", conv_id)

    answer_tokens: list[str] = []
    sources: list[dict] = []
    error_msg: Optional[str] = None

    try:
        async for event in client.stream(
            f"/conversations/{conv_id}/stream_messages",
            json={
                "query": question,
                "public_collections": collection_list,
                "k": k,
            },
            timeout=DEFAULT_STREAM_TIMEOUT,
        ):
            event_type = event.get("type", "")

            if event_type == "token":
                answer_tokens.append(event.get("content", ""))

            elif event_type == "source":
                sources.append(event.get("data", event))

            elif event_type == "error":
                error_msg = event.get("message", str(event))
                logger.error("EVE stream error: %s", error_msg)
                break

            elif event_type == "final":
                # Some responses include the full text in the final
                # event; prefer the streamed tokens if we have them.
                if not answer_tokens and event.get("content"):
                    answer_tokens.append(event["content"])
                break

    finally:
        # Clean up the temporary conversation
        try:
            await client.delete(f"/conversations/{conv_id}")
            logger.info("Deleted conversation %s", conv_id)
        except Exception as exc:  # pylint: disable=broad-except
            logger.warning(
                "Failed to delete conversation %s: %s",
                conv_id,
                exc,
            )

    result = {
        "answer": "".join(answer_tokens),
        "sources": sources,
        "conversation_id": conv_id,
    }

    if error_msg:
        result["error"] = error_msg

    return json.dumps(result, ensure_ascii=False)


async def _extract_factuality_issues(question: str, python_code: str) -> str:


    prompt = f"""
    You are a helpful assistant for Earth Observation data analysis with Google Earth Engine.
    The Python code below was devised to answer the following question

    <QUESTION>
    {question}
    </QUESTION>

    Your task is to analyze the Google Earth Engine Python code below and extract what aspects 
    or issues are making scientific or data assumptions either explicitly or implicitly and might require 
    factual verification.

    <PYTHON_CODE>
    {python_code}
    </PYTHON CODE>

    Your response must be a list of json structures, each one describing a specific aspect you identify
    and containing the following fields:
    [ 
    {{"title": "A short title describing the aspect or assumption",
      "description": "A detailed description of the aspect or assumption, why it might require factual verification",
      "facts": "Data, information, constants or facts to be verified",
      "question_for_expert": "The question that should be posed to an expert to verify the aspect or assumption"
    }}
    {{ ... more issues ...}}
    ]

    """
    r = await _query_eve(prompt)
    r = json.loads(r)
    issues = extract_tag(r['answer'], 'json')
    r.update({'issues': issues})
    return json.dumps(r)


async def _assess_factuality_issue(question: str, 
                                   python_code: str,
                                   issue_title: str,
                                   issue_description: str,
                                   issue_facts: str,
                                   issue_question_for_expert: str) -> str:

    prompt = f"""
    I am trying solve the following Earth Observation question

    <EO_QUESTION>
    {question}
    </EO_QUESTION>

    using the following Google Earth Engine Python script

    <PYTHON>
    {python_code}
    </PYTHON>

    I want to check the following issue raised by an Earth Observation expert

    <ISSUE_TITLE>
    {issue_title}
    </ISSUE_TITLE>

    <ISSUE_DESCRIPTION>
    {issue_description}
    </ISSUE_DESCRIPTION>

    <ISSUE_FACTS>
    {issue_facts}
    </ISSUE_FACTS>

    You task, as an Earth Observation expert, is to answer the following question

    {issue_question_for_expert}

    Express your asessment as free Markdown text. 

    If you have recommendations to fix or update the code, add a json string within
    an xml tag <CODE_RECOMMENDATIONS> with the following structure

    <CODE_RECOMMENDATIONS>
    {{ 'recommendation_1_title': {{ 'explanation': an explanation of the recommendation,
                                    'code_snippet': a string with python code with the suggested code udpate }}
    'recommendation_1_title': {{ 'explanation': an explanation of the recommendation,
                                    'code_snippet': a string with python code with the suggested code udpate }}
    }}
    </CODE_RECOMMENDATIONS>
    """

    r = await _query_eve(prompt)
    r = json.loads(r)
    code_recommendations = extract_xml_tag(r['answer'], 'CODE_RECOMMENDATIONS')
    if '```json' in code_recommendations:
        code_recommendations = extract_tag(code_recommendations, 'json')
    r['answer'] = r['answer'].replace(code_recommendations, '')
    r.update({'code_recommendations': code_recommendations})
    return json.dumps(r)
