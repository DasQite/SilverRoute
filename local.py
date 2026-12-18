"""Локальный учебный стенд. Python 3.12, PostgreSQL на 127.0.0.1."""

import os, subprocess, sys, secrets, time, threading, webbrowser, importlib.util
from pathlib import Path
import hashlib, re, tempfile
from datetime import datetime
from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parent
os.chdir(ROOT)


def runtime_dir(root, appdata):
    old = root / "runtime"
    # Не переключаем ранее настроенный экземпляр PostgreSQL.
    if not appdata or (old / "db" / "PG_VERSION").exists():
        return old
    key = hashlib.sha256(os.fsencode(os.path.normcase(str(root)))).hexdigest()[:12]
    return Path(appdata) / "SilverRoute" / key


RUNTIME = runtime_dir(ROOT, os.getenv("LOCALAPPDATA") if os.name == "nt" else None)
DATA = RUNTIME / "db"
ENV = RUNTIME / "local.env"
PORT = 55439
URL = "http://127.0.0.1:8000/"
spec = importlib.util.find_spec("pgserver")
if not spec:
    sys.exit("Установите pgserver из requirements-local.txt.")
BIN = Path(spec.origin).parent / "pginstall" / "bin"
os.environ["PATH"] = str(BIN) + os.pathsep + os.environ.get("PATH", "")


def pg(tool, *args, **kwargs):
    exe = BIN / (tool + (".exe" if os.name == "nt" else ""))
    kwargs.setdefault("check", True)
    return subprocess.run([str(exe), *map(str, args)], **kwargs)


def supply_timezones():
    """В части сборок pgserver нет каталога timezone. Берём TZif из локального tzdata."""
    share = BIN.parent / "share"
    zones = (
        share / "postgresql" if (share / "postgresql").is_dir() else share
    ) / "timezone"
    required = ("UTC", "GMT", "Etc/UTC", "Europe/Moscow")
    if all((zones / key).is_file() for key in required):
        return
    package = importlib.util.find_spec("tzdata")
    if not package or not package.origin:
        raise RuntimeError("В окружении нет tzdata. Запустите обновлённый START.cmd.")
    source = Path(package.origin).parent / "zoneinfo"
    installed = 0
    for origin in source.rglob("*"):
        if not origin.is_file() or "__pycache__" in origin.parts:
            continue
        raw = origin.read_bytes()
        if not raw.startswith(b"TZif"):
            continue
        dest = zones / origin.relative_to(source)
        if dest.exists():
            continue
        dest.parent.mkdir(parents=True, exist_ok=True)
        try:
            with dest.open("xb") as target:
                target.write(raw)
            installed += 1
        except FileExistsError:
            pass
    if not all((zones / key).is_file() for key in required):
        raise RuntimeError(f"Не все часовые пояса доступны в {zones}.")
    print(f"Для PostgreSQL добавлены часовые пояса из tzdata: {installed}.", flush=True)


def check_timezones():
    result = pg(
        "psql",
        "-X",
        "-w",
        "-d",
        "postgres",
        "-v",
        "ON_ERROR_STOP=1",
        "-Atqc",
        "SET TIME ZONE 'UTC'; SELECT current_setting('TimeZone'); "
        "SET TIME ZONE 'Europe/Moscow'; SELECT current_setting('TimeZone');",
        capture_output=True,
        check=False,
        timeout=15,
    )
    if result.returncode or result.stdout.splitlines() != [b"UTC", b"Europe/Moscow"]:
        raise RuntimeError(
            "Проверка часовых поясов PostgreSQL не пройдена. "
            + result.stderr.decode("utf8", "replace")
        )
    print("PostgreSQL: UTC и Europe/Moscow — OK.", flush=True)


