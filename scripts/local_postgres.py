#!/usr/bin/env python
"""Project-local PostgreSQL for development, without sudo or Docker."""
import argparse
import os
from pathlib import Path
import subprocess
import tempfile
import psycopg
from psycopg import sql
from dotenv import dotenv_values

BASE = Path(__file__).resolve().parent.parent
CONFIG = {**dotenv_values(BASE / '.env'), **os.environ}
DATA = BASE / 'data/postgres'
SOCKET = BASE / 'data/pgsocket'
PORT = CONFIG.get('POSTGRES_PORT', '55432')
USER = CONFIG.get('POSTGRES_USER', 'forma')
PASSWORD = CONFIG.get('POSTGRES_PASSWORD', '')
DB = CONFIG.get('POSTGRES_DB', 'forma_crm')


def run(*args, **kwargs):
    return subprocess.run(args, check=True, **kwargs)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('action', choices=['start', 'stop', 'status'])
    action = parser.parse_args().action
    if action == 'stop':
        run('pg_ctl', '-D', str(DATA), '-m', 'fast', 'stop')
        return
    if action == 'status':
        run('pg_ctl', '-D', str(DATA), 'status')
        return
    if not PASSWORD:
        parser.error('Set POSTGRES_PASSWORD in .env')
    if not DATA.exists():
        DATA.parent.mkdir(exist_ok=True)
        with tempfile.NamedTemporaryFile(mode='w') as password_file:
            password_file.write(PASSWORD + '\n')
            password_file.flush()
            run('initdb', '-D', str(DATA), '-U', USER, '--encoding=UTF8', '--locale=C.UTF-8',
                '--auth-local=scram-sha-256', '--auth-host=scram-sha-256', '--pwfile=' + password_file.name,
                stdout=subprocess.DEVNULL)
        with (DATA / 'postgresql.conf').open('a') as config:
            config.write(f"\nlisten_addresses = '127.0.0.1'\nport = {int(PORT)}\nunix_socket_directories = '{str(SOCKET).replace(chr(39), chr(39)*2)}'\n")
    SOCKET.mkdir(exist_ok=True, mode=0o700)
    status = subprocess.run(['pg_ctl', '-D', str(DATA), 'status'], stdout=subprocess.DEVNULL)
    if status.returncode:
        run('pg_ctl', '-D', str(DATA), '-l', str(BASE / 'data/postgres.log'), '-w', 'start')
    with psycopg.connect(host='127.0.0.1', port=PORT, user=USER, password=PASSWORD, dbname='postgres', autocommit=True) as conn:
        if not conn.execute('SELECT 1 FROM pg_database WHERE datname=%s', (DB,)).fetchone():
            conn.execute(sql.SQL('CREATE DATABASE {}').format(sql.Identifier(DB)))
    print(f'PostgreSQL ready on 127.0.0.1:{PORT}, database {DB}')

if __name__ == '__main__':
    main()
