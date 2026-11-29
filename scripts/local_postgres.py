"""Manage the PostgreSQL cluster stored in this project's data directory."""

import argparse
import os
import secrets
import shutil
import subprocess
import tempfile
from pathlib import Path

import psycopg
from dotenv import dotenv_values
from psycopg import sql

BASE = Path(__file__).resolve().parent.parent
DATA = BASE / "data/postgres"


def postgres_bin():
    version_file = DATA / "PG_VERSION"
    major = version_file.read_text(encoding="ascii").strip() if version_file.is_file() else None
    if os.getenv("POSTGRES_BIN"):
        return Path(os.environ["POSTGRES_BIN"])
    if os.name == "nt":
        installations = Path(os.environ["ProgramFiles"]) / "PostgreSQL"
        if major and (installations / major / "bin/pg_ctl.exe").is_file():
            return installations / major / "bin"
    found = shutil.which("pg_ctl")
    if found:
        return Path(found).parent
    if os.name == "nt":
        versions = sorted(
            (path for path in installations.glob("*") if path.name.isdecimal()),
            key=lambda path: int(path.name),
            reverse=True,
        )
        for path in versions:
            if (path / "bin/pg_ctl.exe").is_file():
                return path / "bin"
    raise SystemExit("Install PostgreSQL 14+ or set POSTGRES_BIN to its bin directory.")


def create_env():
    example = (BASE / ".env.example").read_text(encoding="utf-8")
    config = example.replace("replace-with-a-random-secret", secrets.token_urlsafe(48))
    config = config.replace("replace-with-a-random-password", secrets.token_urlsafe(32))
    try:
        with (BASE / ".env").open("x", encoding="utf-8") as target:
            target.write(config)
    except FileExistsError:
        pass


def start(bindir, config):
    password = config.get("POSTGRES_PASSWORD", "")
    if not password or password == "replace-with-a-random-password":
        raise SystemExit("Set POSTGRES_PASSWORD in .env or start with a generated .env.")
    if config.get("POSTGRES_HOST", "127.0.0.1") not in {"localhost", "127.0.0.1"}:
        raise SystemExit("The project-local server requires POSTGRES_HOST=127.0.0.1.")
    port = int(config.get("POSTGRES_PORT", "55432"))
    user = config.get("POSTGRES_USER", "forma")
    dbname = config.get("POSTGRES_DB", "forma_crm")
    if not (DATA / "PG_VERSION").is_file():
        DATA.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory() as folder:
            pwfile = Path(folder) / "password"
            pwfile.write_text(password + "\n", encoding="utf-8")
            subprocess.run(
                [
                    bindir / "initdb",
                    "-D",
                    DATA,
                    "-U",
                    user,
                    "--encoding=UTF8",
                    "--locale=C",
                    "--auth-local=scram-sha-256",
                    "--auth-host=scram-sha-256",
                    f"--pwfile={pwfile}",
                ],
                check=True,
            )
    control = [bindir / "pg_ctl", "-D", DATA]
    status = subprocess.run([*control, "status"], stdout=subprocess.DEVNULL)
    if status.returncode == 3:
        result = subprocess.run(
            [
                *control,
                "-l",
                DATA.parent / "postgres.log",
                "-w",
                "-o",
                f"-h 127.0.0.1 -p {port} -c unix_socket_directories=",
                "start",
            ],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
        if result.returncode:
            raise SystemExit(f"PostgreSQL could not start. See {DATA.parent / 'postgres.log'}.")
    else:
        status.check_returncode()
    active_port = int((DATA / "postmaster.pid").read_bytes().splitlines()[3])
    if active_port != port:
        raise SystemExit(
            f"The local cluster is active on port {active_port}. Stop it before changing ports."
        )
    with psycopg.connect(
        host="127.0.0.1",
        port=port,
        user=user,
        password=password,
        dbname="postgres",
        autocommit=True,
    ) as conn:
        if not conn.execute("SELECT 1 FROM pg_database WHERE datname=%s", (dbname,)).fetchone():
            conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(dbname)))
    print(f"PostgreSQL ready on 127.0.0.1:{port}, database {dbname}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["start", "stop", "status"])
    parser.add_argument("--init-env", action="store_true", help="Generate .env if it is missing.")
    args = parser.parse_args()
    if args.init_env:
        create_env()
    bindir = postgres_bin()
    if args.action == "start":
        start(bindir, {**dotenv_values(BASE / ".env"), **os.environ})
    else:
        control = [bindir / "pg_ctl", "-D", DATA]
        if args.action == "stop":
            control.extend(["-m", "fast", "-w"])
        raise SystemExit(subprocess.run([*control, args.action]).returncode)


if __name__ == "__main__":
    main()
