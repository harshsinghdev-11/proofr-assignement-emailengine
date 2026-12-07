from __future__ import annotations

import re
import subprocess
import tempfile
from pathlib import Path

from founder_finder.emails import PublishedEmail
from founder_finder.knowledge import GitLogHint, KnowledgeBundle

IGNORED_GIT_EMAILS = ("noreply.github.com", "users.noreply.github.com")


def harvest_github_git(
    bundle: KnowledgeBundle,
    domain: str,
    founder_name: str,
    github_org: str,
) -> tuple[list[PublishedEmail], list[str]]:
    errors: list[str] = []
    emails: list[PublishedEmail] = []
    org = (github_org or "").strip().strip("/")
    if not org:
        return emails, errors

    repo_url = f"https://github.com/{org}.git"
    source = f"https://github.com/{org}"

    with tempfile.TemporaryDirectory(prefix="ff-git-") as tmpdir:
        target = Path(tmpdir) / "repo"
        try:
            subprocess.run(
                ["git", "clone", "--depth", "50", repo_url, str(target)],
                check=True,
                capture_output=True,
                timeout=120,
            )
        except (subprocess.SubprocessError, FileNotFoundError) as e:
            errors.append(f"git_clone:{e}")
            return emails, errors

        try:
            out = subprocess.run(
                ["git", "log", "--format=%ae|%an", "-n", "200"],
                cwd=target,
                check=True,
                capture_output=True,
                text=True,
                timeout=60,
            )
        except subprocess.SubprocessError as e:
            errors.append(f"git_log:{e}")
            return emails, errors

        dom = domain.lower().removeprefix("www.")
        founder_l = founder_name.lower()

        for line in out.stdout.splitlines():
            if "|" not in line:
                continue
            email, author = line.split("|", 1)
            email = email.strip().lower()
            author = author.strip()
            if "@" not in email:
                continue
            if any(skip in email for skip in IGNORED_GIT_EMAILS):
                continue
            addr_dom = email.split("@", 1)[1]
            if addr_dom != dom and not addr_dom.endswith("." + dom):
                continue
            bundle.git_hints.append(GitLogHint(email=email, author=author, source_url=source))
            name_match = founder_l in author.lower() or all(
                p in author.lower() for p in founder_l.split()[:2]
            )
            snippet = f"git log author {author} <{email}>"
            pe = PublishedEmail(
                email=email,
                source_url=source,
                snippet=snippet,
                on_domain=True,
                is_generic=False,
                personal_risk=False,
            )
            if name_match:
                emails.append(pe)

    return emails, errors