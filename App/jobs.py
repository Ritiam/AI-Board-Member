"""Parse jobs: download the PDF from Drive -> run pipeline.py in its own process -> upload the result.
With reuse=True a re-parse downloads the Docling JSON already in Parsed/ instead and skips the slow PDF step.

Each job runs in a background thread with its own Drive client (the Google client is not thread-safe).
Stop kills the pipeline process (and everything it started), then deletes the temp folder and any
half-uploaded Drive folder, so nothing half-done is left anywhere.
"""
import atexit
import json
import math
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional

import drive_io
from config import PIPELINE_DIR

WORK_ROOT = Path(tempfile.gettempdir()) / "ai_board_member"


def sweep_stale() -> None:
    """At start-up no job can be running, so any temp folder left by a crash is garbage."""
    shutil.rmtree(WORK_ROOT, ignore_errors=True)


def kill_tree(proc: subprocess.Popen) -> None:
    if proc.poll() is not None:
        return
    try:
        if os.name == "nt":
            subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True)
        else:
            os.killpg(proc.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError, OSError):
        proc.kill()
    try:
        proc.wait(timeout=10)
    except subprocess.TimeoutExpired:
        pass


@dataclass
class Job:
    owner: str
    company: str
    doc_id: str
    state: str = "running"          # running | done | failed | stopped
    percent: int = 0
    label: str = "Starting"
    error: str = ""
    started: float = field(default_factory=time.time)
    stop_flag: threading.Event = field(default_factory=threading.Event)
    proc: Optional[subprocess.Popen] = None
    workdir: Optional[Path] = None
    incoming: Optional[tuple] = None        # (company_folder_id, folder_id) of an unfinished upload
    base_label: str = ""
    reading_since: Optional[float] = None   # set while the (slow, progress-less) PDF reading step runs

    def public(self) -> dict:
        return {"company": self.company, "doc_id": self.doc_id, "state": self.state, "percent": self.percent,
                "label": self.label, "error": self.error}


