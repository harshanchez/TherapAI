"""Windows shared-camera capture for the native desktop client.

Qt Multimedia does not expose ``MediaCaptureSharingMode.SharedReadOnly``.  This
module keeps that Windows-specific code behind a small optional boundary and
delivers ordinary ``QImage`` frames to the rest of TherapAI.  Other platforms,
or Windows installations without the optional bindings, continue to use the
Qt camera declared in QML.
"""

from __future__ import annotations

import asyncio
import logging
import sys
from dataclasses import dataclass
from threading import Event, Lock, Thread, current_thread
from time import monotonic
from typing import Any, ClassVar

from PySide6.QtCore import QObject, QRectF, Signal
from PySide6.QtGui import QImage, QPainter
from PySide6.QtQuick import QQuickPaintedItem

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class CameraChoice:
    id: str
    name: str


class SharedCameraView(QQuickPaintedItem):
    """Paint shared-camera QImages directly into the Qt Quick scene."""

    _active_instance: ClassVar[SharedCameraView | None] = None

    def __init__(self, parent: QQuickPaintedItem | None = None) -> None:
        super().__init__(parent)
        self._image = QImage()
        self._lock = Lock()
        self._paint_logged = False
        self.setOpaquePainting(True)
        type(self)._active_instance = self
        logger.info("Shared camera painted view constructed")

    @classmethod
    def publish_frame(cls, image: QImage) -> bool:
        view = cls._active_instance
        if view is None:
            return False
        view.set_image(image)
        return True

    def set_image(self, image: QImage) -> None:
        with self._lock:
            self._image = image.copy()
        self.update()

    def paint(self, painter: QPainter) -> None:
        with self._lock:
            image = self._image.copy()
        if image.isNull() or self.width() <= 0 or self.height() <= 0:
            return
        target = QRectF(0.0, 0.0, self.width(), self.height())
        source = aspect_crop_source_rect(
            float(image.width()),
            float(image.height()),
            self.width(),
            self.height(),
        )
        painter.drawImage(target, image, source)
        if not self._paint_logged:
            self._paint_logged = True
            logger.info(
                "Shared camera pixels painted: frame=%dx%d, viewport=%dx%d",
                image.width(),
                image.height(),
                round(self.width()),
                round(self.height()),
            )


def aspect_crop_source_rect(
    source_width: float,
    source_height: float,
    view_width: float,
    view_height: float,
) -> QRectF:
    """Return the centered source crop needed to fill a view without distortion."""

    if min(source_width, source_height, view_width, view_height) <= 0:
        return QRectF()
    source_aspect = source_width / source_height
    view_aspect = view_width / view_height
    if source_aspect > view_aspect:
        crop_width = source_height * view_aspect
        return QRectF((source_width - crop_width) / 2, 0.0, crop_width, source_height)
    crop_height = source_width / view_aspect
    return QRectF(0.0, (source_height - crop_height) / 2, source_width, crop_height)


def choose_camera(
    devices: list[CameraChoice],
    preferred_id: str = "",
    preferred_name: str = "",
) -> CameraChoice | None:
    """Choose a persisted device without silently switching between cameras."""

    if not devices:
        return None
    if preferred_id:
        match = next((item for item in devices if item.id == preferred_id), None)
        if match is not None:
            return match
    if preferred_name:
        target = preferred_name.strip().casefold()
        match = next((item for item in devices if item.name.strip().casefold() == target), None)
        if match is not None:
            return match
    return devices[0]


def windows_shared_camera_available() -> bool:
    if sys.platform != "win32":
        return False
    try:
        import winrt.runtime  # noqa: F401
        import winrt.windows.devices.enumeration  # noqa: F401
        import winrt.windows.foundation.collections  # noqa: F401
        import winrt.windows.media.capture  # noqa: F401
        import winrt.windows.media.capture.frames  # noqa: F401
    except ImportError:
        return False
    return True


