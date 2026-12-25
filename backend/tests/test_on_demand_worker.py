"""On-demand workers (Google Cloud): start one when work is queued, stop it when there is none."""
import threading
import time

from app import worker
from app.core import settings_store, wake
from app.core.jobs import enqueue, handler
from app.db import migrate, session
from app.models import Job, Setting


def _reset():
    migrate()
    with session() as s:
        s.query(Job).delete()
        s.query(Setting).filter(Setting.key.like("worker%")).delete(synchronize_session=False)
    wake._local["at"] = 0.0


def test_no_worker_job_means_no_wake(monkeypatch):
    _reset()
    monkeypatch.delenv("WORKER_JOB", raising=False)
    assert wake.wake("process_claim") is False


def test_wake_starts_one_worker_per_burst(monkeypatch):
    _reset()
    started = []
    monkeypatch.setenv("WORKER_JOB", "projects/p/locations/r/jobs/claimproof-worker")
    monkeypatch.setattr(wake, "_run_job", lambda name: started.append(name))
    assert wake.wake("process_claim") is True
    for _ in range(20):                                   # a ZIP import of 20 claims
        wake.wake("process_claim")
    assert len(started) == 1
    wake._local["at"] = 0.0                               # another API instance: the shared slot still holds
    assert wake.wake("process_claim") is False
    assert len(started) == 1


def test_awake_worker_is_not_woken_but_a_draining_one_is(monkeypatch):
    _reset()
    started = []
    monkeypatch.setenv("WORKER_JOB", "projects/p/locations/r/jobs/claimproof-worker")
    monkeypatch.setattr(wake, "_run_job", lambda name: started.append(name))
    worker.heartbeat("worker@a", ["claims"], mode="on_demand")
    assert wake.wake("process_claim") is False
    worker.heartbeat("worker@a", ["claims"], draining=True, mode="on_demand")
    assert wake.wake("process_claim") is True
    assert len(started) == 1


def test_failed_start_lets_the_next_job_try_again(monkeypatch):
    _reset()
    monkeypatch.setenv("WORKER_JOB", "projects/p/locations/r/jobs/claimproof-worker")

    def boom(name):
        raise RuntimeError("403")
    monkeypatch.setattr(wake, "_run_job", boom)
    assert wake.wake("process_claim") is False
    assert not settings_store.get(wake.WAKE_KEY)
    wake._local["at"] = 0.0
    monkeypatch.setattr(wake, "_run_job", lambda name: None)
    assert wake.wake("process_claim") is True


def test_enqueue_wakes_a_worker(monkeypatch):
    _reset()
    started = []
    monkeypatch.setenv("WORKER_JOB", "projects/p/locations/r/jobs/claimproof-worker")
    monkeypatch.setattr(wake, "_run_job", lambda name: started.append(name))
    enqueue("core_sweep", {})
    assert started == ["projects/p/locations/r/jobs/claimproof-worker"]
    enqueue("core_sweep", {}, delay_s=3600)               # far in the future: the scheduled run takes it
    assert len(started) == 1


def test_on_demand_worker_does_its_work_then_stops(monkeypatch):
    _reset()
    done = []

    @handler("test_ping")
    def ping(payload):
        done.append(payload["n"])

    monkeypatch.delenv("WORKER_JOB", raising=False)
    monkeypatch.setenv("WORKER_IDLE_EXIT", "1")
    monkeypatch.setenv("WORKER_NAME", "ondemand")
    monkeypatch.delenv("WORKER_QUEUES", raising=False)
    for n in range(3):
        enqueue("test_ping", {"n": n})
    t0 = time.time()
    worker.main()                                         # returns by itself once the queue is empty
    assert time.time() - t0 < 20
    assert sorted(done) == [0, 1, 2]
    with session() as s:
        assert s.query(Job).filter(Job.status == "queued").count() == 0
        assert not s.query(Setting).filter(Setting.key.like("worker:ondemand%")).count()   # heartbeat removed
    assert threading.main_thread().is_alive()
