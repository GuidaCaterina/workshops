"""Shared pytest options, as in workshops 3-6."""

import pytest


def pytest_addoption(parser: pytest.Parser) -> None:
    """Require an explicit flag before running billable model calls."""
    parser.addoption(
        "--run-live",
        action="store_true",
        default=False,
        help="run live model tests that may incur OpenRouter charges",
    )


def pytest_collection_modifyitems(
    config: pytest.Config, items: list[pytest.Item]
) -> None:
    """Skip live tests unless the caller explicitly opts in."""
    if config.getoption("--run-live"):
        return
    skip_live = pytest.mark.skip(reason="live model calls require --run-live")
    for item in items:
        if item.get_closest_marker("live"):
            item.add_marker(skip_live)
