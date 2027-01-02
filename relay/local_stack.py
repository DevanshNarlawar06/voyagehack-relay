"""Run the whole backend as ordinary processes, without Docker (`relay up`).

Starts the mock TBO systems, the API and the engine workers, restarts one that crashes, and stops
them all together. Postgres is not included: DATABASE_URL points at a local or hosted one.
"""

from __future__ import annotations

import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from relay.config import REPO_ROOT

LOOPBACK = "127.0.0.1"
# A process that dies sooner than this after starting is broken, not unlucky: stop instead of looping.
MIN_UPTIME_SECONDS = 10.0

_CLI = ("-c", "from relay.bootstrap import cli; cli()")


class StackError(RuntimeError):
    """The stack can't start, or a process keeps failing."""


@dataclass(frozen=True)
class Service:
    """One process: its name, its Python arguments and, for a server, the URL that proves it is up."""

    name: str
    args: tuple[str, ...]
    health_url: str | None = None


def plan(
    *, host: str, api_port: int, mocks_port: int, workers: int, slack: bool = False
) -> list[Service]:
    """The processes to run, in start order. The mocks only ever listen on this machine."""
    api_check = LOOPBACK if host in ("0.0.0.0", "localhost") else host
    services = [
        Service(
            "mocks",
            (
                "-m",
                "uvicorn",
                "mocks.app:create_app",
                "--factory",
                "--host",
                LOOPBACK,
                "--port",
                str(mocks_port),
                "--log-level",
                "warning",
            ),
            f"http://{LOOPBACK}:{mocks_port}/healthz",
        ),
        Service(
            "api",
            (
                "-m",
                "uvicorn",
                "relay.bootstrap:create_app",
                "--factory",
                "--host",
                host,
                "--port",
                str(api_port),
            ),
            f"http://{api_check}:{api_port}/api/v1/health",
        ),
    ]
    services += [Service(f"worker-{n}", (*_CLI, "worker")) for n in range(1, workers + 1)]
    if slack:
        services.append(Service("slack", (*_CLI, "slack")))
    return services


def child_env(base: Mapping[str, str], mocks_port: int) -> dict[str, str]:
    """`base` with the connectors pointed at the mocks this stack starts, which keep their records
    in `storage/` so that stopping the stack loses nothing."""
    mocks_url = f"http://{LOOPBACK}:{mocks_port}"
    state = {
        "MOCK_STATE_FILE": str(REPO_ROOT / "storage" / "mocks.db"),
        "MOCK_TEST_CONTROLS": "1",
    }
    return {**state, **base, "RELAY_MOCKS_URL": mocks_url, "RELAY_NOTIFY_URL": mocks_url}


def require_free_port(port: int, host: str = LOOPBACK) -> None:
    """Raise if something, such as the Docker stack, already answers on `port`."""
    target = LOOPBACK if host in ("0.0.0.0", "localhost") else host
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.settimeout(1)
        if probe.connect_ex((target, port)) == 0:
            raise StackError(
                f"port {port} is already in use. If the Docker stack is running, stop it with "
                "`docker compose stop api worker mocks`, or choose another port."
            )


class Stack:
    """Starts, watches and stops a list of services."""

    def __init__(
        self,
        services: Sequence[Service],
        env: Mapping[str, str],
        *,
        echo: Callable[[str], None],
        cwd: Path = REPO_ROOT,
        min_uptime: float = MIN_UPTIME_SECONDS,
    ) -> None:
        self._services = list(services)
        self._env = dict(env)
        self._echo = echo
        self._cwd = cwd
        self._min_uptime = min_uptime
        self._running: dict[str, tuple[subprocess.Popen[bytes], float]] = {}

    def start(self, *, health_timeout: float = 90.0) -> None:
        """Start every service in order, waiting for each server to answer before the next."""
        for service in self._services:
            self._spawn(service)
            if service.health_url:
                self._wait_healthy(service, health_timeout)

    def check(self) -> None:
        """Restart any service that has exited. Raises if it died straight after starting."""
        for service in self._services:
            process, started = self._running[service.name]
            code = process.poll()
            if code is None:
                continue
            if time.monotonic() - started < self._min_uptime:
                raise StackError(f"{service.name} stopped right after starting (exit code {code})")
            self._echo(f"{service.name} stopped (exit code {code}); restarting")
            self._spawn(service)

    def watch(self, *, interval: float = 1.0) -> None:
        """Keep the services running until interrupted."""
        while True:
            self.check()
            time.sleep(interval)

    def stop(self, *, grace: float = 10.0) -> None:
        """Stop everything, last started first. A killed worker's lease is reclaimed next time."""
        processes = [process for process, _ in reversed(self._running.values())]
        for process in processes:
            if process.poll() is None:
                process.terminate()
        deadline = time.monotonic() + grace
        for process in processes:
            try:
                process.wait(timeout=max(0.0, deadline - time.monotonic()))
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
        self._running.clear()

    def pids(self) -> dict[str, int]:
        """Process id of each running service."""
        return {name: process.pid for name, (process, _) in self._running.items()}

    def _spawn(self, service: Service) -> None:
        process = subprocess.Popen([sys.executable, *service.args], cwd=self._cwd, env=self._env)
        self._running[service.name] = (process, time.monotonic())
        self._echo(f"{service.name} started (pid {process.pid})")

    def _wait_healthy(self, service: Service, timeout: float) -> None:
        assert service.health_url is not None
        process, _ = self._running[service.name]
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if process.poll() is not None:
                raise StackError(f"{service.name} failed to start (exit code {process.returncode})")
            try:
                with urllib.request.urlopen(service.health_url, timeout=2):
                    return
            except (urllib.error.URLError, OSError):
                time.sleep(0.2)
        raise StackError(f"{service.name} did not answer within {timeout:.0f} seconds")
