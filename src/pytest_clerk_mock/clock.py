import asyncio
import time
from types import ModuleType


class ModuleView:
    """A module whose attributes are read through, apart from the ones replaced."""

    def __init__(self, module: ModuleType, replacements: dict[str, object]) -> None:
        self.module = module
        self.replacements = replacements

    def __getattr__(self, name: str) -> object:
        """Return the replacement for a name, or the module's own attribute."""

        if name in self.replacements:
            return self.replacements[name]

        return getattr(self.module, name)


class RetryClock:
    """Virtual time for the Clerk SDK's retry loop."""

    def __init__(self, waits: list[float]) -> None:
        self.now = time.time()
        self.waits = waits
        self.time_module = ModuleView(time, {"time": self.time, "sleep": self.sleep})
        self.asyncio_module = ModuleView(asyncio, {"sleep": self.async_sleep})

    def time(self) -> float:
        """Return the virtual current time."""

        return self.now

    def sleep(self, seconds: float) -> None:
        """Record a wait and advance virtual time past it."""

        self.waits.append(seconds)
        self.now += seconds

    async def async_sleep(self, seconds: float) -> None:
        """Record a wait and advance virtual time past it, without suspending."""

        self.sleep(seconds)
