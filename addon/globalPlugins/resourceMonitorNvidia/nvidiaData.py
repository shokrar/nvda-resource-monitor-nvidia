# SPDX-License-Identifier: GPL-2.0-or-later
"""Russian reports for the NVIDIA Monitor gestures. Call getReport off NVDA's UI thread."""

import math
import os
import re
import subprocess
from xml.etree import ElementTree


# Keep the script identifiers and gestures from NVIDIA Monitor 1.0.
# Each entry gives the gesture, spoken label, nvidia-smi field and unit.
_ITEMS = {
	"nombre_grafica": ("kb:NVDA+alt+g", "Модель видеокарты", "name", ""),
	"uuid_grafica": ("kb:NVDA+alt+u", "UUID видеокарты", "uuid", ""),
	"version_driver": ("kb:NVDA+alt+v", "Версия драйвера NVIDIA", "driver_version", ""),
	"version_bios": ("kb:NVDA+alt+control+v", "Версия BIOS видеокарты", "vbios_version", ""),
	"carga": ("kb:NVDA+alt+1", "Загрузка видеокарты", "utilization.gpu", "%"),
	"carga_memoria": ("kb:NVDA+alt+2", "Активность видеопамяти", "utilization.memory", "%"),
	"memoria_libre": ("kb:NVDA+alt+3", "Свободно видеопамяти", "memory.free", "MiB"),
	"memoria_usada": ("kb:NVDA+alt+4", "Занято видеопамяти", "memory.used", "MiB"),
	"memoria_total": ("kb:NVDA+alt+5", "Всего видеопамяти", "memory.total", "MiB"),
	"temperatura": ("kb:NVDA+alt+6", "Температура видеокарты", "temperature.gpu", "C"),
	"consumo": ("kb:NVDA+alt+7", "Потребляемая мощность", "power.draw", "W"),
	"limite_energia": ("kb:NVDA+alt+8", "Предел мощности", "power.limit", "W"),
	"cudas": ("kb:NVDA+alt+9", "Число процессов CUDA", None, ""),
	"procesos_memoria": ("kb:NVDA+alt+0", "Видеопамять процессов CUDA", None, "MiB"),
	"ventilador": ("kb:NVDA+alt+control+1", "Скорость вентилятора", "fan.speed", "%"),
	"frecuencia": ("kb:NVDA+alt+control+2", "Частота ядра", "clocks.gr", "MHz"),
	"frecuencia_max": ("kb:NVDA+alt+control+3", "Максимальная частота ядра", "clocks.max.gr", "MHz"),
	"frecuencia_sm": ("kb:NVDA+alt+control+4", "Частота SM", "clocks.sm", "MHz"),
	"frecuencia_max_sm": ("kb:NVDA+alt+control+5", "Максимальная частота SM", "clocks.max.sm", "MHz"),
	"frecuencia_memoria": ("kb:NVDA+alt+control+6", "Частота видеопамяти", "clocks.mem", "MHz"),
	"frecuencia_max_memoria": ("kb:NVDA+alt+control+7", "Максимальная частота видеопамяти", "clocks.max.mem", "MHz"),
	"tx_throughput": ("kb:NVDA+alt+control+8", "Передача по PCI Express", "tx_util", "PCIe"),
	"rx_throughput": ("kb:NVDA+alt+control+9", "Приём по PCI Express", "rx_util", "PCIe"),
	"estado_energia": ("kb:NVDA+alt+control+0", "Режим производительности", "pstate", ""),
}
COMMANDS = {action: (item[0], item[1]) for action, item in _ITEMS.items()}

_UNITS = {
	"%": ("процент", "процента", "процентов"),
	"MiB": ("мегабайт", "мегабайта", "мегабайт"),
	"GiB": ("гигабайт", "гигабайта", "гигабайт"),
	"W": ("ватт", "ватта", "ватт"),
	"MHz": ("мегагерц", "мегагерца", "мегагерц"),
	"C": ("градус Цельсия", "градуса Цельсия", "градусов Цельсия"),
	"F": ("градус Фаренгейта", "градуса Фаренгейта", "градусов Фаренгейта"),
	"KB/s": ("килобайт в секунду", "килобайта в секунду", "килобайт в секунду"),
	"MB/s": ("мегабайт в секунду", "мегабайта в секунду", "мегабайт в секунду"),
	"GB/s": ("гигабайт в секунду", "гигабайта в секунду", "гигабайт в секунду"),
}
_CSV = "--format=csv,noheader,nounits"
_UNAVAILABLE = "данные недоступны"


