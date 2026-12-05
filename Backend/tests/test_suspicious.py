import numpy as np
from sqlalchemy import create_engine, inspect

import database
from config import settings
from database import FlowLog
from pipeline import pipeline
from predictor import predictor


def test_migration_adds_is_suspicious_to_old_database(tmp_path, monkeypatch):
    old = create_engine(f"sqlite:///{tmp_path / 'old.db'}")
    with old.begin() as conn:
        conn.exec_driver_sql(
            "CREATE TABLE flow_logs (id INTEGER PRIMARY KEY, timestamp DATETIME, "
            "label VARCHAR NOT NULL, confidence FLOAT NOT NULL, is_attack BOOLEAN NOT NULL, "
            "src_ip VARCHAR, dst_ip VARCHAR, src_port INTEGER, dst_port INTEGER, "
            "protocol VARCHAR, raw_features TEXT)"
        )
        conn.exec_driver_sql(
            "INSERT INTO flow_logs (label, confidence, is_attack) VALUES ('Bot', 0.9, 1)"
        )
    monkeypatch.setattr(database, "engine", old)

    database.init_db()
    database.init_db()  # idempotent

    columns = {c["name"] for c in inspect(old).get_columns("flow_logs")}
    assert "is_suspicious" in columns
    with old.connect() as conn:
        assert conn.exec_driver_sql("SELECT is_suspicious FROM flow_logs").scalar() == 0


def test_suspicious_flows_keep_their_class_in_stats(client, auth_headers, db_session,
                                                    zero_features, monkeypatch):
    db_session.query(FlowLog).delete()
    db_session.commit()
    monkeypatch.setattr(settings, "SUSPICIOUS_CONFIDENCE", 0.6)
    sure, unsure = np.zeros(15), np.zeros(15)  # model has 15 classes
    sure[1], unsure[1] = 0.95, 0.4
    monkeypatch.setattr(predictor.model, "predict", lambda x: np.array([1, 1]))
    monkeypatch.setattr(predictor.model, "predict_proba", lambda x: np.array([sure, unsure]))

    pipeline.ingest_payloads([{"features": zero_features}, {"features": zero_features}])

    bot = predictor.encoder.classes_[1]
    logs = client.get("/logs", headers=auth_headers).json()
    assert sorted(log["suspicious"] for log in logs) == [False, True]
    assert {log["label"] for log in logs} == {bot}
    top = client.get("/stats", headers=auth_headers).json()["top_attacks"]
    assert top == [{"label": bot, "count": 2}]
