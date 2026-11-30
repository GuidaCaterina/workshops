from agents import Model
from test_chat import Reply, ScriptedModel


def test_home_page_serves_staff_chat_and_upload_controls(make_client):
    with make_client(ScriptedModel()) as client:
        response = client.get("/")

    assert response.status_code == 200
    assert 'type="file"' in response.text
    assert 'id="new-chat"' in response.text
    assert "chat.js" in response.text
    with make_client(ScriptedModel()) as client:
        script = client.get("/static/chat.js")
    assert script.status_code == 200
    assert "citation.document_id" in script.text
    assert "result.proposal_pending" in script.text
    assert "sendMessage('confirm')" in script.text
    assert "sendMessage('cancel')" in script.text


def test_session_reset_expires_cookie_and_starts_fresh_history(make_client):
    model: Model = ScriptedModel(Reply("First answer"), Reply("Fresh answer"))
    with make_client(model) as client:
        client.post("/chat", json={"message": "Old question"})
        old_cookie = client.cookies.get("session_id")

        reset = client.post("/session/reset")
        assert reset.status_code == 204
        assert "session_id" in reset.headers.get("set-cookie", "")
        assert "Max-Age=0" in reset.headers["set-cookie"]
        client.cookies.clear()
        client.post("/chat", json={"message": "New question"})

    scripted = model
    assert isinstance(scripted, ScriptedModel)
    assert old_cookie
    assert scripted.inputs[1][0]["role"] == "user"
    assert scripted.inputs[1][0]["content"] == "New question"

