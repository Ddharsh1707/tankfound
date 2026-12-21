"""Minimal pure-Python stand-in for the parts of pydantic v2 that tankfound's engine uses.

Used only in the browser build, where compiled pydantic-core is not available. It covers:
BaseModel (typed fields with defaults, nested model / dict / list / Optional / Union parsing with
pydantic's 'smart' union rules for float|str, extra keys ignored), Field(default, default_factory),
model_validator(mode="after"), model_dump(), model_copy(deep=True).
The full engine test suite runs against this shim in CI-like conditions before each hosted build.
"""
from __future__ import annotations

import copy
import types
import typing
from typing import Any, Union, get_args, get_origin

__version__ = "2-shim"

_MISSING = object()


class ValidationError(ValueError):
    pass


class FieldInfo:
    def __init__(self, default: Any = _MISSING, default_factory=None, **_: Any):
        self.default, self.default_factory = default, default_factory

    def make(self):
        if self.default_factory is not None:
            return self.default_factory()
        return copy.deepcopy(self.default)


def Field(default: Any = _MISSING, *, default_factory=None, **kw: Any) -> Any:  # noqa: N802
    return FieldInfo(default, default_factory, **kw)


def model_validator(*, mode: str = "after"):
    def deco(fn):
        fn.__shim_validator__ = mode
        return fn
    return deco


def _coerce(v: Any, tp: Any) -> Any:
    if tp is Any or tp is typing.Any:
        return v
    origin = get_origin(tp)
    if origin in (Union, types.UnionType):
        args = get_args(tp)
        if v is None:
            if type(None) in args:
                return None
            raise ValidationError("None is not allowed")
        non_none = [a for a in args if a is not type(None)]
        for a in non_none:                                   # exact type first (pydantic smart mode)
            if isinstance(a, type) and type(v) is a:
                return v
        for a in non_none:
            if isinstance(a, type) and issubclass(a, BaseModel) and isinstance(v, (dict, a)):
                return _coerce(v, a)
        if float in non_none and isinstance(v, int) and not isinstance(v, bool):
            return float(v)
        for a in non_none:
            try:
                return _coerce(v, a)
            except (ValidationError, TypeError, ValueError):
                continue
        raise ValidationError(f"{v!r} does not match {tp}")
    if origin is dict:
        _, vt = get_args(tp) or (Any, Any)
        if not isinstance(v, dict):
            raise ValidationError("expected an object")
        return {k: _coerce(x, vt) for k, x in v.items()}
    if origin is list:
        (it,) = get_args(tp) or (Any,)
        if not isinstance(v, (list, tuple)):
            raise ValidationError("expected a list")
        return [_coerce(x, it) for x in v]
    if isinstance(tp, type) and issubclass(tp, BaseModel):
        if isinstance(v, tp):
            return v
        if isinstance(v, dict):
            return tp(**v)
        raise ValidationError(f"expected {tp.__name__}")
    if tp is float:
        if isinstance(v, bool):
            raise ValidationError("bool is not a float")
        if isinstance(v, (int, float)):
            return float(v)
        if isinstance(v, str):
            return float(v)
        raise ValidationError("expected a number")
    if tp is bool:
        if isinstance(v, bool):
            return v
        if v in (0, 1, "true", "false", "True", "False"):
            return v in (1, "true", "True")
        raise ValidationError("expected a boolean")
    if tp is str:
        if isinstance(v, str):
            return v
        raise ValidationError("expected a string")
    if tp is int:
        if isinstance(v, int) and not isinstance(v, bool):
            return v
        raise ValidationError("expected an integer")
    if isinstance(tp, type) and issubclass(tp, str) and hasattr(tp, "__members__"):   # str Enum
        return tp(v)
    return v


class BaseModel:
    __shim_fields__: dict[str, tuple[Any, Any]] = {}

    def __init_subclass__(cls, **kw: Any) -> None:
        super().__init_subclass__(**kw)
        cls.__shim_resolved__ = False

    @classmethod
    def _fields(cls) -> dict[str, tuple[Any, Any]]:
        if not cls.__dict__.get("__shim_resolved__", False):
            hints = typing.get_type_hints(cls)
            fields = {}
            for name, tp in hints.items():
                if name.startswith("__") or get_origin(tp) is typing.ClassVar:
                    continue
                default = getattr(cls, name, _MISSING)
                if isinstance(default, FieldInfo):
                    fi = default
                elif default is _MISSING:
                    fi = FieldInfo()
                else:
                    fi = FieldInfo(default)
                fields[name] = (tp, fi)
            cls.__shim_fields__ = fields
            cls.__shim_resolved__ = True
        return cls.__shim_fields__

    def __init__(self, **data: Any) -> None:
        for name, (tp, fi) in self._fields().items():
            if name in data:
                val = _coerce(data[name], tp)
            else:
                val = fi.make()
                if val is _MISSING:
                    raise ValidationError(f"{type(self).__name__}.{name} is required")
            object.__setattr__(self, name, val)
        for attr in dir(type(self)):
            fn = getattr(type(self), attr, None)
            if callable(fn) and getattr(fn, "__shim_validator__", None) == "after":
                fn(self)

    @classmethod
    def model_validate(cls, data: Any):
        if isinstance(data, cls):
            return data
        if not isinstance(data, dict):
            raise ValidationError(f"{cls.__name__}: expected a mapping")
        return cls(**data)

    def model_dump(self) -> dict[str, Any]:
        def dump(v: Any) -> Any:
            if isinstance(v, BaseModel):
                return v.model_dump()
            if isinstance(v, dict):
                return {k: dump(x) for k, x in v.items()}
            if isinstance(v, list):
                return [dump(x) for x in v]
            return v
        return {name: dump(getattr(self, name)) for name in self._fields()}

    def model_copy(self, *, deep: bool = False, update: dict | None = None):
        new = copy.deepcopy(self) if deep else copy.copy(self)
        for k, v in (update or {}).items():
            object.__setattr__(new, k, v)
        return new

    def __eq__(self, other: Any) -> bool:
        return type(self) is type(other) and self.model_dump() == other.model_dump()

    def __repr__(self) -> str:
        return f"{type(self).__name__}({', '.join(f'{k}={getattr(self, k)!r}' for k in self._fields())})"
