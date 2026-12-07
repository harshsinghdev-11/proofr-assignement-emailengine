from __future__ import annotations

import httpx


def mx_lookup(domain: str, timeout: float = 10.0) -> dict:
    """MX check via DNS-over-HTTPS (no extra system deps)."""
    host = domain.lower().removeprefix("www.").split("/")[0]
    out: dict = {"ok": False, "hosts": []}
    try:
        resp = httpx.get(
            "https://cloudflare-dns.com/dns-query",
            params={"name": host, "type": "MX"},
            headers={"accept": "application/dns-json"},
            timeout=timeout,
        )
        resp.raise_for_status()
        data = resp.json()
    except Exception as e:
        out["error"] = str(e)
        return out

    answers = data.get("Answer") or []
    hosts: list[str] = []
    for ans in answers:
        if not isinstance(ans, dict):
            continue
        raw = str(ans.get("data") or "")
        # priority host.
        parts = raw.split()
        mx_host = parts[-1].rstrip(".") if parts else raw.rstrip(".")
        if mx_host:
            hosts.append(mx_host)

    out["hosts"] = sorted(set(hosts))
    out["ok"] = bool(hosts)
    return out