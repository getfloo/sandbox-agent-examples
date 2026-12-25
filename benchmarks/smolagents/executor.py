"""Small smolagents executor for a dedicated, disposable Floo sandbox."""
import json
from pathlib import Path
from queue import Empty, Queue
from threading import Event, Lock, Thread

from floo_sandbox import Sandbox
from smolagents.default_tools import FinalAnswerTool
from smolagents.local_python_executor import CodeOutput, PythonExecutor

WORKER = Path(__file__).with_name("worker.py").read_text()
COMMAND = ("python3", "-I", "-u", "-c", WORKER)


class SessionEnded(RuntimeError):
    """State or the last command outcome is unknown. Never replay automatically."""


class FlooExecutor(PythonExecutor):
    """Takes ownership of one sandbox. A failed exchange ends the session."""

    def __init__(self, box: Sandbox, *, timeout=5):
        self.box, self.timeout = box, timeout
        self.closed = Event()
        self._step, self._close = Lock(), Lock()
        self._terminated = False
        self._seq = 0
        try:
            self.process = box.exec(*COMMAND, bufsize=1, timeout=120)
            self.lines = iter(self.process.stdout)
        except BaseException:
            self.cleanup()
            raise

    def send_tools(self, tools):
        if set(tools) != {"final_answer"} or type(tools["final_answer"]) is not FinalAnswerTool:
            raise ValueError("only the default final_answer tool is supported")

    def send_variables(self, variables):
        for name in variables:
            if not name.isidentifier() or name.startswith("_") or name == "final_answer":
                raise ValueError("invalid variable name")
        self._request(variables=variables)

    def __call__(self, code_action):
        return self._request(code=code_action)

    def _request(self, **body):
        if not self._step.acquire(blocking=False):
            raise RuntimeError("one step at a time")
        try:
            if self.closed.is_set():
                raise SessionEnded("closed")
            self._seq += 1
            wire = json.dumps(dict(id=self._seq, **body), allow_nan=False) + "\n"
            if len(wire) > 32768:
                raise ValueError("input limit")
            result = Queue()

            def exchange():
                try:
                    self.process.stdin.write(wire)
                    self.process.stdin.drain()
                    result.put(next(self.lines, None))
                except Exception as error:
                    result.put(error)

            try:
                Thread(target=exchange, daemon=True).start()
                try:
                    line = result.get(timeout=self.timeout)
                except Empty:
                    raise TimeoutError("step deadline exceeded") from None
                if self.closed.is_set() or not line or isinstance(line, Exception):
                    raise SessionEnded("interpreter unavailable")
                reply = json.loads(line)
                if "error" in reply:
                    raise SessionEnded(reply["error"])
                if reply["id"] != self._seq or type(reply["final"]) is not bool:
                    raise SessionEnded("unexpected response")
                return CodeOutput(reply["output"], reply["logs"], reply["final"])
            except BaseException:
                self.cleanup()
                raise
        finally:
            self._step.release()

    def cleanup(self):
        self.closed.set()
        with self._close:
            if not self._terminated:
                self.box.terminate(wait=True)
                self._terminated = True

    def cancel(self):
        self.cleanup()
