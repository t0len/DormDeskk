import re
import shutil
import subprocess
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
APPS = ("users", "housing", "residency", "tickets", "passes")
LANGUAGES = ("en", "ru", "kk")
CATALOG = Path("LC_MESSAGES") / "django.po"
COMPILED_SUFFIX = ".mo"
HEADER_MSGID = ""


def main() -> int:
    if shutil.which("msgfmt") is None:
        print("msgfmt is not on PATH: install GNU gettext")
        return 1

    problems = 0

    for app in APPS:
        for language in LANGUAGES:
            po = BASE_DIR / "apps" / app / "locale" / language / CATALOG
            report = _check(po, language)
            problems += report != "ok"
            print(f"{app:<10} {language}  {report}")

    print(f"\nCatalogs with problems: {problems}")
    return 1 if problems else 0


def _check(po: Path, language: str) -> str:
    if not po.exists():
        return "MISSING"

    text = po.read_text(encoding="utf-8").replace("\r\n", "\n")
    entries, untranslated, fuzzy = _count(text)

    notes = []

    if entries == 0:
        notes.append("EMPTY")

    if untranslated:
        notes.append(f"untranslated {untranslated}/{entries}")

    if fuzzy:
        notes.append(f"fuzzy {fuzzy} (msgfmt skips them)")

    if f'"Language: {language}\\n"' not in text:
        notes.append("wrong Language header")

    result = subprocess.run(
        ["msgfmt", "--check", "-o", "-", str(po)],
        capture_output=True,
        text=False,
    )

    if result.returncode != 0:
        errors = result.stderr.decode(errors="replace").strip().splitlines()
        first_error = errors[0] if errors else "unknown error"
        notes.append(f"DOES NOT COMPILE: {first_error}")

    mo = po.with_suffix(COMPILED_SUFFIX)

    if not mo.exists() or mo.stat().st_mtime < po.stat().st_mtime:
        notes.append(".mo is missing or older than .po")

    return "; ".join(notes) or "ok"


def _count(text: str) -> tuple[int, int, int]:
    """Return entries, untranslated entries and fuzzy entries."""

    entries = untranslated = fuzzy = 0

    for block in text.split("\n\n"):
        lines = [line for line in block.strip().splitlines() if line]

        if not any(line.startswith("msgid ") for line in lines):
            continue

        if any(line.startswith("#~") for line in lines):
            continue

        msgid = _value(lines, "msgid ")

        if msgid == HEADER_MSGID:
            continue

        entries += 1

        if any(
            line.startswith("#,") and "fuzzy" in line.split(",")
            for line in lines
        ):
            fuzzy += 1

        translations = []

        for line in lines:
            match = re.match(r"msgstr(?:\[(\d+)\])? ", line)

            if match:
                keyword = match.group(0)
                translations.append(_value(lines, keyword))

        if not translations or not all(translations):
            untranslated += 1

    return entries, untranslated, fuzzy


def _value(lines: list[str], keyword: str) -> str:
    """Join a keyword's string with its continuation lines."""

    collected = []
    reading = False

    for line in lines:
        if line.startswith(keyword):
            reading = True
            collected.append(line[len(keyword):].strip().strip('"'))

        elif reading and line.startswith('"'):
            collected.append(line.strip('"'))

        elif reading:
            break

    return "".join(collected)


if __name__ == "__main__":
    sys.exit(main())
