"""Persistent per-source state (enabled, config, health, counters)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from ..connectors.base import Connector
from ..db import Database, dumps, loads, utcnow
from ..util.text import iso_to_dt
from .secrets import SecretStore


def ensure_sources(db: Database, connectors: dict[str, Connector]) -> None:
    for cid, c in connectors.items():
        if not db.one("SELECT id FROM sources WHERE id = ?", (cid,)):
            enabled = 1 if (c.info.implemented and c.info.default_enabled and c.info.scan_mode == "scan") else 0
            status = "unsupported" if not c.info.implemented else ("manual" if c.info.scan_mode == "manual" else "untested")
            db.insert("sources", {"id": cid, "enabled": enabled, "status": status, "config_json": "{}"})


def credentials_for(secrets: SecretStore, c: Connector) -> dict:
    return {cr["key"]: secrets.get(f"{c.info.id}:{cr['key']}") for cr in c.info.credentials}


def source_view(db: Database, c: Connector, secrets: SecretStore) -> dict:
    row = db.one("SELECT * FROM sources WHERE id = ?", (c.info.id,)) or {}
    i = c.info
    creds = {cr["key"]: secrets.has(f"{i.id}:{cr['key']}") for cr in i.credentials}
    status = row.get("status")
    if not i.implemented:
        status = "unsupported"
    elif i.scan_mode == "manual":
        status = "manual"
    elif not row.get("enabled"):
        status = "disabled"
    return {
        "id": i.id, "name": i.name, "category": i.category, "access_method": i.access_method, "website": i.website,
        "description": i.description, "restrictions": i.restrictions, "attribution": i.attribution,
        "implemented": i.implemented, "unsupported_reason": i.unsupported_reason, "scan_mode": i.scan_mode,
        "verified_live": i.verified_live, "min_interval_minutes": i.min_interval_minutes,
        "credentials": [{**{k: v for k, v in cr.items()}, "configured": creds.get(cr["key"], False)} for cr in i.credentials],
        "config_fields": i.config_fields, "config": loads(row.get("config_json"), {}),
        "enabled": bool(row.get("enabled")), "status": status, "last_attempt_at": row.get("last_attempt_at"),
        "last_success_at": row.get("last_success_at"), "fetched_total": row.get("fetched_total", 0),
        "new_total": row.get("new_total", 0), "duplicate_total": row.get("duplicate_total", 0),
        "failure_count": row.get("failure_count", 0), "consecutive_failures": row.get("consecutive_failures", 0),
        "last_error": row.get("last_error"), "rate_limited_until": row.get("rate_limited_until"),
    }


def record_attempt(db: Database, sid: str, *, ok: bool, status: str, fetched: int = 0, new: int = 0, dup: int = 0,
                   error: str | None = None, rate_limited_minutes: int | None = None) -> None:
    now = utcnow()
    row = db.one("SELECT * FROM sources WHERE id = ?", (sid,)) or {}
    upd = {"last_attempt_at": now, "status": status, "fetched_total": row.get("fetched_total", 0) + fetched,
           "new_total": row.get("new_total", 0) + new, "duplicate_total": row.get("duplicate_total", 0) + dup}
    if ok:
        upd.update(last_success_at=now, consecutive_failures=0, last_error=error)
    else:
        upd.update(failure_count=row.get("failure_count", 0) + 1, consecutive_failures=row.get("consecutive_failures", 0) + 1,
                   last_error=(error or "")[:1000])
    if rate_limited_minutes:
        upd["rate_limited_until"] = (datetime.now(timezone.utc) + timedelta(minutes=rate_limited_minutes)).replace(microsecond=0).isoformat()
    db.update("sources", sid, upd)


def due(db: Database, c: Connector, manual: bool) -> tuple[bool, str]:
    row = db.one("SELECT * FROM sources WHERE id = ?", (c.info.id,)) or {}
    now = datetime.now(timezone.utc)
    rl = iso_to_dt(row.get("rate_limited_until"))
    if rl and rl > now:
        return False, f"rate-limited until {rl.isoformat()}"
    last = iso_to_dt(row.get("last_success_at"))
    if last:
        # Manual scans still keep a small floor to stay polite to free APIs.
        floor = min(c.info.min_interval_minutes, 10) if manual else c.info.min_interval_minutes
        if now - last < timedelta(minutes=floor):
            return False, f"fetched {int((now - last).total_seconds() // 60)} min ago (minimum interval {floor} min)"
    return True, ""


def set_config(db: Database, sid: str, config: dict) -> None:
    db.update("sources", sid, {"config_json": dumps(config)})
