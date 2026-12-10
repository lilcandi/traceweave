from unittest.mock import patch

from magent import cli


def test_health_returns_failure_when_no_source_is_available():
    with patch("magent.health.probe_source", return_value=("source", False, "FAIL", "offline")), \
         patch("magent.health.probe_extra", return_value=("extra", False, "FAIL", "offline")), \
         patch("magent.headless.is_available", return_value=(False, "missing")), \
         patch("magent.config.load", return_value={"use_headless": False}):
        assert cli.main(["health"]) == 1


def test_health_ignores_missing_browser_when_headless_is_disabled():
    with patch("magent.health.probe_source", return_value=("source", True, "OK", "ready")), \
         patch("magent.health.probe_extra", return_value=("extra", False, "FAIL", "offline")), \
         patch("magent.headless.is_available", return_value=(False, "missing")), \
         patch("magent.config.load", return_value={"use_headless": False}):
        assert cli.main(["health"]) == 0


def test_health_requires_browser_when_headless_is_enabled():
    with patch("magent.health.probe_source", return_value=("source", True, "OK", "ready")), \
         patch("magent.health.probe_extra", return_value=("extra", True, "OK", "ready")), \
         patch("magent.headless.is_available", return_value=(False, "missing")), \
         patch("magent.config.load", return_value={"use_headless": True}):
        assert cli.main(["health"]) == 1
