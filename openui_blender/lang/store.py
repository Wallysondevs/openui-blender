"""Reactive state store for OpenUI Lang 1.0 (port of store.ts, spec section 5.1)."""

from __future__ import annotations

import inspect
from typing import Any, Callable

from .types import UNSET


def unwrap_field_value(v: Any) -> Any:
    """Unwrap `{ 'value': ..., 'componentType': ... }` form field entries to their raw value."""
    if isinstance(v, dict) and "value" in v and "componentType" in v:
        return v["value"]
    return v


def _same_value(a: Any, b: Any) -> bool:
    if type(a) is not type(b):
        return False
    if isinstance(a, dict):
        if a.keys() != b.keys():
            return False
        return all(type(a[k]) is type(b[k]) and a[k] == b[k] for k in a.keys())
    return a == b


class Store:
    """Flat reactive `$variable` and form state store."""

    def __init__(self, initial_state: dict[str, Any] | None = None) -> None:
        self._state: dict[str, Any] = {}
        self._defaults: dict[str, Any] = {}
        self._pristine: set[str] = set()
        self._listeners: list[Callable[..., Any]] = []

        if initial_state:
            for k, v in initial_state.items():
                self._state[k] = v

    def has(self, name: str) -> bool:
        return name in self._state

    def get(self, name: str, default: Any = None) -> Any:
        return self._state.get(name, default)

    def set(self, name: str, value: Any, pristine: bool = False) -> None:
        if pristine:
            self._pristine.add(name)
        else:
            self._pristine.discard(name)

        if name in self._state and _same_value(self._state[name], value):
            return

        self._state[name] = value
        self._notify()

    def reset(self, name: str) -> None:
        """Restore `name` to its declared default (`None` if undeclared) and mark pristine."""
        default_val = self._defaults.get(name, None)
        self.set(name, default_val, pristine=True)

    def seed_defaults(
        self,
        decls: dict[str, Any] | None,
        persisted: dict[str, Any] | None = None,
    ) -> None:
        """Apply parsed `$state` declarations without overwriting user-modified values."""
        changed = False
        if decls:
            self._defaults.update(decls)

        if persisted:
            for k, v in persisted.items():
                self._pristine.discard(k)
                if k not in self._state or not _same_value(self._state[k], v):
                    self._state[k] = v
                    changed = True

        for k, v in (decls or {}).items():
            if k not in self._state:
                self._state[k] = v
                self._pristine.add(k)
                changed = True
            elif k in self._pristine and not _same_value(self._state[k], v):
                self._state[k] = v
                changed = True

        if changed:
            self._notify()

    # Alias matching TypeScript `store.initialize(defaults, persisted)`
    initialize = seed_defaults

    def snapshot(self) -> dict[str, Any]:
        return dict(self._state)

    get_snapshot = snapshot
    getSnapshot = snapshot

    def subscribe(self, cb: Callable[..., Any]) -> Callable[[], None]:
        """Register a change listener; returns an `unsubscribe()` function."""
        if cb not in self._listeners:
            self._listeners.append(cb)

        def _unsubscribe() -> None:
            if cb in self._listeners:
                self._listeners.remove(cb)

        return _unsubscribe

    def dispose(self) -> None:
        self._state.clear()
        self._defaults.clear()
        self._pristine.clear()
        self._listeners.clear()

    def _notify(self) -> None:
        snap = self.snapshot()
        for listener in list(self._listeners):
            try:
                sig = inspect.signature(listener)
                pos = [
                    p
                    for p in sig.parameters.values()
                    if p.kind
                    in (inspect.Parameter.POSITIONAL_ONLY, inspect.Parameter.POSITIONAL_OR_KEYWORD)
                ]
                has_varargs = any(
                    p.kind == inspect.Parameter.VAR_POSITIONAL for p in sig.parameters.values()
                )
                if len(pos) >= 1 or has_varargs:
                    listener(snap)
                else:
                    listener()
            except (ValueError, TypeError):
                listener()


def create_store(initial_state: dict[str, Any] | None = None) -> Store:
    """Create a reactive `Store`, optionally pre-populated with `initial_state`."""
    return Store(initial_state=initial_state)
