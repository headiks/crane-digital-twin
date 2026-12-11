import pytest
from emulator.backend.app import Command, apply_command, engine, owners, release_session


def test_session_ownership_disconnect_pause_reset():
    engine.reset()
    owners.clear()
    a = object()
    b = object()
    apply_command(Command(action="move", x=1), a, 0)
    assert engine.cranes["CRANE_01"]["cmd_x"] == 1
    with pytest.raises(ValueError):
        apply_command(Command(action="move", x=-1), b, 0)
    apply_command(Command(action="stop"), b, 0)
    assert engine.cranes["CRANE_01"]["cmd_x"] == 1
    release_session(a)
    assert engine.cranes["CRANE_01"]["cmd_x"] == 0
    apply_command(Command(action="pause"), a, 0)
    with pytest.raises(ValueError):
        apply_command(Command(action="move", x=1), a, 0)
    apply_command(Command(action="reset"), a, 0)
    assert not engine.paused and not owners


def test_invalid_control_and_monitor_has_no_control_routes():
    with pytest.raises(ValueError):
        Command(action="move", x=2)
    from monitor.backend.app import app

    assert all(getattr(r, "methods", {"GET"}) <= {"GET", "HEAD"} for r in app.routes)