class WindowsSharedCamera(QObject):
    """Read a Windows camera in SharedReadOnly mode on a worker thread."""

    devices_discovered = Signal(list, int)
    frame_ready = Signal(QImage, int)
    started = Signal(str, str, int)
    failed = Signal(str, int)
    stopped = Signal(int)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._generation = 0
        self._stop_event: Event | None = None
        self._thread: Thread | None = None

    @property
    def available(self) -> bool:
        return windows_shared_camera_available()

    @property
    def generation(self) -> int:
        return self._generation

    def start(self, preferred_id: str = "", preferred_name: str = "") -> int:
        self.stop()
        self._generation += 1
        generation = self._generation
        if not self.available:
            self.failed.emit(
                "Windows shared-camera support is not installed; using the Qt camera.",
                generation,
            )
            return generation
        stop_event = Event()
        self._stop_event = stop_event
        self._thread = Thread(
            target=self._thread_main,
            args=(generation, stop_event, preferred_id, preferred_name),
            daemon=True,
            name="therapai-shared-camera",
        )
        self._thread.start()
        return generation

    def stop(self) -> None:
        stop_event = self._stop_event
        thread = self._thread
        self._stop_event = None
        self._thread = None
        if stop_event is not None:
            stop_event.set()
        if (
            thread is not None
            and thread.is_alive()
            and thread is not current_thread()
        ):
            thread.join(timeout=3.0)

    def close(self) -> None:
        self.stop()

    def _thread_main(
        self,
        generation: int,
        stop_event: Event,
        preferred_id: str,
        preferred_name: str,
    ) -> None:
        try:
            asyncio.run(
                self._capture(
                    generation,
                    stop_event,
                    preferred_id,
                    preferred_name,
                )
            )
        except Exception as exc:
            if not stop_event.is_set() and generation == self._generation:
                logger.warning("Shared camera worker failed: %s", exc)
                self.failed.emit(self._friendly_error(exc), generation)
        finally:
            self.stopped.emit(generation)

    async def _capture(
        self,
        generation: int,
        stop_event: Event,
        preferred_id: str,
        preferred_name: str,
    ) -> None:
        from winrt.runtime import ApartmentType, init_apartment, uninit_apartment
        from winrt.windows.devices.enumeration import DeviceClass, DeviceInformation
        from winrt.windows.media.capture import (
            MediaCapture,
            MediaCaptureInitializationSettings,
            MediaCaptureMemoryPreference,
            MediaCaptureSharingMode,
            StreamingCaptureMode,
        )
        from winrt.windows.media.capture.frames import (
            MediaFrameReaderAcquisitionMode,
            MediaFrameReaderStartStatus,
            MediaFrameSourceKind,
        )

        init_apartment(ApartmentType.MULTI_THREADED)
        capture: Any | None = None
        reader: Any | None = None
        frame_token: Any | None = None
        failed_token: Any | None = None
        failure_message: list[str] = []
        frame_lock = Lock()
        last_frame_at = [0.0]
        try:
            raw_devices = await DeviceInformation.find_all_async_device_class(
                DeviceClass.VIDEO_CAPTURE
            )
            devices = [
                CameraChoice(str(item.id), str(item.name))
                for item in raw_devices
                if bool(item.is_enabled)
            ]
            self.devices_discovered.emit(
                [{"id": item.id, "name": item.name} for item in devices],
                generation,
            )
            choice = choose_camera(devices, preferred_id, preferred_name)
            if choice is None:
                raise RuntimeError("No enabled camera was found by Windows.")
            logger.info(
                "Shared camera selected: %s (%d enabled camera%s)",
                choice.name,
                len(devices),
                "s" if len(devices) != 1 else "",
            )

            settings = MediaCaptureInitializationSettings()
            settings.video_device_id = choice.id
            settings.streaming_capture_mode = StreamingCaptureMode.VIDEO
            settings.sharing_mode = MediaCaptureSharingMode.SHARED_READ_ONLY
            settings.memory_preference = MediaCaptureMemoryPreference.CPU

            capture = MediaCapture()

            def on_capture_failed(_sender: Any, args: Any) -> None:
                failure_message.append(str(getattr(args, "message", "Camera capture failed.")))
                stop_event.set()

            failed_token = capture.add_failed(on_capture_failed)
            await capture.initialize_with_settings_async(settings)

            source = next(
                (
                    item
                    for item in capture.frame_sources.values()
                    if item.info.source_kind == MediaFrameSourceKind.COLOR
                ),
                None,
            )
            if source is None:
                raise RuntimeError("The selected camera has no colour frame source.")

            # In SharedReadOnly mode the other camera owner controls the active format.
            # Teams commonly switches USB webcams to MJPG, where forcing a BGRA8 reader
            # fails with OUTPUT_FORMAT_NOT_SUPPORTED. Consume the active native format;
            # CPU memory preference still supplies a SoftwareBitmap that we convert below.
            reader = await capture.create_frame_reader_async(source)
            if reader is None:
                raise RuntimeError("Windows did not create a shared camera frame reader.")
            reader.acquisition_mode = MediaFrameReaderAcquisitionMode.REALTIME

            def on_frame_arrived(sender: Any, _args: Any) -> None:
                if stop_event.is_set() or generation != self._generation:
                    return
                now = monotonic()
                if now - last_frame_at[0] < 1 / 30 or not frame_lock.acquire(blocking=False):
                    return
                reference: Any | None = None
                try:
                    reference = sender.try_acquire_latest_frame()
                    if reference is None:
                        return
                    video_frame = reference.video_media_frame
                    bitmap = video_frame.software_bitmap if video_frame is not None else None
                    if bitmap is not None:
                        image = _software_bitmap_to_qimage(bitmap)
                    else:
                        # When Teams owns this webcam it selects native MJPG. WinRT
                        # exposes those shared frames as compressed BufferMediaFrame
                        # payloads rather than VideoMediaFrame/SoftwareBitmap objects.
                        buffer_frame = reference.buffer_media_frame
                        encoded = buffer_frame.buffer if buffer_frame is not None else None
                        image = _encoded_buffer_to_qimage(encoded)
                    if image.isNull():
                        return
                    last_frame_at[0] = now
                    self.frame_ready.emit(image, generation)
                finally:
                    if reference is not None:
                        reference.close()
                    frame_lock.release()

            frame_token = reader.add_frame_arrived(on_frame_arrived)
            status = await reader.start_async()
            if status != MediaFrameReaderStartStatus.SUCCESS:
                raise RuntimeError(f"Windows could not start the shared camera ({status.name}).")
            logger.info("Shared camera reader started: %s", choice.name)
            self.started.emit(choice.id, choice.name, generation)

            while not stop_event.is_set() and generation == self._generation:
                await asyncio.sleep(0.15)
            if failure_message and generation == self._generation:
                raise RuntimeError(failure_message[-1])
        finally:
            if reader is not None:
                if frame_token is not None:
                    try:
                        reader.remove_frame_arrived(frame_token)
                    except OSError:
                        pass
                try:
                    await reader.stop_async()
                except OSError:
                    pass
                reader.close()
            if capture is not None:
                if failed_token is not None:
                    try:
                        capture.remove_failed(failed_token)
                    except OSError:
                        pass
                capture.close()
            uninit_apartment()

    @staticmethod
    def _friendly_error(exc: Exception) -> str:
        message = str(exc).strip() or type(exc).__name__
        lowered = message.casefold()
        if "access" in lowered and ("denied" in lowered or "permission" in lowered):
            return "Windows denied camera access. Enable desktop camera access in Privacy settings."
        if "sharing" in lowered or "exclusive" in lowered or "in use" in lowered:
            return (
                "This camera or its driver refused shared access. Select a virtual camera "
                "or close the other camera owner."
            )
        if "cannot find the file" in lowered or "system cannot find" in lowered:
            return "Windows could not enumerate a shared camera in this desktop session."
        return f"Shared camera unavailable: {message}"


