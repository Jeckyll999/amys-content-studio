"""Hintergrund-Aufträge (Transkribieren, Schneiden, Rendern) mit Fortschrittsanzeige."""
from __future__ import annotations

import threading
import time
import traceback
from dataclasses import asdict, dataclass, field
from typing import Callable


@dataclass
class Job:
    project: str
    kind: str                 # new | cut | render
    title: str
    status: str = "running"   # running | done | error
    step: str = ""
    progress: float = 0.0
    error: str = ""
    result: dict = field(default_factory=dict)
    started: float = field(default_factory=time.time)
    finished: float | None = None

    def update(self, progress: float | None = None, step: str | None = None) -> None:
        if progress is not None:
            self.progress = round(max(0.0, min(progress, 100.0)), 1)
        if step is not None:
            self.step = step


class Jobs:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._jobs: dict[str, Job] = {}

    def get(self, project: str) -> Job | None:
        return self._jobs.get(project)

    def all(self) -> list[dict]:
        return [asdict(j) for j in self._jobs.values()]

    def running(self, project: str) -> bool:
        j = self._jobs.get(project)
        return bool(j and j.status == "running")

    def start(self, project: str, kind: str, title: str, fn: Callable[[Job], dict | None]) -> Job:
        with self._lock:
            if self.running(project):
                raise RuntimeError(f"Für '{project}' läuft bereits: {self._jobs[project].title}")
            job = Job(project=project, kind=kind, title=title)
            self._jobs[project] = job

        def runner() -> None:
            try:
                job.result = fn(job) or {}
                job.update(100, "Fertig")
                job.status = "done"
            except BaseException as e:  # noqa: BLE001 – Fehler gehen an die Oberfläche, nicht verloren
                job.status = "error"
                job.error = f"{e}\n\n{traceback.format_exc(limit=4)}"
            finally:
                job.finished = time.time()

        threading.Thread(target=runner, daemon=True, name=f"job-{project}").start()
        return job


JOBS = Jobs()
