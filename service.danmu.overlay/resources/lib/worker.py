"""Latest-request-wins executor with bounded workers and one pending job.

Playback callbacks only enqueue/cancel immutable job descriptors. No blocking
I/O, file parsing, thread joining, or Kodi GUI work in submit/cancel. At most
two workers run, at most one pending request; stale results are suppressed.
"""
from dataclasses import dataclass
import threading
import time

from client import Cancelled, DanmuError
from cancellation import CancelSignal
from pipeline import Result


@dataclass
class _Job:
    generation: int
    media: object
    layout: object
    cancel: CancelSignal
    deadline: float


class LatestWorker:
    def __init__(self, fetch, workers=2, budget=40):
        if workers not in (1,2) or not 0.05<=budget<=90:
            raise ValueError("unsafe worker configuration")
        self._fetch=fetch
        self._budget=budget
        self._condition=threading.Condition()
        self._generation=0
        self._pending=None
        self._running={}
        self._result=None
        self._closed=False
        self._threads=[]
        for i in range(workers):
            t=threading.Thread(target=self._run,name="DanmuFetch%d"%i,daemon=True)
            t.start()
            self._threads.append(t)

    def submit(self,media,layout):
        with self._condition:
            if self._closed:
                raise RuntimeError("worker closed")
            self._cancel_locked()
            generation=self._generation
            self._pending=_Job(generation,media,layout,CancelSignal(),
                               time.monotonic()+self._budget)
            self._condition.notify()
            return generation

    def _cancel_locked(self):
        self._generation+=1
        self._result=None
        if self._pending:
            self._pending.cancel.set()
            self._pending=None
        for job in self._running.values():
            job.cancel.set()

    def cancel(self):
        with self._condition:
            self._cancel_locked()

    def poll(self,generation):
        with self._condition:
            if self._result is None or self._result[0]!=generation:
                return None
            _,result=self._result
            self._result=None
            return result

    def _run(self):
        current=threading.current_thread()
        while True:
            with self._condition:
                self._condition.wait_for(lambda:self._pending is not None or self._closed)
                if self._closed:
                    return
                job=self._pending
                self._pending=None
                self._running[current]=job
            result=None
            try:
                if job.cancel.is_set():
                    raise Cancelled("cancelled")
                if time.monotonic()>=job.deadline:
                    raise DanmuError("request deadline exceeded")
                result=self._fetch(job.media,job.layout,job.cancel,job.deadline)
            except Cancelled:
                pass
            except DanmuError as exc:
                # Public DanmuError messages from client are sanitized.
                result=Result("error",detail=str(exc)[:100])
            except Exception:
                # Do not log exception text (may contain private paths/tokens).
                result=Result("error",detail="internal backend error")
            finally:
                with self._condition:
                    self._running.pop(current,None)
                    if (not self._closed and not job.cancel.is_set() and
                            job.generation==self._generation and result is not None):
                        self._result=(job.generation,result)
                    self._condition.notify_all()

    def close(self,timeout=3):
        """Only call at service shutdown, not a playback callback.
        Returns false if workers still await a bounded network operation.
        """
        with self._condition:
            self._closed=True
            self._cancel_locked()
            self._condition.notify_all()
        deadline=time.monotonic()+max(0,timeout)
        for t in self._threads:
            t.join(max(0,deadline-time.monotonic()))
        return not any(t.is_alive() for t in self._threads)

    def stats(self):
        with self._condition:
            return {"generation":self._generation,"running":len(self._running),
                    "pending":int(self._pending is not None),"closed":self._closed}