def _software_bitmap_to_qimage(bitmap: Any) -> QImage:
    """Copy a WinRT SoftwareBitmap into Qt-owned BGRA image memory."""

    from winrt.windows.graphics.imaging import (
        BitmapAlphaMode,
        BitmapPixelFormat,
        SoftwareBitmap,
    )
    from winrt.windows.storage.streams import Buffer

    converted = bitmap
    owns_converted = False
    if bitmap.bitmap_pixel_format != BitmapPixelFormat.BGRA8:
        converted = SoftwareBitmap.convert_with_alpha(
            bitmap,
            BitmapPixelFormat.BGRA8,
            BitmapAlphaMode.IGNORE,
        )
        owns_converted = True
    try:
        width = int(converted.pixel_width)
        height = int(converted.pixel_height)
        if width <= 0 or height <= 0:
            return QImage()
        size = width * height * 4
        pixel_buffer = Buffer(size)
        pixel_buffer.length = size
        converted.copy_to_buffer(pixel_buffer)
        image = QImage(
            bytes(memoryview(pixel_buffer)),
            width,
            height,
            width * 4,
            # IGNORE alpha does not guarantee initialized alpha bytes. RGB32
            # makes the preview opaque while preserving the BGRA colour bytes.
            QImage.Format.Format_RGB32,
        )
        return image.copy()
    finally:
        if owns_converted:
            converted.close()


def _encoded_buffer_to_qimage(buffer: Any | None) -> QImage:
    """Decode a shared MJPG/PNG BufferMediaFrame into Qt-owned image memory."""

    if buffer is None:
        return QImage()
    image = QImage.fromData(bytes(memoryview(buffer)))
    return image.copy() if not image.isNull() else image
