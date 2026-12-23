"""Configuration helpers for the portable package; no I/O at import time."""
import fnmatch
import ipaddress
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))


class ConfigurationError(RuntimeError):
    """An operation needs a setting that is missing or malformed."""


def require_setting(value, name):
    if not isinstance(value, str) or not value.strip():
        raise ConfigurationError("Configuration error: set %s; see the configuration guide." % name)
    return value


def left_out(path):
    """The list of folders and files that never go in. No list, no run.

    A missing, unreadable or empty list stops everything, because "nothing is
    private" should never be a typo. To leave nothing out on purpose, the list
    has to say so: one line that reads NOTHING."""
    require_setting(path, "MEMORY_EXCLUDE_FILE")
    try:
        with open(path, encoding="utf-8") as fh:
            lines = fh.read().splitlines()
    except FileNotFoundError as e:
        raise ConfigurationError("The list of folders to leave out isn't there. MEMORY_EXCLUDE_FILE has to "
                                 "point to it. Nothing was read or changed.") from e
    except (OSError, UnicodeError) as e:
        raise ConfigurationError("The list of folders to leave out can't be read (%s). Check MEMORY_EXCLUDE_FILE. "
                                 "Nothing was read or changed." % (getattr(e, "strerror", None) or "not text")) from e
    rules = [line.split("#", 1)[0].strip().replace("\\", "/").lstrip("/").casefold() for line in lines]
    rules = [rule for rule in rules if rule]
    if not rules:
        raise ConfigurationError("The list of folders to leave out is empty. If nothing should be left out, put "
                                 "the one word NOTHING in it. Nothing was read or changed.")
    return [] if rules == ["nothing"] else rules


def is_left_out(rel, rules):
    """Rules can only take things out, and they apply in both roots."""
    local = rel.removeprefix("canon/").casefold()
    for rule in rules:
        target = rel.casefold() if rule.startswith("canon/") else local
        if rule.endswith("/"):
            if target == rule[:-1] or target.startswith(rule):
                return True
        elif "/" in rule:
            if fnmatch.fnmatchcase(target, rule):
                return True
        elif any(fnmatch.fnmatchcase(part, rule) for part in target.split("/")):
            return True
    return False


def run(main):
    """Start a script. A missing or wrong setting ends it with one plain line."""
    try:
        main()
    except ConfigurationError as e:
        sys.exit("Stopped. %s" % e)


def configured_command(name, default):
    raw = os.environ.get(name, "").strip()
    if not raw:
        return list(default)
    try:
        args = json.loads(raw)
    except (ValueError, TypeError) as e:
        raise ConfigurationError("%s must be a JSON array of command arguments." % name) from e
    if (not isinstance(args, list) or not args
            or any(not isinstance(x, str) or not x or "\0" in x for x in args)):
        raise ConfigurationError("%s must be a nonempty JSON array of nonempty strings." % name)
    return args


def psql_command(default_user, csv=False, tuples=False):
    command = configured_command("MEMORY_PSQL_CMD", [
        "docker", "compose", "-f", os.path.join(HERE, "docker-compose.yml"),
        "-p", "estate-memory-demo", "exec", "-T", "db", "psql",
    ])
    user = os.environ.get("MEMORY_DB_USER", default_user)
    database = os.environ.get("MEMORY_DB_NAME", "memory")
    require_setting(user, "MEMORY_DB_USER")
    require_setting(database, "MEMORY_DB_NAME")
    args = command + ["-U", user, "-d", database, "-q", "-v", "ON_ERROR_STOP=1"]
    if csv:
        args.append("--csv")
    if tuples:
        args.append("-t")
    return args


def require_loopback(host):
    try:
        allowed = host == "localhost" or ipaddress.ip_address(host).is_loopback
    except ValueError:
        allowed = False
    if not allowed:
        raise ConfigurationError("MEMORY_MCP_HOST must be a loopback address; use a secured proxy for remote access.")


def optional_public_host(value):
    """Allow an empty proxy name or one explicit DNS hostname, never a wildcard."""
    value = value.strip()
    if not value:
        return ""
    labels = value.split(".")
    if (len(value) > 253 or any(not label or len(label) > 63
            or label.startswith("-") or label.endswith("-")
            or not re.fullmatch(r"[A-Za-z0-9-]+", label) for label in labels)):
        raise ConfigurationError("MEMORY_MCP_PUBLIC_HOST must be one hostname without a scheme, port or wildcard.")
    return value
