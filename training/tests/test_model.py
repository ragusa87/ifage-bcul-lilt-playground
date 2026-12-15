import json

import pytest
import torch
from transformers import LiltForTokenClassification
from transformers.modeling_outputs import TokenClassifierOutput

import core
from tests.fixtures import tiny_config, tiny_model


@pytest.mark.parametrize(("kind", "linears"), [("linear", 1), ("mlp", 2)])
def test_head_shape(kind, linears):
    head = core.Head(12, 7, kind, hidden=5, activation="relu")
    assert head(torch.zeros(2, 3, 12)).shape == (2, 3, 7)
    assert sum(isinstance(m, torch.nn.Linear) for m in head.modules()) == linears


def test_head_init():
    head = core.Head(64, 7, "mlp", hidden=32)
    core.init_head(head, "zeros")
    first, last = head.layers[1], head.layers[4]
    assert torch.all(last.weight == 0) and first.weight.abs().sum() > 0 and torch.all(first.bias == 0)
    core.init_head(head, "xavier")
    assert first.weight.abs().max() <= (6 / (64 + 32)) ** 0.5
    core.init_head(head, "normal", std=0.02)
    assert abs(first.weight.std().item() - 0.02) < 0.005


def batch():
    return {"input_ids": torch.tensor([[0, 5, 6, 2]]), "bbox": torch.zeros(1, 4, 4, dtype=torch.long),
            "attention_mask": torch.ones(1, 4, dtype=torch.long), "labels": torch.tensor([[-100, 1, 2, -100]])}


@pytest.mark.parametrize("head", ["linear", "mlp"])
def test_tagger_from_an_old_run_gets_a_fresh_head(tmp_path, head):
    cfg = tiny_config(tiny_model(tmp_path / "tiny"), head=head, head_init="zeros", head_hidden=8)
    model = core.build_tagger(cfg.init, cfg)
    out = model(**batch())
    assert isinstance(out, TokenClassifierOutput) and out.logits.shape == (1, 4, 7)
    assert torch.all(out.logits == 0) and out.loss.item() == pytest.approx(torch.log(torch.tensor(7.0)).item())
    old = LiltForTokenClassification.from_pretrained(cfg.init)
    assert torch.equal(model.lilt.embeddings.word_embeddings.weight, old.lilt.embeddings.word_embeddings.weight)


def test_load_model_picks_the_class_from_run_json(tmp_path):
    old = tmp_path / "old"
    tiny_model(old / "model")
    (old / "run.json").write_text(json.dumps({"private": False}))
    assert isinstance(core.load_model(old), LiltForTokenClassification)
    new = tmp_path / "new"
    cfg = tiny_config(old / "model", head="mlp", head_hidden=8, hidden_dropout=0.2)
    core.build_tagger(cfg.init, cfg).save_pretrained(new / "model")
    (new / "run.json").write_text(json.dumps({"head": cfg.head_config()}))
    loaded = core.load_model(new)
    assert isinstance(loaded, core.LiltTagger) and loaded.head.layers[1].out_features == 8
    assert loaded.config.hidden_dropout_prob == 0.2


def test_set_backbone_trainable_flips_only_backbone(tmp_path):
    cfg = tiny_config(tiny_model(tmp_path / "tiny"))
    model = core.build_tagger(cfg.init, cfg)
    core.set_backbone_trainable(model, False)
    assert not any(p.requires_grad for p in model.lilt.parameters())
    assert all(p.requires_grad for p in model.head.parameters())
    core.set_backbone_trainable(model, True)
    assert all(p.requires_grad for p in model.parameters())
