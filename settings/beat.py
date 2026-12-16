from importlib import import_module
from importlib.util import find_spec
from typing import Any

PROJECT_APP_PREFIX = "apps."
SCHEDULE_MODULE_NAME = "schedule"
SCHEDULE_ATTRIBUTE = "BEAT_SCHEDULE"

BeatSchedule = dict[str, dict[str, Any]]


def collect_beat_schedule(instaleld_apps: list[str]) -> BeatSchedule:
    schedule: BeatSchedule = {}
    for app_name in instaleld_apps:
        if not app_name.startswith(PROJECT_APP_PREFIX):
            continue
        module_name = f"{app_name}.{SCHEDULE_MODULE_NAME}"
        if find_spec(module_name) is None:
            continue
        app_schedule: BeatSchedule = getattr(
            import_module(module_name), SCHEDULE_ATTRIBUTE, {}
        )
        for entry_name, entry in app_schedule.items():
            if entry_name in schedule:
                raise ValueError(
                    f"Periodic task {entry_name!r} is declared twice ({module_name})"
                )
            schedule[entry_name] = entry
    return schedule
