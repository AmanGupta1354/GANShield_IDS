from pathlib import Path

import pytest

import pcap_watcher


@pytest.fixture
def dirs(tmp_path, monkeypatch):
    flow_dir, pcap_dir, attack_dir = (tmp_path / n for n in ("flow", "pcap", "attack_log"))
    flow_dir.mkdir()
    pcap_dir.mkdir()
    monkeypatch.setattr(pcap_watcher.settings, "FLOW_OUTPUT_DIR", str(flow_dir))
    monkeypatch.setattr(pcap_watcher.settings, "CAPTURE_PCAP_DIR", str(pcap_dir))
    monkeypatch.setattr(pcap_watcher, "_ATTACK_LOG_DIR", attack_dir)
    return flow_dir, pcap_dir, attack_dir


def _make_pairs(flow_dir: Path, pcap_dir: Path, n: int):
    stems = [f"capture_20261205_1200{i:02d}" for i in range(n)]
    for stem in stems:
        (flow_dir / f"{stem}.csv").write_text("x")
        (pcap_dir / f"{stem}.pcap").write_bytes(b"x")
    return stems


def _fake_ingest(calls, has_attack):
    def ingest(rows, source):
        calls.append((rows, source))
        return {"processed": len(rows), "has_attack": has_attack}
    return ingest


def test_rotation_keeps_only_newest_benign_pairs(dirs):
    flow_dir, pcap_dir, attack_dir = dirs
    stems = _make_pairs(flow_dir, pcap_dir, 8)

    pcap_watcher._rotate_files(str(flow_dir / f"{stems[-1]}.csv"), had_attack=False)

    keep = stems[-pcap_watcher._KEEP_LAST_N:]
    assert sorted(p.stem for p in flow_dir.glob("*.csv")) == keep
    assert sorted(p.stem for p in pcap_dir.glob("*.pcap")) == keep
    assert not any(attack_dir.glob("*"))


def test_attack_pair_is_archived_not_deleted(dirs):
    flow_dir, pcap_dir, attack_dir = dirs
    stems = _make_pairs(flow_dir, pcap_dir, 3)

    pcap_watcher._rotate_files(str(flow_dir / f"{stems[0]}.csv"), had_attack=True)

    assert sorted(p.name for p in attack_dir.iterdir()) == [f"{stems[0]}.csv", f"{stems[0]}.pcap"]
    assert sorted(p.stem for p in flow_dir.glob("*.csv")) == stems[1:]
    assert sorted(p.stem for p in pcap_dir.glob("*.pcap")) == stems[1:]


def test_convert_pcap_ingests_and_archives_attacks(dirs, monkeypatch):
    _, pcap_dir, attack_dir = dirs
    pcap = pcap_dir / "capture_20261205_120000.pcap"
    pcap.write_bytes(b"x")
    rows = [{"Dst Port": 8000}]
    calls = []
    monkeypatch.setattr(pcap_watcher, "pcap_to_flows", lambda path, bpf_ports: rows)
    monkeypatch.setattr(pcap_watcher.pipeline, "ingest_rows", _fake_ingest(calls, True))

    csv_path = pcap_watcher._convert_pcap(str(pcap))

    assert calls == [(rows, "pcap")]
    assert Path(csv_path).name == "capture_20261205_120000.csv"
    assert sorted(p.name for p in attack_dir.iterdir()) == [
        "capture_20261205_120000.csv", "capture_20261205_120000.pcap",
    ]


def test_convert_pcap_with_no_flows_skips_ingest(dirs, monkeypatch):
    flow_dir, pcap_dir, _ = dirs
    pcap = pcap_dir / "capture_20261205_120000.pcap"
    pcap.write_bytes(b"x")
    calls = []
    monkeypatch.setattr(pcap_watcher, "pcap_to_flows", lambda path, bpf_ports: [])
    monkeypatch.setattr(pcap_watcher.pipeline, "ingest_rows", _fake_ingest(calls, False))

    assert pcap_watcher._convert_pcap(str(pcap)) is not None
    assert calls == []
    assert (flow_dir / "capture_20261205_120000.csv").exists()


def test_convert_pcap_returns_none_on_error(dirs, monkeypatch):
    _, pcap_dir, _ = dirs

    def boom(path, bpf_ports):
        raise OSError("corrupt pcap")
    monkeypatch.setattr(pcap_watcher, "pcap_to_flows", boom)
    assert pcap_watcher._convert_pcap(str(pcap_dir / "bad.pcap")) is None


def test_start_skips_pcaps_that_were_already_processed(dirs):
    # The kept pcap/csv pairs must not be ingested again on every capture start.
    flow_dir, pcap_dir, _ = dirs
    _make_pairs(flow_dir, pcap_dir, 3)
    (pcap_dir / "capture_20261205_130000.pcap").write_bytes(b"x")  # never converted

    pending = pcap_watcher.pending_pcaps(pcap_dir)

    assert [p.name for p in pending] == ["capture_20261205_130000.pcap"]
