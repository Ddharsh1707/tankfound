"""Revision store: every saved run keeps its frozen input snapshot, its SHA-256,
the engine version and the results, so any run can be reproduced.

Backends: Supabase (PostgREST) when SUPABASE_URL and SUPABASE_SERVICE_KEY are set,
otherwise a local JSON directory (TANKFOUND_DATA, default ./data/runs).
"""
from __future__ import annotations

import datetime as dt
import json
import os
import uuid
from pathlib import Path
from typing import Any, Optional

import httpx

from . import __version__
from .design.run import DesignInput, run_design
from .report.pdf import input_hash


def _record(inp: DesignInput, note: str) -> dict[str, Any]:
    res = run_design(inp, explain=False)
    return {
        "id": str(uuid.uuid4()),
        "created_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "engine_version": __version__,
        "git_sha": os.environ.get("GIT_SHA", ""),
        "input_snapshot": inp.model_dump(),
        "input_snapshot_sha256": input_hash(inp),
        "note": note,
        "tank_id": inp.meta.tank_id,
        "revision": inp.meta.revision,
        "summary": res["summary"],
        "checks": [{k: c[k] for k in ("check_id", "status", "demand", "capacity", "unit")} for c in res["checks"]],
    }


class LocalStore:
    def __init__(self, root: Optional[str] = None):
        self.root = Path(root or os.environ.get("TANKFOUND_DATA", "data/runs"))
        self.root.mkdir(parents=True, exist_ok=True)

    def save(self, inp: DesignInput, note: str = "") -> dict:
        rec = _record(inp, note)
        (self.root / f"{rec['id']}.json").write_text(json.dumps(rec))
        return rec

    def list(self) -> list[dict]:
        recs = [json.loads(p.read_text()) for p in self.root.glob("*.json")]
        recs.sort(key=lambda r: r["created_at"], reverse=True)
        return [{k: r[k] for k in ("id", "created_at", "tank_id", "revision", "note", "input_snapshot_sha256",
                                   "engine_version", "summary")} for r in recs]

    def get(self, run_id: str) -> Optional[dict]:
        p = self.root / f"{run_id}.json"
        if not p.exists() or p.parent != self.root:
            return None
        return json.loads(p.read_text())


class SupabaseStore:
    """Stores runs in a `saved_runs` table (see supabase/migrations/0002_saved_runs.sql)."""

    def __init__(self, url: str, key: str):
        self.url = url.rstrip("/") + "/rest/v1/saved_runs"
        self.h = {"apikey": key, "Authorization": f"Bearer {key}", "Content-Type": "application/json"}

    def save(self, inp: DesignInput, note: str = "") -> dict:
        rec = _record(inp, note)
        r = httpx.post(self.url, headers={**self.h, "Prefer": "return=minimal"}, json=rec, timeout=30)
        r.raise_for_status()
        return rec

    def list(self) -> list[dict]:
        r = httpx.get(self.url, headers=self.h, timeout=30, params={
            "select": "id,created_at,tank_id,revision,note,input_snapshot_sha256,engine_version,summary",
            "order": "created_at.desc"})
        r.raise_for_status()
        return r.json()

    def get(self, run_id: str) -> Optional[dict]:
        r = httpx.get(self.url, headers=self.h, timeout=30, params={"id": f"eq.{run_id}", "select": "*"})
        r.raise_for_status()
        rows = r.json()
        return rows[0] if rows else None


def get_store():
    url, key = os.environ.get("SUPABASE_URL"), os.environ.get("SUPABASE_SERVICE_KEY")
    return SupabaseStore(url, key) if url and key else LocalStore()
