"""Exercise MCP through the actual CLI with a fresh HOME and local Git repos."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


def request(method, rid, **params):
    return dict(jsonrpc="2.0", method=method, id=rid, params=params)


def tool(rid, **args):
    return request("tools/call", rid, name="carryover_recall", arguments=args)


INIT = request("initialize", 0, protocolVersion="2025-06-18",
               capabilities={}, clientInfo={"name": "test", "version": "1"})
NOTIFY = dict(jsonrpc="2.0", method="notifications/initialized")


class MCPTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.repo = self.home / "a" / "repo"
        self.other = self.home / "b" / "repo"
        self.env = dict(PATH=os.environ["PATH"], HOME=str(self.home), PYTHONPATH=str(ROOT),
                        PYTHONDONTWRITEBYTECODE="1", GIT_CONFIG_NOSYSTEM="1")
        for folder in (self.repo, self.other):
            subprocess.run(["git", "init", "-q", str(folder)], env=self.env, check=True, capture_output=True)

    def cli(self, *args, cwd=None, data=""):
        return subprocess.run([sys.executable, "-m", "carryover", *args], cwd=cwd or self.repo,
                              input=data, text=True, env=self.env, capture_output=True,
                              check=True, timeout=10).stdout

    def client(self, *requests):
        data = "".join((r if isinstance(r, str) else json.dumps(r)) + "\n" for r in requests)
        return [json.loads(line) for line in self.cli("mcp", data=data).splitlines()]

    def test_scoped_read_only(self):
        self.cli("save", "decision", "pino local")
        self.cli("save", "note", "pino nota")
        self.cli("save", "decision", "pino ajeno", cwd=self.other)
        before = self.cli("export")
        replies = self.client(INIT, NOTIFY, request("tools/list", "list"), tool(1),
                              tool(2, query="pino"), tool(3, query="ausente"))
        self.assertEqual([r["id"] for r in replies], [0, "list", 1, 2, 3])
        self.assertEqual(replies[0]["result"]["protocolVersion"], "2025-06-18")
        tools = replies[1]["result"]["tools"]
        self.assertEqual([t["name"] for t in tools], ["carryover_recall"])
        index, result = [r["result"]["content"][0]["text"] for r in replies[2:4]]
        self.assertIn("pino local", index)
        self.assertNotIn("nota", index)
        self.assertIn("pino nota", result)
        self.assertNotIn("ajeno", str(replies))
        self.assertLessEqual(len(index), 512)
        self.assertLessEqual(len(result), 2048)
        self.assertEqual(replies[-1]["result"]["content"], [])
        self.assertEqual(before, self.cli("export"))

    def test_invalid_requests_are_isolated(self):
        replies = self.client(tool(0), INIT, NOTIFY, "{", "x" * 66000,
                              tool(1, path=str(self.other)), tool(2, query=None),
                              tool(3, query=" " * 600), request("tools/call", 4, name="save"),
                              request("resources/list", 5), request("ping", 6))
        self.assertEqual([r.get("error", {}).get("code") for r in replies],
                         [-32600, None, -32700, -32600, -32602, -32602, -32602,
                          -32602, -32601, None])
        self.assertFalse((self.home / ".carryover-v2").exists())


if __name__ == "__main__":
    unittest.main()