class JobManager:
    def __init__(self):
        self._jobs: dict[tuple, Job] = {}
        self._lock = threading.Lock()
        self.pipeline_cmd = [sys.executable, str(PIPELINE_DIR / "pipeline.py")]
        atexit.register(self.stop_all)

    def get(self, owner: str, doc_id: str) -> Optional[Job]:
        return self._jobs.get((owner, doc_id))

    def for_owner(self, owner: str) -> list[dict]:
        return [j.public() for (o, _), j in self._jobs.items() if o == owner]

    def is_running(self, doc_id: str) -> bool:
        """Anyone's running job for this document (two people must not parse the same file at once)."""
        return any(j.state == "running" and j.doc_id == doc_id for j in self._jobs.values())

    def start(self, owner: str, company: str, doc_id: str, pdf_id: str, make_service: Callable,
              company_folder_id: Callable[[object], str], reuse: bool = False) -> Job:
        with self._lock:
            if self.is_running(doc_id):
                raise RuntimeError("busy")
            job = Job(owner, company, doc_id)
            self._jobs[(owner, doc_id)] = job
        threading.Thread(target=self._run, args=(job, pdf_id, make_service, company_folder_id, reuse), daemon=True).start()
        return job

    # ----------------------------------------------------------------- worker
    def _run(self, job: Job, pdf_id: str, make_service, company_folder_id, reuse: bool = False) -> None:
        service = None
        try:
            service = make_service()
            job.workdir = WORK_ROOT / uuid.uuid4().hex
            source = job.workdir / "in" / f"{job.doc_id}.pdf"
            out = job.workdir / "out"
            stop = job.stop_flag.is_set
            progress = lambda f: setattr(job, "percent", int(f * 8))

            json_id = None
            if reuse:                       # the Docling file from an earlier run, if it is still in Parsed/
                job.label = "Looking for the earlier Docling file"
                json_id = drive_io.find_docling_json(service, company_folder_id(service), job.doc_id)
            if json_id:
                job.label = "Downloading the earlier Docling file from Drive"
                source = source.with_suffix(".json")
                drive_io.download_file(service, json_id, source, stop, progress)
            else:
                job.label = "Downloading the PDF from Drive"
                drive_io.download_file(service, pdf_id, source, stop, progress)

            self._run_pipeline(job, source, out)

            job.label, job.percent = "Uploading to Drive", 86
            folder = company_folder_id(service)
            drive_io.publish(
                service, folder, job.doc_id, out / job.doc_id, stop,
                lambda d, n: setattr(job, "percent", 86 + int(13 * d / max(n, 1))),
                on_incoming=lambda fid: setattr(job, "incoming", (folder, fid)))
            job.incoming = None
            job.state, job.percent, job.label = "done", 100, "Done"
        except drive_io.Stopped:
            job.state, job.label = "stopped", "Stopped"
        except Exception as e:
            job.state, job.error, job.label = ("stopped", "", "Stopped") if job.stop_flag.is_set() else (
                "failed", str(e) or type(e).__name__, "Failed")
        finally:
            self._cleanup(job, service)

    def _run_pipeline(self, job: Job, source: Path, out: Path) -> None:
        kwargs = {"start_new_session": True} if os.name != "nt" else {"creationflags": 0x00000200}  # new process group
        job.proc = subprocess.Popen(
            self.pipeline_cmd + ["run", str(source), "--out", str(out), "--json-progress"],
            cwd=str(PIPELINE_DIR), stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, bufsize=1, **kwargs)
        if job.stop_flag.is_set():              # Stop pressed while the process was being created
            kill_tree(job.proc)
            raise drive_io.Stopped()
        error = ""
        threading.Thread(target=self._tick_reading, args=(job, job.proc), daemon=True).start()
        for line in job.proc.stdout:
            try:
                msg = json.loads(line)
            except ValueError:
                continue
            if "percent" in msg:
                # percent 2 = the PDF reading step: Docling reports no progress, so _tick_reading animates it
                job.reading_since = (job.reading_since or time.time()) if msg["percent"] <= 2 else None
                job.percent, job.label = 8 + int(msg["percent"] * 0.78), msg["label"]
                job.base_label = msg["label"]
            if "error" in msg:
                error = msg["error"]
        code = job.proc.wait()
        if job.stop_flag.is_set():
            raise drive_io.Stopped()
        if code != 0:
            raise RuntimeError(error or f"the pipeline stopped with exit code {code}")

    @staticmethod
    def _tick_reading(job: Job, proc) -> None:
        """While the PDF is being read there is no real progress to show, so show that it is alive:
        elapsed time in the label and a bar that creeps towards (never reaches) the end of that step."""
        while proc.poll() is None and not job.stop_flag.is_set():
            if job.reading_since:
                secs = int(time.time() - job.reading_since)
                job.percent = 9 + int(48 * (1 - math.exp(-secs / 420)))
                job.label = f"{job.base_label} ({secs // 60} min {secs % 60:02d} s so far)"
            time.sleep(1)

    def _cleanup(self, job: Job, service) -> None:
        if job.proc:
            kill_tree(job.proc)
        if job.workdir:
            shutil.rmtree(job.workdir, ignore_errors=True)
        if job.incoming and service:                      # unfinished upload: remove it (the old parsed folder is untouched)
            try:
                drive_io.delete(service, job.incoming[1])
            except Exception:
                pass
        job.incoming = None

    # ----------------------------------------------------------------- stop
    def stop(self, owner: str, doc_id: str) -> bool:
        job = self.get(owner, doc_id)
        if not job or job.state != "running":
            return False
        job.stop_flag.set()
        job.label = "Stopping and cleaning up"
        if job.proc:
            kill_tree(job.proc)
        return True

    def stop_all(self) -> None:
        for j in list(self._jobs.values()):
            if j.state == "running":
                j.stop_flag.set()
                if j.proc:
                    kill_tree(j.proc)
                if j.workdir:
                    shutil.rmtree(j.workdir, ignore_errors=True)
