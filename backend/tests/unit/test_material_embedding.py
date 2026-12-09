from types import SimpleNamespace

import numpy as np
import pytest
from tokenizers import Tokenizer
from tokenizers.models import WordLevel
from tokenizers.pre_tokenizers import Whitespace

from app.infrastructure.storage import material_embedding


class RecordingSession:
    def get_inputs(self):
        return [
            SimpleNamespace(name=name) for name in ("input_ids", "attention_mask", "token_type_ids")
        ]

    def run(self, output_names, input_values):
        assert output_names == ["last_hidden_state"]
        self.inputs = input_values
        return [np.ones((*input_values["input_ids"].shape, 384), dtype=np.float32)]


@pytest.mark.parametrize(("padding_token", "padding_id"), [("<pad>", 1), ("[PAD]", 0)])
def test_embedding_uses_the_tokenizers_padding_id(tmp_path, monkeypatch, padding_token, padding_id):
    tokenizer = Tokenizer(
        WordLevel(
            {
                padding_token: padding_id,
                "unused": 1 - padding_id,
                "[UNK]": 2,
                "passage": 3,
                ":": 4,
                "a": 5,
                "b": 6,
            },
            unk_token="[UNK]",
        )
    )
    tokenizer.pre_tokenizer = Whitespace()
    tokenizer.save(str(tmp_path / "tokenizer.json"))
    (tmp_path / "model.onnx").touch()
    session = RecordingSession()
    monkeypatch.setattr(material_embedding, "InferenceSession", lambda *_args, **_kwargs: session)

    result = material_embedding.LocalMaterialEmbedding(tmp_path).vectors(["a", "a b"])

    assert session.inputs["input_ids"].tolist() == [[3, 4, 5, padding_id], [3, 4, 5, 6]]
    assert session.inputs["attention_mask"].tolist() == [[1, 1, 1, 0], [1, 1, 1, 1]]
    assert np.asarray(result).shape == (2, 384)
    assert np.linalg.norm(result, axis=1) == pytest.approx([1.0, 1.0])
