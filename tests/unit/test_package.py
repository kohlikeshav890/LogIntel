from importlib.metadata import version

import logintel


def test_package_version_matches_installed_distribution():
    assert logintel.__version__ == version("logintel")