def init_cluster(data, user, password, port):
    """Инициализация нового кластера до публикации каталога и запуска сервера."""
    if not re.fullmatch(r"[a-z_][a-z0-9_]{0,62}", user) or not re.fullmatch(
        r"[A-Za-z0-9_-]{1,256}", password
    ):
        sys.exit(
            "Проверьте параметры новой базы в local.env. Используйте латинские буквы, цифры, дефис и подчёркивание для пароля."
        )
    if data.exists() and any(data.iterdir()):
        sys.exit(f"Папка {data} не пуста. Для сохранности данных запуск остановлен.")
    opts = ["-E", "UTF8", "--locale=C", "-U", user]
    # initdb сам создаёт один новый каталог относительно рабочей папки.
    # Не используем ранее созданные временные каталоги и не изменяем их права.
    stage = data.parent / ("pgnew_" + secrets.token_hex(10))
    if stage.exists():
        raise FileExistsError(stage)
    work = dict(cwd=str(data.parent))
    pg("initdb", "-D", stage.name, *opts, "--auth=reject", "--no-instructions", **work)
    # В однопользовательском режиме нет сетевых соединений.
    # SQL передаётся по закрытому каналу ввода, не через параметры командной строки.
    query = (
        "SET password_encryption = 'scram-sha-256';\n"
        f"ALTER ROLE {user} WITH PASSWORD '{password}';\n"
        f"SELECT 'SR_ROLE_READY' FROM pg_authid WHERE rolname='{user}' "
        "AND rolpassword LIKE 'SCRAM-SHA-256$%';\n"
    )
    result = pg(
        "postgres",
        "--single",
        "-D",
        stage.name,
        "postgres",
        **work,
        input=query.encode("ascii"),
        capture_output=True,
        check=False,
        timeout=60,
    )
    if result.returncode == 0 and b"SR_ROLE_READY" in result.stdout:
        # Правила добавляются только после установки пароля.
        (stage / "pg_hba.conf").write_text(
            "host all all 127.0.0.1/32 scram-sha-256\n", encoding="ascii"
        )
    else:
        # Некоторые сборки для Windows не передают stdin дочернему процессу.
        # В этом случае используем штатную инициализацию в закрытой папке профиля.
        print("Повторная инициализация во временной папке профиля.")
        stage = data.parent / ("pgnew_" + secrets.token_hex(10))
        with tempfile.NamedTemporaryFile(
            mode="w", dir=data.parent, delete=False, encoding="ascii", suffix=".txt"
        ) as key:
            key.write(password + "\n")
        try:
            pg(
                "initdb",
                "-D",
                stage.name,
                *opts,
                "--auth=scram-sha-256",
                "--pwfile",
                Path(key.name).name,
                "--no-instructions",
                **work,
            )
        finally:
            Path(key.name).unlink(missing_ok=True)
    with (stage / "postgresql.conf").open("a", encoding="ascii") as f:
        f.write(f"\nlisten_addresses = '127.0.0.1'\nport = {int(port)}\n")
        if os.name != "nt":
            f.write("unix_socket_directories = ''\n")
    if data.exists():
        data.rmdir()  # только пустой каталог
    # После закрытия initdb Windows может ненадолго удерживать каталог.
    for attempt in range(10):
        try:
            stage.rename(data)
            break
        except PermissionError:
            if attempt == 9:
                raise
            time.sleep(0.2)


def database():
    supply_timezones()
    print("Папка данных:", RUNTIME, flush=True)
    if os.name == "nt":
        RUNTIME.mkdir(parents=True, exist_ok=True)
    else:
        RUNTIME.mkdir(mode=0o700, parents=True, exist_ok=True)
    if not ENV.exists():
        if (DATA / "PG_VERSION").exists():
            sys.exit("Не найден local.env в папке данных. Верните файл настроек.")
        ENV.write_text(
            "SECRET_KEY="
            + secrets.token_urlsafe(55)
            + "\nDB_PASSWORD="
            + secrets.token_urlsafe(28)
            + f"\nDB_PORT={PORT}\nDB_USER=silverroute\nDB_HOST=127.0.0.1\nDB_NAME=silverroute\nHTTPS=0\n",
            encoding="utf8",
        )
        ENV.chmod(0o600)
    config = dotenv_values(ENV)
    os.environ.update(config)
    os.environ.update(
        PGHOST="127.0.0.1",
        PGPORT=config["DB_PORT"],
        PGUSER=config["DB_USER"],
        PGPASSWORD=config["DB_PASSWORD"],
    )
    if not (DATA / "PG_VERSION").exists():
        init_cluster(DATA, config["DB_USER"], config["DB_PASSWORD"], config["DB_PORT"])
    try:
        pg("pg_ctl", "-D", DATA, "status", stdout=subprocess.DEVNULL)
    except subprocess.CalledProcessError:
        pg("pg_ctl", "-D", DATA, "-l", RUNTIME / "postgres.log", "-w", "start")
    check_timezones()
    exists = pg(
        "psql",
        "-w",
        "-d",
        "postgres",
        "-Atc",
        "SELECT 1 FROM pg_database WHERE datname='silverroute'",
        capture_output=True,
    )
    if exists.stdout.strip() != b"1":
        pg("createdb", "silverroute")


def manage(*args):
    subprocess.run([sys.executable, "manage.py", *args], check=True)


def backup():
    folder = RUNTIME / "copies"
    folder.mkdir(exist_ok=True)
    path = folder / (datetime.now().strftime("%Y-%m-%d") + ".dump")
    if not path.exists():
        tmp = path.with_suffix(".tmp")
        pg("pg_dump", "-Fc", "-f", tmp, os.environ["DB_NAME"])
        pg("pg_restore", "-l", tmp, stdout=subprocess.DEVNULL)
        tmp.replace(path)
        print("Резервная копия:", path, flush=True)


def schedule():
    while True:
        time.sleep(900)
        try:
            backup()
            manage("clean_demo")
        except Exception as e:
            print("Ошибка резервного копирования:", e, flush=True)


