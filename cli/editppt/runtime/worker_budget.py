"""Resolve worker limits from Codex configuration and the current session."""

import argparse
import json
import os
import re
from pathlib import Path


FALLBACK_WORKER_LIMIT = 6


def positive_limit(value, label):
    if isinstance(value, bool):
        raise ValueError(f"{label} must be a positive integer")
    try:
        result = int(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{label} must be a positive integer") from exc
    if result < 1 or str(value).strip() != str(result):
        raise ValueError(f"{label} must be a positive integer")
    return result


def codex_config_path():
    return Path(os.environ.get("CODEX_HOME", str(Path.home() / ".codex"))) / "config.toml"


def configured_worker_limit(config_path):
    path = Path(config_path).expanduser()
    if not path.is_file():
        return None
    text = path.read_text(encoding="utf-8")
    try:
        import tomllib
    except ImportError:
        # Python 3.10 is supported by the CLI. Only inspect integer keys in the
        # exact [agents] table; do not add a TOML dependency just for this limit.
        section = None
        agents = {}
        for line in text.splitlines():
            line = line.split("#", 1)[0].strip()
            if line.startswith("["):
                section = line
            elif section == "[agents]":
                match = re.fullmatch(r"(max_concurrent_threads_per_session|max_threads)\s*=\s*([0-9_]+)", line)
                if match:
                    agents[match.group(1)] = int(match.group(2).replace("_", ""))
    else:
        agents = tomllib.loads(text).get("agents", {})
    limits = [positive_limit(agents[key], f"agents.{key}") for key in
              ("max_concurrent_threads_per_session", "max_threads") if key in agents]
    return min(limits) if limits else None


def resolve_worker_budget(requested=None, session_worker_limit=None, config_path=None):
    path = Path(config_path) if config_path is not None else codex_config_path()
    configured = configured_worker_limit(path)
    if session_worker_limit is None:
        session_worker_limit = os.environ.get("EDITPPT_SESSION_WORKER_LIMIT")
    session = (positive_limit(session_worker_limit, "session_worker_limit")
               if session_worker_limit is not None else None)
    requested = positive_limit(requested, "requested_limit") if requested is not None else None
    caps = [limit for limit in (configured, session) if limit is not None]
    effective = min(caps) if caps else FALLBACK_WORKER_LIMIT
    if requested is not None:
        effective = min(requested, effective) if caps else requested
    return {
        "config_path": str(path.expanduser()),
        "configured_worker_limit": configured,
        "session_worker_limit": session,
        "requested_limit": requested,
        "effective_worker_limit": effective,
        "fallback_used": not caps and requested is None,
    }


def default_worker_limit():
    return resolve_worker_budget()["effective_worker_limit"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", help="Codex config.toml; defaults to CODEX_HOME/config.toml.")
    parser.add_argument("--session-capacity", type=int, help="Total session agent slots including the parent.")
    parser.add_argument("--max-workers", type=int, help="Optional lower worker limit.")
    args = parser.parse_args()
    session = None
    if args.session_capacity is not None:
        if args.session_capacity < 2:
            parser.error("--session-capacity must allow a parent and at least one worker")
        session = args.session_capacity - 1
    try:
        budget = resolve_worker_budget(args.max_workers, session, args.config)
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    print(json.dumps(budget, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
