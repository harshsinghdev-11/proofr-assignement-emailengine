from __future__ import annotations

import json
import os
import random
import time
import shutil
import sys
from pathlib import Path
import smtplib
import socket
import string
import subprocess
from dataclasses import dataclass, field
from typing import Any

MAX_CHECKS_DEFAULT = 2


@dataclass
class EmailCheckResult:
    email: str
    reachable: str | None = None
    is_deliverable: bool | None = None
    is_catch_all: bool | None = None
    tool: str = "none"
    detail: str | None = None
    raw: dict[str, Any] = field(default_factory=dict)


@dataclass
class SmtpVerificationReport:
    enabled: bool = False
    tool: str = "none"
    accept_all: bool | None = None
    checks: list[dict] = field(default_factory=list)
    warning: str | None = None
    probes_used: int = 0
    probes_max: int = MAX_CHECKS_DEFAULT

    def to_dict(self) -> dict:
        return {
            "enabled": self.enabled,
            "tool": self.tool,
            "accept_all": self.accept_all,
            "checks": self.checks,
            "warning": self.warning,
            "probes_used": self.probes_used,
            "probes_max": self.probes_max,
        }


def _project_bin_dir() -> Path:
    # .../src/founder_finder/verify.py -> project root
    return Path(__file__).resolve().parents[2]


def _cie_binary() -> str | None:
    env = os.environ.get("FOUNDER_FINDER_CIE_PATH")
    if env and (os.path.isfile(env) or env.endswith(".cmd") or env.endswith(".ps1")):
        return env

    for name in (
        "check_if_email_exists.cmd",
        "check_if_email_exists.ps1",
        "check_if_email_exists.exe",
    ):
        p = _project_bin_dir() / "bin" / name
        if p.is_file():
            return str(p)

    for name in (
        "check_if_email_exists",
        "check-if-email-exists",
        "cie",
        "check_if_email_exists.exe",
        "check-if-email-exists.exe",
    ):
        path = shutil.which(name)
        if path:
            return path

    wsl_bin = os.environ.get("FOUNDER_FINDER_CIE_WSL", "~/.founder-finder/reacher/check_if_email_exists")
    if os.environ.get("FOUNDER_FINDER_CIE_USE_WSL", "").lower() in ("1", "true", "yes"):
        return f"wsl:{wsl_bin}"

    return None


def _parse_cie_stdout(raw: str) -> dict[str, Any]:
    raw = raw.strip()
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        pass
    start = raw.find("{")
    if start >= 0:
        try:
            return json.loads(raw[start:])
        except json.JSONDecodeError:
            pass
    return {}


def _cie_command(binary: str, email: str) -> tuple[list[str] | str, bool]:
    """Returns (command, use_shell)."""
    if binary.startswith("wsl:"):
        linux = binary.removeprefix("wsl:")
        return ["wsl", linux, email], False
    low = binary.lower()
    if low.endswith(".cmd") and sys.platform == "win32":
        return f'"{binary}" {email}', True
    if low.endswith(".ps1"):
        return ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", binary, email], False
    return [binary, email], False


def _run_cie(email: str, binary: str, timeout: float = 90.0) -> EmailCheckResult:
    result = EmailCheckResult(email=email, tool="check_if_email_exists")
    try:
        cmd, use_shell = _cie_command(binary, email)
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
            shell=use_shell,
        )
        data = _parse_cie_stdout(proc.stdout or proc.stderr or "")
        result.raw = data
        result.reachable = str(data.get("is_reachable") or "") or None
        smtp = data.get("smtp") or {}
        if isinstance(smtp, dict):
            if smtp.get("is_deliverable") is not None:
                result.is_deliverable = bool(smtp.get("is_deliverable"))
            if smtp.get("is_catch_all") is not None:
                result.is_catch_all = bool(smtp.get("is_catch_all"))
        if not result.reachable and proc.returncode != 0:
            result.detail = (proc.stderr or proc.stdout or "")[:300]
    except subprocess.TimeoutExpired:
        result.reachable = "unknown"
        result.detail = "check_if_email_exists timed out"
    except Exception as e:
        result.reachable = "unknown"
        result.detail = str(e)
    return result


