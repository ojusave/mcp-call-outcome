"""Reference host with real MCP Python SDK dispatch and recovery over stdio."""
import asyncio
import sys

from conformance import _fixture as fixture
from conformance.contract import AccessDenied
from conformance.reference import ReferenceAdapter
from tests.stdio_transport import connect_call, decode


def request(root, actor, tool, key):
    return decode(asyncio.run(connect_call(root, tool, {"key": key}, actor=actor)))


def recover(root, actor):
    return fixture.reconcile(root, actor, read_result=lambda path, key:
                             request(path, actor, "get_outcome", key))


def execute(root, actor, instruction="I", stop=None, unsafe=False):
    if instruction != "I" or stop or unsafe:
        raise ValueError("stdio contract worker only supports the normal claim path")
    key, fresh = fixture.claim(root, actor)
    if fresh:
        fixture.sign(root, key)
        request(root, actor, "payment", key)
    return recover(root, actor)


class StdioAdapter(ReferenceAdapter):
    def worker_command(self):
        return [sys.executable, "-m", "tests.stdio_adapter"]

    def execute(self, actor):
        try:
            return execute(self.root, actor)
        except PermissionError as exc:
            raise AccessDenied(str(exc)) from exc

    def recover(self, actor):
        try:
            return recover(self.root, actor)
        except PermissionError as exc:
            raise AccessDenied(str(exc)) from exc


if __name__ == "__main__":
    fixture.main(execute)
