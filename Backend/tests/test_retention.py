from datetime import datetime, timezone

from database import FlowLog, RequestLog, trim_flow_logs, trim_request_logs


def _add_requests(db, n):
    for i in range(n):
        db.add(RequestLog(
            timestamp=datetime.now(timezone.utc), method="GET", path=f"/r/{i}",
            status_code=200, duration_ms=1.0,
        ))
    db.commit()


def _add_flows(db, labels):
    for label in labels:
        db.add(FlowLog(
            timestamp=datetime.now(timezone.utc), label=label, confidence=0.9,
            is_attack=label != "Benign",
        ))
    db.commit()


def test_trim_request_logs_keeps_newest(db_session):
    db_session.query(RequestLog).delete()
    db_session.commit()
    _add_requests(db_session, 12)

    deleted = trim_request_logs(db_session, 5)

    assert deleted == 7
    paths = [r.path for r in db_session.query(RequestLog).order_by(RequestLog.id)]
    assert paths == [f"/r/{i}" for i in range(7, 12)]


def test_trim_request_logs_noop_under_cap(db_session):
    db_session.query(RequestLog).delete()
    db_session.commit()
    _add_requests(db_session, 3)
    assert trim_request_logs(db_session, 5) == 0
    assert trim_request_logs(db_session, 0) == 0
    assert db_session.query(RequestLog).count() == 3


def test_trim_flow_logs_drops_benign_first(db_session):
    db_session.query(FlowLog).delete()
    db_session.commit()
    _add_flows(db_session, ["DoS attacks-Hulk", "Benign", "Benign", "Bot", "Benign"])

    deleted = trim_flow_logs(db_session, 3)

    assert deleted == 2
    remaining = [f.label for f in db_session.query(FlowLog).order_by(FlowLog.id)]
    assert remaining == ["DoS attacks-Hulk", "Bot", "Benign"]


def test_trim_flow_logs_falls_back_to_oldest_attacks(db_session):
    db_session.query(FlowLog).delete()
    db_session.commit()
    _add_flows(db_session, ["Bot", "Benign", "SSH-Bruteforce", "DoS attacks-Hulk"])

    deleted = trim_flow_logs(db_session, 2)

    assert deleted == 2
    remaining = [f.label for f in db_session.query(FlowLog).order_by(FlowLog.id)]
    assert remaining == ["SSH-Bruteforce", "DoS attacks-Hulk"]
