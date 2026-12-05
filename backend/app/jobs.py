"""Research runs as background jobs, so they keep going when the browser leaves the page.

A run executes its event generator on its own thread and records every event. Any number of
clients can follow a run, from the start or from where they left off; a client disconnecting
does not stop it. Runs live in memory: a backend restart ends them. Finished portfolio runs
are saved to the database by the caller-supplied `on_finish`.
"""
import threading
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Callable, Iterator

KEEP_FINISHED_S = 3600  # finished runs stay listed for an hour so a returning page can replay them
PING_S = 15


@dataclass
class Run:
    id: str
    user_id: str
    kind: str  # "research" | "portfolio"
    params: dict
    created_at: str
    status: str = "running"  # running | done | error
    events: list[dict] = field(default_factory=list)
    finished_at: float | None = None
    cond: threading.Condition = field(default_factory=threading.Condition)

    def summary(self) -> dict:
        last_step = next((e for e in reversed(self.events) if e.get("type") == "step"), None)
        return {"id": self.id, "kind": self.kind, "params": self.params, "status": self.status,
                "created_at": self.created_at, "event_count": len(self.events),
                "last_step": last_step and {k: last_step.get(k) for k in ("step", "status", "detail", "ticker")}}


_runs: dict[str, Run] = {}
_lock = threading.Lock()


def _prune() -> None:
    cutoff = time.monotonic() - KEEP_FINISHED_S
    with _lock:
        for rid in [r.id for r in _runs.values() if r.finished_at and r.finished_at < cutoff]:
            del _runs[rid]


def new_id() -> str:
    return uuid.uuid4().hex[:12]


def start(user_id: str, kind: str, params: dict, events: Iterator[dict],
          on_finish: Callable[[Run], None] | None = None, run_id: str | None = None) -> Run:
    _prune()
    run = Run(id=run_id or new_id(), user_id=user_id, kind=kind, params=params,
              created_at=datetime.now(timezone.utc).isoformat(timespec="seconds"))

    def work() -> None:
        failed = False
        try:
            for ev in events:
                failed = failed or (ev.get("type") == "error" and "ticker" not in ev)
                with run.cond:
                    run.events.append(ev)
                    run.cond.notify_all()
        except Exception as exc:  # the generators report their own errors; this is a last resort
            failed = True
            with run.cond:
                run.events.append({"type": "error", "message": f"{type(exc).__name__}: {exc}"})
        if on_finish:
            try:
                on_finish(run)
            except Exception:
                pass
        with run.cond:
            run.status = "error" if failed else "done"
            run.finished_at = time.monotonic()
            run.cond.notify_all()

    with _lock:
        _runs[run.id] = run
    threading.Thread(target=work, name=f"run-{run.id}", daemon=True).start()
    return run


def get(run_id: str, user_id: str) -> Run | None:
    run = _runs.get(run_id)
    return run if run and run.user_id == user_id else None


def list_for(user_id: str) -> list[Run]:
    _prune()
    with _lock:
        mine = [r for r in _runs.values() if r.user_id == user_id]
    return sorted(mine, key=lambda r: r.created_at, reverse=True)


def active(user_id: str, kind: str) -> Run | None:
    return next((r for r in list_for(user_id) if r.kind == kind and r.status == "running"), None)


def follow(run: Run, after: int = 0) -> Iterator[dict | None]:
    """Yield the run's events from index `after`, then new ones as they arrive, until it finishes.
    Yields None every PING_S seconds while waiting so the caller can send a keep-alive."""
    i = max(0, after)
    while True:
        with run.cond:
            if i >= len(run.events) and run.status == "running":
                run.cond.wait(timeout=PING_S)
            batch, finished = run.events[i:], run.status != "running"
        if batch:
            yield from batch
            i += len(batch)
        elif finished:
            return
        else:
            yield None
