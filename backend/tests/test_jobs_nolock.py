"""A job may opt out of the shared heavy-job lock (used by the update download)."""
import threading

from app import jobs
from conftest import wait_job


def test_job_with_its_own_lock_does_not_block_regular_jobs():
    release = threading.Event()
    started = threading.Event()

    def slow(upd):
        started.set()
        release.wait(5)
        return {"ok": 1}

    own = threading.Lock()
    slow_id = jobs.start_job("update", slow, lock=own)
    assert started.wait(5)
    try:
        assert wait_job(jobs.start_job("export", lambda upd: {"ok": 2}), 5)["status"] == "done"
    finally:
        release.set()
        assert wait_job(slow_id, 5)["status"] == "done"


def test_job_with_its_own_lock_stays_cancellable_and_reports_progress():
    started = threading.Event()

    def slow(upd):
        started.set()
        while True:
            upd(7, "trabajando")
            threading.Event().wait(0.02)

    jid = jobs.start_job("update", slow, lock=threading.Lock())
    assert started.wait(5)
    jobs.cancel_job(jid)
    assert wait_job(jid, 5)["status"] == "cancelled"


def test_two_jobs_sharing_a_custom_lock_run_one_at_a_time():
    own = threading.Lock()
    release, order = threading.Event(), []

    def first(upd):
        order.append("first")
        release.wait(5)

    def second(upd):
        order.append("second")

    a = jobs.start_job("update", first, lock=own)
    threading.Event().wait(0.2)
    b = jobs.start_job("update", second, lock=own)
    threading.Event().wait(0.2)
    assert order == ["first"]
    release.set()
    wait_job(a, 5), wait_job(b, 5)
    assert order == ["first", "second"]
