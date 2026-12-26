"""Assert exact fault-injection diagnostics in an individual unittest only."""
from functools import wraps
from inspect import iscoroutinefunction
from contextlib import contextmanager


def expected_logs(logger, *expected):
    """Unexpected warnings/errors from this logger fail; other loggers are untouched."""
    def decorate(test):
        @contextmanager
        def capture(case):
            with case.assertLogs(logger, level="WARNING") as logs:
                try:
                    yield
                except BaseException as error:
                    error.add_note("Captured diagnostics: " + repr(logs.output))
                    raise
            case.assertEqual(
                [(record.levelname, record.getMessage()) for record in logs.records],
                list(expected),
                msg="Captured diagnostics:\n" + "\n".join(logs.output),
            )

        if iscoroutinefunction(test):
            @wraps(test)
            async def wrapped(case):
                with capture(case):
                    await test(case)
        else:
            @wraps(test)
            def wrapped(case):
                with capture(case):
                    test(case)
        return wrapped
    return decorate
