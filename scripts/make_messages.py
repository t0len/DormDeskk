import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
APPS_DIR = BASE_DIR / "apps"
LOCALE_DIR_NAME = "locale"
CATALOG_PATH = Path("LC_MESSAGES") / "django.po"
LANGUAGES = ("en", "ru", "kk")
ENGLISH = "en"
GETTEXT_TOOLS = ("xgettext", "msgmerge", "msgfmt", "msgen")
SETTINGS_ENV = "DJANGO_SETTINGS_MODULE"
PROJECT_IGNORES = (
    "apps/*",
    "venv/*",
    "staticfiles/*",
    "media/*",
    "logs/*",
)


def main() -> int:
    args = _parse_args()

    missing = [
        tool for tool in GETTEXT_TOOLS
        if shutil.which(tool) is None
    ]

    if missing:
        print(
            f"GNU gettext is not on PATH, missing: {', '.join(missing)}"
        )
        return 1

    if args.project:
        _process_project(compile_only=args.compile_only)

    for app_label in args.apps:
        app_dir = APPS_DIR / app_label

        if not app_dir.is_dir():
            print(f"No such app: {app_dir}")
            return 1

        _process_app(app_dir, compile_only=args.compile_only)

    return 0


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=__doc__.splitlines()[0]
        if __doc__ else "Django localization utility"
    )

    parser.add_argument(
        "apps",
        nargs="*",
        help="app folders inside apps/"
    )

    parser.add_argument(
        "--project",
        action="store_true",
        help="root locale/"
    )

    parser.add_argument(
        "--compile-only",
        action="store_true",
        help="compile existing translations only"
    )

    args = parser.parse_args()

    if not args.apps and not args.project:
        parser.error("Name at least one app or pass --project")

    return args


def _process_app(app_dir: Path, *, compile_only: bool) -> None:
    (app_dir / LOCALE_DIR_NAME).mkdir(
        parents=True,
        exist_ok=True
    )

    if not compile_only:
        _django(
            ["makemessages", *_language_flags()],
            cwd=app_dir,
            settings=False
        )

        _fill_english(app_dir / LOCALE_DIR_NAME)

    _django(
        ["compilemessages"],
        cwd=app_dir,
        settings=False
    )


def _process_project(*, compile_only: bool) -> None:
    if not compile_only:
        ignores = [
            flag
            for p in PROJECT_IGNORES
            for flag in ("--ignore", p)
        ]

        _django(
            ["makemessages", *_language_flags(), *ignores],
            cwd=BASE_DIR,
            settings=True
        )

        _fill_english(BASE_DIR / LOCALE_DIR_NAME)

    _django(
        ["compilemessages"],
        cwd=BASE_DIR / LOCALE_DIR_NAME,
        settings=True
    )


def _language_flags() -> list[str]:
    return [
        flag
        for language in LANGUAGES
        for flag in ("-l", language)
    ]


def _fill_english(locale_dir: Path) -> None:
    """Fill untranslated English msgstr entries with msgid text."""

    catalog = locale_dir / ENGLISH / CATALOG_PATH

    if catalog.exists():
        _run(
            ["msgen", "-o", str(catalog), str(catalog)],
            cwd=BASE_DIR
        )


def _django(
    arguments: list[str],
    *,
    cwd: Path,
    settings: bool
) -> None:

    env = dict(os.environ)

    if settings:
        command = [
            sys.executable,
            str(BASE_DIR / "manage.py"),
            *arguments
        ]

    else:
        env.pop(SETTINGS_ENV, None)

        command = [
            sys.executable,
            "-P",
            "-m",
            "django",
            *arguments
        ]

    _run(command, cwd=cwd, env=env)


def _run(
    command: list[str],
    *,
    cwd: Path,
    env: dict[str, str] | None = None
) -> None:

    print("$", " ".join(command))

    subprocess.run(
        command,
        cwd=cwd,
        env=env,
        check=True
    )


if __name__ == "__main__":
    sys.exit(main())
