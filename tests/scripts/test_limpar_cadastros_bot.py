from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest

from lotoia.database import database as db
from scripts.ops import limpar_cadastros_bot as script

OLD = datetime(2026, 12, 1, tzinfo=UTC)
NEW = script.CUTOFF + timedelta(hours=1)
LOT = {"ml_enabled": False, "seed": 1, "strategy": "x", "ranking_score": 0.0, "execution_time_ms": 0.0}


def _seed(path: Path) -> None:
    with db.get_session(path) as s:
        for i, when in ((1, OLD), (2, NEW)):
            s.add(db.LotoiaClient(id=i, phone=f"p{i}", created_at=when, data_expiracao=OLD))
            s.add(db.WhatsAppConversationState(phone=f"p{i}", updated_at=when))
            s.add(db.MessengerConversationState(psid=f"m{i}", updated_at=when))
        s.flush()
        for i in (1, 2):
            s.add(db.LotoiaClientDailyUsage(client_id=i, usage_date=date(2026, 12, 1)))
            s.add(db.LotoiaClientResultNotice(client_id=i, contest_number=3861))
        for i, source in ((1, "whatsapp_bot"), (2, "messenger"), (3, "test")):
            s.add(db.Lead(id=i, first_name="n", whatsapp=f"l{i}", source=source, created_at=OLD))
        s.flush()
        for i in (1, 3):
            s.add(db.GenerationEvent(id=i, lead_id=i, first_name="n", whatsapp=f"l{i}", generated_games=[[i]], **LOT))
        s.commit()


def _clean(path: Path, scope: str) -> None:
    with db.get_session(path) as s:
        script.clean(s.connection(), scope)
        s.commit()


@pytest.mark.parametrize(("scope", "leads"), [("bot", [3]), ("bot-e-testes", [])])
def test_deletes_only_old_records_and_keeps_lots(tmp_path: Path, scope: str, leads: list[int]) -> None:
    path = tmp_path / "lotoia.db"
    _seed(path)
    _clean(path, scope)
    with db.get_session(path) as s:
        assert [c.id for c in s.query(db.LotoiaClient)] == [2]
        assert [u.client_id for u in s.query(db.LotoiaClientDailyUsage)] == [2]
        assert [n.client_id for n in s.query(db.LotoiaClientResultNotice)] == [2]
        assert [w.phone for w in s.query(db.WhatsAppConversationState)] == ["p2"]
        assert [m.psid for m in s.query(db.MessengerConversationState)] == ["m2"]
        assert [lead.id for lead in s.query(db.Lead)] == leads
        lots = {e.id: (e.whatsapp, e.first_name, e.lead_id, e.generated_games) for e in s.query(db.GenerationEvent)}
        assert lots[1] == ("", "", None, [[1]])
        assert lots[3] == (("l3", "n", 3, [[3]]) if leads else ("", "", None, [[3]]))


def test_stops_when_a_plan_is_active(tmp_path: Path) -> None:
    path = tmp_path / "lotoia.db"
    _seed(path)
    with db.get_session(path) as s:
        s.get(db.LotoiaClient, 1).data_expiracao = datetime.now(UTC) + timedelta(days=5)
        s.commit()
    with pytest.raises(RuntimeError):
        _clean(path, "bot")
    with db.get_session(path) as s:
        assert s.query(db.LotoiaClient).count() == 2
