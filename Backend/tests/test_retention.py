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


def test_trim_flow_logs_benign_cap_spares_attacks(db_session):
    db_session.query(FlowLog).delete()
    db_session.commit()
    _add_flows(db_session, ["DoS attacks-Hulk", "Benign", "Benign", "Bot", "Benign"])

    deleted = trim_flow_logs(db_session, max_benign_rows=1, max_attack_rows=0)

    assert deleted == 2
    remaining = [f.label for f in db_session.query(FlowLog).order_by(FlowLog.id)]
    assert remaining == ["DoS attacks-Hulk", "Bot", "Benign"]


def test_trim_flow_logs_attack_cap_spares_benign(db_session):
    db_session.query(FlowLog).delete()
    db_session.commit()
    _add_flows(db_session, ["Bot", "Benign", "SSH-Bruteforce", "DoS attacks-Hulk"])

    deleted = trim_flow_logs(db_session, max_benign_rows=1, max_attack_rows=2)

    assert deleted == 1
    remaining = [f.label for f in db_session.query(FlowLog).order_by(FlowLog.id)]
    assert remaining == ["Benign", "SSH-Bruteforce", "DoS attacks-Hulk"]


def test_trim_flow_logs_noop_under_caps(db_session):
    db_session.query(FlowLog).delete()
    db_session.commit()
    _add_flows(db_session, ["Bot", "Benign"])
    assert trim_flow_logs(db_session, 5, 5) == 0
    assert db_session.query(FlowLog).count() == 2


def test_trim_request_logs_keeps_errors_longest(db_session):
    db_session.query(RequestLog).delete()
    db_session.commit()
    for i, code in enumerate([401, 200, 200, 500, 200]):
        db_session.add(RequestLog(
            timestamp=datetime.now(timezone.utc), method="POST", path=f"/r/{i}",
            status_code=code, duration_ms=1.0,
        ))
    db_session.commit()

    assert trim_request_logs(db_session, 3) == 2
    codes = [r.status_code for r in db_session.query(RequestLog).order_by(RequestLog.id)]
    assert codes == [401, 500, 200]
    # Once only errors remain, the oldest of them go.
    assert trim_request_logs(db_session, 1) == 2
    codes = [r.status_code for r in db_session.query(RequestLog).order_by(RequestLog.id)]
    assert codes == [500]
