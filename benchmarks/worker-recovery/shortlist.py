"""Resume a personal shortlist in a different Python process. All data is synthetic."""
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from typing import TypedDict
import unittest


class State(TypedDict, total=False):
    revision: int
    digest: str
    answer: list[str]


def request(store, user, step):
    from langgraph.checkpoint.sqlite import SqliteSaver
    from langgraph.graph import END, START, StateGraph
    from langgraph.types import Command, interrupt

    # The controller authenticates the user, then maps the job to a thread.
    # Both the principal and this server-side mapping are fixture values.
    if user != "reader-7":
        return "denied"
    config = {"configurable": {"thread_id": "shortlist-7"}}
    payload = store / "v2.json"

    def save(state):
        marker = store / "created"
        marker.touch(exist_ok=False)  # fail the test if this step repeats
        Path("worker-only").touch()
        data = json.dumps(["North", "West"]).encode()
        payload.write_bytes(data)
        return {"revision": 2, "digest": sha256(data).hexdigest()}

    def follow_up(state):
        # LangGraph starts this node again on resume. No effects before interrupt.
        revision = interrupt({"review": state["revision"]})
        if revision != state["revision"]:
            raise ValueError("stale selection")
        data = payload.read_bytes()
        if sha256(data).hexdigest() != state["digest"]:
            raise ValueError("changed shortlist")
        return {"answer": json.loads(data)}

    with SqliteSaver.from_conn_string(str(store / "graph.sqlite")) as db:
        graph = StateGraph(State)
        graph.add_node("save", save)
        graph.add_node("follow_up", follow_up)
        graph.add_edge(START, "save")
        graph.add_edge("save", "follow_up")
        graph.add_edge("follow_up", END)
        app = graph.compile(checkpointer=db)
        if step == "today":
            result = app.invoke({"revision": 0}, config)
            if result["__interrupt__"][0].value != {"review": 2}:
                raise RuntimeError("missing interrupt")
            return "waiting"
        if Path("worker-only").exists():
            raise RuntimeError("reused working directory")
        saved = app.get_state(config)
        if not saved.values:
            return "missing checkpoint"
        if saved.values["revision"] != int(step):
            raise ValueError("stale selection")
        if not saved.next:
            return saved.values["answer"]
        if saved.next != ("follow_up",):
            raise RuntimeError("unexpected step")
        return app.invoke(Command(resume=int(step)), config)["answer"]


def fresh(store, step, user="reader-7"):
    with TemporaryDirectory() as work:
        proc = subprocess.run([sys.executable, "-I", str(Path(__file__).resolve()),
                               "worker", str(store), user, step], cwd=work,
                              capture_output=True, text=True, timeout=30)
        if proc.returncode:
            raise RuntimeError(proc.stderr)
    if Path(work).exists():
        raise RuntimeError("left worker files behind")
    return json.loads(proc.stdout)


class Shortlist(unittest.TestCase):
    def test_new_worker(self):
        with TemporaryDirectory() as root:
            store = Path(root)
            self.assertEqual(fresh(store, "today"), "waiting")
            self.assertEqual(fresh(store, "2", "reader-8"), "denied")
            self.assertEqual(fresh(store, "2"), ["North", "West"])
            self.assertEqual(fresh(store, "2"), ["North", "West"])
            with self.assertRaisesRegex(RuntimeError, "stale selection"):
                fresh(store, "1")

    def test_changed_object(self):
        with TemporaryDirectory() as root:
            store = Path(root)
            self.assertEqual(fresh(store, "today"), "waiting")
            (store / "v2.json").write_text('["South"]')
            with self.assertRaisesRegex(RuntimeError, "changed shortlist"):
                fresh(store, "2")

    def test_missing_or_stale(self):
        with TemporaryDirectory() as root:
            store = Path(root)
            self.assertEqual(fresh(store, "2"), "missing checkpoint")
            self.assertEqual(fresh(store, "today"), "waiting")
            with self.assertRaisesRegex(RuntimeError, "stale selection"):
                fresh(store, "1")


if __name__ == "__main__":
    if sys.argv[1:2] == ["worker"]:
        os.environ.update(LANGSMITH_TRACING="false", LANGCHAIN_TRACING_V2="false")
        print(json.dumps(request(Path(sys.argv[2]), *sys.argv[3:])))
    else:
        unittest.main(verbosity=2)
