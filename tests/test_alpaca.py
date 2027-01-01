import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock

import duckdb

from minerva_data.alpaca import Client, decode, request_params
from minerva_data.archive import pages


def page(rows, token=None):
    return json.dumps({"bars": rows, "next_page_token": token}).encode()


class CaptureTests(unittest.TestCase):
    def test_retry_and_no_fallback(self):
        connect, sleep = Mock(), Mock()
        conn = connect.return_value
        conn.getresponse.side_effect = [
            Mock(status=429, **{"getheader.return_value": "3"}),
            Mock(status=503, **{"getheader.return_value": ""}),
            Mock(status=200, **{"read.return_value": b"ok"}),
            Mock(status=403),
        ]
        client = Client({}, connect=connect, sleep=sleep)
        params = request_params("bars", "march", "sip")
        self.assertEqual(client("bars", params), b"ok")
        sleep.assert_any_call(3)
        with self.assertRaisesRegex(RuntimeError, "403"):
            client("bars", params)
        self.assertEqual(conn.request.call_count, 4)
        for call in conn.request.call_args_list:
            self.assertEqual(call.args[0], "GET")
            self.assertTrue(call.args[1].startswith("/v2/stocks/bars?"))
            self.assertIn("feed=sip", call.args[1])

    def test_resume_replay_and_request_identity(self):
        first = page({"AAPL": [{"v": 1}]}, "continue")
        last = page({"MSFT": [{"v": 2}]})
        params = request_params("bars", "march", "sip")
        with TemporaryDirectory() as tmp, duckdb.connect() as db:
            path = Path(tmp)
            with self.assertRaises(TimeoutError):
                pages(db, path, "bars", params, Mock(side_effect=[first, TimeoutError()]))
            fetch = Mock(return_value=last)
            rows, manifest = pages(db, path, "bars", params, fetch)
            fetch.assert_called_once_with("bars", dict(params, page_token="continue"))
            self.assertEqual(len(manifest), 2)
            self.assertEqual(pages(db, path, "bars", params, None), (rows, manifest))
            clean, _ = pages(db, path / "clean", "bars", params, Mock(side_effect=[first, last]))
            self.assertEqual(rows, clean)
            with self.assertRaisesRegex(ValueError, "mismatch"):
                pages(db, path, "bars", dict(params, feed="iex"), None)

    def test_bad_pages(self):
        with self.assertRaises(ValueError):
            decode("bars", b'{"bars": {}}')
        with TemporaryDirectory() as tmp, duckdb.connect() as db:
            with self.assertRaisesRegex(ValueError, "Repeated"):
                pages(db, Path(tmp), "bars", {}, Mock(return_value=page({}, "a")))
