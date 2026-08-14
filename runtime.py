"""The whole plugin runtime: context, services, events, effects, and fibers."""

from __future__ import annotations

import inspect
from collections import defaultdict
from contextvars import ContextVar
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Awaitable, Callable

Disposer = Callable[[], object | Awaitable[object]]
Apply = Callable[["Context", dict[str, Any]], object | Awaitable[object]]


class State(str, Enum):
    PENDING = "pending"
    ACTIVE = "active"
    DISPOSED = "disposed"


@dataclass(frozen=True)
class Plugin:
    name: str
    apply: Apply
    requires: tuple[str, ...] = ()
    config: dict[str, Any] = field(default_factory=dict)


@dataclass
class Fiber:
    plugin: Plugin
    state: State = State.PENDING
    effects: list[Disposer] = field(default_factory=list)
    provides: set[str] = field(default_factory=set)


class Context:
    def __init__(self, parent: Context | None = None) -> None:
        self.parent = parent
        self.services: dict[str, Any] = {}
        self.fibers: list[Fiber] = []
        self.listeners: dict[str, list[tuple[Fiber, Callable[..., Any]]]] = defaultdict(list)
        self.owner: ContextVar[Fiber | None] = ContextVar("owner", default=None)

    async def mount(self, plugin: Plugin) -> Fiber:
        if any(fiber.plugin.name == plugin.name for fiber in self.fibers):
            raise ValueError(f"duplicate plugin: {plugin.name}")
        fiber = Fiber(plugin)
        self.fibers.append(fiber)
        await self._activate_ready()
        return fiber

    async def _activate_ready(self) -> None:
        changed = True
        while changed:
            changed = False
            for fiber in self.fibers:
                if fiber.state is State.PENDING and all(
                    self.has(name) for name in fiber.plugin.requires
                ):
                    token = self.owner.set(fiber)
                    try:
                        await resolve(fiber.plugin.apply(self, dict(fiber.plugin.config)))
                        fiber.state = State.ACTIVE
                        changed = True
                    except BaseException:
                        await self._dispose(fiber)
                        raise
                    finally:
                        self.owner.reset(token)

    def provide(self, name: str, value: Any) -> None:
        if name in self.services:
            raise ValueError(f"duplicate service: {name}")
        owner = self.owner.get()
        if owner is None:
            raise RuntimeError("services must belong to a loading plugin")
        self.services[name] = value
        owner.provides.add(name)

        def dispose() -> None:
            self.services.pop(name, None)
            owner.provides.discard(name)

        self.effect(dispose)

    def require(self, name: str) -> Any:
        if name in self.services:
            return self.services[name]
        if self.parent:
            return self.parent.require(name)
        raise LookupError(f"missing service: {name}")

    def has(self, name: str) -> bool:
        return name in self.services or bool(self.parent and self.parent.has(name))

    def child(self) -> Context:
        return Context(self)

    def effect(self, disposer: Disposer) -> None:
        owner = self.owner.get()
        if owner is None:
            raise RuntimeError("registrations must belong to a loading plugin")
        owner.effects.append(disposer)

    def on(self, event: str, listener: Callable[..., Any]) -> None:
        owner = self.owner.get()
        if owner is None:
            raise RuntimeError("listeners must belong to a loading plugin")
        entry = (owner, listener)
        self.listeners[event].append(entry)
        self.effect(lambda: self.listeners[event].remove(entry))

    async def emit(self, event: str, *args: Any) -> None:
        for listener in self._listeners(event):
            await resolve(listener(*args))

    async def waterfall(self, event: str, *args: Any, default: Callable[[], Any]) -> Any:
        listeners = self._listeners(event)

        async def dispatch(index: int) -> Any:
            if index == len(listeners):
                return await resolve(default())
            return await resolve(listeners[index](*args, lambda: dispatch(index + 1)))

        return await dispatch(0)

    def _listeners(self, event: str) -> tuple[Callable[..., Any], ...]:
        local = tuple(listener for _, listener in self.listeners[event])
        inherited = self.parent._listeners(event) if self.parent else ()
        return local + inherited

    async def close(self) -> None:
        active = [fiber for fiber in self.fibers if fiber.state is State.ACTIVE]
        while active:
            fiber = next(
                candidate
                for candidate in active
                if not any(
                    candidate.provides.intersection(other.plugin.requires)
                    for other in active
                    if other is not candidate
                )
            )
            await self._dispose(fiber)
            active.remove(fiber)
        for fiber in self.fibers:
            if fiber.state is State.PENDING:
                fiber.state = State.DISPOSED

    async def unmount(self, fiber: Fiber) -> None:
        if fiber not in self.fibers:
            raise ValueError("fiber does not belong to this context")
        dependents = [
            other.plugin.name
            for other in self.fibers
            if other.state is State.ACTIVE
            and other is not fiber
            and fiber.provides.intersection(other.plugin.requires)
        ]
        if dependents:
            raise RuntimeError(f"fiber still has dependents: {', '.join(dependents)}")
        if fiber.state is not State.DISPOSED:
            await self._dispose(fiber)
        self.fibers.remove(fiber)

    async def _dispose(self, fiber: Fiber) -> None:
        for disposer in reversed(fiber.effects):
            await resolve(disposer())
        fiber.effects.clear()
        fiber.state = State.DISPOSED


async def resolve(value: Any) -> Any:
    return await value if inspect.isawaitable(value) else value
