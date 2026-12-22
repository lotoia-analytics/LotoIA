"""M-UI-ML-001-FIX — Central ML renderização nativa (sem HTML cru)."""

from __future__ import annotations


from dashboard.institutional_build import BUILD_MARKER


def test_build_marker_v79_native_render() -> None:
    assert BUILD_MARKER == "institutional-adm-runtime-v83"
