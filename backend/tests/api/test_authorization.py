"""Every route refuses another learner's ids with "not found" (review S10, A10).

Two real learners, not a visitor: a visitor owns nothing, which short-circuits the checks
this is meant to exercise.
"""

import pytest
from fastapi.testclient import TestClient

from app.main import app

from .test_learning_flow import GOOD, lesson, reply, start


@pytest.fixture
def owners_ids(client):
    """The first learner's map, lesson and assessment."""
    cid = start(client)
    current = lesson(client, cid)
    reply(client, current["id"], GOOD)
    assessment = client.post(f"/api/curricula/{cid}/assessment").json()
    return {"cid": cid, "lid": current["id"], "aid": assessment["id"]}


@pytest.fixture
def stranger(client):
    """A second, real learner (their own cookie and map), sharing the test database."""
    other = TestClient(app)
    start(other)
    return other


ROUTES = [
    ("get", "/api/curricula/{cid}", None),
    ("post", "/api/curricula/{cid}/approve", {"branch_mode": "branch"}),
    ("put", "/api/curricula/{cid}/settings", {"complexity": "hard"}),
    ("post", "/api/curricula/{cid}/next", None),
    ("post", "/api/curricula/{cid}/choose", {"concept_key": "key_terms"}),
    ("post", "/api/curricula/{cid}/start", {"concept_key": "key_terms"}),
    ("post", "/api/curricula/{cid}/move-on", {"concept_key": "foundations"}),
    ("get", "/api/curricula/{cid}/concepts/foundations/history", None),
    ("post", "/api/curricula/{cid}/questions", {"question": "why?"}),
    ("post", "/api/curricula/{cid}/assessment", None),
    ("post", "/api/lessons/{lid}/reply", {"message": GOOD, "mode": "answer"}),
    ("post", "/api/lessons/{lid}/reply", {"message": "why?", "mode": "ask"}),
    ("post", "/api/lessons/{lid}/more", None),
    ("post", "/api/lessons/{lid}/advance", None),
    ("post", "/api/lessons/{lid}/resources", None),
    ("post", "/api/assessments/{aid}/reply", {"message": GOOD}),
    ("post", "/api/assessments/{aid}/finish", None),
    ("delete", "/api/curricula/{cid}", None),
]


@pytest.mark.parametrize(("method", "path", "body"), ROUTES)
def test_another_learners_ids_are_not_found(owners_ids, stranger, method, path, body):
    url = path.format(**owners_ids)
    kwargs = {"json": body} if body is not None else {}
    response = getattr(stranger, method)(url, **kwargs)
    assert response.status_code == 404, (method, url, response.status_code, response.text)


def test_the_owner_still_reaches_everything(client, owners_ids, stranger):
    assert client.get(f"/api/curricula/{owners_ids['cid']}").status_code == 200
    assert [c["id"] for c in client.get("/api/curricula").json()] == [owners_ids["cid"]]
