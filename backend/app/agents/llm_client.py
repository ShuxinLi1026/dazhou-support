"""Chat Completions transport shared by the workflow nodes."""

import requests

from app.config import settings

_session: requests.Session | None = None


def _build_client() -> requests.Session:
    session = requests.Session()
    session.headers.update({
        "Authorization": f"Bearer {settings.llm_api_key}",
        "Content-Type": "application/json",
    })
    return session


def _get_session() -> requests.Session:
    global _session
    if _session is None:
        _session = _build_client()
    return _session


def call_llm(messages, temperature=0.1, max_tokens=1024, response_format=None, **kwargs):
    url = settings.llm_base_url.rstrip("/") + "/chat/completions"
    request = {
        "model": settings.llm_model,
        "messages": messages,
        "temperature": temperature,
        "max_tokens": max_tokens,
    }
    if response_format:
        request["response_format"] = response_format
    request.update(kwargs)

    try:
        response = _get_session().post(url, json=request, timeout=60)
        response.raise_for_status()
        completion = response.json()
    except requests.exceptions.Timeout as error:
        raise RuntimeError("LLM 请求超时，请检查网络连接") from error
    except requests.exceptions.RequestException as error:
        raise RuntimeError(f"LLM 请求失败: {error}") from error

    return completion["choices"][0]["message"]
