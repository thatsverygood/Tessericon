import pytest

from tessericon.adapters import REGISTRY
from tessericon.pipeline import collect
from tessericon.state import initial


@pytest.mark.live
@pytest.mark.parametrize("source", REGISTRY)
async def test_public_page(source, cfg):
    result = (await collect(cfg, initial(), source=source)).results[0]
    assert result.complete, (source, result.result, result.reason)
