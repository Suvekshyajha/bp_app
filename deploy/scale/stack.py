"""Starts a backend of its own for load_test.py and failure_test.py, and removes it again.

Postgres, Redis and Nginx run in Docker (empty, in memory, free ports, this computer only); the records service and
the orchestrators run from this checkout. No real data, no address of a .env file and no AI provider is used.
"""

import json
import os
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
BACKEND = HERE.parents[1] / "backend"
ORCHESTRATOR = BACKEND / "orchestrator"
POSTGRES, REDIS, NGINX = "infomate-load-postgres", "infomate-load-redis", "infomate-load-nginx"
PASSWORD = "only-for-this-test"
TOKEN = "load-test-token-0123456789"

# What the orchestrator may do in Redis: its own keys and its one channel. The same line as in docker-compose.yml
APP_USER = [
    "~login:*", "~limit:*", "resetchannels", "&live", "-@all", "+get", "+set", "+del", "+exists", "+time", "+pexpire",
    "+zadd", "+zcard", "+zrange", "+zremrangebyscore", "+eval", "+evalsha", "+script|load", "+multi", "+exec", "+publish",
    "+subscribe", "+unsubscribe", "+ping", "+hello", "+auth", "+client|setinfo", "+client|setname",
]

MAKE_USERS = """
import json, sys, uuid, auth, models
from database import Base, SessionLocal, engine
from common.database import create_schema
create_schema(engine, Base.metadata)
with SessionLocal() as db:
    ids = [str(uuid.uuid4()) for _ in range(int(sys.argv[1]))]
    db.add_all(models.User(id=i, username="load", email=i + "@example.com", password_hash="x") for i in ids)
    db.commit()
    print(json.dumps([auth.create_session(db, i) for i in ids]))
"""


def docker(*words: str, check: bool = True) -> str:
    return subprocess.run(["docker", *words], check=check, capture_output=True, text=True).stdout


def free_port() -> int:
    """Windows keeps changing ranges of ports for itself, so a fixed number may be refused."""

    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))

        return probe.getsockname()[1]


def wait_for(port: int) -> None:
    end = time.time() + 40

    while time.time() < end:
        try:
            socket.create_connection(("127.0.0.1", port), 0.5).close()
            return
        except OSError:
            time.sleep(0.2)

    raise RuntimeError(f"Nothing answers on port {port}")


def sql(statement: str) -> str:
    return docker("exec", POSTGRES, "psql", "-U", "postgres", "-tAc", statement).strip()