def demo_sqlite():
    """Запускается только по выбору пользователя, отдельно от основной БД."""
    RUNTIME.mkdir(parents=True, exist_ok=True)
    file = RUNTIME / "preview.sqlite3"
    print("ОТДЕЛЬНЫЙ ПОКАЗ НА SQLite. Для сдачи нужен запуск с PostgreSQL.", flush=True)
    print("Файл демонстрации:", file, flush=True)
    os.environ["DJANGO_SETTINGS_MODULE"] = "silver.settings"
    os.environ["HTTPS"] = "0"
    os.environ["SECRET_KEY"] = secrets.token_urlsafe(55)
    os.environ["DB_PASSWORD"] = ""
    import django
    from silver import settings
    from django.db.backends.signals import connection_created
    from django.core.management import call_command

    settings.DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": str(file),
            "OPTIONS": {"timeout": 20, "transaction_mode": "IMMEDIATE"},
        }
    }

    def functions(sender, connection, **kw):
        if connection.vendor == "sqlite":

            def translate(value, upper, lower):
                return (
                    value.translate(str.maketrans(upper, lower))
                    if value is not None
                    else None
                )

            connection.connection.create_function(
                "TRANSLATE", 3, translate, deterministic=True
            )

    connection_created.connect(functions, weak=False)
    django.setup()
    call_command("migrate", interactive=False, verbosity=0)
    call_command("seed")
    call_command("clean_demo")
    call_command("collectstatic", interactive=False, verbosity=0)
    from silver.wsgi import application
    from waitress import serve

    print("Демонстрация SQLite  • ", URL, "  |  Для выхода нажмите Ctrl+C", flush=True)
    if not os.getenv("NO_BROWSER"):
        threading.Timer(1.3, webbrowser.open, args=[URL]).start()
    serve(application, host="127.0.0.1", port=8000, threads=8)


def main():
    if sys.argv[1:] == ["--demo"]:
        return demo_sqlite()
    print("SilverRoute • Запуск 3 • PostgreSQL", flush=True)
    database()
    if sys.argv[1:] == ["stop"]:
        pg("pg_ctl", "-D", DATA, "-m", "fast", "stop")
        return
    if sys.argv[1:] == ["backup"]:
        backup()
        return
    if sys.argv[1:] == ["check-copy"]:
        backup()
        dump = sorted((RUNTIME / "copies").glob("*.dump"))[-1]
        name = "check_" + secrets.token_hex(5)
        pg("createdb", name)
        try:
            pg("pg_restore", "-e", "-d", name, dump)
            pg(
                "psql",
                "-d",
                name,
                "-c",
                "SELECT count(*) AS bookings FROM center_booking;",
            )
        finally:
            pg("dropdb", name)
        return
    if sys.argv[1:2] == ["restore"]:
        if len(sys.argv) != 3:
            sys.exit("Укажите путь к доверенной резервной копии.")
        dump = Path(sys.argv[2]).resolve(strict=True)
        name = "restored_" + secrets.token_hex(5)
        pg("createdb", name)
        try:
            pg("pg_restore", "-e", "-d", name, dump)
            pg(
                "psql",
                "-d",
                name,
                "-v",
                "ON_ERROR_STOP=1",
                "-c",
                "SELECT count(*) AS bookings FROM center_booking;",
            )
        except Exception:
            pg("dropdb", name)
            raise
        print(
            f"Новая база проверена. Остановите сайт и замените строку DB_NAME в {ENV} на DB_NAME="
            + name
        )
        return
    manage("migrate", "--noinput")
    manage("seed")
    if len(sys.argv) > 1:
        manage(*sys.argv[1:])
        return
    manage("clean_demo")
    manage("collectstatic", "--noinput", "--verbosity", "0")
    backup()
    threading.Thread(target=schedule, daemon=True).start()
    from waitress import serve
    from silver.wsgi import application

    print(
        "Серебряный маршрут 1.0  • ", URL, "  |  Для выхода нажмите Ctrl+C", flush=True
    )
    if not os.getenv("NO_BROWSER"):
        threading.Timer(1.3, webbrowser.open, args=[URL]).start()
    try:
        serve(application, host="127.0.0.1", port=8000, threads=12)
    finally:
        pg("pg_ctl", "-D", DATA, "-m", "fast", "stop")


if __name__ == "__main__":
    try:
        main()
    except (OSError, subprocess.SubprocessError, RuntimeError) as err:
        print("Ошибка запуска SilverRoute:", err, file=sys.stderr)
        print(f"Папка данных: {RUNTIME}", file=sys.stderr)
        if (RUNTIME / "postgres.log").exists():
            print(f"Журнал базы: {RUNTIME / 'postgres.log'}", file=sys.stderr)
        if len(sys.argv) == 1 and sys.stdin and sys.stdin.isatty():
            print(
                "Можно отдельно посмотреть сайт с учебной базой SQLite. Данные в PostgreSQL останутся без изменений."
            )
            choice = input(
                "Введите 1 для показа на SQLite или нажмите Enter для выхода: "
            ).strip()
            if choice == "1":
                demo_sqlite()
                sys.exit(0)
        sys.exit(1)
