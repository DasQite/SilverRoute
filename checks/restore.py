"""Проверка № 9. Дополнительный локальный кластер с другим портом и каталогом."""

import sys, os, time, socket, tempfile
from pathlib import Path
import psycopg
from psycopg import sql

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import local


def sample(conn):
    names = conn.execute("""SELECT tablename FROM pg_tables
       WHERE schemaname='public' ORDER BY tablename""").fetchall()
    result = {}
    for (table,) in names:
        query = sql.SQL(
            "SELECT count(*), md5(coalesce(string_agg(to_jsonb(t)::text,'' ORDER BY to_jsonb(t)::text),'')) FROM {} AS t"
        ).format(sql.Identifier(table))
        result[table] = conn.execute(query).fetchone()
    return result


def run():
    local.database()
    config = dict(
        host="127.0.0.1", user=os.environ["PGUSER"], password=os.environ["PGPASSWORD"]
    )
    with tempfile.TemporaryDirectory(dir=local.RUNTIME) as folder:
        root = Path(folder).resolve()
        data = root / "cluster"
        dump = root / "test.dump"
        with psycopg.connect(
            dbname=os.environ["DB_NAME"], port=os.environ["PGPORT"], **config
        ) as conn:
            conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
            snapshot = conn.execute("SELECT pg_export_snapshot()").fetchone()[0]
            before = sample(conn)
            local.pg(
                "pg_dump",
                "--snapshot",
                snapshot,
                "-Fc",
                "-f",
                dump,
                os.environ["DB_NAME"],
            )
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        start = time.perf_counter()
        local.init_cluster(data, config["user"], config["password"], port)
        local.pg("pg_ctl", "-D", data, "-l", root / "pg.log", "-w", "start")
        try:
            local.pg("createdb", "-p", port, "restored")
            local.pg("pg_restore", "-e", "-p", port, "-d", "restored", dump)
            with psycopg.connect(dbname="restored", port=port, **config) as conn:
                after = sample(conn)
            duration = time.perf_counter() - start
            if after != before:
                raise RuntimeError("Содержимое таблиц различается.")
            if duration > 7200:
                raise RuntimeError("Лимит времени превышен.")
            print(
                f'OK · {len(before)} таблиц · записей {before["center_booking"][0]} · {before["center_product"][0]} товаров · {duration:.3f} с'
            )
        finally:
            local.pg("pg_ctl", "-D", data, "-m", "fast", "stop")


if __name__ == "__main__":
    run()