def _smtp_rcpt_probe(email: str, mx_host: str, timeout: float = 12.0) -> EmailCheckResult:
    """Lightweight RCPT probe — often blocked; advisory only."""
    result = EmailCheckResult(email=email, tool="smtplib")
    domain = email.split("@", 1)[-1]
    try:
        with smtplib.SMTP(timeout=timeout) as smtp:
            smtp.connect(mx_host, 25)
            smtp.ehlo_or_helo_if_needed()
            smtp.mail("probe@founder-finder.local")
            code, msg = smtp.rcpt(email)
            result.raw = {"code": code, "message": msg.decode() if isinstance(msg, bytes) else str(msg)}
            if code in (250, 251):
                result.is_deliverable = True
                result.reachable = "risky"
            elif code in (550, 551, 553, 554):
                result.is_deliverable = False
                result.reachable = "invalid"
            else:
                result.reachable = "unknown"
                result.detail = f"SMTP code {code}"
    except (smtplib.SMTPException, socket.error, OSError) as e:
        result.reachable = "unknown"
        result.detail = str(e)[:300]
    return result


def _random_probe_email(domain: str) -> str:
    token = "".join(random.choices(string.ascii_lowercase + string.digits, k=12))
    return f"ff-probe-{token}@{domain}"


def pick_best_verified_email(report: SmtpVerificationReport) -> str | None:
    if report.accept_all:
        return None
    for chk in report.checks:
        if chk.get("purpose") != "candidate":
            continue
        if chk.get("is_deliverable") is True:
            return str(chk.get("email") or "").lower() or None
    return None


def verify_emails(
    domain: str,
    emails: list[str],
    *,
    mx_hosts: list[str] | None = None,
    max_checks: int = MAX_CHECKS_DEFAULT,
    allow_smtp_fallback: bool | None = None,
    probe_delay_seconds: float = 0.0,
) -> SmtpVerificationReport:
    report = SmtpVerificationReport(
        enabled=True,
        probes_max=max_checks,
    )
    if allow_smtp_fallback is None:
        allow_smtp_fallback = os.environ.get("FOUNDER_FINDER_SMTP_PROBE", "").lower() in (
            "1",
            "true",
            "yes",
        )

    unique: list[str] = []
    seen_addrs: set[str] = set()
    for e in emails:
        el = e.lower().strip()
        if el and "@" in el and el not in seen_addrs:
            seen_addrs.add(el)
            unique.append(el)
    to_check = unique if max_checks < 1 else unique[:max_checks]
    if not to_check:
        report.enabled = False
        report.warning = "no addresses to verify"
        return report

    binary = _cie_binary()
    if binary:
        report.tool = "check_if_email_exists"
    elif allow_smtp_fallback and mx_hosts:
        report.tool = "smtplib"
        report.warning = "Using SMTP RCPT probe (advisory). Run scripts/install-reacher.ps1 for Reacher."
    else:
        report.enabled = False
        report.tool = "none"
        report.warning = (
            "Reacher not found. On Windows run: .\\scripts\\install-reacher.ps1 "
            "(or set FOUNDER_FINDER_CIE_PATH). Fallback: FOUNDER_FINDER_SMTP_PROBE=1"
        )
        return report

    # Catch-all probe uses one slot when we have room and a candidate to validate
    domain_host = domain.lower().removeprefix("www.").split("/")[0]
    probes_left = max_checks
    rnd = _random_probe_email(domain_host)
    if probes_left > 0 and len(to_check) >= 1 and binary:
        rnd_result = _run_cie(rnd, binary)
        probes_left -= 1
        report.probes_used += 1
        if rnd_result.is_catch_all is True:
            report.accept_all = True
        elif rnd_result.is_deliverable is True and rnd_result.is_catch_all is None:
            # Random address accepted — likely catch-all unless Reacher omitted the flag
            report.accept_all = True
        report.checks.append(
            {
                "email": rnd,
                "purpose": "catch_all_probe",
                "reachable": rnd_result.reachable,
                "is_deliverable": rnd_result.is_deliverable,
                "is_catch_all": rnd_result.is_catch_all,
                "tool": rnd_result.tool,
                "detail": rnd_result.detail,
            }
        )

    for email in to_check:
        if probes_left <= 0:
            break
        if probe_delay_seconds > 0 and report.probes_used > 0:
            time.sleep(probe_delay_seconds)
        if binary:
            chk = _run_cie(email, binary)
        elif mx_hosts:
            chk = _smtp_rcpt_probe(email, mx_hosts[0])
        else:
            break
        probes_left -= 1
        report.probes_used += 1
        report.checks.append(
            {
                "email": email,
                "purpose": "candidate",
                "reachable": chk.reachable,
                "is_deliverable": chk.is_deliverable,
                "is_catch_all": chk.is_catch_all,
                "tool": chk.tool,
                "detail": chk.detail,
            }
        )

    if report.accept_all:
        report.warning = (report.warning or "") + " Domain appears accept-all; do not trust inferred emails."

    return report