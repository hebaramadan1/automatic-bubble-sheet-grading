"""Fetch the pinned public Arabic model for the hosted synthetic preview."""

from hashlib import sha256
from pathlib import Path
from tempfile import NamedTemporaryFile, gettempdir
from threading import Lock
from urllib.request import urlopen

WEIGHTS_URL = (
    "https://huggingface.co/sdkv2/muharaf-arabic-ocr/resolve/"
    "e75d511257d6a0c0ffdede92308e8e022c79e1c5/models/ctc_backbone/model.pt"
)
WEIGHTS_SHA256 = "bba3b6f5301822fcf6c3c0fcb592f34f0bbb4cccaf86c152aef697ca11e03153"
WEIGHTS_SIZE = 17_016_105
lock = Lock()


def arabic_weights():
    target = Path(gettempdir()) / ("gradeflow-arabic-" + WEIGHTS_SHA256[:16] + ".pt")
    with lock:
        if target.exists() and target.stat().st_size == WEIGHTS_SIZE:
            return target
        with NamedTemporaryFile(dir=target.parent, delete=False) as download:
            path = Path(download.name)
            try:
                with urlopen(WEIGHTS_URL, timeout=25) as response:
                    data = response.read(WEIGHTS_SIZE + 1)
                if len(data) != WEIGHTS_SIZE or sha256(data).hexdigest() != WEIGHTS_SHA256:
                    raise OSError("The Arabic handwriting model could not be verified.")
                download.write(data)
                download.close()
                path.replace(target)
                return target
            finally:
                download.close()
                path.unlink(missing_ok=True)

