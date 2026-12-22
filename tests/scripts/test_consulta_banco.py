from __future__ import annotations

import pytest

from scripts.ops.consulta_banco import extract_armor
from scripts.ops.consulta_banco_runner import RECIPIENT, QueryRefused, check_sql


@pytest.mark.parametrize(
    "sql",
    [
        "select 1",
        "  -- nota\n/* outra */ WITH a AS (SELECT 1) TABLE a",
        "EXPLAIN SELECT 1",
        "SHOW server_version",
    ],
)
def test_accepts_read_statements(sql):
    assert check_sql(sql)


@pytest.mark.parametrize(
    "sql",
    [
        "",
        "-- select 1",
        "DELETE FROM leads",
        "/* select */ DROP TABLE leads",
        "SET ROLE postgres",
        "DO $$ BEGIN END $$",
        "COPY leads TO PROGRAM 'cat'",
        "SELECT set_config('role', 'postgres', false)",
        "selected",
    ],
)
def test_refuses_everything_else(sql):
    with pytest.raises(QueryRefused):
        check_sql(sql)


def test_recipient_must_be_a_single_age_key():
    assert RECIPIENT.fullmatch("age1" + "q" * 58)
    assert not RECIPIENT.fullmatch("age1" + "q" * 58 + "\n-o x")


def test_extract_armor_removes_log_timestamps():
    stamp = "2026-12-22T08:23:04.2299414Z "
    lines = ["-----BEGIN AGE ENCRYPTED FILE-----", "YWJj", "-----END AGE ENCRYPTED FILE-----"]
    log = "".join(f"{stamp}{line}\n" for line in ["antes", *lines, "depois"])
    assert extract_armor(log) == "\n".join(lines) + "\n"
