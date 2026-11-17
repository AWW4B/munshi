"""Small .env loader for local deployments.

The cloud service is configured from environment variables. In development it is
convenient to keep those variables in a git-ignored .env file next to the repo.
This loader supports only the simple KEY=VALUE form used by .env.example and never
overwrites variables already set by the host.

Since the product work it loads a file ONLY when MUNSHI_ENV is `development` (the
default); outside development a .env file next to the service stops start-up instead
(see secrets.refuse_dotenv_outside_development), because secrets belong in the
secret store or the container environment. The parsing lives in secrets.py so there
is one implementation; this module keeps the entry point the rest of the code uses.
"""

from __future__ import annotations

import os

from .secrets import load_dotenv_for_development


def load_env_file(path: str | os.PathLike[str] = ".env") -> None:
    load_dotenv_for_development(path)
