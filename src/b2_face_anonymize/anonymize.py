"""Face detection and blurring with deface's CenterFace model on the onnxruntime CPU provider.

Videos keep their resolution, frame rate and frame count; audio is not carried over.
Images keep their size and format; metadata (EXIF, GPS) is dropped.
"""
from __future__ import annotations

import contextlib
import io
import math
import os
from dataclasses import dataclass, field

import imageio.v2 as iio
import imageio_ffmpeg
import numpy as np

from .config import ConfigError, MediaError
from .progress import Progress

VIDEO_EXT = {".mp4": "video/mp4", ".mov": "video/quicktime", ".mkv": "video/x-matroska",
             ".avi": "video/x-msvideo"}
IMAGE_EXT = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png"}
DETECTOR = "CenterFace"
PROVIDER = "CPUExecutionProvider"
SAMPLE_FRAMES = 5  # frames per file whose blurred regions go into the report for checking


def media_kind(name: str) -> str | None:
    ext = os.path.splitext(name)[1].lower()
    return "video" if ext in VIDEO_EXT else "image" if ext in IMAGE_EXT else None


def content_type(name: str) -> str:
    ext = os.path.splitext(name)[1].lower()
    return VIDEO_EXT.get(ext) or IMAGE_EXT.get(ext) or "application/octet-stream"


def deface_version() -> str:
    import deface

    return deface.__version__


@dataclass
class Result:
    media: str
    width: int
    height: int
    frames: int
    fps: float | None
    detections: int = 0
    frames_with_faces: int = 0
    max_faces_per_frame: int = 0
    regions: dict[int, list[list[int]]] = field(default_factory=dict)  # frame -> blurred boxes

    def sample_regions(self) -> list[dict]:
        idx = sorted(self.regions)
        if len(idx) > SAMPLE_FRAMES:
            idx = [idx[round(i * (len(idx) - 1) / (SAMPLE_FRAMES - 1))] for i in range(SAMPLE_FRAMES)]
        return [{"frame": i, "boxes": self.regions[i]} for i in idx]


def check_settings(threshold: float, mask_scale: float) -> None:
    for flag, v in (("--threshold", threshold), ("--mask-scale", mask_scale)):
        if not math.isfinite(v):
            raise ConfigError(f"{flag} must be a finite number")
    if not 0.0 < threshold < 1.0:
        raise ConfigError("--threshold must be between 0 and 1 (exclusive)")
    if mask_scale < 1.0:
        raise ConfigError("--mask-scale must be 1.0 or more")


