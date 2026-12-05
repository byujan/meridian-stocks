import threading

from app import jobs


def test_run_keeps_going_without_a_follower_and_replays():
    gate = threading.Event()

    def events():
        yield {"type": "step", "step": "a"}
        gate.wait(5)
        yield {"type": "step", "step": "b"}

    run = jobs.start("u1", "research", {}, events())
    follower = jobs.follow(run)
    assert next(follower)["step"] == "a"
    follower.close()  # the browser left the page
    gate.set()
    assert [e["step"] for e in jobs.follow(run)] == ["a", "b"]
    assert run.status == "done"
    assert jobs.get(run.id, "u1") is run and jobs.get(run.id, "u2") is None


def test_run_error_status_and_on_finish():
    seen = []

    def events():
        yield {"type": "error", "message": "boom"}

    run = jobs.start("u1", "portfolio", {}, events(), on_finish=lambda r: seen.append(len(r.events)))
    list(jobs.follow(run))
    assert run.status == "error" and seen == [1]


def test_generator_crash_is_recorded():
    def events():
        yield {"type": "step", "step": "a"}
        raise RuntimeError("bad")

    run = jobs.start("u1", "research", {}, events())
    evs = list(jobs.follow(run))
    assert evs[-1]["type"] == "error" and "bad" in evs[-1]["message"] and run.status == "error"
