"""The Delivery Pack smoke check over HTTP, run without paid calls.

As in ``test_acceptance.py``, the check's HTTP clients reach an in-process
app with the scripted model of ``test_chat.py`` and fake embeddings, and the
real Dummy case service. Against the container it runs as
``uv run smoke-check``.
"""

import json

import httpx
import pytest
from conftest import DUMMY_TOKEN
from fastapi.testclient import TestClient
from test_chat import Reply, ScriptedModel, Search, staff_messages
from test_documents import FakeEmbedder, FakeOcr

from municipal_assistant.acceptance.smoke import WATER_QUESTION, smoke_check
from municipal_assistant.app import create_app
from municipal_assistant.config import Settings


def directorate_answer(outputs: list[str]) -> str:
    """Names the Directorate, citing the passage on the domestic water supply."""
    passages = json.loads(outputs[-1])
    number = next(
        p["citation"] for p in passages if "Domestic water supply" in p["text"]
    )
    return f"The Directorate is responsible for the domestic water supply [{number}]."


@pytest.fixture
def check(tmp_path, api, dummy_case_service_url):
    """Runs the smoke check against a fresh app with the given scripted model."""

    def go(model: ScriptedModel) -> list[tuple[str, bool, str]]:
        app = create_app(
            Settings.from_env({"DATA_DIR": str(tmp_path / "data")}),
            ocr_engine=FakeOcr(),
            embedder=FakeEmbedder(),
            model=model,
        )
        with (
            TestClient(app) as app_client,
            httpx.Client(
                base_url=dummy_case_service_url,
                headers={"Authorization": f"Bearer {DUMMY_TOKEN}"},
            ) as case_client,
        ):
            return smoke_check(app_client, case_client)

    return go


def test_the_smoke_check_passes_from_empty_index_to_cited_answer(check):
    model = ScriptedModel(
        Search("domestic water supply directorate home"),
        Reply("I cannot verify this."),
        Search("domestic water supply directorate home"),
        Reply(directorate_answer),
    )

    steps = check(model)

    assert [passed for _, passed, _ in steps] == [True] * len(steps), steps
    assert staff_messages(model.inputs[0]) == [WATER_QUESTION]


def test_an_answer_without_the_expected_citation_fails_the_smoke_check(check):
    model = ScriptedModel(
        Search("domestic water supply directorate home"),
        Reply("I cannot verify this."),
        Search("domestic water supply directorate home"),
        Reply("The Directorate is responsible."),  # No citation.
    )

    failed = [name for name, passed, _ in check(model) if not passed]

    assert failed == ["the answer cites the uploaded document at page 1"]
