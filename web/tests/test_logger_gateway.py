import asyncio
from threading import Event
import unittest
from unittest.mock import patch

from app.gateways.logger_gateway import LoggerGateway, LoggerUnavailable, parse_cursor


class LoggerGatewayTests(unittest.IsolatedAsyncioTestCase):
    def test_cursor(self):
        self.assertIsNone(parse_cursor(None))
        self.assertEqual(parse_cursor("9223372036854775807"), (1 << 63)-1)
        for value in ("0", "01", "-1", "1.5", "9223372036854775808", "", "١"):
            with self.assertRaises(ValueError):
                parse_cursor(value)

    async def test_unavailable_and_error(self):
        with self.assertRaises(LoggerUnavailable):
            await LoggerGateway().page(None, False)
        gateway=LoggerGateway(11, 12)
        with patch.object(gateway,"_read",side_effect=OSError("private diagnostic")):
            with self.assertRaisesRegex(LoggerUnavailable,"Logger read unavailable"):
                await gateway.page(None, False)

    async def test_cancelled_http_does_not_admit_another_worker(self):
        gateway=LoggerGateway(11, 12)
        entered, release=Event(), Event()
        def read(cursor, developer):
            entered.set()
            release.wait(5)
            return {"records":[]}
        with patch.object(gateway,"_read",side_effect=read) as worker:
            first=asyncio.create_task(gateway.page(None,False))
            try:
                self.assertTrue(await asyncio.to_thread(entered.wait,2))
                first.cancel()
                with self.assertRaises(asyncio.CancelledError):
                    await first
                with self.assertRaises(LoggerUnavailable):
                    await gateway.page(None,True)
                self.assertEqual(worker.call_count,1)
            finally:
                release.set()
                if gateway._task is not None:
                    await gateway._task
            self.assertEqual(await gateway.page(None,True),{"records":[]})


if __name__ == "__main__":
    unittest.main()
