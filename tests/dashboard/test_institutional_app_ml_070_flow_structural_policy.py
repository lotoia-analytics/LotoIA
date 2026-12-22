from __future__ import annotations


from dashboard.institutional_build import BUILD_MARKER
def test_build_marker_v59() -> None:
    assert BUILD_MARKER == "institutional-adm-runtime-v83"
