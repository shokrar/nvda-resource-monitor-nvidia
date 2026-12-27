# SPDX-License-Identifier: GPL-2.0-only
"""Driver thread and NVDA main queue boundary, independent of NVDA and the GPU."""

import importlib.util
from pathlib import Path
from queue import Queue
import sys
from threading import Event
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch


REPORTS = Path(__file__).resolve().parents[1] / "addon/globalPlugins/resourceMonitorNvidia/gpuReports.py"


class ReportTests(unittest.TestCase):
	def setUp(self):
		self.calls = Queue()
		self.deliver = Mock()
		self.locked = False
		fakes = {
			"queueHandler": SimpleNamespace(
				eventQueue=self.calls,
				queueFunction=lambda queue, func, *args: queue.put((func, args)),
			),
			"logHandler": SimpleNamespace(log=Mock()),
			"utils.security": SimpleNamespace(isLockScreenModeActive=lambda: self.locked),
		}
		with patch.dict(sys.modules, fakes):
			spec = importlib.util.spec_from_file_location("gpuReports", REPORTS)
			module = importlib.util.module_from_spec(spec)
			spec.loader.exec_module(module)
		self.reports = module.GpuReports(self.deliver)
		self.addCleanup(self.reports.close)

	def pump(self):
		callback, args = self.calls.get(timeout=3)
		callback(*args)

	def test_second_press_after_speech_copies_same_result(self):
		read = Mock(side_effect=["one", "two"])
		self.reports.request("gpu", read, copy=False)
		self.pump()
		self.deliver.assert_called_once_with("one", copy=False)
		self.reports.request("gpu", read, copy=True)
		self.pump()
		self.deliver.assert_called_with("one", copy=True)
		read.assert_called_once()
		self.reports.request("gpu", read, copy=False)
		self.pump()
		self.deliver.assert_called_with("two", copy=False)

	def test_double_press_before_delivery(self):
		read = Mock(return_value="temperature")
		self.reports.request("temp", read, copy=False)
		self.reports.request("temp", read, copy=True)
		self.pump()
		self.deliver.assert_called_once_with("temperature", copy=True)
		read.assert_called_once()

	def test_newest_request_wins_and_queue_stays_bounded(self):
		started, release = Event(), Event()
		self.addCleanup(release.set)
		def slow():
			started.set()
			release.wait(3)
			return "old"
		self.reports.request("a", slow, copy=False)
		self.assertTrue(started.wait(3))
		skipped = Mock()
		for _ in range(25):
			self.reports.request("b", skipped, copy=False)
		self.reports.request("c", lambda: "new", copy=False)
		release.set()
		self.pump()
		self.pump()
		skipped.assert_not_called()
		self.deliver.assert_called_once_with("new", copy=False)

	def test_lock_and_shutdown_suppress_results(self):
		self.reports.request("gpu", lambda: "private", copy=False)
		self.locked = True
		self.pump()
		self.locked = False
		self.reports.request("gpu", lambda: "private", copy=True)
		self.reports.close()
		self.pump()
		self.deliver.assert_not_called()

	def test_failure_is_spoken_without_overwriting_clipboard(self):
		self.reports.request("gpu", Mock(side_effect=RuntimeError("unavailable")), copy=True)
		self.pump()
		self.deliver.assert_called_once_with("unavailable", copy=False)


if __name__ == "__main__":
	unittest.main()
