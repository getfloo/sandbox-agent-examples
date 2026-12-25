"""Resume two private LangGraph runs after both the worker and Postgres restart."""

import os
from pathlib import Path
import subprocess
from multiprocessing import get_context
from tempfile import TemporaryDirectory
from typing import TypedDict

import psycopg
from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt


class Review(TypedDict, total=False):
    draft: str
    answer: str


def approve(state):
    # LangGraph starts this node again on resume. Keep effects out of it.
    decision = interrupt("Review draft")
    return {"answer": f"{decision}: {state['draft']}"}


def worker(socket, phase):
    dsn = f"host={socket} dbname=postgres user=owner"
    with psycopg.connect(dsn, autocommit=True) as db, PostgresSaver.from_conn_string(dsn) as saver:
        if phase == "save":
            # Run migrations once, outside any application transaction.
            saver.setup()
            db.execute("""
                CREATE TABLE grants_by_app (
                    app text, subject text, tenant text, label text,
                    thread_id text UNIQUE NOT NULL,
                    PRIMARY KEY (app, subject, tenant, label)
                )
            """)
            db.execute("""
                INSERT INTO grants_by_app VALUES
                  ('desk', 'alice', 'north', 'today', 'run-1'),
                  ('desk', 'bob',   'south', 'today', 'run-2'),
                  ('desk', 'kim',   'north', 'today', 'run-3')
            """)

        builder = StateGraph(Review)
        builder.add_node("approve", approve)
        builder.add_edge(START, "approve")
        builder.add_edge("approve", END)
        graph = builder.compile(checkpointer=saver)

        def request(app, subject, tenant, label, action):
            # app and subject stand in for the server's app and verified user.
            # Only tenant and label are selectors supplied by the caller.
            row = db.execute("""
                SELECT thread_id FROM grants_by_app
                WHERE app = %s AND subject = %s AND tenant = %s AND label = %s
            """, (app, subject, tenant, label)).fetchone()
            if row is None:
                return "denied"
            config = {"configurable": {"thread_id": row[0]}}
            if phase == "save":
                result = graph.invoke({"draft": action}, config)
                return result["__interrupt__"][0].value
            if graph.get_state(config).next != ("approve",):
                return "closed"
            return graph.invoke(Command(resume=action), config)["answer"]

        if phase == "save":
            assert request("desk", "alice", "north", "today", "order A") == "Review draft"
            assert request("desk", "bob", "south", "today", "order B") == "Review draft"
            assert request("desk", "kim", "north", "today", "order C") == "Review draft"
            db.execute("DELETE FROM grants_by_app WHERE subject = 'kim'")
            print("Saved three reviews under the same label. Revoked Kim.")
        else:
            for app, user, tenant, label in [
                ("desk", "alice", "south", "today"),
                ("desk", "bob", "north", "today"),
                ("other", "alice", "north", "today"),
                ("desk", None, "north", "today"),
                ("desk", "kim", "north", "today"),
                ("desk", "alice", "north", "run-2"),
            ]:
                assert request(app, user, tenant, label, "approve") == "denied"
            assert request("desk", "alice", "north", "today", "approve") == "approve: order A"
            assert request("desk", "bob", "south", "today", "hold") == "hold: order B"
            assert request("desk", "alice", "north", "today", "hold") == "closed"
            print("Denied six requests. Restored A and B separately. Rejected replay.")


def run():
    # Use a fresh local cluster only. Ignore any inherited database settings.
    with TemporaryDirectory(dir="/tmp") as root:
        env = {"PATH": os.environ["PATH"], "HOME": root, "LC_ALL": "C",
               "LANGSMITH_TRACING": "false", "LANGCHAIN_TRACING_V2": "false"}

        # Spawn new workers without inherited connection or tracing settings.
        os.environ.clear()
        os.environ.update(env)

        def call(*args):
            subprocess.run(args, cwd=root, env=env, check=True, stdout=subprocess.DEVNULL)

        data = Path(root, "data")
        call("initdb", "-D", data, "-U", "owner", "-A", "trust", "-E", "UTF8")
        for phase in ("save", "resume"):
            call("pg_ctl", "-D", data, "-l", Path(root, "log"), "-o",
                 f"-k {root} -c listen_addresses=''", "-w", "start")
            try:
                child = get_context("spawn").Process(target=worker, args=(root, phase))
                child.start()
                child.join(timeout=90)
                if child.is_alive():
                    child.kill()
                    child.join()
                    raise TimeoutError(phase)
                if child.exitcode != 0:
                    raise RuntimeError(f"{phase} failed")
            finally:
                call("pg_ctl", "-D", data, "-m", "fast", "-w", "stop")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run without -O to enable checks.")
    run()
