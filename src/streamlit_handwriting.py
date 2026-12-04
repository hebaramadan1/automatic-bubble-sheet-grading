"""Load public OCR weights on demand; uploaded images stay in the app."""
from functools import lru_cache
import logging
import os
from pathlib import Path
from tempfile import gettempdir

from .handwriting import handwriting_fields, line_image, read_handwriting
from .hosted_handwriting import arabic_weights
from .printed_id import read_printed_id

logger = logging.getLogger(__name__)


@lru_cache(maxsize=1)
def english_weights():
    from huggingface_hub import snapshot_download

    folder = Path(gettempdir()) / "gradeflow-trocr-small"
    snapshot_download(
        "microsoft/trocr-small-handwritten",
        revision="b4648cfa171985a6745f37ddd637e98c0da958ac",
        local_dir=folder,
        allow_patterns=["*.json", "pytorch_model.bin", "sentencepiece.bpe.model"],
        token=False,
    )
    snapshot_download(
        "Xenova/trocr-small-handwritten",
        revision="02bea33ca09a70e2e2d91140a7e6e1a729606a5b",
        local_dir=folder,
        allow_patterns=["tokenizer.json"],
        token=False,
    )
    return folder


def read_student_fields(corrected, *, cloud_models):
    layout = handwriting_fields(corrected)
    if layout is None:
        return None
    fields, arabic = layout
    printed = read_printed_id(corrected) or ""
    arabic_model = None
    if cloud_models:
        name_has_ink = line_image(fields[0]) is not None
        id_has_ink = not printed and line_image(fields[1]) is not None
        needs_english_model = (not arabic and name_has_ink) or id_has_ink
        if arabic and name_has_ink and not os.environ.get("GRADEFLOW_ARABIC_HANDWRITING_MODEL"):
            try:
                arabic_model = arabic_weights()
            except (OSError, RuntimeError) as error:
                logger.warning("Arabic weights unavailable (%s)", type(error).__name__)
        if needs_english_model and not os.environ.get("GRADEFLOW_HANDWRITING_MODEL"):
            try:
                os.environ["GRADEFLOW_HANDWRITING_MODEL"] = str(english_weights())
            except (ImportError, OSError, RuntimeError, ValueError) as error:
                logger.warning("English weights unavailable (%s)", type(error).__name__)
    try:
        return read_handwriting(corrected, arabic_model_path=arabic_model, printed_student_id=printed)
    except (ImportError, OSError, RuntimeError, ValueError):
        return "", printed, "Name recognition is unavailable. Check and enter the identity from the paper."
