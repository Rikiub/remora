"""Helpers to merge CLI parameters into configuration models."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import asdict, is_dataclass
from typing import Any, TypeVar

from pydantic import BaseModel

from remora.models._base import RemoraModel

__all__ = ["apply_overrides"]

_ModelT = TypeVar("_ModelT", bound=RemoraModel)


def _is_mapping_like(value: Any) -> bool:
    return isinstance(value, (Mapping, BaseModel)) or (
        is_dataclass(value) and not isinstance(value, type)
    )


def _as_mapping(value: Any) -> Mapping[str, Any]:
    if isinstance(value, Mapping):
        return value
    if isinstance(value, BaseModel):
        return value.model_dump()
    if is_dataclass(value) and not isinstance(value, type):
        return asdict(value)
    return vars(value)


def apply_overrides(
    model: _ModelT,
    values: Any,
    aliases: Mapping[str, str] | None = None,
) -> _ModelT:
    """Recursively copy a config model, replacing fields with non-None values.

    `values` can be a mapping, a Pydantic model, a dataclass, or an object.
    `aliases` maps a model field name to a different key in `values`.
    """

    data = _as_mapping(values)
    aliases = aliases or {}
    updates: dict[str, Any] = {}

    for name in type(model).model_fields:
        key = aliases.get(name, name)

        if key not in data or data[key] is None:
            continue

        value = data[key]
        current = getattr(model, name)

        if isinstance(current, BaseModel) and _is_mapping_like(value):
            value = apply_overrides(current, value)

        updates[name] = value
    return model.model_copy(update=updates)
