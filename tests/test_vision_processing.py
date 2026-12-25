"""E.2.1 offline engine contract; no physical camera or catalogue writes."""

import hashlib
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from uuid import uuid4

from vision import image_processing as processing


def sha(data):
    return hashlib.sha256(data).hexdigest()


class ProcessingTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.original = self.root / "original.dng"
        self.metadata = self.root / "metadata.json"
        self.output = self.root / "output"
        self.output.mkdir(mode=0o700)
        self.original.write_bytes(b"mock DNG bytes")
        self.data = {"schema": 1, "namespace": "BENCH", "mission_id": None,
                     **{k: str(uuid4()) for k in ("original_media_id", "metadata_media_id",
                                                 "frame_id", "operation_id")},
                     "original": {"extension": "dng", "bytes": self.original.stat().st_size,
                                  "sha256": sha(self.original.read_bytes())},
                     "configuration": {"resolution": [48, 32]},
                     "requested_profile": {"colour_gains": [9, 9]},
                     "actual": {"colour_gains": [2.30, 1.35],
                                "validity": {"colour_gains": "OBSERVED"}}}
        self.write_context()

    def write_context(self):
        self.metadata.write_text(json.dumps(self.data))
        self.meta_hash = sha(self.metadata.read_bytes())

    def process(self):
        return processing.process_bench(self.original, self.metadata, self.meta_hash, self.output)

    def test_bad_metadata_hash_never_invokes_tools(self):
        self.meta_hash = "0" * 64
        with patch.object(processing, "_run") as run, self.assertRaises(ValueError):
            self.process()
        run.assert_not_called()
        self.assertEqual(list(self.output.iterdir()), [])

    def test_original_hash_mismatch_never_invokes_tools(self):
        self.original.write_bytes(b"tampered data")
        with patch.object(processing, "_run") as run, self.assertRaises(ValueError):
            self.process()
        run.assert_not_called()
        self.assertEqual(list(self.output.iterdir()), [])

    def test_missing_observed_gains_never_uses_requested(self):
        self.data["actual"]["validity"]["colour_gains"] = "UNAVAILABLE"
        self.write_context()
        with patch.object(processing, "_run") as run, self.assertRaises(ValueError):
            self.process()
        run.assert_not_called()

    def test_nonempty_output_rejected(self):
        existing = self.output / "existing"
        existing.write_bytes(b"keep")
        with patch.object(processing, "_run") as run, self.assertRaises(ValueError):
            self.process()
        run.assert_not_called()
        self.assertEqual(existing.read_bytes(), b"keep")

    def test_native_failure_cleans_stage_only(self):
        before = self.original.read_bytes(), self.metadata.read_bytes()
        with patch.object(processing, "_run", side_effect=RuntimeError("tool failure")), \
                self.assertRaises(RuntimeError):
            self.process()
        self.assertEqual(list(self.output.iterdir()), [])
        self.assertEqual((self.original.read_bytes(), self.metadata.read_bytes()), before)

    @unittest.skipUnless(os.path.isfile(processing.MAGICK) and os.path.isfile(processing.PRLIMIT),
                         "native ImageMagick/prlimit unavailable")
    def test_real_native_filter_rgb16_and_provenance(self):
        original_run = processing._run

        def fake_libraw(args, work):
            if args[0] == "/usr/bin/dpkg-query":
                return "fixture-version"
            if args[0] == processing.RAW:
                self.assertEqual(args[args.index("-r")+1:args.index("-r")+5], ["2.3", "1", "1.35", "1"])
                # Synthetic RGB16 decoded input; actual DNG decoder is a Pi target check.
                return original_run([processing.MAGICK, "-size", "48x32", "xc:#a4521e",
                                     "-depth", "16", "TIFF:decoded.tiff"], work)
            return original_run(args, work)

        before = self.original.read_bytes(), self.metadata.read_bytes()
        with patch.object(processing, "_run", side_effect=fake_libraw):
            report = self.process()
        result = self.output / "result"
        self.assertEqual({p.name for p in result.iterdir()}, {"derivative.tiff", "report.json"})
        self.assertEqual(report, json.loads((result / "report.json").read_bytes()))
        self.assertEqual(report["derivative"]["sha256"], sha((result / "derivative.tiff").read_bytes()))
        self.assertEqual(report["source"]["original_media_id"], self.data["original_media_id"])
        self.assertEqual(report["observed_colour_gains"], [2.30, 1.35])
        self.assertEqual((self.original.read_bytes(), self.metadata.read_bytes()), before)
        # A flat reddish region must remain coloured, not collapse into luma.
        s = original_run([processing.MAGICK, "TIFF:result/derivative.tiff", "-format",
                          "%[fx:u.p{20,20}.r],%[fx:u.p{20,20}.g],%[fx:u.p{20,20}.b]", "info:"],
                         self.output)
        for observed, expected in zip(map(float, s.split(",")), (164/255, 82/255, 30/255), strict=True):
            self.assertAlmostEqual(observed, expected, delta=0.002)


if __name__ == "__main__":
    unittest.main()
