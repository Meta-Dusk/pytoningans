"""Tests for memoized runtime entity protocol type guards."""
from __future__ import annotations

from unittest.mock import MagicMock

from pytoningans.core.api.protocol.entity import (
    is_base_entity,
    is_entity,
    is_item,
    is_structure,
)


class _EmptyObject:
    pass


def test_protocol_guards_reject_plain_object_consistently() -> None:
    obj = _EmptyObject()
    assert is_base_entity(obj) is False
    assert is_entity(obj) is False
    assert is_item(obj) is False
    assert is_structure(obj) is False
    # Second call exercises memoized cache path
    assert is_base_entity(obj) is False
    assert is_entity(obj) is False


def test_protocol_guards_handle_types_and_mocks() -> None:
    assert is_entity(_EmptyObject) is False
    mock_obj = MagicMock()
    # Must never crash or falsely poison the cache with MagicMock
    _ = is_base_entity(mock_obj)
    _ = is_entity(mock_obj)
    _ = is_item(mock_obj)
    _ = is_structure(mock_obj)
    assert is_entity(_EmptyObject()) is False
