"""Plane API client."""

from __future__ import annotations

import re
from typing import Any, Iterator

import requests

from .config import PlaneConfig

# UUID pattern
UUID_PATTERN = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$", re.I)


class PlaneAPIError(Exception):
    """Raised when API request fails."""

    def __init__(self, status_code: int, message: str):
        self.status_code = status_code
        self.message = message
        super().__init__(f"API Error {status_code}: {message}")


class PlaneClient:
    """Client for Plane API."""

    def __init__(self, config: PlaneConfig, verbose: bool = False):
        self.config = config
        self.verbose = verbose
        self.session = requests.Session()
        self.session.headers.update({
            "X-API-Key": config.api_key,
            "Content-Type": "application/json",
        })
        self._project_cache: dict[tuple[str, str], str] = {}  # (workspace, identifier) -> id
        self._state_cache: dict[tuple[str, str, str], str] = {}  # (workspace, project, name) -> id

    def _url(self, path: str) -> str:
        return f"{self.config.base_url.rstrip('/')}{path}"

    def _request(self, method: str, path: str, **kwargs) -> dict[str, Any]:
        url = self._url(path)
        if self.verbose:
            import sys
            print(f"[DEBUG] {method} {url}", file=sys.stderr)
            if kwargs.get("params"):
                print(f"[DEBUG] params: {kwargs['params']}", file=sys.stderr)
        response = self.session.request(method, self._url(path), **kwargs)
        if not response.ok:
            raise PlaneAPIError(response.status_code, response.text)
        if response.status_code == 204:
            return {}
        return response.json()

    def resolve_project_id(self, workspace: str, project: str) -> str:
        """Resolve project identifier/name to UUID if needed."""
        if UUID_PATTERN.match(project):
            return project

        cache_key = (workspace, project.lower())
        if cache_key in self._project_cache:
            return self._project_cache[cache_key]

        # Look up project by identifier or name
        projects = self.list_projects(workspace)
        for p in projects:
            if (p.get("identifier", "").lower() == project.lower() or
                p.get("name", "").lower() == project.lower()):
                project_id = p.get("id")
                self._project_cache[cache_key] = project_id
                if self.verbose:
                    import sys
                    print(f"[DEBUG] Resolved project '{project}' -> {project_id}", file=sys.stderr)
                return project_id

        raise PlaneAPIError(404, f"Project '{project}' not found in workspace '{workspace}'")

    def resolve_state_id(self, workspace: str, project: str, state: str) -> str:
        """Resolve state name to UUID if needed."""
        if UUID_PATTERN.match(state):
            return state

        project_id = self.resolve_project_id(workspace, project)
        cache_key = (workspace, project_id, state.lower())
        if cache_key in self._state_cache:
            return self._state_cache[cache_key]

        # Look up state by name
        states = self.list_states(workspace, project_id)
        for s in states:
            if s.get("name", "").lower() == state.lower():
                state_id = s.get("id")
                self._state_cache[cache_key] = state_id
                if self.verbose:
                    import sys
                    print(f"[DEBUG] Resolved state '{state}' -> {state_id}", file=sys.stderr)
                return state_id

        raise PlaneAPIError(404, f"State '{state}' not found in project")

    def list_states(self, workspace: str, project: str) -> list[dict[str, Any]]:
        """List all states for a project."""
        project = self.resolve_project_id(workspace, project)
        path = f"/api/v1/workspaces/{workspace}/projects/{project}/states/"
        result = self._request("GET", path)
        return result.get("results", [])

    def list_work_items(
        self,
        workspace: str,
        project: str,
        state: str | None = None,
        per_page: int = 100,
    ) -> Iterator[dict[str, Any]]:
        """List work items with optional state filter. Handles pagination."""
        project_id = self.resolve_project_id(workspace, project)
        state_id = self.resolve_state_id(workspace, project_id, state) if state else None
        path = f"/api/v1/workspaces/{workspace}/projects/{project_id}/work-items/"
        cursor = None

        while True:
            params = {"per_page": per_page, "expand": "state"}
            # Note: Server-side state filter doesn't work on self-hosted, so we filter client-side
            if cursor:
                params["cursor"] = cursor

            result = self._request("GET", path, params=params)
            items = result.get("results", [])

            for item in items:
                # Client-side state filtering
                if state_id:
                    item_state = item.get("state")
                    if isinstance(item_state, dict):
                        item_state = item_state.get("id")
                    if item_state != state_id:
                        continue
                yield item

            # Check for next page
            next_cursor = result.get("next_cursor")
            if not next_cursor or not items:
                break
            cursor = next_cursor

    def archive_work_item(self, workspace: str, project: str, work_item_id: str) -> dict[str, Any]:
        """Archive a work item."""
        from datetime import date
        project = self.resolve_project_id(workspace, project)
        path = f"/api/v1/workspaces/{workspace}/projects/{project}/work-items/{work_item_id}/"
        return self._request("PATCH", path, json={"archived_at": date.today().isoformat()})

    def list_projects(self, workspace: str) -> list[dict[str, Any]]:
        """List all projects in a workspace."""
        path = f"/api/v1/workspaces/{workspace}/projects/"
        result = self._request("GET", path)
        return result.get("results", [])

    def list_workspaces(self) -> list[dict[str, Any]]:
        """List all workspaces."""
        path = "/api/v1/workspaces/"
        result = self._request("GET", path)
        return result.get("results", [])
