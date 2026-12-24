"""Typed wrappers for calls that pyright strict sees as partially unknown."""

from typing import Any

import pytest

from homeassistant.data_entry_flow import FlowContext, FlowManager, FlowResult


async def async_configure[
    _ContextT: FlowContext,
    _ResultT: FlowResult[Any, Any],
    _HandlerT,
](
    manager: FlowManager[_ContextT, _ResultT, _HandlerT],
    flow_id: str,
    user_input: dict[str, Any] | None = None,
) -> _ResultT:
    """Continue a data entry flow."""
    return await manager.async_configure(flow_id, user_input)  # pyright: ignore[reportUnknownMemberType]  # Home Assistant annotates user_input as a bare dict


def approx(expected: float | None, *, rel: float | None = None) -> object:
    """Compare a float within a tolerance."""
    return pytest.approx(expected, rel=rel)  # pyright: ignore[reportUnknownMemberType]  # The pytest library leaves approx unannotated
