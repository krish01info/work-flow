from unittest.mock import Mock

import pytest
import requests

import reelbuilder as rb


@pytest.fixture(params=[("GET", "params"), ("POST", "data")], ids=["get", "post"])
def graph_request(request, monkeypatch):
    method, field = request.param
    monkeypatch.setattr(rb, "GRAPH_BASE", "https://graph.example.test")
    monkeypatch.setattr(rb, "GRAPH_VERSION", "v99.0")
    monkeypatch.setattr(rb, "META_ACCESS_TOKEN", "fake-token")
    monkeypatch.setattr(
        requests.sessions.Session, "request",
        Mock(side_effect=AssertionError("Unexpected live HTTP request")),
    )
    send = Mock()
    monkeypatch.setattr(requests, method.lower(), send)
    wrapper = rb.graph_get if method == "GET" else rb.graph_post
    return method, field, wrapper, send


def test_wrapper_preserves_request_format_without_mutating_input(graph_request):
    _, field, wrapper, send = graph_request
    body = [{"id": "example"}]
    send.return_value = Mock(ok=True, **{"json.return_value": body})
    values = {"fields": "id", "access_token": "original-value"}

    assert wrapper("/reels", **{field: values}) == body
    send.assert_called_once_with(
        "https://graph.example.test/v99.0/reels",
        timeout=60,
        **{field: {"fields": "id", "access_token": "fake-token"}},
    )
    assert values == {"fields": "id", "access_token": "original-value"}


def test_wrapper_returns_raw_text_and_accepts_omitted_fields(graph_request):
    _, field, wrapper, send = graph_request
    send.return_value = Mock(ok=True, text="plain text")
    send.return_value.json.side_effect = ValueError("invalid JSON")

    assert wrapper("reels") == {"raw": "plain text"}
    send.assert_called_once_with(
        "https://graph.example.test/v99.0/reels", timeout=60, **{field: {"access_token": "fake-token"}}
    )


def test_wrapper_preserves_http_error_with_json_body(graph_request):
    method, _, wrapper, send = graph_request
    response = Mock(ok=False, status_code=400)
    response.json.return_value = {"error": "bad request"}
    send.return_value = response

    with pytest.raises(RuntimeError) as error:
        wrapper("/reels")
    assert str(error.value) == f'Meta {method} failed (400):\n{{\n  "error": "bad request"\n}}'


def test_wrapper_preserves_http_error_with_raw_body(graph_request):
    method, _, wrapper, send = graph_request
    response = Mock(ok=False, status_code=502, text="gateway error")
    response.json.side_effect = ValueError("invalid JSON")
    send.return_value = response

    with pytest.raises(RuntimeError) as error:
        wrapper("/reels")
    assert str(error.value) == f'Meta {method} failed (502):\n{{\n  "raw": "gateway error"\n}}'


def test_wrapper_propagates_request_timeout(graph_request):
    _, _, wrapper, send = graph_request
    timeout = requests.Timeout("test timeout")
    send.side_effect = timeout

    with pytest.raises(requests.Timeout) as error:
        wrapper("/reels")
    assert error.value is timeout
