import importlib.util
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch


def load_module(rel_path, name):
    path = Path(__file__).resolve().parents[1] / rel_path
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class TestVideoWatchPlusIssue4(unittest.TestCase):
    def test_tiles_in_range_handles_read_manifest_with_panels(self):
        vw = load_module("vendor/vw.py", "vw_mod")
        read_manifest = {
            "sheets": [
                {"sheet": "read_01.png", "panels": [{"t": 5.6, "row": 1, "col": 1}]}
            ],
            "panels": [{"t": 5.6, "row": 1, "col": 1}],
        }
        hits = vw.tiles_in_range(read_manifest, 5.0, 6.0)
        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0]["sheet"], "read_01.png")
        self.assertEqual(hits[0]["pos"], "第1行第1列")

    def test_tiles_in_range_handles_grid_manifest_with_top_level_tiles(self):
        vw = load_module("vendor/vw.py", "vw_mod_grid")
        grid_manifest = {
            "sheet": "grid_01.png",
            "cols": 5,
            "tiles": [{"t": 2.5, "index": 1}],
        }
        hits = vw.tiles_in_range(grid_manifest, 2.0, 3.0)
        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0]["sheet"], "grid_01.png")

    def test_cmd_sheet_rejects_timeline_json_with_clear_message(self):
        vw = load_module("vendor/vw.py", "vw_mod_sheet")
        with tempfile.TemporaryDirectory() as tmp:
            tl_path = Path(tmp) / "timeline.json"
            tl_path.write_text(json.dumps({"cuts": [], "freezes": []}), encoding="utf-8")
            args = SimpleNamespace(shotlist=str(tl_path), media=str(Path(tmp) / "clip.mp4"), out=tmp, strip=None, strip_zoom=2)
            stderr_buf = io.StringIO()
            with patch.object(vw, "resolve_ffmpeg", return_value="ffmpeg"),                  patch.object(vw, "ffprobe_info", return_value={"width": 768, "height": 768}),                  patch.object(sys, "stderr", stderr_buf):
                with self.assertRaises(SystemExit) as cm:
                    vw.cmd_sheet(args)
            self.assertNotEqual(cm.exception.code, 0)
            self.assertIn("shots", stderr_buf.getvalue())

    def test_audio_probe_main_reconfigures_stdout_to_utf8(self):
        ap_mod = load_module("scripts/audio_probe.py", "audio_probe_mod")
        reconfigured = []

        class DummyStdout(io.StringIO):
            def reconfigure(self, **kwargs):
                reconfigured.append(kwargs)

        with tempfile.TemporaryDirectory() as tmp:
            media = Path(tmp) / "clip.mp4"
            media.write_bytes(b"fake")
            dummy_out = DummyStdout()
            with patch.object(sys, "argv", ["audio_probe.py", str(media)]),                  patch.object(sys, "stdout", dummy_out),                  patch.object(ap_mod, "resolve_ffmpeg", return_value="ffmpeg"),                  patch.object(ap_mod, "decode_mono", return_value=[0.0] * 16000),                  patch.object(ap_mod, "features", return_value={
                     "duration_s": 1.0, "frames": 10, "frame_rate": 10,
                     "rms_dbfs_mean": -20.0, "rms_dbfs_peak": -10.0,
                     "dynamic_range_db": 10.0, "silence_ratio_below_-50dbfs": 0.1,
                     "spectral_centroid_hz": 500.0, "spectral_flatness": 0.2,
                     "rolloff85_hz": 2000.0, "speech_band_300_3400_ratio": 0.5,
                     "beat_bpm": 0.0, "beat_autocorr_peak": 0.0,
                     "loudness_swing_db_p95_p5": 5.0, "syllabic_modulation_2_8hz_ratio": 0.3,
                 }),                  patch.object(ap_mod, "verdict", return_value={"kind": "语音", "confidence": "高", "reasons": ["ok"]}):
                ap_mod.main()

        self.assertTrue(
            any(kw.get("encoding") == "utf-8" for kw in reconfigured),
            f"Expected sys.stdout.reconfigure(encoding='utf-8', ...), got {reconfigured}",
        )


if __name__ == "__main__":
    unittest.main()
