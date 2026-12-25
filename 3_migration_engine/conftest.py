import os
import sys

os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")
os.environ.setdefault("ARTIFACTS_DIR", "/tmp/m3_artifacts")
os.environ.setdefault("WORKSPACE_DIR", "/tmp/m3_workspaces")

import app

sys.modules.setdefault("migration_engine", app)
