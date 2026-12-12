import numpy as np
import pytest
import torch

from kukkiri import geometry, ltx

cuda = pytest.mark.skipif(not torch.cuda.is_available(), reason="needs a GPU")


def _file(tmp_path):
    from safetensors.torch import save_file

    g = torch.Generator().manual_seed(0)
    ts = {"a.weight": torch.randn(64, 33, generator=g).to(torch.bfloat16),
          "b.bias": torch.randn(7, generator=g),
          "c.q": torch.randint(-128, 127, (300, 17), generator=g, dtype=torch.int8),
          "d.big": torch.randn(1000, 50, generator=g).to(torch.bfloat16)}
    p = tmp_path / "m.safetensors"
    save_file(ts, str(p))
    return p, ts


@cuda
@pytest.mark.parametrize("budget", [1 << 62, 0])
def test_every_tensor_loads_exactly(tmp_path, monkeypatch, budget):
    monkeypatch.setattr(ltx, "_pin_budget", lambda: budget)
    p, ts = _file(tmp_path)
    got = ltx._read_to_device(p, torch.device("cuda"))
    assert set(got) == set(ts)
    for k, v in ts.items():
        assert got[k].device.type == "cuda" and got[k].dtype == v.dtype and torch.equal(got[k].cpu(), v)


@cuda
def test_a_truncated_file_fails_instead_of_hanging(tmp_path, monkeypatch):
    monkeypatch.setattr(ltx, "_pin_budget", lambda: 1 << 62)
    p, _ = _file(tmp_path)
    data = p.read_bytes()
    p.write_bytes(data[: len(data) - 5000])
    with pytest.raises(ValueError, match="incomplete"):
        ltx._read_to_device(p, torch.device("cuda"))


@cuda
def test_a_truncated_file_fails_without_pinning_too(tmp_path, monkeypatch):
    monkeypatch.setattr(ltx, "_pin_budget", lambda: 0)
    p, _ = _file(tmp_path)
    data = p.read_bytes()
    p.write_bytes(data[: len(data) - 5000])
    with pytest.raises((ValueError, RuntimeError)):
        ltx._read_to_device(p, torch.device("cuda"))


@cuda
def test_no_buffer_stays_page_locked(tmp_path, monkeypatch):
    monkeypatch.setattr(ltx, "_pin_budget", lambda: 1 << 62)
    p, _ = _file(tmp_path)
    ltx._read_to_device(p, torch.device("cuda"))
    stats = torch.cuda.host_memory_stats() if hasattr(torch.cuda, "host_memory_stats") else {}
    assert stats.get("allocated_bytes.current", 0) == 0


def test_a_thin_mask_keeps_its_blend():
    h, w = 1080, 1920
    mask = np.zeros((h, w), np.float32)
    mask[500:540, 900] = 1
    rect = (860, 460, 940, 580)
    a = geometry.blend_mask(mask, rect, (h, w))
    assert a.shape == (120, 80, 1) and a.max() > 0.9


@cuda
def test_no_staging_buffers_when_part_of_the_model_stays_in_ram(tmp_path, monkeypatch):
    monkeypatch.setattr(ltx, "_pin_budget", lambda: 1 << 62)
    p, ts = _file(tmp_path)
    staged = []
    real = torch.empty

    def empty(*a, **k):
        if k.get("pin_memory") and k.get("dtype") == torch.uint8:
            staged.append(a)
        return real(*a, **k)

    monkeypatch.setattr(ltx.torch, "empty", empty)
    got = ltx._read_to_device(p, torch.device("cuda"), on_host=lambda n: n == "d.big")
    assert staged == []
    assert got["d.big"].device.type == "cpu" and torch.equal(got["d.big"], ts["d.big"])
    assert got["a.weight"].device.type == "cuda" and torch.equal(got["a.weight"].cpu(), ts["a.weight"])
    ltx._read_to_device(p, torch.device("cuda"))
    assert staged
