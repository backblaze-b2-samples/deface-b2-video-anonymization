import os

import imageio_ffmpeg
import numpy as np
import pytest

from b2_face_anonymize import anonymize as an
from b2_face_anonymize.config import ConfigError, MediaError
from b2_face_anonymize.pipeline import INSIDE_MIN, OUTSIDE_MAX

from conftest import EXAMPLES

STILL = os.path.join(EXAMPLES, "depot-north", "badge-check-0001.jpg")
EMPTY = os.path.join(EXAMPLES, "depot-south", "empty-bay-0002.jpg")


@pytest.fixture(scope="module")
def detector():
    return an.Detector()


def test_runs_on_the_cpu_execution_provider(detector):
    assert detector.provider == "CPUExecutionProvider"


def test_blurs_every_face_in_the_example_still(detector, tmp_path):
    out = str(tmp_path / "out.jpg")
    res = detector.image(STILL, out)
    assert res.detections == 3
    raw, anon = an.read_frames(STILL, {0})[0], an.read_frames(out, {0})[0]
    assert raw.shape == anon.shape
    inside, outside = an.region_change(raw, anon, res.regions[0])
    assert inside >= INSIDE_MIN and outside <= OUTSIDE_MAX


def test_an_image_without_faces_is_left_alone(detector, tmp_path):
    out = str(tmp_path / "out.jpg")
    res = detector.image(EMPTY, out)
    assert res.detections == 0 and res.sample_regions() == []
    _, outside = an.region_change(an.read_frames(EMPTY, {0})[0], an.read_frames(out, {0})[0], [])
    assert outside <= OUTSIDE_MAX


def test_an_unblurred_output_fails_the_region_check(detector, tmp_path):
    """Negative test: if faces were not blurred, the inside-region check must catch it."""
    res = detector.image(STILL, str(tmp_path / "out.jpg"))
    raw = an.read_frames(STILL, {0})[0]
    inside, _ = an.region_change(raw, raw.copy(), res.regions[0])
    assert inside < INSIDE_MIN


def _clip(path, w=640, h=360, fps=24, frames=12):
    """A short clip from the example still, at a size that is not a multiple of 16."""
    still = an.read_frames(STILL, {0})[0]
    ys = np.linspace(0, still.shape[0] - 1, h).astype(int)
    xs = np.linspace(0, still.shape[1] - 1, w).astype(int)
    small = np.ascontiguousarray(still[ys][:, xs])
    wr = imageio_ffmpeg.write_frames(path, (w, h), fps=fps, codec="libx264", macro_block_size=1,
                                     pix_fmt_out="yuv420p", output_params=["-crf", "18"])
    wr.send(None)
    for _ in range(frames):
        wr.send(small)
    wr.close()


def test_video_keeps_resolution_frame_rate_and_frame_count(detector, tmp_path):
    src, dst = str(tmp_path / "in.mp4"), str(tmp_path / "out.mp4")
    _clip(src)
    res = detector.video(src, dst)
    assert an.probe_video(dst) == an.probe_video(src) == (640, 360, 24.0, 12)
    assert res.frames == 12 and res.frames_with_faces == 12 and res.max_faces_per_frame == 3
    s = res.sample_regions()
    assert 0 < len(s) <= an.SAMPLE_FRAMES
    fa, fb = an.read_frames(src, {s[0]["frame"]}), an.read_frames(dst, {s[0]["frame"]})
    inside, outside = an.region_change(fa[s[0]["frame"]], fb[s[0]["frame"]], s[0]["boxes"])
    assert inside >= INSIDE_MIN and outside <= OUTSIDE_MAX


def test_unreadable_media_is_a_media_error(detector, tmp_path):
    bad = tmp_path / "broken.mp4"
    bad.write_bytes(b"not a video")
    with pytest.raises(MediaError):
        detector.video(str(bad), str(tmp_path / "out.mp4"))
    bad_img = tmp_path / "broken.jpg"
    bad_img.write_bytes(b"not an image")
    with pytest.raises(MediaError):
        detector.image(str(bad_img), str(tmp_path / "out.jpg"))


@pytest.mark.parametrize("kw", [{"threshold": 0}, {"threshold": 1.5}, {"mask_scale": 0.5}])
def test_invalid_detector_settings_are_rejected(kw):
    with pytest.raises(ConfigError):
        an.Detector(**kw)
