import pytest
from conftest import ack, cycle, show

from tessericon.state import load, save, serialize


def test_atomic(tmp_path, cfg):
    p = tmp_path / "state.json"
    s = cycle(cfg, [show()])
    assert save(s, p)
    assert not save(load(p), p)
    assert serialize(load(p)) == serialize(s)
    assert list(tmp_path.iterdir()) == [p]


@pytest.mark.parametrize(
    "invalid", ["{}", '{"schema_version":2}', '{"events":{},"events":{}}', '{"events":']
)
def test_corrupt(tmp_path, invalid):
    p = tmp_path / "state.json"
    p.write_text(invalid)
    with pytest.raises(ValueError):
        load(p)


def test_failures_threshold_cooldown(cfg):
    s = ack(cycle(cfg))
    for h in range(0, 31, 3):
        s = cycle(cfg, old=s, hours=h, failed=("iticket",))
        assert [n.kind for n in s.outbox] == (["source"] if h in (6, 30) else [])
        ack(s, h)
    assert s.health["iticket"].consecutive_failures == 11
    s = cycle(cfg, old=s, hours=33)
    assert s.health["iticket"].consecutive_failures == 0


def test_disabled(cfg):
    cfg.sources["fest"].enabled = False
    s = cycle(cfg)
    assert "7/7" in s.outbox[0].text
    assert s.health["fest"].consecutive_failures == 0


def test_no_deletion(cfg):
    s = ack(cycle(cfg, [show()]))
    for i in range(3):
        s = cycle(cfg, old=s, hours=3 * i)
    e = next(iter(s.events.values()))
    assert e.observations[0].missing_complete_scans == 3
    assert e.status == "scheduled"
    assert not s.outbox
    assert not cycle(cfg, [show()], s, 12).outbox


def test_heartbeat(cfg):
    s = ack(cycle(cfg))
    assert not cycle(cfg, old=s, hours=42).outbox
    sunday = cycle(cfg, old=s, hours=45)
    assert [x.kind for x in sunday.outbox] == ["heartbeat"]
    assert not cycle(cfg, old=ack(sunday, 45), hours=48).outbox
    assert cycle(cfg, old=s, hours=72).outbox[0].kind == "heartbeat"


def test_maintenance_and_retention(cfg):
    s = ack(cycle(cfg, [show(date="2027-01-02")]))
    maintenance = s.heartbeat.last_maintenance_at
    s = cycle(cfg, old=s, hours=24 * 30)
    assert s.heartbeat.last_maintenance_at > maintenance
    assert not cycle(cfg, old=ack(s), hours=24 * 96).events


def test_late_baseline(cfg):
    s = ack(cycle(cfg, failed=["iticket"]))
    assert "iticket" not in s.initialized_sources
    assert not cycle(cfg, [show()], s, 3).outbox


def test_first_batch_notify(cfg):
    cfg.first_run = "notify_existing"
    s = cycle(cfg, [show()])
    assert sorted(n.kind for n in s.outbox) == ["baseline", "new"]
