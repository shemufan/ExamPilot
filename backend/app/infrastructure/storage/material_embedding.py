from pathlib import Path
from threading import Lock

import numpy as np
from onnxruntime import InferenceSession
from tokenizers import Tokenizer

from app.application.errors import ContractError

_CHUNK_TOKENS = 384
_OVERLAP_TOKENS = 64


class LocalMaterialEmbedding:
    def __init__(self, directory: Path) -> None:
        self.directory = directory
        self._lock = Lock()
        self._tokenizer: Tokenizer | None = None
        self._session: InferenceSession | None = None

    def _load(self) -> tuple[Tokenizer, InferenceSession]:
        with self._lock:
            if self._tokenizer is None or self._session is None:
                model = self.directory / "onnx" / "model.onnx"
                if not model.is_file():
                    model = self.directory / "model.onnx"
                tokenizer = self.directory / "tokenizer.json"
                if not model.is_file() or not tokenizer.is_file():
                    raise ContractError("EMBEDDING_FAILED", "本地 E5 模型或分词器文件未配置。")
                self._tokenizer = Tokenizer.from_file(str(tokenizer))
                self._tokenizer.no_padding()
                self._tokenizer.no_truncation()
                self._session = InferenceSession(str(model), providers=["CPUExecutionProvider"])
            return self._tokenizer, self._session

    def passages(self, page_text: str) -> list[str]:
        tokenizer, _ = self._load()
        text = " ".join(page_text.split())
        offsets = tokenizer.encode(text, add_special_tokens=False).offsets
        passages: list[str] = []
        start = 0
        while start < len(offsets):
            end = min(start + _CHUNK_TOKENS, len(offsets))
            passage = text[offsets[start][0] : offsets[end - 1][1]].strip()
            while len(tokenizer.encode(passage, add_special_tokens=False).ids) > _CHUNK_TOKENS:
                end -= 1
                passage = text[offsets[start][0] : offsets[end - 1][1]].strip()
            if passage:
                passages.append(passage)
            if end == len(offsets):
                break
            start = max(start + 1, end - _OVERLAP_TOKENS)
        return passages

    def vectors(self, passages: list[str]) -> list[list[float]]:
        tokenizer, session = self._load()
        pad_id = tokenizer.token_to_id("[PAD]")
        if pad_id is None:
            raise ContractError("EMBEDDING_FAILED", "本地 E5 分词器缺少填充标记。")
        result = []
        for start in range(0, len(passages), 16):
            batch = tokenizer.encode_batch(
                [f"passage: {text}" for text in passages[start : start + 16]]
            )
            width = max(len(item.ids) for item in batch)
            if width > 512:
                raise ContractError("EMBEDDING_FAILED", "资料片段超过本地 E5 输入长度。")
            masks = np.asarray(
                [[1] * len(item.ids) + [0] * (width - len(item.ids)) for item in batch],
                dtype=np.int64,
            )
            input_values = {
                "input_ids": np.asarray(
                    [item.ids + [pad_id] * (width - len(item.ids)) for item in batch],
                    dtype=np.int64,
                ),
                "attention_mask": masks,
                "token_type_ids": np.zeros_like(masks),
            }
            (features,) = session.run(
                ["last_hidden_state"],
                {item.name: input_values[item.name] for item in session.get_inputs()},
            )
            if features.shape != (*masks.shape, 384):
                raise ContractError("EMBEDDING_FAILED", "本地模型输出与 E5 向量契约不匹配。")
            pooled = (features * masks[..., None]).sum(axis=1) / masks.sum(axis=1, keepdims=True)
            norms = np.linalg.norm(pooled, axis=1, keepdims=True)
            if not np.isfinite(norms).all() or (norms == 0).any():
                raise ContractError("EMBEDDING_FAILED", "本地 E5 返回无效向量。")
            result.extend((pooled / norms).tolist())
        return result
