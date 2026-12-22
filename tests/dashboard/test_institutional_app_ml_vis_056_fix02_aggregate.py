from __future__ import annotations


import dashboard.institutional_app as institutional_app
from dashboard.institutional_build import BUILD_MARKER
def test_build_marker_v37() -> None:
    assert BUILD_MARKER == "institutional-adm-runtime-v51"
    assert institutional_app.APP_BUILD == BUILD_MARKER
