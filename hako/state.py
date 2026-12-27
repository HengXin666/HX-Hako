"""Machine-local state: pause flag, health tracking, restore progress"""

import json
from pathlib import Path


def state_dir() -> Path:
    return Path.home() / ".local/state/hako"


def _empty() -> dict:
    return {"paused": False, "paused_reason": "", "health": {}, "counted_boots": []}


def write_json(path: Path, obj: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    tmp.replace(path)


def load() -> dict:
    path = state_dir() / "state.json"
    st = _empty()
    if path.is_file():
        st.update(json.loads(path.read_text(encoding="utf-8")))
    return st


def save(st: dict) -> None:
    write_json(state_dir() / "state.json", st)


def progress_path(sha: str) -> Path:
    return state_dir() / f"restore-{sha}.json"


def load_progress(sha: str) -> set[str]:
    path = progress_path(sha)
    if not path.is_file():
        return set()
    return set(json.loads(path.read_text(encoding="utf-8")).get("done", []))


def save_progress(sha: str, done: set[str]) -> None:
    write_json(progress_path(sha), {"sha": sha, "done": sorted(done)})
