# SPDX-License-Identifier: GPL-2.0-only
"""Exercise the Windows GPU data path using synthetic adapter and counter samples."""

import importlib.util
from pathlib import Path
import typing
import unittest
from unittest.mock import Mock, patch


SOURCE = Path(__file__).resolve().parents[1] / "addon/globalPlugins/resourceMonitorNvidia/gpu.py"
spec = importlib.util.spec_from_file_location("gpu", SOURCE)
gpu = importlib.util.module_from_spec(spec)
# typing.override was added in Python 3.12. NVDA uses 3.13, offline tests also support 3.10.
with patch.object(typing, "override", getattr(typing, "override", lambda f: f), create=True):
	spec.loader.exec_module(gpu)

MIB = 1024**2
AMD, NVIDIA = 0x1002, 0x10DE
ADAPTER = "luid_0x00000001_0x0000000a_phys_0"


class MultiGpuTests(unittest.TestCase):
	def setUp(self):
		self.wddm = gpu.WddmGpuProvider()
		self.igpu = gpu._AdapterInfo((1, 10), AMD, 384*MIB, 8192*MIB)
		self.discrete = gpu._AdapterInfo((1, 11), NVIDIA, 8192*MIB, 8192*MIB)
		mapping = patch.object(gpu, "_enumerateDxgiAdapters", return_value=[self.igpu, self.discrete])
		mapping.start()
		self.addCleanup(mapping.stop)

	def test_separate_ram_and_vram(self):
		self.wddm._sample = Mock(return_value=([], [(ADAPTER, 99.25*MIB)], [(ADAPTER, 42.5*MIB)]))
		item, = self.wddm.collect(frozenset(), includeUtilization=False)
		self.wddm._sample.assert_called_once_with(False)
		self.assertEqual((item.memoryUsed, item.memoryTotal), (99.25, 384))
		self.assertEqual((item.sharedUsed, item.sharedLimit), (42.5, 8192))

	def test_missing_counter_is_not_zero(self):
		self.wddm._sample = Mock(return_value=([], [], [(ADAPTER, 0)]))
		item, = self.wddm.collect(frozenset())
		self.assertIsNone(item.memoryUsed)
		self.assertEqual(item.sharedUsed, 0)
		self.assertEqual(item.memoryTotal, 384)
		self.assertEqual(item.sharedLimit, 8192)

	def test_two_cards_without_duplicate_nvidia(self):
		driver = Mock()
		driver.collect.return_value = [gpu.GpuTelemetry("6", "39", "512", "8192", NVIDIA)]
		other = ADAPTER.replace("0a_phys", "0b_phys")
		self.wddm._sample = Mock(return_value=(
			[(ADAPTER+"_eng_0_engtype_3D", 12), (ADAPTER+"_eng_1_engtype_Copy", 8)],
			[(ADAPTER, 100*MIB), (other, 512*MIB)],
			[(ADAPTER, 10*MIB), (other, 5*MIB)],
		))
		result = gpu.collectGpuTelemetry([driver, self.wddm])
		self.assertEqual([gpu.getVendorName(t.vendorId) for t in result], ["NVIDIA", "AMD"])
		self.assertEqual([t.utilization for t in result], ["6", "12"])
		self.assertEqual([t.temperature for t in result], ["39", None])
		self.assertIsNone(result[0].sharedLimit)
		self.assertEqual(result[1].sharedLimit, 8192)

	def test_missing_nvidia_utility_leaves_windows_counters_available(self):
		driver = Mock()
		driver.collect.return_value = None
		other = ADAPTER.replace("0a_phys", "0b_phys")
		self.wddm._sample = Mock(return_value=([], [(other, MIB)], [(other, 2*MIB)]))
		item, = gpu.collectGpuTelemetry([driver, self.wddm], includeUtilization=False)
		self.assertEqual(item.vendorId, NVIDIA)
		self.assertEqual((item.memoryUsed, item.memoryTotal), (1, 8192))
		self.assertEqual((item.sharedUsed, item.sharedLimit), (2, 8192))


if __name__ == "__main__":
	unittest.main()
