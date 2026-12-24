"""Exercise the actual Agents SDK with scripted responses and one trusted local tool."""
import asyncio
from dataclasses import dataclass, field
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
import sys
from tempfile import TemporaryDirectory

from agents import Agent, RunConfig, RunContextWrapper, Runner, function_tool
from agents.testing import ScriptedModel, assistant_message, function_call


@dataclass
class Job:
    owner: str
    key: str
    version: int
    amounts: list[int]
    db: sqlite3.Connection
    mode: str = "ok"
    starts: int = 0
    verified: list[str] = field(default_factory=list)


def setup(db):
    db.execute("""CREATE TABLE reports (
        owner TEXT, job TEXT, revision INTEGER, body BLOB, digest TEXT,
        PRIMARY KEY(owner,job,revision))""")


def save(job, body):
    key = (job.owner, job.key, job.version)
    checksum = sha256(body).hexdigest()
    with job.db:
        job.db.execute("INSERT OR IGNORE INTO reports VALUES(?,?,?,?,?)", (*key, body, checksum))
        row = job.db.execute("SELECT body,digest FROM reports WHERE owner=? AND job=? AND revision=?",
                             key).fetchone()
        if row != (body, checksum):
            raise ValueError("conflicting report")
    return checksum


@function_tool
async def make_report(ctx: RunContextWrapper[Job], job_id: str) -> str:
    """Build the requested weekly total in cents."""
    job = ctx.context
    if job_id != job.key:
        return "refused"
    job.starts += 1
    with TemporaryDirectory() as tmp:
        process = await asyncio.create_subprocess_exec(
            sys.executable, "-I", "-S", "-B", str(Path(__file__).with_name("total.py").resolve()),
            cwd=tmp, env={}, stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.DEVNULL)
        payload = dict(revision=job.version, cents=job.amounts, mode=job.mode)
        try:
            await asyncio.wait_for(process.communicate(json.dumps(payload).encode()), 10)
        finally:
            if process.returncode is None:
                process.kill()
                await process.wait()
        path = Path(tmp) / "report.json"
        if process.returncode != 0 or not path.is_file():
            return "no verified report"
        body = path.read_bytes()
        expected = json.dumps(dict(revision=job.version, total=sum(job.amounts)), sort_keys=True).encode()
        if body != expected:
            return "wrong revision or value"
        checksum = save(job, body)
        job.verified.append(checksum)
        return checksum


async def run(job, requested):
    job.verified.clear()
    steps = []
    if requested is not None:
        steps.append([function_call("make_report", {"job_id": requested}, call_id="job-1")])
    steps.append([assistant_message("Report saved")])
    agent = Agent(name="Weekly totals", model=ScriptedModel(steps), tools=[make_report])
    result = await Runner.run(agent, "Save the requested total", context=job,
                              run_config=RunConfig(tracing_disabled=True))
    if result.final_output != "Report saved":
        raise AssertionError("script changed")
    outputs = [item.output for item in result.new_items if item.type == "tool_call_output_item"]
    if len(job.verified) != 1 or outputs != job.verified:
        return False
    return True


async def replay():
    with TemporaryDirectory() as tmp:
        path = Path(tmp) / "app.db"
        db = sqlite3.connect(path)
        try:
            setup(db)
            for mode in ("missing", "stale", "wrong", "ok"):
                job = Job("north", "week-7", 2, [1300, -100], db, mode)
                ok = await run(job, job.key)
                if ok != (mode == "ok") or job.starts != 1:
                    raise AssertionError(mode)
                print(mode, "accepted" if ok else "rejected")
        finally:
            db.close()
        db = sqlite3.connect(path)
        try:
            rows = db.execute("SELECT owner,job,revision,body FROM reports").fetchall()
            if rows != [('north', 'week-7', 2, b'{"revision": 2, "total": 1200}')]:
                raise AssertionError(rows)
        finally:
            db.close()
        print("PASS: 4 success messages, 1 verified report, 1200 cents")


if __name__ == "__main__":
    asyncio.run(replay())