class Stack:
    """`with Stack(copies=2, redis=True) as stack:`; `stack.ports` are the orchestrators, `stack.tokens` the logins."""

    def __init__(self, copies: int, redis: bool, users: int, code: Path = ORCHESTRATOR, nginx: bool = False,
                 chat_service: bool = False, **settings: str):
        self.copies, self.redis, self.users, self.code, self.nginx = copies, redis, users, code, nginx
        self.chat_service, self.settings = chat_service, settings
        self.folder, self.started = Path(tempfile.mkdtemp()), []

    def start(self, folder: Path, words: list[str], **more: str) -> subprocess.Popen:
        with open(self.folder / f"{len(self.started)}.log", "w") as log:
            self.started.append(subprocess.Popen(
                [sys.executable, *words], cwd=folder, env={**self.environment, **more}, stdout=log, stderr=log,
            ))

        return self.started[-1]

    def orchestrator(self, port: int) -> subprocess.Popen:
        # With Nginx in Docker the requests do not come from this computer's own address
        return self.start(self.code, ["-m", "uvicorn", "main:app", "--host", "0.0.0.0" if self.nginx else "127.0.0.1",
                                      "--port", str(port), "--no-access-log", "--log-level", "warning"])

    def __enter__(self) -> "Stack":
        try:
            self._start_all()
        except BaseException:
            self.show_logs()
            self.__exit__()
            raise

        return self

    def _start_all(self) -> None:
        from cryptography.fernet import Fernet

        postgres, redis, records, chat = (free_port() for _ in range(4))
        self.ports = [free_port() for _ in range(self.copies)]
        self.environment = {
            **os.environ, "DATABASE_URL": f"postgresql://postgres:{PASSWORD}@127.0.0.1:{postgres}/postgres",
            "REDIS_URL": f"redis://app:{PASSWORD}@127.0.0.1:{redis}/0" if self.redis else "",
            "RECORDS_SERVICE_ADDRESS": f"127.0.0.1:{records}", "RECORDS_SERVICE_TOKEN": TOKEN, "RECORDS_TLS_CA": "",
            "CHAT_SERVICE_ADDRESS": f"127.0.0.1:{chat}", "CHAT_SERVICE_TOKEN": TOKEN, "CHAT_TLS_CA": "",
            "RECORDS_RELAY_ENABLED": str(self.chat_service).lower(), "METRICS_PORT": "0", "EMAIL_VERIFICATION": "false",
            "SMTP_HOST": "", "APP_ENV": "", "PYTHONPATH": "", **self.settings,
        }
        docker("rm", "-f", POSTGRES, REDIS, NGINX, check=False)
        docker("run", "-d", "--name", POSTGRES, "-p", f"127.0.0.1:{postgres}:5432", "-e", f"POSTGRES_PASSWORD={PASSWORD}",
               "--tmpfs", "/var/lib/postgresql/data", "postgres:17-alpine", "-c", "shared_preload_libraries=pg_stat_statements")

        if self.redis:
            docker("run", "-d", "--name", REDIS, "-p", f"127.0.0.1:{redis}:6379", "redis:8.2", "redis-server", "--save", "",
                   "--requirepass", PASSWORD, "--user", "app", "on", f">{PASSWORD}", *APP_USER)
            wait_for(redis)

        # During its own set-up Postgres does not listen on the network yet
        while "accepting" not in docker("exec", POSTGRES, "pg_isready", "-h", "127.0.0.1", check=False):
            time.sleep(0.3)

        sql("CREATE EXTENSION IF NOT EXISTS pg_stat_statements")
        self.start(BACKEND / "records", ["main.py"], RECORDS_ENCRYPTION_KEYS=Fernet.generate_key().decode(),
                   RECORDS_DATABASE_URL="", RECORDS_DB_PATH=str(self.folder / "records.db"), RECORDS_SERVICE_PORT=str(records))

        if self.chat_service:
            self.start(BACKEND / "retriever", [str(HERE / "small_chat_service.py"), str(chat)])

        made = subprocess.run([sys.executable, "-c", MAKE_USERS, str(self.users)], cwd=self.code, env=self.environment,
                              capture_output=True, text=True)
        assert made.returncode == 0, made.stderr[-2000:]
        self.tokens = json.loads(made.stdout.splitlines()[-1])
        self.processes = [self.orchestrator(port) for port in self.ports]

        for port in (records, *([chat] if self.chat_service else []), *self.ports):
            wait_for(port)

        if self.nginx:
            self.front = free_port()
            servers = "".join(f"    server host.docker.internal:{port} max_fails=1 fail_timeout=5s;\n" for port in self.ports)
            settings = self.folder / "nginx.conf"
            settings.write_text((HERE / "nginx.conf").read_text().replace("    # SERVERS\n", servers))
            docker("run", "-d", "--name", NGINX, "--add-host", "host.docker.internal:host-gateway",
                   "-p", f"127.0.0.1:{self.front}:8080", "-v", f"{settings}:/etc/nginx/nginx.conf:ro", "nginx:1.29-alpine")
            wait_for(self.front)

    def show_logs(self) -> None:
        for log in sorted(self.folder.glob("*.log")):
            print(f"--- {log}\n{log.read_text(errors='replace')[-1500:]}")

    def __exit__(self, *_) -> None:
        for process in self.started:
            process.terminate()

        docker("rm", "-f", POSTGRES, REDIS, NGINX, check=False)
