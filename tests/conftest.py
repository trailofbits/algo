"""Configure local module and collection discovery for the test suite."""

import sys
from pathlib import Path

from ansible.plugins.loader import init_plugin_loader

sys.path.insert(0, str(Path(__file__).parent.parent / "library"))


def pytest_configure(config):
    """Configure Ansible collection discovery before tests import or render templates."""
    init_plugin_loader()
