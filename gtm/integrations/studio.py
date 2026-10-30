"""Agent Studio REST client: start a workflow, read an execution, check that an ID exists.

Studio holds the agents, prompts and business rules; the CRM only calls workflows by ID. Every call is authenticated
here and nowhere else, because the method for the CRM's service user isn't confirmed yet (spec section 13): it's sent as
a bearer token until the Studio team says otherwise. Without a token nothing is sent.
"""
from __future__ import annotations

import re
from typing import Any, Protocol

import httpx

TIMEOUT_SECONDS = 30.0
# Studio's IDs are Mongo ObjectIds: 24 hexadecimal characters.
_ID = re.compile(r"[0-9a-fA-F]{24}")


class StudioError(Exception):
    """Studio refused a call or couldn't be reached. Never carries the token."""


class StudioNotConnected(StudioError):
    """No service credentials are set, so nothing was sent."""


def looks_like_id(value: str) -> bool:
    return bool(_ID.fullmatch(value.strip()))


class Studio(Protocol):
    async def start(self, workflow_id: str, payload: dict[str, Any]) -> str: ...

    async def execution(self, execution_id: str) -> dict[str, Any]: ...

    async def workflow_exists(self, workflow_id: str) -> bool | None: ...

    async def answer_gate(self, execution_id: str, answer: str) -> None: ...


class StudioClient:
    def __init__(self, base_url: str, token: str, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._base_url = base_url.rstrip("/")
        self._token = token
        self._transport = transport

    async def _call(self, method: str, path: str, *, params: dict[str, str] | None = None, body: dict[str, Any] | None = None) -> httpx.Response:
        if not self._token:
            raise StudioNotConnected("Studio isn't connected: STUDIO_API_TOKEN isn't set")
        headers = {"Authorization": f"Bearer {self._token}"}
        try:
            async with httpx.AsyncClient(base_url=self._base_url, timeout=TIMEOUT_SECONDS, headers=headers, transport=self._transport) as client:
                return await client.request(method, path, params=params, json=body)
        except httpx.HTTPError as exc:
            raise StudioError(f"Studio couldn't be reached ({type(exc).__name__})") from None

    @staticmethod
    def _json(response: httpx.Response, action: str) -> dict[str, Any]:
        if response.status_code >= 400:
            raise StudioError(f"Studio answered {response.status_code} when {action}")
        try:
            found = response.json()
        except ValueError:
            raise StudioError(f"Studio's answer wasn't JSON when {action}") from None
        if not isinstance(found, dict):
            raise StudioError(f"Studio's answer wasn't an object when {action}")
        return found

    async def start(self, workflow_id: str, payload: dict[str, Any]) -> str:
        """Start a workflow; returns the execution ID."""
        response = await self._call("POST", "/api/workflows/executions/start", body={"workflowId": workflow_id, "payload": payload})
        found = self._json(response, "starting a workflow")
        execution_id = found.get("_id")
        if not execution_id:
            raise StudioError("Studio started a workflow without giving an execution ID")
        return str(execution_id)

    async def execution(self, execution_id: str) -> dict[str, Any]:
        response = await self._call("GET", "/api/workflows/executions/get", params={"id": execution_id})
        return self._json(response, "reading an execution")

    async def workflow_exists(self, workflow_id: str) -> bool | None:
        """Whether Studio knows this ID; None when it couldn't say.

        The spec names no endpoint for this, so an answer other than found or not found means "couldn't check".
        """
        response = await self._call("GET", "/api/workflows/get", params={"id": workflow_id})
        if response.status_code == 404:
            return False
        return True if response.status_code < 300 else None

    async def answer_gate(self, execution_id: str, answer: str) -> None:
        """Answer a paused review gate, which resumes the workflow.

        The spec leaves the resume API to be confirmed with the Studio team (section 13), so this path and body are our
        best guess, kept here so the confirmed ones are a one-place change. Until then a refusal only means the
        reviewer's decision stays queued for delivery; nothing is lost.
        """
        response = await self._call("POST", "/api/workflows/executions/resume", body={"id": execution_id, "input": answer})
        if response.status_code >= 400:
            raise StudioError(f"Studio answered {response.status_code} when answering a review gate")
