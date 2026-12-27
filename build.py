# SPDX-License-Identifier: GPL-2.0-only
"""Build the NVDA package from a fixed list of distributable files."""

from pathlib import Path
import re
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parent
ADDON = ROOT / "addon"
NAME = "resourceMonitorNvidia"
PLUGIN = f"globalPlugins/{NAME}"
FILES = (
	"manifest.ini",
	"installTasks.py",
	"doc/ru/readme.html",
	"locale/ru/LC_MESSAGES/nvda.mo",
	"locale/ru/LC_MESSAGES/nvda.po",
	f"{PLUGIN}/__init__.py",
	f"{PLUGIN}/gpu.py",
	f"{PLUGIN}/gpuReports.py",
	f"{PLUGIN}/nvidiaData.py",
	f"{PLUGIN}/wlanapi.py",
	f"{PLUGIN}/connect.wav",
	f"{PLUGIN}/disconnect.wav",
	"LICENSE",
)


def build(output: Path = ROOT / "dist") -> Path:
	manifest = (ADDON / "manifest.ini").read_text("utf-8")
	version = re.search(r"^version = (\d+\.\d+\.\d+)$", manifest, re.MULTILINE)
	if not manifest.startswith(f"name = {NAME}\n") or not version:
		raise ValueError("Invalid name or version in manifest.ini")
	output.mkdir(parents=True, exist_ok=True)
	target = output / f"{NAME}-{version[1]}.nvda-addon"
	with ZipFile(target, "w") as archive:
		for filename in FILES:
			path = (ROOT if filename == "LICENSE" else ADDON) / filename
			data = path.read_bytes()
			if filename.endswith(".py"):
				compile(data, filename, "exec")
			entry = ZipInfo(filename, (2026, 12, 27, 0, 0, 0))
			entry.create_system = 3
			entry.external_attr = 0o100644 << 16
			archive.writestr(entry, data, compress_type=ZIP_DEFLATED, compresslevel=9)
	with ZipFile(target) as archive:
		if archive.testzip() or tuple(archive.namelist()) != FILES:
			raise ValueError("Failed to verify archive")
	return target


if __name__ == "__main__":
	print(build())
