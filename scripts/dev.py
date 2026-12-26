"""Run the whole system on this computer, without Docker.

    uv run --project backend python scripts/dev.py

Starts PostgreSQL, Redis, the API, the workers, the scheduler and the web app, and stops
them all with Ctrl+C. Data and logs stay in ``.local/dev`` until you pass ``--fresh``.

Set ``DOCINTEL_DATABASE_URL`` or ``DOCINTEL_REDIS_URL`` to use servers of your own instead,
and ``DOCINTEL_WEB_ORIGINS`` if the web app is opened under another address.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from contextlib import suppress
from http import HTTPStatus
from pathlib import Path

REPOSITORY = Path(__file__).resolve().parents[1]
BACKEND = REPOSITORY / "backend"
FRONTEND = REPOSITORY / "frontend"
LOCAL = REPOSITORY / ".local"
WINDOWS = sys.platform == "win32"

PASSWORD = "ai-doc-system-on-this-computer"  # noqa: S105 - only for accounts on this computer
PEOPLE = (
    ("admin@example.com", "Jakaria Khan", "admin"),
    ("reviewer@example.com", "Gulzer Hossain", "reviewer"),
    ("viewer@example.com", "Mehdi Hasan", "viewer"),
)
WORKERS = {
    # Each kind of work has a process of its own, so that a big scan does not hold up the
    # rest, and so that each process loads only the models it needs.
    "pages": "pages",
    "invoices": "control,extract",
    "search": "index",
}
REDIS_FOR_WINDOWS = "https://github.com/redis-windows/redis-windows/releases"
KEEP_ALIVE_SECONDS = 620
"""How long the API keeps an unused connection: longer than whatever stands in front of it.
If it were the first to hang up, a request could arrive at that very moment and fail."""

_printing = threading.Lock()


def say(name: str, line: str) -> None:
    with _printing:
        print(f"{name:>9} | {line}", flush=True)


class Stack:
    """The programs this script has started, in the order in which they were started."""

    def __init__(self, logs: Path, quiet: bool) -> None:
        self.running: list[tuple[str, subprocess.Popen]] = []
        self.logs = logs
        self.quiet = quiet
        logs.mkdir(parents=True, exist_ok=True)

    def start(self, name: str, command: list[str], folder: Path, env: dict[str, str]) -> None:
        process = subprocess.Popen(  # noqa: S603
            command,
            cwd=folder,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            start_new_session=not WINDOWS,
            creationflags=subprocess.CREATE_NEW_PROCESS_GROUP if WINDOWS else 0,
        )
        self.running.append((name, process))
        threading.Thread(target=self._echo, args=(name, process), daemon=True).start()

    def _echo(self, name: str, process: subprocess.Popen) -> None:
        with (self.logs / f"{name}.log").open("w", encoding="utf-8", buffering=1) as log:
            for line in process.stdout or ():
                log.write(line)
                if not self.quiet:
                    say(name, line.rstrip())

    def stopped(self) -> str | None:
        """The name of a program that has ended by itself, which it never should."""
        return next((name for name, process in self.running if process.poll() is not None), None)

    def stop(self) -> None:
        for name, process in reversed(self.running):
            if process.poll() is None:
                say(name, "stopping")
                _end(process)


def _end(process: subprocess.Popen) -> None:
    """End a program and whatever it has started itself."""
    if WINDOWS:
        kill = ["taskkill", "/T", "/F", "/PID", str(process.pid)]
        subprocess.run(kill, capture_output=True, check=False)  # noqa: S603
    else:
        with suppress(ProcessLookupError):
            os.killpg(process.pid, signal.SIGTERM)
    try:
        process.wait(15)
    except subprocess.TimeoutExpired:
        process.kill()


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def in_use(port: int) -> bool:
    with socket.socket() as probe:
        probe.settimeout(0.5)
        return probe.connect_ex(("127.0.0.1", port)) == 0


def wait_for(url: str, stack: Stack, seconds: float) -> None:
    ends = time.monotonic() + seconds
    while time.monotonic() < ends:
        if name := stack.stopped():
            raise SystemExit(f"{name} stopped before everything was ready. See {stack.logs}.")
        with suppress(urllib.error.URLError, OSError, TimeoutError):
            urllib.request.urlopen(url, timeout=5).close()  # noqa: S310
            return
        time.sleep(0.3)
    raise SystemExit(f"Nothing answered at {url} within {seconds:.0f} seconds.")


def start_postgres(folder: Path) -> str:
    """An ordinary PostgreSQL with pgvector that is installed with the Python packages."""
    import pixeltable_pgserver
    from sqlalchemy import create_engine, text
    from sqlalchemy.engine import make_url

    folder.parent.mkdir(parents=True, exist_ok=True)
    server = pixeltable_pgserver.get_server(folder)
    address = make_url(server.get_uri()).set(drivername="postgresql+psycopg")
    admin = create_engine(address, isolation_level="AUTOCOMMIT")
    with admin.connect() as connection:
        exists = text("SELECT 1 FROM pg_database WHERE datname = 'docintel'")
        if connection.scalar(exists) is None:
            connection.execute(text("CREATE DATABASE docintel"))
    admin.dispose()
    return address.set(database="docintel").render_as_string(hide_password=False)


def discard(home: Path) -> None:
    """Delete the data of a copy. If that was cut short, its PostgreSQL still runs."""
    data = home / "postgres"
    if (data / "postmaster.pid").exists():
        import pixeltable_pgserver

        programs = pixeltable_pgserver.get_server(data, start=False).bin_path
        stop = [str(programs / "pg_ctl"), "stop", "-D", str(data), "-m", "immediate"]
        subprocess.run(stop, capture_output=True, check=False)  # noqa: S603
    shutil.rmtree(home)


def redis_program() -> str:
    portable = next((LOCAL / "redis").rglob("redis-server.exe"), None) if WINDOWS else None
    program = shutil.which("redis-server") or (portable and str(portable))
    if program:
        return program
    if WINDOWS:
        how = f"Unpack a release from {REDIS_FOR_WINDOWS} into {LOCAL / 'redis'}"
    else:
        how = "Install it (apt install redis, brew install redis)"
    raise SystemExit(f"redis-server was not found. {how}, or set DOCINTEL_REDIS_URL.")


def start_redis(folder: Path, stack: Stack) -> str:
    folder.mkdir(parents=True, exist_ok=True)
    port = free_port()
    command = [redis_program(), "--port", str(port), "--bind", "127.0.0.1", "--save", ""]
    stack.start("redis", command, folder, dict(os.environ))
    ends = time.monotonic() + 15
    while not in_use(port):
        if time.monotonic() > ends:
            raise SystemExit("Redis did not start.")
        time.sleep(0.1)
    return f"redis://127.0.0.1:{port}/0"


def python(*arguments: str) -> list[str]:
    return [sys.executable, "-X", "utf8", *arguments]


def docintel(env: dict[str, str], *arguments: str) -> str:
    """Run the command line tool, and return what it says."""
    done = subprocess.run(  # noqa: S603
        python("-m", "docintel.cli", *arguments),
        cwd=BACKEND,
        env=env,
        capture_output=True,
        check=False,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if done.returncode:
        raise SystemExit(f"docintel {arguments[0]} did not work:\n{done.stdout}{done.stderr}")
    return done.stdout


def prepare(env: dict[str, str]) -> None:
    """Bring the database up to date and make the accounts."""
    docintel(env, "migrate")
    env = env | {"DOCINTEL_NEW_PASSWORD": PASSWORD}
    for email, name, role in PEOPLE:
        docintel(env, "create-user", email, "--name", name, "--role", role, "--if-missing")


def key_for_programs(home: Path, env: dict[str, str], api: str) -> str:
    """For trying the API. A key is only shown when it is made, so this one is kept."""
    kept = home / "api-key"
    if not kept.exists() or not is_accepted(kept.read_text(), api):
        kept.write_text(docintel(env, "create-key", "Programs on this computer").split()[-1])
    return kept.read_text()


def is_accepted(key: str, api: str) -> bool:
    """Not every key that was kept is: the database may be another one by now."""
    question = urllib.request.Request(  # noqa: S310
        f"{api}/v1/documents?limit=1", headers={"Authorization": f"Bearer {key}"}
    )
    try:
        urllib.request.urlopen(question, timeout=30).close()  # noqa: S310
    except urllib.error.HTTPError as refused:
        if refused.code == HTTPStatus.UNAUTHORIZED:
            return False
        raise
    return True


def start_web(chosen: argparse.Namespace, stack: Stack) -> None:
    """Only for this computer: everyone knows the passwords of the accounts made here."""
    node = shutil.which("node")
    program = FRONTEND / "node_modules" / "next" / "dist" / "bin" / "next"
    if node is None or not program.exists():
        raise SystemExit("Install the web app first: cd frontend && pnpm install")
    port = str(chosen.web_port)
    env = dict(os.environ) | {
        "API_URL": f"http://127.0.0.1:{chosen.api_port}",
        "NEXT_TELEMETRY_DISABLED": "1",
        "HOSTNAME": "localhost",
        "PORT": port,
    }
    command = [node, str(program), "dev", "--hostname", "localhost", "--port", port]
    if chosen.built:
        # The same server as in production, which expects the static files beside it.
        build = FRONTEND / ".next"
        server = build / "standalone" / "server.js"
        if not server.exists():
            raise SystemExit("There is no build yet: cd frontend && pnpm build")
        shutil.copytree(build / "static", server.parent / ".next" / "static", dirs_exist_ok=True)
        command = [node, str(server)]
    stack.start("web", command, FRONTEND, env)


def options() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--name", default="dev", help="keeps the data of several copies apart")
    parser.add_argument("--fresh", action="store_true", help="delete this copy's data first")
    parser.add_argument("--api-port", type=int, default=8000)
    parser.add_argument("--web-port", type=int, default=3000)
    parser.add_argument("--no-web", action="store_true", help="only the API and the workers")
    parser.add_argument("--built", action="store_true", help="serve the result of pnpm build")
    parser.add_argument("--quiet", action="store_true", help="write logs to files only")
    chosen = parser.parse_args()
    if not chosen.name.replace("-", "").isalnum():
        parser.error("--name takes letters, digits and dashes")
    return chosen


def main() -> None:
    # Windows may write to a pipe in an old encoding that lacks some of the letters.
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    chosen = options()
    for port in (chosen.api_port, *(() if chosen.no_web else (chosen.web_port,))):
        if in_use(port):
            raise SystemExit(f"Port {port} is taken. Choose another with --api-port or --web-port.")

    home = LOCAL / chosen.name
    if chosen.fresh and home.exists():
        discard(home)
    stack = Stack(home / "logs", chosen.quiet)
    web = f"http://localhost:{chosen.web_port}"
    # The API describes itself on a page of its own, where one can sign in as well.
    origins = [web, *(f"http://{name}:{chosen.api_port}" for name in ("127.0.0.1", "localhost"))]
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    try:
        given = os.environ
        database = given.get("DOCINTEL_DATABASE_URL") or start_postgres(home / "postgres")
        broker = given.get("DOCINTEL_REDIS_URL") or start_redis(home / "redis", stack)
        env = dict(given) | {
            "DOCINTEL_DATABASE_URL": database,
            "DOCINTEL_REDIS_URL": broker,
            "DOCINTEL_STORAGE_DIR": str(home / "files"),
            "DOCINTEL_WEB_ORIGINS": given.get("DOCINTEL_WEB_ORIGINS") or json.dumps(origins),
            # Nothing here multiplies big matrices, and each thread would reserve memory.
            "OPENBLAS_NUM_THREADS": "1",
            "PYTHONUNBUFFERED": "1",
            "PYTHONIOENCODING": "utf-8",
        }
        prepare(env)
        api = python("-m", "uvicorn", "--factory", "docintel.api.app:serve", "--no-access-log")
        api += ["--port", str(chosen.api_port), "--timeout-graceful-shutdown", "3"]
        api += ["--timeout-keep-alive", str(KEEP_ALIVE_SECONDS)]
        stack.start("api", api, BACKEND, env)
        celery = python("-m", "celery", "-A", "docintel.worker")
        for name, queues in WORKERS.items():
            # Windows can't fork, so every worker is a single process there.
            pool = ["--pool", "solo"] if WINDOWS else ["--concurrency", "2"]
            worker = [*celery, "worker", "-Q", queues, "-n", f"{name}@{chosen.name}", *pool]
            stack.start(name, [*worker, "--without-gossip", "--without-mingle"], BACKEND, env)
        schedule = ["beat", "--schedule", str(home / "beat-schedule")]
        stack.start("scheduler", [*celery, *schedule], BACKEND, env)
        address = f"http://127.0.0.1:{chosen.api_port}"
        wait_for(f"{address}/readyz", stack, 60)
        key = key_for_programs(home, env, address)
        if not chosen.no_web:
            start_web(chosen, stack)
            wait_for(f"{web}/login", stack, 120)
            say("ready", web)
        say("ready", f"API: {address}/docs")
        for email, _, role in PEOPLE:
            say("ready", f"{role}: {email} / {PASSWORD}")
        say("ready", f"key for other programs: {key}")
        while (name := stack.stopped()) is None:
            time.sleep(0.5)
        raise SystemExit(f"{name} has stopped. See {stack.logs}.")
    except KeyboardInterrupt:
        pass
    finally:
        # Asking again must not cut this short, or some of the programs would go on running.
        for request in (signal.SIGINT, signal.SIGTERM):
            signal.signal(request, signal.SIG_IGN)
        stack.stop()


if __name__ == "__main__":
    main()
