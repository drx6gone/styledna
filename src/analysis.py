"""CPU inference. Cache weights, never the visitor's image or text."""

import json
import os
from dataclasses import dataclass, field
from functools import lru_cache
from io import BytesIO
from pathlib import Path

import numpy as np
from huggingface_hub.errors import LocalEntryNotFoundError
from PIL import Image, ImageFilter, ImageOps, UnidentifiedImageError
from sklearn.cluster import KMeans
from threadpoolctl import threadpool_limits

os.environ.setdefault("HF_HUB_DISABLE_XET", "1")
os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")

VISION = ("mattmdjaga/segformer_b0_clothes", "7142c7f9d2be9ee39a47bd2091ad9d5fbe61bb1b")
TEXT = ("cointegrated/rubert-tiny2", "e8ed3b0c8bbf4fb6984c3de043bf7d2f4e5969ae")
LABELS = {
    4: "Верх",
    5: "Юбка",
    6: "Брюки",
    7: "Платье",
    8: "Ремень",
    9: "Обувь",
    16: "Сумка",
    17: "Шарф",
    1: "Головной убор",
}
COLORS = {
    "молочный": "#eee6d4",
    "белый": "#fafafa",
    "бежевый": "#ccb397",
    "карамельный": "#af7546",
    "шоколадный": "#684237",
    "чёрный": "#252426",
    "графитовый": "#484950",
    "серый": "#929298",
    "синий": "#283c59",
    "голубой": "#9abbd1",
    "оливковый": "#70734e",
    "зелёный": "#306458",
    "бордовый": "#812e3c",
    "красный": "#ca4737",
    "розовый": "#e6a5a8",
    "сиреневый": "#b3a1c9",
    "терракотовый": "#b45f3d",
}


@dataclass(frozen=True)
class Piece:
    name: str
    color: str
    shade: str
    height: float = 0
    cutout: bytes = field(default=b"", repr=False, compare=False)


def cutout(image, region):
    """Keep only garment pixels from the model mask, in session memory."""
    mask = Image.fromarray(region.astype("uint8") * 255)
    box = mask.getbbox()
    tile = Image.new("RGB", image.size, "#f4f2ee")
    tile.paste(image, mask=mask)
    tile = tile.crop(box)
    tile.thumbnail((360, 450))
    data = BytesIO()
    tile.save(data, format="JPEG", quality=88)
    return data.getvalue()


def read_image(raw: bytes) -> Image.Image:
    try:
        if len(raw) > 10 * 1024**2:
            raise ValueError("Размер файла превышает 10 МБ.")
        with Image.open(BytesIO(raw), formats=["JPEG", "PNG", "WEBP"]) as img:
            if img.width * img.height > 24_000_000 or min(img.size) < 64:
                raise ValueError("Нужно фото от 64 пикселей по короткой стороне и до 24 Мп.")
            img = ImageOps.exif_transpose(img)
            img.thumbnail((1200, 1600))
            return img.convert("RGB")
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError, SyntaxError) as exc:
        raise ValueError("Не удалось прочитать фото. Выберите JPG, PNG или WebP.") from exc


def dominant(pixels):
    rgb = pixels[:: max(1, len(pixels) // 2000)].astype(float)
    k = min(3, len(np.unique(rgb, axis=0)))
    with threadpool_limits(limits=1):
        fit = KMeans(n_clusters=k, n_init=3, random_state=42).fit(rgb)
    center = fit.cluster_centers_[np.bincount(fit.labels_).argmax()].round().astype(int)
    name = min(
        COLORS, key=lambda x: np.linalg.norm(np.array(list(bytes.fromhex(COLORS[x][1:]))) - center)
    )
    return name, "#" + bytes(center.astype("uint8")).hex()


def describe(image, mask):
    mask = mask.copy()
    mask[mask == 10] = 9
    rgb = np.asarray(image)
    pieces = []
    overlay = rgb.copy()
    for i, (label, name) in enumerate(LABELS.items()):
        region = mask == label
        if region.mean() < 0.002:
            continue
        y = np.where(region)[0]
        color, shade = dominant(rgb[region])
        pieces.append(
            Piece(name, color, shade, float(np.ptp(y) / mask.shape[0]), cutout(image, region))
        )
        border = region & (
            np.asarray(Image.fromarray(region.astype("uint8")).filter(ImageFilter.MinFilter(5)))
            == 0
        )
        overlay[border] = (255, 245, 197) if i % 2 else (242, 116, 82)
    if not any(p.name in ("Верх", "Платье", "Юбка", "Брюки") for p in pieces):
        raise ValueError(
            "Не вижу одежду достаточно чётко. Попробуйте другое фото при дневном свете."
        )
    return pieces, Image.fromarray(overlay)


@lru_cache(maxsize=2)
def load_model(pair):
    import torch
    from huggingface_hub import snapshot_download
    from transformers import (
        AutoModel,
        AutoModelForSemanticSegmentation,
        AutoTokenizer,
        SegformerImageProcessor,
    )

    torch.set_num_threads(min(4, torch.get_num_threads()))
    name, rev = pair
    files = (
        ["model.safetensors", "config.json", "preprocessor_config.json"]
        if pair == VISION
        else [
            "model.safetensors",
            "config.json",
            "tokenizer.json",
            "tokenizer_config.json",
            "special_tokens_map.json",
            "vocab.txt",
        ]
    )
    try:
        path = snapshot_download(name, revision=rev, allow_patterns=files, local_files_only=True)
    except LocalEntryNotFoundError:
        path = None
    if not path or not all((Path(path) / file).exists() for file in files):
        path = snapshot_download(name, revision=rev, allow_patterns=files)
    if pair == VISION:
        # This checkpoint predates the rename of reduce_labels in Transformers.
        config = json.loads((Path(path) / "preprocessor_config.json").read_text(encoding="utf-8"))
        config["do_reduce_labels"] = config.pop("reduce_labels")
        config.pop("feature_extractor_type", None)
        processor = SegformerImageProcessor.from_dict(config)
        model = AutoModelForSemanticSegmentation.from_pretrained(path)
    else:
        processor = AutoTokenizer.from_pretrained(path)
        model = AutoModel.from_pretrained(path)
    return processor, model.eval()


def segment(image):
    import torch

    processor, model = load_model(VISION)
    with torch.inference_mode():
        logits = model(**processor(images=image, return_tensors="pt")).logits
        mask = torch.nn.functional.interpolate(
            logits, size=(image.height, image.width), mode="bilinear", align_corners=False
        )
        return describe(image, mask.argmax(1)[0].numpy())


def embed(texts):
    import torch

    tokenizer, model = load_model(TEXT)
    result = []
    with torch.inference_mode():
        for i in range(0, len(texts), 16):
            tokens = tokenizer(
                texts[i : i + 16],
                padding=True,
                truncation=True,
                max_length=256,
                return_tensors="pt",
            )
            vectors = model(**tokens).last_hidden_state[:, 0]
            result.append(torch.nn.functional.normalize(vectors).numpy())
    return np.concatenate(result)
