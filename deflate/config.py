"""Project configuration: technical-term whitelist and per-rule settings.

A config is a JSON file named ``.deflate.json``. It is read from the input
file's directory when it exists, or passed explicitly with ``--config``.

    {
      "deflate": {"ignore": ["R14"], "min_severity": "warn"},
      "rules": {
        "R15": {"enabled": false},
        "R13": {"severity": "warn"}
      },
      "whitelist": {"terms": ["leverage", "novel", "key factor"]}
    }

``deflate.ignore`` switches rules off entirely; ``rules.<ID>.enabled = false``
does the same per rule, and ``rules.<ID>.severity`` raises or lowers one rule.
``whitelist.terms`` are matched against the text a rule matched: a whitelisted
term is never replaced and never flagged.

Matching is case-insensitive and exact on the matched text, so a whitelisted
term only silences the span the rule matched, not the whole sentence.
"""

from __future__ import annotations

import os
import json
from dataclasses import dataclass, field

CONFIG_NAME = ".deflate.json"

SEVERITIES = ("error", "warn", "info")


@dataclass
class Config:
    path: str | None = None
    ignore: set[str] = field(default_factory=set)
    min_severity: str | None = None
    severity: dict[str, str] = field(default_factory=dict)
    disabled: set[str] = field(default_factory=set)
    whitelist: set[str] = field(default_factory=set)

    # -- queries ---------------------------------------------------------
    def enabled(self, rule_id: str) -> bool:
        return rule_id not in self.ignore and rule_id not in self.disabled

    def severity_of(self, rule_id: str, default: str) -> str:
        return self.severity.get(rule_id, default)

    def whitelisted(self, text: str) -> bool:
        return text.strip().lower() in self.whitelist


def parse(data: dict, path: str | None = None) -> Config:
    """Build a Config from already-parsed TOML data."""
    cfg = Config(path=path)
    top = data.get("deflate", {})
    if not isinstance(top, dict):
        raise ValueError("[deflate] must be a table")
    for rid in top.get("ignore", []) or []:
        cfg.ignore.add(str(rid).strip().upper())
    ms = top.get("min_severity")
    if ms is not None:
        ms = str(ms).lower()
        if ms not in SEVERITIES:
            raise ValueError(f"min_severity must be one of {', '.join(SEVERITIES)}")
        cfg.min_severity = ms
    rules = data.get("rules", {}) or {}
    if not isinstance(rules, dict):
        raise ValueError("[rules] must be a table")
    for rid, opts in rules.items():
        rid = str(rid).strip().upper()
        if not isinstance(opts, dict):
            raise ValueError(f"[rules.{rid}] must be a table")
        if "enabled" in opts and not bool(opts["enabled"]):
            cfg.disabled.add(rid)
        if "severity" in opts:
            sev = str(opts["severity"]).lower()
            if sev not in SEVERITIES:
                raise ValueError(f"[rules.{rid}] severity must be one of {', '.join(SEVERITIES)}")
            cfg.severity[rid] = sev
    wl = data.get("whitelist", {}) or {}
    if not isinstance(wl, dict):
        raise ValueError("[whitelist] must be a table")
    for term in wl.get("terms", []) or []:
        term = str(term).strip()
        if term:
            cfg.whitelist.add(term.lower())
    return cfg


def load(path: str) -> Config:
    with open(path, "r", encoding="utf-8") as fh:
        data = json.load(fh)
    if not isinstance(data, dict):
        raise ValueError("the config must be a JSON object")
    return parse(data, path)


def discover(input_path: str) -> str | None:
    """Return the config file that applies to this input, if any."""
    directory = os.path.dirname(os.path.abspath(input_path))
    candidate = os.path.join(directory, CONFIG_NAME)
    return candidate if os.path.isfile(candidate) else None
