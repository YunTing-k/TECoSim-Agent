# -*- coding: utf-8 -*-
"""
Unit tests for run maintenance: the launch status gate, the run registry and the run log files.

Run with: python -m unittest test.simulator_run_test
          python test/simulator_run_test.py
"""

import sys
import os

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

import logging
logging.basicConfig(level=logging.CRITICAL)  # tool implementations log expected failures at ERROR level

import shutil
import unittest

from unittest.mock import MagicMock, patch

from src.constants import *
from src.tool import simulator_support as ss
from src.tool.simulator_support import RunStatus, launch_sim_impl, read_log_impl
from test.simulator_test_utils import FakeProc, SimulatorTestBase, read_config


class TestLaunchGating(SimulatorTestBase):
    """launch_sim refuses anything that is not a ready design, without side effects"""

    def test_launch_rejects_unknown_design(self):
        self.init_design()
        with patch.object(ss.subprocess, "Popen") as popen, patch.object(ss.subprocess, "run") as run:
            ok, label, info = launch_sim_impl({"design_id": 9, "design_rev": 1, "subject": "s", "description": "d", "video_in_path": self.video_in_path, "cuda_device": 0},
                                              self.design_man, self.run_man, self.console)
        self.assertFalse(ok)
        self.assertIn("is not found", info)
        self.assert_no_subprocess(popen, run)
        self.assertEqual(self.run_man.get_num(), 0)

    def test_launch_rejects_editing_design(self):
        self.init_design()
        self.assertTrue(self.modify_design(1, 1)[0])
        with patch.object(ss.subprocess, "Popen") as popen, patch.object(ss.subprocess, "run") as run:
            ok, label, info = launch_sim_impl({"design_id": 1, "design_rev": 2, "subject": "s", "description": "d", "video_in_path": self.video_in_path, "cuda_device": 0},
                                              self.design_man, self.run_man, self.console)
        self.assertFalse(ok)
        self.assertIn(f"is in status `{DESIGN_EDITING_LABEL}`", info)
        self.assertIn(f"Only a design in status `{DESIGN_READY_LABEL}` can be simulated", info)
        self.assert_no_subprocess(popen, run)
        self.assertEqual(self.run_man.get_num(), 0)

    def test_launch_rejects_missing_design_dir(self):
        self.init_design()
        shutil.rmtree(self.design_dir(1, 1))
        with patch.object(ss.subprocess, "Popen") as popen, patch.object(ss.subprocess, "run") as run:
            ok, label, info = launch_sim_impl({"design_id": 1, "design_rev": 1, "subject": "s", "description": "d", "video_in_path": self.video_in_path, "cuda_device": 0},
                                              self.design_man, self.run_man, self.console)
        self.assertFalse(ok)
        self.assertIn("path doesn't exist", info)
        self.assert_no_subprocess(popen, run)

    def test_launch_rejects_missing_video_input(self):
        self.init_design()
        missing = os.path.join(self.tmpdir, "missing.mov")
        with patch.object(ss.subprocess, "Popen") as popen, patch.object(ss.subprocess, "run") as run:
            ok, label, info = launch_sim_impl({"design_id": 1, "design_rev": 1, "subject": "s", "description": "d",
                                               "video_in_path": missing, "cuda_device": 0},
                                              self.design_man, self.run_man, self.console)
        self.assertFalse(ok)
        self.assertIn("does not exist", info)
        self.assert_no_subprocess(popen, run)
        self.assertEqual(self.run_man.get_num(), 0)

    def test_launch_rejects_invalid_cuda_device(self):
        self.init_design()
        with patch.object(ss.subprocess, "Popen") as popen, patch.object(ss.subprocess, "run") as run:
            ok, label, info = launch_sim_impl({"design_id": 1, "design_rev": 1, "subject": "s", "description": "d",
                                               "video_in_path": self.video_in_path, "cuda_device": -1},
                                              self.design_man, self.run_man, self.console)
        self.assertFalse(ok)
        self.assertIn("cuda_device", info)
        self.assert_no_subprocess(popen, run)
        self.assertEqual(self.run_man.get_num(), 0)

    def test_launch_accepts_ready_design(self):
        self.init_design()
        with patch.object(ss.subprocess, "Popen", side_effect=FakeProc) as popen, \
                patch.object(ss.subprocess, "run", return_value=MagicMock(returncode=0, stdout=b"cleaned")):
            ok, label, info = launch_sim_impl({"design_id": 1, "design_rev": 1, "subject": "run 1",
                                               "description": "smoke", "video_in_path": self.video_in_path,
                                               "cuda_device": 0},
                                              self.design_man, self.run_man, self.console)
        self.assertTrue(ok, info)
        self.assertEqual(popen.call_count, 1)
        self.assertEqual(self.run_man.get_num(), 1)
        self.assertEqual(self.run_man.get_run(1)[1]["status"], RunStatus.DONE)
        run_dir = os.path.join(self.session_dir, f"{SIM_RUN_NAME}1")
        self.assertIn("simulator.log", os.listdir(run_dir))
        self.assertIn("stderr.log", os.listdir(run_dir))
        self.assertIn(RUN_CONFIG_NAME, os.listdir(run_dir))
        self.assertIn("panel_param.json", os.listdir(run_dir))
        popen_args = popen.call_args.args[0]
        self.assertEqual(popen_args[1], run_dir + "/")
        self.assertIn("--log-file", popen_args)
        self.assertEqual(popen_args[popen_args.index("--log-file") + 1],
                         os.path.join(run_dir, "simulator.log"))
        self.assertEqual(popen.call_args.kwargs["stdout"], ss.subprocess.DEVNULL)
        self.assertTrue(os.path.isdir(os.path.join(run_dir, SIM_RUN_DATA_DIR_NAME)))
        self.assertTrue(os.path.isdir(os.path.join(run_dir, SIM_RUN_VIDEO_DIR_NAME)))
        run_cfg = read_config(os.path.join(run_dir, RUN_CONFIG_NAME))
        self.assertEqual(run_cfg["video_in_path"], self.video_in_path.replace("\\", "/"))
        self.assertEqual(run_cfg["video_out_path"],
                         os.path.join(run_dir, SIM_RUN_VIDEO_DIR_NAME, SIM_RUN_VIDEO_FILE_NAME).replace("\\", "/"))
        self.assertEqual(run_cfg["data_path"],
                         os.path.join(run_dir, SIM_RUN_DATA_DIR_NAME).replace("\\", "/") + "/")
        self.assertEqual(run_cfg["cuda_device"], 0)

        ok, label, info, total, content = read_log_impl(
            {"run_id": 1, "log_type": "simulator", "method": "all"},
            self.run_man, 10, 500, self.console)
        self.assertTrue(ok, info)
        self.assertIn("fake simulator log", content)
        self.assertIn("fake simulator error", content)

        ok, label, info, total, content = read_log_impl(
            {"run_id": 1, "log_type": "stderr", "method": "all"},
            self.run_man, 10, 500, self.console)
        self.assertTrue(ok, info)
        self.assertIn("fake stderr", content)

        ok, label, info, total, content = read_log_impl(
            {"run_id": 1, "log_type": "stdout", "method": "all"},
            self.run_man, 10, 500, self.console)
        self.assertFalse(ok)
        self.assertIn("Invalid log type", info)

        ok, label, info, total, content = read_log_impl(
            {"run_id": 1, "log_type": "../../etc/passwd", "method": "all"},
            self.run_man, 10, 500, self.console)
        self.assertFalse(ok)
        self.assertIn("Invalid log type", info)

    def test_submitted_revision_can_be_launched(self):
        self.init_design()
        self.assertTrue(self.modify_design(1, 1)[0])
        self.assertTrue(self.submit_design(1, 2)[0])
        with patch.object(ss.subprocess, "Popen", side_effect=FakeProc) as popen, \
                patch.object(ss.subprocess, "run", return_value=MagicMock(returncode=0, stdout=b"cleaned")):
            ok, label, info = launch_sim_impl({"design_id": 1, "design_rev": 2, "subject": "s", "description": "d", "video_in_path": self.video_in_path, "cuda_device": 0},
                                              self.design_man, self.run_man, self.console)
        self.assertTrue(ok, info)
        self.assertEqual(popen.call_count, 1)
        self.assertEqual(self.run_man.get_run(1)[1]["design_rev"], 2)
        run_dir = os.path.join(self.session_dir, f"{SIM_RUN_NAME}1")
        self.assertTrue(os.path.isfile(os.path.join(run_dir, "simulator.log")))

    def test_launch_runtime_error_keeps_logs_and_status(self):
        self.init_design()

        class FailingProc(FakeProc):
            returncode = 2

        with patch.object(ss.subprocess, "Popen", side_effect=FailingProc), \
                patch.object(ss.subprocess, "run", return_value=MagicMock(returncode=0, stdout=b"cleaned")):
            ok, label, info = launch_sim_impl({"design_id": 1, "design_rev": 1, "subject": "s", "description": "d", "video_in_path": self.video_in_path, "cuda_device": 0},
                                              self.design_man, self.run_man, self.console)
        self.assertFalse(ok)
        self.assertEqual(self.run_man.get_run(1)[1]["status"], RunStatus.RUNTIME_ERROR)
        run_dir = os.path.join(self.session_dir, f"{SIM_RUN_NAME}1")
        self.assertIn("simulator.log", os.listdir(run_dir))
        self.assertIn("stderr.log", os.listdir(run_dir))
        self.assertIn(RUN_CONFIG_NAME, os.listdir(run_dir))
        self.assertIn("panel_param.json", os.listdir(run_dir))

    def test_launch_cancel_marks_cancelled_and_keeps_partial_stderr(self):
        self.init_design()

        class CancelProc(FakeProc):
            def __init__(self, argv=None, **kwargs):
                super().__init__(argv, **kwargs)
                self.communicate_calls = 0

            def communicate(self, timeout=None):
                self.communicate_calls += 1
                if self.communicate_calls == 1:
                    raise KeyboardInterrupt
                return None, b"[info] partial stderr after cancel"

        with patch.object(ss.subprocess, "Popen", side_effect=CancelProc), \
                patch.object(ss.subprocess, "run", return_value=MagicMock(returncode=0, stdout=b"cleaned")):
            ok, label, info = launch_sim_impl({"design_id": 1, "design_rev": 1, "subject": "s", "description": "d", "video_in_path": self.video_in_path, "cuda_device": 0},
                                              self.design_man, self.run_man, self.console)
        self.assertFalse(ok)
        self.assertEqual(label, CANCELLED_LABEL)
        self.assertEqual(self.run_man.get_run(1)[1]["status"], RunStatus.CANCELLED)
        with open(os.path.join(self.session_dir, f"{SIM_RUN_NAME}1", "stderr.log"), encoding="utf-8") as f:
            self.assertIn("partial stderr after cancel", f.read())

    def test_launch_timeout_marks_timeout_and_keeps_partial_stderr(self):
        self.init_design()

        class TimeoutProc(FakeProc):
            def __init__(self, argv=None, **kwargs):
                super().__init__(argv, **kwargs)
                self.communicate_calls = 0

            def communicate(self, timeout=None):
                self.communicate_calls += 1
                if self.communicate_calls == 1:
                    raise ss.subprocess.TimeoutExpired(cmd="TECoSim", timeout=timeout)
                return None, b"[info] partial stderr after timeout"

        with patch.object(ss.subprocess, "Popen", side_effect=TimeoutProc), \
                patch.object(ss.subprocess, "run", return_value=MagicMock(returncode=0, stdout=b"cleaned")):
            ok, label, info = launch_sim_impl({"design_id": 1, "design_rev": 1, "subject": "s", "description": "d", "video_in_path": self.video_in_path, "cuda_device": 0},
                                              self.design_man, self.run_man, self.console)
        self.assertFalse(ok)
        self.assertEqual(label, TIMEOUT_LABEL)
        self.assertEqual(self.run_man.get_run(1)[1]["status"], RunStatus.TIMEOUT)
        with open(os.path.join(self.session_dir, f"{SIM_RUN_NAME}1", "stderr.log"), encoding="utf-8") as f:
            self.assertIn("partial stderr after timeout", f.read())



if __name__ == "__main__":
    unittest.main(verbosity=2)
