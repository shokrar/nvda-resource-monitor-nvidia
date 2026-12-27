# SPDX-License-Identifier: GPL-2.0-only
"""Serialise driver queries and deliver the newest request on NVDA's main thread."""

import threading
from collections.abc import Callable

import queueHandler
from logHandler import log
from utils.security import isLockScreenModeActive


class GpuReports:
	"""Keep at most one active query and one pending request, including on key repeat."""

	def __init__(self, deliver: Callable):
		self._deliver = deliver
		self._lock = threading.Lock()
		self._running = False
		self._closed = False
		self._pending = None
		self._generation = 0
		self._key = None
		self._result = None
		self._copy = False

	def request(self, key: str, read: Callable[[], str], *, copy: bool, error: str | None = None):
		with self._lock:
			if self._closed:
				return
			if copy and self._key == key:
				# A double press must copy the very same measurement even if it is still pending.
				self._copy = True
				if self._result is not None:
					queueHandler.queueFunction(queueHandler.eventQueue, self._publish, self._generation)
				return
			self._generation += 1
			self._key = key
			self._result = None
			self._copy = copy
			self._pending = self._generation, read, error
			if self._running:
				return
			self._running = True
		threading.Thread(target=self._collect, daemon=True, name="resourceMonitorNvidia").start()

	def close(self):
		with self._lock:
			self._closed = True
			self._pending = self._result = None
			self._generation += 1

	def _collect(self):
		while True:
			with self._lock:
				if not self._pending:
					self._running = False
					return
				generation, read, error = self._pending
				self._pending = None
			try:
				text = read()
				success = True
			except RuntimeError as exc:
				text = error or str(exc)
				success = False
			except Exception:
				log.exception("resourceMonitorNvidia: GPU query failed")
				text = error or "Не удалось получить данные видеокарты."
				success = False
			queueHandler.queueFunction(queueHandler.eventQueue, self._publish, generation, text, success)

	def _publish(self, generation: int, text: str | None = None, success: bool = True):
		with self._lock:
			if generation != self._generation or self._closed:
				return
			if text is not None:
				self._result = text, success
			if self._result is None:
				return
			text, success = self._result
			copy = self._copy and success
		if not isLockScreenModeActive():
			self._deliver(text, copy=copy)
