"""Safe media operation orchestration and history recording."""

from __future__ import annotations

import time
import os
import multiprocessing
from typing import Callable

from backend.database.history_repository import HistoryRepository


class ProcessingCapacityExceeded(RuntimeError):
    pass


class ProcessingTimeout(RuntimeError):
    pass


class ProcessingWorkerFailed(RuntimeError):
    pass


_SEMAPHORES: dict[int, object] = {}


def _worker(connection, serialized_processor: bytes) -> None:
    try:
        import cloudpickle

        processor = cloudpickle.loads(serialized_processor)
        result = processor()
        connection.send_bytes(b"S" + cloudpickle.dumps(result))
    except BaseException as exc:
        try:
            connection.send_bytes(b"E" + cloudpickle.dumps(exc))
        except Exception:
            pass
    finally:
        connection.close()


def _semaphore(limit: int):
    if limit not in _SEMAPHORES:
        _SEMAPHORES[limit] = multiprocessing.get_context("spawn").Semaphore(limit)
    return _SEMAPHORES[limit]


class MediaWorkflowService:
    def __init__(self, history: HistoryRepository) -> None:
        self.history = history

    def run(
        self,
        *,
        user_id: str,
        media_type: str,
        operation_type: str,
        carrier_format: str,
        carrier_size: int,
        payload_size: int | None,
        processor: Callable[[], object],
        quality_metric: dict | None = None,
        postprocessor: Callable[[object], dict] | None = None,
    ):
        started = time.monotonic()
        timeout_seconds = max(1, int(os.getenv("PROCESSING_TIMEOUT_SECONDS", "300")))
        concurrency_limit = max(1, int(os.getenv("PROCESSING_CONCURRENT_LIMIT", "4")))
        semaphore = _semaphore(concurrency_limit)
        acquired = semaphore.acquire(block=False)
        if not acquired:
            raise ProcessingCapacityExceeded("Media processing capacity is temporarily full")
        try:
            try:
                import cloudpickle
            except ImportError as exc:
                raise ProcessingWorkerFailed("Process isolation dependency is unavailable") from exc
            ctx = multiprocessing.get_context("spawn")
            parent_connection, child_connection = ctx.Pipe(duplex=False)
            process = ctx.Process(
                target=_worker,
                args=(child_connection, cloudpickle.dumps(processor)),
            )
            process.start()
            child_connection.close()
            process.join(timeout_seconds)
            if process.is_alive():
                process.terminate()
                process.join(5)
                if process.is_alive():
                    process.kill()
                    process.join(5)
                raise ProcessingTimeout("Media processing exceeded the configured timeout")
            if process.exitcode != 0:
                raise ProcessingWorkerFailed("Media processing worker failed")
            if not parent_connection.poll():
                raise ProcessingWorkerFailed("Media processing worker returned no result")
            payload = parent_connection.recv_bytes()
            if payload.startswith(b"E"):
                try:
                    worker_error = cloudpickle.loads(payload[1:])
                except Exception:
                    raise ProcessingWorkerFailed("Media processing failed")
                if isinstance(worker_error, BaseException):
                    raise worker_error
                raise ProcessingWorkerFailed("Media processing failed")
            if not payload.startswith(b"S"):
                raise ProcessingWorkerFailed("Media processing worker returned invalid output")
            result = cloudpickle.loads(payload[1:])
            duration_ms = int((time.monotonic() - started) * 1000)
            if postprocessor:
                quality_metric = postprocessor(result)
            metadata = {
                "carrier_format": carrier_format,
                "carrier_size": carrier_size,
                "payload_size": payload_size,
                "quality_metric": quality_metric or {},
            }
            self.history.add(
                user_id=user_id,
                media_type=media_type,
                operation_type=operation_type,
                algorithm="LSB",
                input_metadata=metadata,
                output_metadata={"carrier_format": carrier_format},
                processing_duration_ms=duration_ms,
                success=True,
            )
            return result
        except Exception as exc:
            duration_ms = int((time.monotonic() - started) * 1000)
            category = exc.__class__.__name__
            self.history.add(
                user_id=user_id,
                media_type=media_type,
                operation_type=operation_type,
                algorithm="LSB",
                input_metadata={
                    "carrier_format": carrier_format,
                    "carrier_size": carrier_size,
                    "payload_size": payload_size,
                },
                output_metadata={"error_category": category},
                processing_duration_ms=duration_ms,
                success=False,
            )
            raise
        finally:
            try:
                parent_connection.close()
            except (NameError, AttributeError):
                pass
            semaphore.release()
