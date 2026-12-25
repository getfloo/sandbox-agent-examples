"""Run synthetic steps with released clients. No real service or model."""
import socket
import unittest
from concurrent.futures import ThreadPoolExecutor
from importlib.metadata import version
from unittest.mock import patch

from smolagents import CodeAgent, InferenceClientModel, Model
from smolagents.local_python_executor import LocalPythonExecutor
from smolagents.models import ChatMessage, MessageRole

from executor import FlooExecutor, SessionEnded
from local_service import LocalService, EXIT, FINISH, OVERFLOW, SLEEP, UPDATE


class Script(Model):
    """Two fixed responses. There is no model service or generated code."""

    def __init__(self):
        super().__init__(model_id="fixed-steps")
        self.steps = iter((UPDATE, FINISH))

    def generate(self, *args, **kwargs):
        step = next(self.steps)
        return ChatMessage(role=MessageRole.ASSISTANT, content=f"<code>{step}</code>")


class Sessions(unittest.TestCase):
    def start(self):
        service = LocalService()
        self.addCleanup(service.close)
        engine = FlooExecutor(service.sandbox())
        self.addCleanup(engine.cleanup)
        return engine, service

    def check_closed(self, service):
        self.assertTrue(service.forgotten.wait(5))
        self.assertIsNotNone(service.child.poll())
        for op in ("app", "create", "session", "run", "terminate", "forget"):
            self.assertEqual(service.calls.count(op), 1, op)

    def test_agent_run(self):
        engine, service = self.start()
        with CodeAgent(tools=[], model=Script(), executor=engine,
                       max_steps=2, verbosity_level=-1) as agent:
            self.assertEqual(agent.run("Add the rows", additional_args={"rows": [40, 50]}), 90)
            self.assertEqual(service.calls.count("stdin"), 3)
        self.check_closed(service)

    @patch.object(InferenceClientModel, "create_client", return_value=None)
    def test_restore_requires_explicit_executor(self, _client):
        original, service = self.start()
        model = InferenceClientModel(model_id="fixture", token="offline")
        with CodeAgent(tools=[], model=model, executor=original) as agent:
            self.assertIs(agent.python_executor, original)
            config = agent.to_dict()
        self.check_closed(service)

        # Only round-trip our own fixture. Never dispatch a step on the fallback.
        self.assertEqual(config["executor_type"], "local")
        with CodeAgent.from_dict(config) as default:
            self.assertIsInstance(default.python_executor, LocalPythonExecutor)

        fresh, service = self.start()
        with CodeAgent.from_dict(config, executor=fresh) as restored:
            self.assertIs(restored.python_executor, fresh)
            self.assertIsNot(fresh, original)
            restored.python_executor.send_variables({"rows": [40, 50]})
            restored.python_executor(UPDATE)
            self.assertEqual(restored.python_executor(FINISH).output, 90)
        self.check_closed(service)

    def test_unsupported_inputs(self):
        engine, service = self.start()
        with self.assertRaises(ValueError):
            engine.send_tools({"another": object()})
        with self.assertRaises(ValueError):
            engine.send_variables({"final_answer": "override"})
        with self.assertRaises(TypeError):
            engine.send_variables({"rows": object()})
        with self.assertRaises(ValueError):
            engine.send_variables({"rows": "x" * 32768})
        self.assertNotIn("stdin", service.calls)
        engine.cleanup()
        self.check_closed(service)

    def test_two_sessions(self):
        a, first = self.start()
        b, second = self.start()
        with CodeAgent(tools=[], model=Model(), executor=a) as one, \
             CodeAgent(tools=[], model=Model(), executor=b) as two:
            for agent, rows in [(one, [40, 50]), (two, [200, 15])]:
                agent.python_executor.send_variables(variables={"rows": rows})
                agent.python_executor.send_tools(agent.tools)
                step = agent.python_executor(UPDATE)
                self.assertFalse(step.is_final_answer)
                self.assertEqual(step.logs.strip(), str(sum(rows)))
            for agent, expected in [(one, 90), (two, 215)]:
                result = agent.python_executor(FINISH)
                self.assertTrue(result.is_final_answer)
                self.assertEqual(result.output, expected)
        self.check_closed(first)
        self.check_closed(second)

    def test_timeout(self):
        engine, service = self.start()
        engine.send_variables({})
        engine.timeout = 0.25
        with self.assertRaises(TimeoutError):
            engine(SLEEP)
        with self.assertRaises(SessionEnded):
            engine("total")
        self.check_closed(service)

    def test_cancel(self):
        engine, service = self.start()
        with ThreadPoolExecutor(1) as pool:
            future = pool.submit(engine, SLEEP)
            self.assertTrue(service.started.wait(3))
            with self.assertRaisesRegex(RuntimeError, "one step"):
                engine("total")
            engine.cancel()
            with self.assertRaises(SessionEnded):
                future.result(3)
        engine.cleanup()
        self.check_closed(service)

    def test_lost_process_requires_explicit_checkpoint(self):
        engine, service = self.start()
        engine.send_variables({"rows": [40, 50]})
        engine(UPDATE)
        approved = engine("total").output
        self.assertEqual(approved, 90)
        with self.assertRaises(SessionEnded):
            engine(EXIT)
        with self.assertRaises(SessionEnded):
            engine(FINISH)
        self.check_closed(service)
        fresh, other = self.start()
        fresh.send_variables({"total": approved})
        self.assertEqual(fresh(FINISH).output, 90)
        fresh.cleanup()
        self.check_closed(other)

    def test_failed_step_is_not_replayed(self):
        engine, service = self.start()
        with self.assertRaisesRegex(SessionEnded, "ZeroDivisionError"):
            engine("1 / 0")
        self.check_closed(service)

    def test_log_limit(self):
        engine, service = self.start()
        with self.assertRaisesRegex(SessionEnded, "ValueError"):
            engine(OVERFLOW)
        self.check_closed(service)

    def test_wrong_reply_stops_session(self):
        engine, service = self.start()
        service.wrong_reply = True
        with self.assertRaisesRegex(SessionEnded, "unexpected response"):
            engine.send_variables({})
        self.check_closed(service)

    def test_unconfirmed_cleanup(self):
        engine, service = self.start()
        service.fail_stop = True
        with self.assertRaisesRegex(RuntimeError, "unconfirmed"):
            engine.cleanup()
        with self.assertRaises(SessionEnded):
            engine(UPDATE)
        service.fail_stop = False
        engine.cleanup()
        self.assertTrue(service.forgotten.wait(5))
        self.assertEqual(service.calls.count("terminate"), 2)


if __name__ == "__main__":
    if not __debug__ or (version("smolagents"), version("floo-sandbox")) != ("1.26.2", "0.7.0"):
        raise RuntimeError("use the pinned versions and enable assertions")
    with patch.object(socket.socket, "connect", side_effect=AssertionError("offline only")):
        unittest.main(verbosity=2)
