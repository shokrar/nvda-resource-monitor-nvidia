# SPDX-License-Identifier: GPL-2.0-or-later
"""Offline tests of the NVIDIA commands, with no NVDA or driver dependency."""

from contextlib import ExitStack
import importlib.util
import os
from pathlib import Path
import subprocess
import unittest
from unittest.mock import patch


# Import only this module. The global plug-in's __init__ depends on a running NVDA.
MODULE = Path(__file__).resolve().parents[1] / "addon/globalPlugins/resourceMonitorNvidia/nvidiaData.py"
spec = importlib.util.spec_from_file_location("nvidiaData", MODULE)
nvidia = importlib.util.module_from_spec(spec)
spec.loader.exec_module(nvidia)

CSV = "--format=csv,noheader,nounits"
COMPUTE = "--query-compute-apps=pid,used_gpu_memory"
PCIE = """<nvidia_smi_log><gpu><pci>
<tx_util>32 KB/s</tx_util><rx_util>0.5 MB/s</rx_util>
</pci></gpu></nvidia_smi_log>"""


class NvidiaTests(unittest.TestCase):
	def setUp(self):
		# Simulate a Windows installation even when running the suite on Linux.
		self.root = str(MODULE.parent / "Test Windows")
		mocks = ExitStack()
		self.addCleanup(mocks.close)
		mocks.enter_context(patch.dict(os.environ, {"SystemRoot": self.root}))
		mocks.enter_context(patch.object(subprocess, "CREATE_NO_WINDOW", 0x08000000, create=True))
		self.runSmi = mocks.enter_context(patch.object(subprocess, "run"))

	def report(self, action, data, *, fahrenheit=False):
		self.runSmi.reset_mock()
		self.runSmi.return_value.stdout = data.encode("utf-8")
		text = nvidia.getReport(action, fahrenheit=fahrenheit)
		self.runSmi.assert_called_once()
		return text

	def test_runs_only_system_executable_hidden_with_timeout(self):
		self.assertEqual(self.report("carga", "\ufeff42\r\n"), "Загрузка видеокарты 42 процента.")
		system = os.path.join(self.root, "System32")
		self.runSmi.assert_called_once_with(
			[os.path.join(system, "nvidia-smi.exe"), "--query-gpu=utilization.gpu", CSV],
			cwd=system,
			stdin=subprocess.DEVNULL,
			stdout=subprocess.PIPE,
			stderr=subprocess.DEVNULL,
			creationflags=0x08000000,
			timeout=5,
			check=True,
		)

	def test_original_gestures(self):
		alt = {
			"g": "nombre_grafica", "u": "uuid_grafica", "v": "version_driver",
			"1": "carga", "2": "carga_memoria", "3": "memoria_libre",
			"4": "memoria_usada", "5": "memoria_total", "6": "temperatura",
			"7": "consumo", "8": "limite_energia", "9": "cudas", "0": "procesos_memoria",
		}
		ctrlAlt = {
			"v": "version_bios", "1": "ventilador", "2": "frecuencia", "3": "frecuencia_max",
			"4": "frecuencia_sm", "5": "frecuencia_max_sm", "6": "frecuencia_memoria",
			"7": "frecuencia_max_memoria", "8": "tx_throughput", "9": "rx_throughput", "0": "estado_energia",
		}
		expected = {action: "kb:NVDA+alt+" + key for key, action in alt.items()}
		expected.update({action: "kb:NVDA+alt+control+" + key for key, action in ctrlAlt.items()})
		self.assertEqual({action: item[0] for action, item in nvidia.COMMANDS.items()}, expected)
		for action, (_, label) in nvidia.COMMANDS.items():
			with self.subTest(action=action):
				self.assertRegex(label, "[А-Яа-яЁё]")

	def test_single_field_queries(self):
		cases = (
			("nombre_grafica", "name", "Test GPU", "Test GPU"),
			("uuid_grafica", "uuid", "GPU-EXAMPLE", "GPU-EXAMPLE"),
			("version_driver", "driver_version", "123.40", "123.40"),
			("version_bios", "vbios_version", "01.02.AB", "01.02.AB"),
			("carga", "utilization.gpu", "100", "100 процентов"),
			("carga_memoria", "utilization.memory", "11", "11 процентов"),
			("memoria_libre", "memory.free", "101", "101 мегабайт"),
			("memoria_usada", "memory.used", "2", "2 мегабайта"),
			("memoria_total", "memory.total", "4096", "4 гигабайта"),
			("temperatura", "temperature.gpu", "41", "41 градус Цельсия"),
			("consumo", "power.draw", "12.50", "12,5 ватта"),
			("limite_energia", "power.limit", "250.00", "250 ватт"),
			("ventilador", "fan.speed", "0", "0 процентов"),
			("frecuencia", "clocks.gr", "1200", "1200 мегагерц"),
			("frecuencia_max", "clocks.max.gr", "2253", "2253 мегагерца"),
			("frecuencia_sm", "clocks.sm", "2001", "2001 мегагерц"),
			("frecuencia_max_sm", "clocks.max.sm", "3014", "3014 мегагерц"),
			("frecuencia_memoria", "clocks.mem", "104", "104 мегагерца"),
			("frecuencia_max_memoria", "clocks.max.mem", "5011", "5011 мегагерц"),
			("estado_energia", "pstate", "P8", "P8"),
		)
		for action, field, raw, spoken in cases:
			with self.subTest(action=action):
				self.assertEqual(self.report(action, raw), f"{nvidia.COMMANDS[action][1]} {spoken}.")
				self.assertEqual(self.runSmi.call_args.args[0][1:], [f"--query-gpu={field}", CSV])

	def test_memory_units_rounding_and_grammar(self):
		cases = (
			(0, "0 мегабайт"),
			(1, "1 мегабайт"),
			(3.25, "3,25 мегабайта"),
			(12, "12 мегабайт"),
			(1023, "1023 мегабайта"),
			(1024, "1 гигабайт"),
			(1536, "1,5 гигабайта"),
			(2047, "2 гигабайта"),
			(5120, "5 гигабайт"),
			(12000, "11,72 гигабайта"),
			(12 * 1024, "12 гигабайт"),
			(21 * 1024, "21 гигабайт"),
			(24 * 1024, "24 гигабайта"),
		)
		for mib, spoken in cases:
			with self.subTest(mib=mib):
				self.assertEqual(nvidia.formatMemory(mib), spoken)
		self.runSmi.assert_not_called()

	def test_memory_commands_use_same_spoken_units(self):
		self.assertEqual(self.report("memoria_libre", "12000"), "Свободно видеопамяти 11,72 гигабайта.")
		self.assertEqual(self.report("memoria_usada", "0"), "Занято видеопамяти 0 мегабайт.")
		self.assertEqual(self.report("memoria_total", "12288"), "Всего видеопамяти 12 гигабайт.")
		self.assertEqual(self.report("procesos_memoria", "10, 512\n11, 1024"), "Видеопамять процессов CUDA 1,5 гигабайта.")

	def test_missing_or_invalid_memory_is_not_zero(self):
		for mib in (None, "[N/A]", "N/A", -1, float("inf"), float("nan")):
			with self.subTest(mib=mib):
				self.assertEqual(nvidia.formatMemory(mib), "данные недоступны")
		for action in ("memoria_libre", "memoria_usada", "memoria_total"):
			with self.subTest(action=action):
				self.assertIn("данные недоступны", self.report(action, "[N/A]"))

	def test_fahrenheit(self):
		self.assertEqual(self.report("temperatura", "35", fahrenheit=True), "Температура видеокарты 95 градусов Фаренгейта.")
		self.assertIn("33,8 градуса Фаренгейта", self.report("temperatura", "1", fahrenheit=True))
		self.assertEqual(self.report("carga", "35", fahrenheit=True), "Загрузка видеокарты 35 процентов.")

	def test_multiple_cards_and_missing_readings(self):
		self.assertEqual(
			self.report("carga", " 21 \r\n\r\n [N/A] \r\n 0"),
			"NVIDIA 1. Загрузка видеокарты 21 процент. "
			"NVIDIA 2. Загрузка видеокарты, данные недоступны. NVIDIA 3. Загрузка видеокарты 0 процентов.",
		)
		for raw in ("N/A", "[Not Supported]", "Unknown", "Not Available", "-", "NaN", "3.4.5", "1 C"):
			with self.subTest(raw=raw):
				self.assertEqual(self.report("temperatura", raw, fahrenheit=True), "Температура видеокарты, данные недоступны.")

	def test_pcie_direction_units_and_missing_counter(self):
		self.assertEqual(self.report("tx_throughput", PCIE), "Передача по PCI Express 32 килобайта в секунду.")
		self.assertEqual(self.runSmi.call_args.args[0][1:], ["-q", "-x"])
		self.assertEqual(self.report("rx_throughput", PCIE), "Приём по PCI Express 0,5 мегабайта в секунду.")
		xml = PCIE.replace("32 KB/s", "1 GB/s").replace("</gpu>", "</gpu><gpu/>")
		self.assertEqual(
			self.report("tx_throughput", xml),
			"NVIDIA 1. Передача по PCI Express 1 гигабайт в секунду. "
			"NVIDIA 2. Передача по PCI Express, данные недоступны.",
		)
		self.assertIn("данные недоступны", self.report("rx_throughput", PCIE.replace("0.5 MB/s", "N/A")))

	def test_no_cuda_contexts(self):
		self.assertEqual(self.report("cudas", ""), "Число процессов CUDA 0.")
		self.assertEqual(self.report("procesos_memoria", "  \n"), "Активных процессов CUDA нет.")

	def test_cuda_contexts_count_unique_pids_and_sum_all_allocations(self):
		data = "10, 25\n 11, 100\n10, 125"
		self.assertEqual(self.report("cudas", data), "Число процессов CUDA 2.")
		self.assertEqual(self.runSmi.call_args.args[0][1:], [COMPUTE, CSV])
		self.assertEqual(self.report("procesos_memoria", data), "Видеопамять процессов CUDA 250 мегабайт.")
		self.assertEqual(self.runSmi.call_args.args[0][1:], [COMPUTE, CSV])

	def test_unavailable_wddm_memory_is_not_zero_or_partial(self):
		data = "10, 25\n11, [N/A]"
		self.assertEqual(self.report("cudas", data), "Число процессов CUDA 2.")
		self.assertEqual(self.report("procesos_memoria", data), "Драйвер не сообщает объём видеопамяти процессов CUDA.")
		self.assertIn("данные недоступны", self.report("cudas", "N/A, 256"))

	def test_missing_hardware_or_invalid_xml(self):
		for action, response in (("carga", "\n"), ("tx_throughput", "<nvidia_smi_log/>")):
			with self.subTest(action=action), self.assertRaisesRegex(RuntimeError, "не обнаружена"):
				self.report(action, response)
		with self.assertRaisesRegex(RuntimeError, "Не удалось прочитать данные PCI Express"):
			self.report("rx_throughput", "<gpu>")

	def test_driver_errors_are_translated(self):
		for error, message in (
			(FileNotFoundError(), "не найдена утилита nvidia-smi"),
			(subprocess.TimeoutExpired("nvidia-smi", 5), "не ответил за пять секунд"),
			(subprocess.CalledProcessError(1, "nvidia-smi"), "Не удалось получить данные"),
			(PermissionError(), "Не удалось получить данные"),
		):
			with self.subTest(error=error), self.assertRaisesRegex(RuntimeError, message):
				self.runSmi.side_effect = error
				nvidia.getReport("carga")

	def test_unknown_action_cannot_start_a_command(self):
		with self.assertRaises(KeyError):
			nvidia.getReport("unknown")
		self.runSmi.assert_not_called()


if __name__ == "__main__":
	unittest.main()
