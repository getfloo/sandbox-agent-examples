"""Recover a Pydantic AI result after the next DBOS step loses its worker."""
import asyncio
from multiprocessing import get_context
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

STOPPED = 75
WORKFLOW = "review-17"


def worker(root, first):
    os.chdir(root)
    from dbos import DBOS, SetWorkflowID
    from pydantic_ai import Agent
    from pydantic_ai.messages import ModelResponse, TextPart
    from pydantic_ai.models import override_allow_model_requests
    from pydantic_ai.models.function import FunctionModel
    from pydantic_ai_harness.dbos import DBOSDurability

    DBOS(config={
        "name": "review-test",
        "system_database_url": f"postgresql+psycopg://owner@/postgres?host={root}",
        "application_version": "test-v1",
        "executor_id": "worker-1",
        "enable_otlp": False,
        "log_level": "WARNING",
    })

    def model(messages, info):
        with (root / "calls").open("a") as log:
            print("model", file=log)
        return ModelResponse(parts=[TextPart("review needed")])

    agent = Agent(FunctionModel(model), name="review", capabilities=[DBOSDurability()])

    @DBOS.step()
    def finish(draft):
        with (root / "attempts").open("a") as log:
            print("finish", file=log)
        # Fault injection belongs inside the step, outside workflow control flow.
        if first:
            os._exit(STOPPED)  # Only the disposable worker exits here.
        return draft.upper()

    @DBOS.workflow()
    async def review():
        draft = await agent.run("Classify this synthetic report.")
        return finish(draft.output)

    with override_allow_model_requests(False):
        DBOS.launch()
        if first:
            with SetWorkflowID(WORKFLOW):
                asyncio.run(review())
            raise AssertionError("expected the test interruption")
        # A fresh process retrieves the existing run without submitting another.
        handle = DBOS.retrieve_workflow(WORKFLOW)
        assert handle.get_result() == "REVIEW NEEDED"
        assert handle.get_status().status == "SUCCESS"
        DBOS.destroy()


def run():
    with TemporaryDirectory(dir="/tmp") as folder:
        root = Path(folder)
        env = {"PATH": os.environ["PATH"], "HOME": folder, "LC_ALL": "C"}
        os.environ.clear()
        os.environ.update(env)
        data = root / "data"

        def call(*args):
            subprocess.run(args, cwd=root, check=True, stdout=subprocess.DEVNULL)

        call("initdb", "-D", data, "-U", "owner", "-A", "trust", "-E", "UTF8")
        call("pg_ctl", "-D", data, "-l", root / "log", "-o",
             f"-k {root} -c listen_addresses=''", "-w", "start")
        try:
            for first, expected in [(True, STOPPED), (False, 0)]:
                proc = get_context("spawn").Process(target=worker, args=(root, first))
                proc.start()
                proc.join(timeout=100)
                if proc.is_alive():
                    proc.kill()
                    proc.join()
                    raise TimeoutError("worker did not finish")
                assert proc.exitcode == expected, proc.exitcode
                assert (root / "calls").read_text().splitlines() == ["model"]
                count = 1 if first else 2
                assert (root / "attempts").read_text().splitlines() == ["finish"] * count
            print("One model call. Two finish attempts. One recovered result.")
        finally:
            call("pg_ctl", "-D", data, "-m", "fast", "-w", "stop")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run without -O to enable checks.")
    run()
