"""One private interpreter per run. The local test permits fixed snippets only."""
import ast
import contextlib
import io
import json
import sys


class Answer(BaseException):
    pass


def final_answer(answer):
    raise Answer(answer)


class Log(io.StringIO):
    def write(self, text):
        if self.tell() + len(text) > 4096:
            raise ValueError("log limit")
        return super().write(text)


def step(message, scope):
    if "variables" in message:
        scope.update(message["variables"])
        return None, False
    tree = ast.parse(message["code"])
    tail = tree.body.pop() if tree.body and isinstance(tree.body[-1], ast.Expr) else None
    try:
        exec(compile(tree, "<step>", "exec"), scope)
        value = eval(compile(ast.Expression(tail.value), "<step>", "eval"), scope) if tail else None
        return value, False
    except Answer as done:
        return done.args[0], True


def main():
    scope = {"final_answer": final_answer}
    for line in sys.stdin:
        log = Log()
        try:
            request = json.loads(line)
            with contextlib.redirect_stdout(log), contextlib.redirect_stderr(log):
                value, final = step(request, scope)
            reply = json.dumps({"id": request["id"], "output": value,
                                "logs": log.getvalue(), "final": final}, allow_nan=False)
            if len(reply) > 32768:
                raise ValueError("result limit")
        except Exception as error:
            print(json.dumps({"error": type(error).__name__}), flush=True)
            return
        print(reply, flush=True)


if __name__ == "__main__":
    main()
