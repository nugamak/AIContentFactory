import hashlib
import json
import platform

from mediapipe.tasks.python.vision.core import image as image_module
from mediapipe.tasks.python.vision.core.image_processing_options import ImageProcessingOptions
from mediapipe.tasks.python.components.containers.rect import RectF
import mediapipe
import numpy as np


def probe(channels, image_format):
    backing = np.arange(6 * 10 * channels, dtype=np.uint8).reshape((6, 10, channels))
    reversed_columns = backing[:, ::-2, :]
    assert not reversed_columns.flags.c_contiguous
    expected = reversed_columns.copy()
    frame = image_module.Image(image_format=image_format, data=reversed_columns)
    backing.fill(0)
    view = frame.numpy_view()
    assert np.array_equal(view, expected) and not view.flags.writeable
    assert (frame.width, frame.height) == (5, 6)
    return {
        "channels": channels,
        "shape": list(view.shape),
        "bytes_match": view.nbytes,
        "read_only": not view.flags.writeable,
        "sha256": hashlib.sha256(view.tobytes()).hexdigest(),
    }


roi = RectF(left=0.125, top=0.25, right=0.875, bottom=0.75)
serialized = ImageProcessingOptions(region_of_interest=roi, rotation_degrees=90).to_ctypes()
assert serialized.has_region_of_interest and serialized.rotation_degrees == 90
rect = serialized.region_of_interest
bounds = [rect.left, rect.top, rect.right, rect.bottom]
assert bounds == [0.125, 0.25, 0.875, 0.75]
assert not ImageProcessingOptions().to_ctypes().has_region_of_interest
print(json.dumps({
    "platform": platform.system(),
    "media_pipe": mediapipe.__version__,
    "numpy": np.__version__,
    "frames": [probe(3, image_module.ImageFormat.SRGB), probe(4, image_module.ImageFormat.SRGBA)],
    "roi_ctypes": {"bounds": bounds, "clockwise_degrees": serialized.rotation_degrees},
}, indent=2))
