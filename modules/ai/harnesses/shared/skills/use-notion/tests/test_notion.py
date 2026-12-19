#!/usr/bin/env python3
"""Test notion.py's export through a stand-in Notion client, with settings in a throwaway ~/.config/ai."""

import atexit
import contextlib
import importlib.util
import io
import json
import os
import shutil
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

SHARED = Path(sys.argv.pop(1) if len(sys.argv) > 1 else Path(__file__).resolve().parents[3])
HOME = tempfile.mkdtemp()
atexit.register(shutil.rmtree, HOME, ignore_errors=True)
os.environ["HOME"] = HOME

sys.path.insert(0, str(SHARED / "lib"))
spec = importlib.util.spec_from_file_location("notion", SHARED / "skills/use-notion/scripts/notion.py")
notion = importlib.util.module_from_spec(spec)
sys.modules["notion"] = notion
spec.loader.exec_module(notion)

ROOT = "11111111-1111-1111-1111-111111111111"
CHILD = "22222222-2222-2222-2222-222222222222"
FILE_A = "https://file.notion.com/alpha/a.png?sig=1"
FILE_B = "https://file.notion.com/alpha/b.png?sig=2"
FILE_A12 = "https://file.notion.com/alpha/a.png?sig=12"


def text(payload):
    return {"content": [{"type": "text", "text": payload if isinstance(payload, str) else json.dumps(payload)}]}


def error(message="boom"):
    return {"isError": True, "content": [{"type": "text", "text": message}]}


def block(kind, block_id="aaaaaaaa-0000-0000-0000-000000000000"):
    return {"object": "block", "id": block_id, "type": kind}


class StandInClient:
    """Answers the tool calls LocalTransport makes; every call is recorded."""

    def __init__(self, pages, children=None):
        self.pages = pages
        self.children = children or {}
        self.calls = []
        self.closed = False

    def call(self, tool, args=None):
        self.calls.append((tool, args))
        if tool == "API-retrieve-page-markdown":
            answer = self.pages[args["page_id"]]
            return answer if isinstance(answer, dict) and "content" in answer or answer.get("isError") else text(answer)
        if tool == "API-get-block-children":
            answer = self.children.get(args["block_id"], [])
            if isinstance(answer, dict):
                return answer
            if not answer:
                return text({"results": [], "has_more": False, "next_cursor": None})
            index = int(args.get("start_cursor", "0"))
            more = index + 1 < len(answer)
            return text({"results": answer[index], "has_more": more, "next_cursor": str(index + 1) if more else None})
        raise AssertionError(f"unexpected tool {tool}")

    def close(self):
        self.closed = True

    def called(self, tool):
        return [a for t, a in self.calls if t == tool]


def page(markdown, **extra):
    return {"object": "page_markdown", "markdown": markdown, "truncated": False, "unknown_block_ids": [], **extra}


class StubTransport:
    name = "stub"

    def __init__(self, markdown, fetch=None):
        self.markdown = markdown
        self.closed = False
        if fetch is not None:
            self.fetch_asset = fetch

    def read_markdown(self, ref):
        return self.markdown

    def close(self):
        self.closed = True


class TreeTransport(StubTransport):
    def __init__(self, tree, fail=None):
        super().__init__("")
        self.tree = tree
        self.fail = fail or {}

    def read_markdown(self, ref):
        if ref in self.fail:
            raise self.fail[ref]
        return f"# Page {ref[:8]}"

    def child_pages(self, ref):
        return self.tree.get(ref, [])


class Export(unittest.TestCase):
    def setUp(self):
        root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, root, ignore_errors=True)
        self.out = root / "out"

    def local(self, pages, children=None):
        transport = notion.LocalTransport.__new__(notion.LocalTransport)
        transport.account = "alpha"
        transport._n = StandInClient(pages, children)
        return transport

    def export(self, transport, depth=None, assets=False, root=ROOT):
        args = types.SimpleNamespace(root=root, out=str(self.out), depth=depth, assets=assets, account=None)
        out = io.StringIO()
        with mock.patch.object(notion, "open_transport", return_value=("alpha", transport)), \
                contextlib.redirect_stdout(out):
            notion.cmd_export(args)
        return out.getvalue()

    def files(self):
        return sorted(p.name for p in self.out.glob("*.md")) if self.out.exists() else []


class TokenExport(Export):
    def test_a_token_export_writes_markdown(self):
        transport = self.local({ROOT: page("# Root\n\ntext")})
        self.export(transport, depth=0)
        [name] = self.files()
        self.assertTrue(name.startswith("root-"))
        body = (self.out / name).read_text()
        self.assertTrue(body.startswith("# Root"))
        self.assertNotIn('"object"', body)

    def test_a_truncated_page_says_so(self):
        transport = self.local({ROOT: page("# Root\n\ntext", truncated=True, unknown_block_ids=["x", "y"])})
        summary = self.export(transport, depth=0)
        [name] = self.files()
        self.assertTrue((self.out / name).read_text().rstrip().endswith(
            "[[truncated: Notion cut this page at its block limit; 2 block(s) not rendered]]"))
        self.assertRegex(summary, r"truncated:\s+1")

    def test_a_token_export_follows_child_pages(self):
        transport = self.local(
            {ROOT: page("# Root"), CHILD: page("# Child")},
            {ROOT: [[block("paragraph"), block("child_page", CHILD)], [block("heading_1"), block("toggle")]]})
        self.export(transport)
        self.assertEqual(len(self.files()), 2)
        self.assertEqual(len(transport._n.called("API-get-block-children")), 3)

    def test_children_are_not_listed_at_the_depth_limit(self):
        transport = self.local({ROOT: page("# Root")}, {ROOT: [[block("child_page", CHILD)]]})
        self.export(transport, depth=0)
        self.assertEqual(transport._n.called("API-get-block-children"), [])

    def test_a_child_listing_that_fails_keeps_the_page(self):
        transport = self.local({ROOT: page("# Root")}, {ROOT: error("listing failed")})
        summary = self.export(transport)
        self.assertEqual(len(self.files()), 1)
        self.assertIn("(children)", summary)

    def test_an_unreadable_child_is_skipped(self):
        transport = self.local({ROOT: page("# Root"), CHILD: error("no access")},
                               {ROOT: [[block("child_page", CHILD)]]})
        summary = self.export(transport)
        self.assertEqual(len(self.files()), 1)
        self.assertIn(CHILD, summary)
        self.assertIn("no access", summary)

    def test_an_unreadable_root_is_fatal(self):
        transport = self.local({ROOT: error("no access")})
        with self.assertRaises(SystemExit):
            self.export(transport)
        self.assertEqual(self.files(), [])
        self.assertTrue(transport._n.closed)


