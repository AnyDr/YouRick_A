"""Known diagnostics must match exactly; do not silently swallow new failures."""
import logging
import unittest

from expected_logs import expected_logs


class ExpectedLogsTests(unittest.TestCase):
    def test_expected_warning_is_required(self):
        @expected_logs("log-fixture", ("WARNING", "injected"))
        def run(case):
            logging.getLogger("log-fixture").warning("injected")
        run(self)

    def test_missing_and_unexpected_warnings_fail(self):
        @expected_logs("log-fixture", ("WARNING", "injected"))
        def missing(case):
            pass

        @expected_logs("log-fixture", ("WARNING", "injected"))
        def extra(case):
            logging.getLogger("log-fixture").warning("injected")
            logging.getLogger("log-fixture").error("unexpected")
        for run in (missing, extra):
            with self.assertRaises(AssertionError):
                run(self)

    def test_other_logger_not_suppressed(self):
        @expected_logs("log-fixture", ("WARNING", "injected"))
        def run(case):
            logging.getLogger("log-fixture").warning("injected")
            logging.getLogger("other-fixture").error("unexpected")
        with self.assertLogs("other-fixture", level="ERROR") as logs:
            run(self)
        self.assertEqual(logs.output, ["ERROR:other-fixture:unexpected"])
