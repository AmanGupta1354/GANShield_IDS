import packet_capture


def test_repeated_sniff_errors_stop_capture_and_record_reason(monkeypatch):
    def boom(**kwargs):
        raise OSError("adapter vanished")
    monkeypatch.setattr(packet_capture, "sniff", boom)
    monkeypatch.setattr(packet_capture.time, "sleep", lambda s: None)
    cap = packet_capture.PacketCapture(interface="x", interval=1, bpf_filter="tcp port 8000")
    cap.running = True

    cap._capture_loop()

    assert cap.running is False
    assert cap.last_error["message"] == "OSError: adapter vanished"
    assert cap.last_error["stopped"] is True