class Detector:
    """deface's CenterFace, pinned to the CPU execution provider."""

    def __init__(self, threshold: float = 0.2, mask_scale: float = 1.3):
        check_settings(threshold, mask_scale)
        from deface.centerface import CenterFace

        # CenterFace prints "Running on <provider>." to stdout; keep stdout for results.
        with contextlib.redirect_stdout(io.StringIO()):
            self.net = CenterFace(backend="onnxrt", override_execution_provider=PROVIDER)
        self.provider = self.net.sess.get_providers()[0]
        if self.provider != PROVIDER:
            raise MediaError(f"onnxruntime chose {self.provider}, expected {PROVIDER}")
        self.threshold, self.mask_scale = threshold, mask_scale

    def blur(self, frame: np.ndarray) -> tuple[np.ndarray, list[list[int]]]:
        """Blur every detected face in place (deface's ellipse blur); return the blurred boxes."""
        from deface.deface import anonymize_frame, scale_bb

        dets, _ = self.net(frame, threshold=self.threshold)
        boxes = []
        h, w = frame.shape[:2]
        for det in dets:
            x1, y1, x2, y2 = scale_bb(*det[:4].astype(int), self.mask_scale)
            boxes.append([int(max(0, x1)), int(max(0, y1)), int(min(w - 1, x2)), int(min(h - 1, y2))])
        anonymize_frame(dets, frame, mask_scale=self.mask_scale, replacewith="blur", ellipse=True,
                        draw_scores=False, replaceimg=None, mosaicsize=20)
        return frame, boxes

    def image(self, src: str, dst: str) -> Result:
        try:
            frame = iio.imread(src)
        except Exception as e:
            raise MediaError(f"cannot read image {os.path.basename(dst)}: {type(e).__name__}") from None
        if frame.ndim == 2:
            frame = np.stack([frame] * 3, axis=-1)
        frame = np.ascontiguousarray(frame[:, :, :3])
        h, w = frame.shape[:2]
        frame, boxes = self.blur(frame)
        res = Result("image", w, h, 1, None)
        self._count(res, 0, boxes)
        ext = os.path.splitext(dst)[1].lower()
        try:
            if ext in (".jpg", ".jpeg"):
                iio.imwrite(dst, frame, quality=95)
            else:
                iio.imwrite(dst, frame)
        except Exception as e:
            raise MediaError(f"cannot write image {os.path.basename(dst)}: {type(e).__name__}") from None
        return res

    def video(self, src: str, dst: str, crf: int = 18, label: str = "deface") -> Result:
        name = os.path.basename(dst)  # the source is a temporary copy; the output keeps the real name
        try:
            reader = imageio_ffmpeg.read_frames(src)
            meta = next(reader)
        except Exception as e:
            raise MediaError(f"cannot read video {name}: {type(e).__name__}") from None
        w, h = meta["size"]
        fps = float(meta["fps"])
        if w % 2 or h % 2:
            raise MediaError(f"{name}: {w}x{h} has an odd dimension; H.264 yuv420p output needs even sizes")
        expected = int(round(float(meta.get("duration") or 0) * fps)) or None
        res = Result("video", w, h, 0, fps)
        writer = imageio_ffmpeg.write_frames(
            dst, (w, h), fps=fps, codec="libx264", pix_fmt_out="yuv420p", macro_block_size=1,
            output_params=["-crf", str(crf), "-preset", "medium"])
        writer.send(None)
        prog = Progress(f"{label} {name}", expected, "frames")
        try:
            for raw in reader:
                frame = np.frombuffer(raw, dtype=np.uint8).reshape(h, w, 3).copy()
                frame, boxes = self.blur(frame)
                self._count(res, res.frames, boxes)
                writer.send(frame)
                res.frames += 1
                prog.advance()
        except MediaError:
            raise
        except Exception as e:
            raise MediaError(f"{name}: failed while processing frame {res.frames}: {type(e).__name__}") from None
        finally:
            writer.close()
            reader.close()
        prog.finish()
        if res.frames == 0:
            raise MediaError(f"{name}: no frames decoded")
        return res

    @staticmethod
    def _count(res: Result, index: int, boxes: list[list[int]]) -> None:
        res.detections += len(boxes)
        res.max_faces_per_frame = max(res.max_faces_per_frame, len(boxes))
        if boxes:
            res.frames_with_faces += 1
            res.regions[index] = boxes


def probe_video(path: str) -> tuple[int, int, float, int]:
    """(width, height, fps, frames) by decoding the whole file."""
    reader = imageio_ffmpeg.read_frames(path)
    meta = next(reader)
    n = sum(1 for _ in reader)
    reader.close()
    w, h = meta["size"]
    return w, h, float(meta["fps"]), n


def read_frames(path: str, wanted: set[int]) -> dict[int, np.ndarray]:
    """Decode a video or image and return the wanted frame indexes as RGB arrays."""
    if media_kind(path) == "image":
        frame = iio.imread(path)
        if frame.ndim == 2:
            frame = np.stack([frame] * 3, axis=-1)
        return {0: np.ascontiguousarray(frame[:, :, :3])} if 0 in wanted else {}
    reader = imageio_ffmpeg.read_frames(path)
    meta = next(reader)
    w, h = meta["size"]
    out = {}
    for i, raw in enumerate(reader):
        if i in wanted:
            out[i] = np.frombuffer(raw, dtype=np.uint8).reshape(h, w, 3).copy()
        if len(out) == len(wanted):
            break
    reader.close()
    return out


def region_change(raw: np.ndarray, anon: np.ndarray, boxes: list[list[int]], margin: int = 12) -> tuple[float, float]:
    """Mean absolute pixel change inside the blurred ellipses and outside every (padded) box."""
    diff = np.abs(raw.astype(np.int16) - anon.astype(np.int16)).mean(axis=2)
    h, w = diff.shape
    yy, xx = np.mgrid[0:h, 0:w]
    inside = np.zeros((h, w), bool)
    padded = np.zeros((h, w), bool)
    for x1, y1, x2, y2 in boxes:
        cx, cy = (x1 + x2) / 2, (y1 + y2) / 2
        rx, ry = max(1.0, (x2 - x1) / 2 * 0.8), max(1.0, (y2 - y1) / 2 * 0.8)
        inside |= ((xx - cx) / rx) ** 2 + ((yy - cy) / ry) ** 2 <= 1.0
        padded[max(0, y1 - margin):min(h, y2 + margin + 1), max(0, x1 - margin):min(w, x2 + margin + 1)] = True
    inside_mean = float(diff[inside].mean()) if inside.any() else 0.0
    outside_mean = float(diff[~padded].mean()) if (~padded).any() else 0.0
    return inside_mean, outside_mean
