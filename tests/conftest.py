"""Test bench fixtures and the V&V results recorder.

Every test declares the requirement(s) it verifies with ``@pytest.mark.req("SRS-xxx")`` and a
test case ID with ``@pytest.mark.tc("TC-xxx-yy")``. After the run, a machine-readable results
file (``build/results.json``) feeds the traceability engine and the V&V portal.
"""

from __future__ import annotations

import inspect
import json
import os
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from pump import __version__
from pump.controller import Error, State
from tests.adapters.base import BenchAdapter
from tests.adapters.sil import SilAdapter

RESULTS: list[dict[str, Any]] = []


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption("--target", default="sil", choices=["sil", "hil"], help="test bench target")
    parser.addoption("--vv-results", default="build/results.json", help="V&V results JSON path")


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    """Process gate: every system-level test must trace to a requirement."""
    missing = [
        i.nodeid for i in items if "/unit/" not in i.nodeid.replace("\\", "/") and i.get_closest_marker("req") is None
    ]
    if missing:
        raise pytest.UsageError("tests without @pytest.mark.req: " + ", ".join(missing))
    unspecified = sorted(
        {
            i.nodeid.split("[")[0]
            for i in items
            if "/unit/" not in i.nodeid.replace("\\", "/")
            and not all(
                k in (getattr(i, "obj", None).__doc__ or "") for k in ("Description:", "Preconditions:", "Steps:")
            )
        }
    )
    if unspecified:
        raise pytest.UsageError(
            "tests without a specification (Description/Preconditions/Steps): " + ", ".join(unspecified)
        )


def source_ref(item: pytest.Item) -> str:
    line = item.reportinfo()[1]
    return f"{item.nodeid.split('::')[0]}#L{(line or 0) + 1}"


def pytest_runtest_setup(item: pytest.Item) -> None:
    SilAdapter.instances.clear()


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item: pytest.Item, call: pytest.CallInfo[None]) -> Iterator[None]:
    outcome = yield
    report = outcome.get_result()  # type: ignore[attr-defined]
    if report.when == "call" or (report.when == "setup" and report.outcome != "passed"):
        req = item.get_closest_marker("req")
        tc = item.get_closest_marker("tc")
        docstring = inspect.cleandoc(getattr(item, "obj", None).__doc__ or "")  # type: ignore[union-attr]
        doc = docstring.splitlines()
        param = item.nodeid.split("[", 1)[1].rstrip("]") if "[" in item.nodeid else ""
        parts = Path(str(item.fspath)).parts
        RESULTS.append(
            {
                "nodeid": item.nodeid,
                "tc": (tc.args[0] if tc else item.name) + (f"[{param}]" if param else ""),
                "title": doc[0] if doc else item.name,
                "requirements": list(req.args) if req else [],
                "level": parts[parts.index("tests") + 1] if "tests" in parts else "other",
                "spec": docstring,
                "execution_log": [line for a in SilAdapter.instances for line in a.log],
                "source": source_ref(item),
                "outcome": report.outcome,
                "duration_s": round(report.duration, 4),
                "message": str(report.longrepr.reprcrash.message)  # type: ignore[union-attr]
                if report.failed and hasattr(report.longrepr, "reprcrash")
                else "",
            }
        )


def pytest_sessionfinish(session: pytest.Session, exitstatus: int) -> None:
    path = Path(session.config.getoption("--vv-results"))
    path.parent.mkdir(parents=True, exist_ok=True)
    run_id = os.environ.get("GITHUB_RUN_ID", "")
    server, repo = os.environ.get("GITHUB_SERVER_URL", ""), os.environ.get("GITHUB_REPOSITORY", "")
    payload = {
        "version": f"v{__version__}",
        "ref": os.environ.get("VV_REF") or os.environ.get("GITHUB_REF_NAME", "local"),
        "commit": os.environ.get("GITHUB_SHA", "local")[:7],
        "trigger": os.environ.get("VV_TRIGGER", os.environ.get("GITHUB_EVENT_NAME", "local")),
        "run_id": f"{run_id}-{os.environ.get('GITHUB_RUN_ATTEMPT', '1')}" if run_id else "",
        "run_url": f"{server}/{repo}/actions/runs/{run_id}" if run_id else "",
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "results": RESULTS,
    }
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")


# ----------------------------------------------------------------- fixtures
@pytest.fixture
def dut(request: pytest.FixtureRequest) -> Iterator[BenchAdapter]:
    """Device under test on the selected bench (SIL by default)."""
    if request.config.getoption("--target") == "hil":
        pytest.skip("HIL rig not available in this environment")
    adapter = SilAdapter()
    yield adapter
    adapter.close()


def start_infusion(dut: BenchAdapter, rate: float = 100.0, vtbi: float = 500.0, confirm: bool = False) -> None:
    """Common precondition: programmed, primed and infusing."""
    assert dut.program(rate, vtbi, confirm) == Error.NONE
    assert dut.command("prime") == Error.NONE
    assert dut.run_until(lambda: dut.state == State.IDLE, 10) is not None
    assert dut.command("start") == Error.NONE
    assert dut.state == State.INFUSING


@pytest.fixture
def infusing(dut: BenchAdapter) -> BenchAdapter:
    """DUT infusing at 100 mL/h for 10 s (steady state)."""
    start_infusion(dut)
    dut.run(10)
    return dut