def _run(*args: str) -> str:
	"""Only use the driver tool installed in the Windows system directory."""
	system = os.path.join(os.environ["SystemRoot"], "System32")
	try:
		result = subprocess.run(
			[os.path.join(system, "nvidia-smi.exe"), *args],
			cwd=system,
			stdin=subprocess.DEVNULL,
			stdout=subprocess.PIPE,
			stderr=subprocess.DEVNULL,
			creationflags=subprocess.CREATE_NO_WINDOW,
			timeout=5,
			check=True,
		)
	except FileNotFoundError as exc:
		raise RuntimeError("В Windows не найдена утилита nvidia-smi.") from exc
	except subprocess.TimeoutExpired as exc:
		raise RuntimeError("Драйвер NVIDIA не ответил за пять секунд.") from exc
	except (OSError, subprocess.CalledProcessError) as exc:
		raise RuntimeError("Не удалось получить данные от драйвера NVIDIA.") from exc
	# Model names and numeric fields are ASCII. XML may contain local process names.
	return result.stdout.decode("utf-8-sig", errors="replace").strip()


def _quantity(value: float, unit: str) -> str:
	number = f"{value:.2f}".rstrip("0").rstrip(".")
	# Choose the grammatical form of the spoken, rounded number.
	n = abs(int(number.partition(".")[0]))
	if "." in number:
		form = 1
	elif 11 <= n % 100 <= 14:
		form = 2
	elif n % 10 == 1:
		form = 0
	elif 2 <= n % 10 <= 4:
		form = 1
	else:
		form = 2
	return f"{number.replace('.', ',')} {_UNITS[unit][form]}"


def formatMemory(mib: float) -> str:
	"""Speak memory in Russian, switching to gigabytes at 1024 megabytes."""
	try:
		value = float(mib)
	except (TypeError, ValueError, OverflowError):
		return _UNAVAILABLE
	if not math.isfinite(value) or value < 0:
		return _UNAVAILABLE
	if value >= 1024:
		return _quantity(value / 1024, "GiB")
	return _quantity(value, "MiB")


def _format(raw: str, unit: str, fahrenheit: bool) -> str:
	if raw.strip("[] ").lower() in ("", "n/a", "not supported", "unknown", "not available", "-"):
		return _UNAVAILABLE
	if not unit:
		return raw
	if unit == "PCIe":
		match = re.fullmatch(r"([0-9.]+)\s*([KMG]B/s)", raw)
		if not match:
			return _UNAVAILABLE
		raw, unit = match.groups()
	if not re.fullmatch(r"-?[0-9]+(?:\.[0-9]+)?", raw):
		return _UNAVAILABLE
	value = float(raw)
	if unit == "MiB":
		return formatMemory(value)
	if unit == "C" and fahrenheit:
		value, unit = value * 9 / 5 + 32, "F"
	return _quantity(value, unit)


def _computeReport(action: str, label: str) -> str:
	# No process names are requested. A PID may have a context on several cards.
	data = _run("--query-compute-apps=pid,used_gpu_memory", _CSV)
	pids = set()
	total = 0
	for row in data.splitlines():
		pid, _, used = row.partition(",")
		if not pid.strip().isdigit():
			return f"{label}, {_UNAVAILABLE}."
		pids.add(pid.strip())
		if action == "procesos_memoria":
			# In WDDM mode the driver can report N/A. Never count it as zero.
			if not used.strip().isdigit():
				return "Драйвер не сообщает объём видеопамяти процессов CUDA."
			total += int(used)
	if action == "cudas":
		return f"{label} {len(pids)}."
	if not pids:
		return "Активных процессов CUDA нет."
	return f"{label} {formatMemory(total)}."


def _readValues(field: str, unit: str) -> list[str]:
	if unit == "PCIe":
		# The XML format includes PCIe rates in KB/s, unlike the rounded dmon display.
		try:
			root = ElementTree.fromstring(_run("-q", "-x"))
		except ElementTree.ParseError:
			raise RuntimeError("Не удалось прочитать данные PCI Express.") from None
		return [gpu.findtext(f"pci/{field}", "").strip() for gpu in root.findall("gpu")]
	return [line.strip() for line in _run(f"--query-gpu={field}", _CSV).splitlines() if line.strip()]


def getReport(action: str, fahrenheit: bool = False) -> str:
	"""Return one spoken report. A failed driver query raises RuntimeError."""
	_, label, field, unit = _ITEMS[action]
	if field is None:
		return _computeReport(action, label)
	values = _readValues(field, unit)
	if not values:
		raise RuntimeError("Видеокарта NVIDIA не обнаружена.")
	messages = []
	for index, raw in enumerate(values, 1):
		prefix = f"NVIDIA {index}. " if len(values) > 1 else ""
		value = _format(raw, unit, fahrenheit)
		separator = ", " if value == _UNAVAILABLE else " "
		messages.append(f"{prefix}{label}{separator}{value}.")
	return " ".join(messages)
