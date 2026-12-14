"""Central application metadata and GitHub release repository configuration."""

from __future__ import annotations

import os

APP_NAME = "DocRecover"
APP_VERSION = "1.0.0"

# Target public GitHub repository ("owner/repo") used by the automatic update system.
# Can be overridden with DOCRECOVER_GITHUB_REPO for testing or custom forks.
DEFAULT_GITHUB_REPO = os.environ.get("DOCRECOVER_GITHUB_REPO", "Emizo59/DocRecover")

GITHUB_API_BASE = "https://api.github.com"
UPDATE_CHECK_TIMEOUT_SEC = 10
UPDATE_DOWNLOAD_TIMEOUT_SEC = 30
