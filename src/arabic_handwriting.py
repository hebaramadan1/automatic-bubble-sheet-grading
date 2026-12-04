"""Inference for the MIT-licensed sdkv2/muharaf-arabic-ocr CTC backbone."""

from functools import lru_cache
from itertools import groupby
import math

import numpy as np
from PIL import Image
import torch
from torch import nn


class ArabicLineReader(nn.Module):
    def __init__(self, classes):
        super().__init__()
        blocks = []
        for index, (incoming, outgoing) in enumerate(((1, 64), (64, 128), (128, 256), (256, 256))):
            blocks.extend((nn.Conv2d(incoming, outgoing, 3, padding=1),
                           nn.BatchNorm2d(outgoing), nn.GELU()))
            if index < 2:
                blocks.append(nn.MaxPool2d(2))
        self.frontend = nn.Sequential(*blocks)
        self.height_attention = nn.Module()
        self.height_attention.score = nn.Sequential(nn.Conv2d(256, 64, 1), nn.GELU(), nn.Conv2d(64, 1, 1))
        self.projection = nn.Linear(256, 256)
        layer = nn.TransformerEncoderLayer(256, 8, 1024, activation="gelu",
                                           batch_first=True, norm_first=True)
        self.encoder = nn.TransformerEncoder(layer, num_layers=4, enable_nested_tensor=False)
        self.norm = nn.LayerNorm(256)
        self.classifier = nn.Linear(256, classes)

    def forward(self, image):
        features = self.frontend(image)
        weights = self.height_attention.score(features).softmax(dim=2)
        sequence = self.projection((features * weights).sum(dim=2).transpose(1, 2))
        frequencies = torch.exp(torch.arange(0, 256, 2) * (-math.log(10000.0) / 256))
        angles = torch.arange(sequence.size(1))[:, None] * frequencies
        position = torch.stack((angles.sin(), angles.cos()), dim=-1).flatten(1)
        return self.classifier(self.norm(self.encoder(sequence + position)))


@lru_cache(maxsize=1)
def load_reader(path):
    checkpoint = torch.load(path, map_location="cpu", weights_only=True)
    alphabet = checkpoint["charset"]
    model = ArabicLineReader(len(alphabet) + 1)
    model.load_state_dict(checkpoint["model_state"])
    return model.eval(), alphabet


def read_arabic_line(image, path):
    if torch.get_num_threads() > 4:
        torch.set_num_threads(4)
    model, alphabet = load_reader(path)
    width = max(4, round(image.width * 96 / image.height))
    gray = image.convert("L").resize((width, 96), Image.Resampling.BILINEAR)
    pixels = torch.tensor(np.array(gray), dtype=torch.float32)[None, None] / 255
    with torch.inference_mode():
        tokens = model(pixels).argmax(dim=-1)[0].tolist()
    return "".join(alphabet[token - 1] for token, _ in groupby(tokens) if token)

