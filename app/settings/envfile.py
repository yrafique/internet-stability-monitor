"""Literal KEY=value .env reader/writer, shared by the Settings UI and the container entrypoint.

Values are data, never shell code: nothing is expanded or executed. Format (a subset
docker compose's env_file parser reads the same way):
  KEY=value         unquoted; whitespace + '#' starts a comment
  KEY='value'       literal (the writer uses this for anything beyond plain characters)
  KEY="value"       \\" and \\\\ unescaped; no $-expansion

Entrypoint use:  python -I envfile.py CMD ARGS...   loads /config/.env, then execs CMD.
"""
import os
import re
import sys

ENV_PATH = "/config/.env"  # the host's .env, bind-mounted by docker-compose.yml
_KEY = re.compile(r"[A-Za-z_][A-Za-z0-9_]*$")
_PLAIN = re.compile(r"[A-Za-z0-9_.,:/@+%-]*$")  # written unquoted; anything else gets '...'
# Names that would change what code runs, not how the monitor behaves.
_DENY = {"PATH", "ENV", "BASH_ENV", "IFS", "SHELL", "PS4"}
_DENY_PREFIX = ("LD_", "PYTHON")


def allowed_key(key: str) -> bool:
    return bool(_KEY.match(key)) and key not in _DENY and not key.startswith(_DENY_PREFIX)


def bad_value(value: str) -> bool:
    """Values the single-quoted form cannot hold (and that never belong in a setting)."""
    return "'" in value or not value.isprintable()  # also catches \n \r \0 and other control characters


def parse_line(line: str) -> tuple[str, str] | None:
    line = line.strip()
    if not line or line.startswith("#") or "=" not in line:
        return None
    key, _, val = line.partition("=")
    key = key.strip()
    if key.startswith("export "):
        key = key[7:].strip()
    val = val.strip()
    if val[:1] == "'":
        end = val.find("'", 1)
        val = val[1:end] if end > 0 else val[1:]
    elif val[:1] == '"':
        m = re.match(r'"((?:[^"\\]|\\.)*)"', val)
        val = re.sub(r'\\(["\\])', r"\1", m.group(1)) if m else val[1:]
    else:
        val = re.split(r"\s#", val, maxsplit=1)[0].strip()
    return (key, val) if allowed_key(key) else None


def read(path: str = ENV_PATH) -> dict[str, str]:
    env: dict[str, str] = {}
    try:
        with open(path, encoding="utf-8") as fh:
            for line in fh:
                kv = parse_line(line)
                if kv:
                    env[kv[0]] = kv[1]
    except FileNotFoundError:
        pass
    return env


def format_line(key: str, value: str) -> str:
    return f"{key}={value}\n" if _PLAIN.match(value) else f"{key}='{value}'\n"


def write(updates: dict[str, str], path: str = ENV_PATH) -> None:
    """Replace the given keys in place (comments and other keys kept), append new ones."""
    for k, v in updates.items():  # never let a caller put a second line or a bad name into the file
        if not allowed_key(k) or bad_value(v):
            raise ValueError(f"refusing to write {k!r}")
    try:
        with open(path, encoding="utf-8") as fh:
            lines = fh.readlines()
    except FileNotFoundError:
        lines = []
    out, written = [], set()
    for line in lines:
        kv = parse_line(line)
        if kv and kv[0] in updates:
            out.append(format_line(kv[0], updates[kv[0]]))
            written.add(kv[0])
        else:
            out.append(line if line.endswith("\n") else line + "\n")
    out += [format_line(k, v) for k, v in updates.items() if k not in written]
    # In place, not rename: the file is a single-file bind mount, so a rename would not reach the host.
    # r+ and truncate after one write, so a crash never leaves an empty file (shortcut: not atomic; a
    # crash mid-write can still leave a mix of old and new text, which rename could prevent off a bind mount).
    try:
        fh = open(path, "r+", encoding="utf-8")
    except FileNotFoundError:
        fh = open(path, "w", encoding="utf-8")
    with fh:
        fh.write("".join(out))
        fh.truncate()
        fh.flush()
        os.fsync(fh.fileno())


def apply(environ, env: dict[str, str]) -> None:
    """Load into environ; a blank KEY= means unset (program default), also undoing compose's env_file copy of it."""
    for key, val in env.items():
        if val:
            environ[key] = val
        else:
            environ.pop(key, None)


if __name__ == "__main__":
    apply(os.environ, read())
    os.execvp(sys.argv[1], sys.argv[1:])
