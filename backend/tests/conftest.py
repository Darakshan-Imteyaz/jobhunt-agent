import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ["JOBAGENT_NO_KEYRING"] = "1"

from jobagent.config import Paths  # noqa: E402
from jobagent.db import Database  # noqa: E402
from jobagent.models import RawJob  # noqa: E402


@pytest.fixture
def paths(tmp_path) -> Paths:
    p = Paths(tmp_path / "data")
    p.ensure()
    return p


@pytest.fixture
def db(paths) -> Database:
    d = Database(paths.db)
    yield d
    d.close()


LONG_DESC = """About the role
We are looking for a Frontend Developer to build our customer dashboard used by thousands of small businesses.
Responsibilities:
• Build responsive web interfaces with React and TypeScript
• Collaborate with designers on our design system and accessibility
• Write unit tests with Jest and end-to-end tests with Cypress
• Improve performance of our single page application
Requirements:
• 1-3 years of experience building web applications
• Strong JavaScript, HTML and CSS skills
• Experience with React and Redux
Nice to have:
• Next.js and GraphQL experience
• Familiarity with Docker
"""


def raw(**kw) -> RawJob:
    base = dict(source="greenhouse", source_job_id="acme:1", title="Frontend Developer", url="https://boards.greenhouse.io/acme/jobs/1",
                apply_url="https://boards.greenhouse.io/acme/jobs/1", company="Acme", location="Bengaluru, India", description=LONG_DESC)
    if "url" in kw and "apply_url" not in kw:
        base["apply_url"] = kw["url"]
    base.update(kw)
    return RawJob(**base)
