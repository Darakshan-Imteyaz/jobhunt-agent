"""Application container wiring all services together."""
from __future__ import annotations

import asyncio
import logging
import logging.handlers
import os

from .ai.provider import AIConfig, AIProvider
from .config import Paths
from .connectors.registry import build_connectors
from .db import Database
from .services import search_profiles
from .services.company import CompanyResearcher
from .services.profile import ProfileService
from .services.scanner import Scanner, Scheduler
from .services.secrets import SecretStore
from .services.sources import ensure_sources
from .util.http import Http

log = logging.getLogger(__name__)


def setup_logging(paths: Paths, level: int = logging.INFO) -> None:
    root = logging.getLogger()
    if any(getattr(h, "_jobagent", False) for h in root.handlers):
        return
    root.setLevel(level)
    fh = logging.handlers.RotatingFileHandler(paths.logs / "jobagent.log", maxBytes=2_000_000, backupCount=3, encoding="utf-8")
    fh.setFormatter(logging.Formatter('{"t":"%(asctime)s","lvl":"%(levelname)s","mod":"%(name)s","msg":%(message)r}'))
    fh._jobagent = True  # type: ignore[attr-defined]
    root.addHandler(fh)
    sh = logging.StreamHandler()
    sh.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    sh._jobagent = True  # type: ignore[attr-defined]
    root.addHandler(sh)
    logging.getLogger("httpx").setLevel(logging.WARNING)


class App:
    def __init__(self, paths: Paths, http: Http | None = None, use_keyring: bool = True):
        self.paths = paths
        paths.ensure()
        self.db = Database(paths.db)
        self.http = http or Http(max_concurrency=int(os.environ.get("JOBAGENT_HTTP_CONCURRENCY", "4")))
        self.secrets = SecretStore(paths.secrets_file, use_keyring=use_keyring)
        self.connectors = build_connectors()
        self._init_data()
        self.profiles = ProfileService(self.db, paths.resumes)
        self.researcher = CompanyResearcher(self.db, self.http)
        self.scanner = Scanner(self)
        self.scheduler = Scheduler(self)

    def _init_data(self) -> None:
        ensure_sources(self.db, self.connectors)
        search_profiles.ensure_default(self.db)
        Scanner.recover(self.db)

    def reopen_db(self) -> None:
        self.db = Database(self.paths.db)
        self._init_data()
        self.profiles.db = self.db
        self.researcher.db = self.db
        self.scanner.db = self.db
        self.scheduler.db = self.db

    def ai(self) -> AIProvider:
        cfg = self.db.get_setting("ai") or {}
        return AIProvider(AIConfig.from_settings(cfg, api_key=self.secrets.get("ai:api_key")))

    async def start(self) -> None:
        self.scheduler.start()
        # Re-evaluate jobs whose match data is stale (e.g. after an update or a profile change) without blocking startup.
        asyncio.get_running_loop().run_in_executor(None, self._rescore_quietly)

    def _rescore_quietly(self) -> None:
        try:
            n = self.scanner.rescore_all()
            if n:
                log.info("re-evaluated %s jobs at startup", n)
        except Exception:  # noqa: BLE001
            log.exception("startup re-evaluation failed")

    async def shutdown(self) -> None:
        self.scanner.cancel()
        self.http.resume()  # let paused requests unwind
        await self.scheduler.stop()
        for _ in range(100):  # give a cancelled scan up to 10 s to record its final state
            if not self.scanner.running:
                break
            await asyncio.sleep(0.1)
        await self.http.aclose()
        self.db.close()