class Assets(Export):
    def stub(self, fetch=None):
        return StubTransport(f"# Root\n\n![a]({FILE_A})\n![b]({FILE_B})\n", fetch)

    def test_a_refused_asset_fails_alone_and_is_not_fetched_another_way(self):
        def fetch(url):
            if url == FILE_A:
                raise RuntimeError("HTTP 403")
            return b"png-bytes"

        transport = self.stub(fetch)
        with mock.patch.object(notion, "_http_download") as plain:
            summary = self.export(transport, assets=True)
        plain.assert_not_called()
        [name] = self.files()
        body = (self.out / name).read_text()
        self.assertIn(FILE_A, body)
        self.assertNotIn(FILE_B, body)
        self.assertIn("assets/", body)
        self.assertIn("1 downloaded, 1 failed", summary)
        self.assertTrue(transport.closed)

    def test_an_asset_the_transport_returns_nothing_for_is_not_fetched_another_way(self):
        transport = self.stub(lambda url: None)
        with mock.patch.object(notion, "_http_download") as plain:
            summary = self.export(transport, assets=True)
        plain.assert_not_called()
        self.assertIn("0 downloaded, 2 failed", summary)

    def test_seven_failed_assets_list_five_and_count_the_rest(self):
        links = [f"https://file.notion.com/alpha/f{i}.png?sig={i}" for i in range(7)]
        transport = StubTransport("# Root\n\n" + "\n".join(f"![x]({u})" for u in links), lambda url: None)
        summary = self.export(transport, assets=True)
        self.assertIn("0 downloaded, 7 failed", summary)
        self.assertEqual(summary.count("    ! "), 5)
        self.assertIn("... and 2 more", summary)

    def test_a_transport_without_fetch_asset_uses_the_plain_download(self):
        transport = self.stub()
        with mock.patch.object(notion, "_http_download", return_value=b"png-bytes"):
            summary = self.export(transport, assets=True)
        self.assertIn("2 downloaded, 0 failed", summary)
        self.assertEqual(len(list((self.out / "assets").iterdir())), 2)

    def test_a_download_that_raises_fails_alone(self):
        import http.client
        transport = self.stub()
        with mock.patch.object(notion, "_http_download", side_effect=http.client.IncompleteRead(b"x")):
            summary = self.export(transport, assets=True)
        self.assertIn("0 downloaded, 2 failed", summary)
        self.assertEqual(len(self.files()), 1)

    def test_a_fetcher_that_raises_without_a_message_names_the_error(self):
        def fetch(url):
            raise TimeoutError()

        summary = self.export(self.stub(fetch), assets=True)
        self.assertIn("TimeoutError", summary)

    def test_a_link_is_rewritten_only_when_it_is_the_downloaded_one(self):
        transport = StubTransport(f"# Root\n\n![a]({FILE_A})\n![b]({FILE_A12})\n",
                                  lambda url: b"x" if url == FILE_A else None)
        self.export(transport, assets=True)
        [name] = self.files()
        body = (self.out / name).read_text()
        self.assertIn(FILE_A12, body)
        self.assertEqual(body.count("assets/"), 1)


class Walk(Export):
    def test_an_unreadable_page_without_a_message_names_the_error(self):
        kids = ["33333333-3333-3333-3333-333333333333"]
        transport = TreeTransport({ROOT: kids}, {kids[0]: TimeoutError()})
        summary = self.export(transport)
        self.assertIn("TimeoutError", summary)
        self.assertEqual(len(self.files()), 1)

    def test_a_walk_stopped_at_the_cap_reports_what_is_left(self):
        kids = [f"{i:08d}-0000-0000-0000-000000000000" for i in range(1, 6)]
        transport = TreeTransport({ROOT: kids})
        with mock.patch.object(notion, "EXPORT_MAX_PAGES", 3):
            summary = self.export(transport)
        self.assertEqual(len(self.files()), 3)
        self.assertRegex(summary, r"not read:\s+3")
        self.assertIn("3 pages", summary)

    def test_a_long_skip_list_says_how_many_more(self):
        kids = [f"{i:08d}-0000-0000-0000-000000000000" for i in range(1, 13)]
        transport = TreeTransport({ROOT: kids}, {k: RuntimeError("no access") for k in kids})
        summary = self.export(transport)
        self.assertIn("skipped:       12", summary)
        self.assertIn("and 2 more", summary)


if __name__ == "__main__":
    unittest.main(verbosity=2)
