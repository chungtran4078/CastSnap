import os
from collections.abc import Iterator

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_MEDIA_BACKEND", "ffmpeg")

from castsnap.i18n import use_language


@pytest.fixture(autouse=True)
def vietnamese() -> Iterator[None]:
    """Give the checks of messages one fixed language."""
    use_language("vi")
    yield
    use_language("vi")
