"""Chequeo diario de salud del conjunto de repos de ~/code -- complementa a
heartbeat.py/check.py (que vigilan "¿está vivo?") con "¿está al día y sano?":
dependencias desactualizadas, tests rotos, trabajo sin subir, y el sitio
público en pie. Nace de un hallazgo real (11/12/2026): un fork de llama.cpp
lleva 834 commits sin actualizar sin que nadie lo notara hasta que hizo falta
a mano para probar un modelo nuevo.

Un informe diario por Telegram, no cinco avisos sueltos.
"""
import os
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

import httpx

# Mismo patrón que obsidian-ideas/skip_repos.txt: repos de terceros (forks
# vendorizados) cuyos tests no son responsabilidad de David, pero cuyo
# desfase de commits SÍ interesa vigilar (por eso no se excluyen del todo,
# solo de la parte de tests).
THIRD_PARTY_MARKERS = {"llama.cpp-tq3", "iteratr", "ec-su_axb35-linux", "agent-loops"}


@dataclass
class RepoStatus:
    name: str
    commits_behind: int | None = None   # None = sin remoto o no se pudo comprobar
    unpushed_days: int = 0              # 0 = nada sin subir
    tests: tuple[bool, str] | None = None  # None = no se detectaron tests
    error: str | None = None


def find_repos(base: Path) -> list[Path]:
    return sorted(p for p in base.iterdir() if p.is_dir() and (p / ".git").exists())


def _run(cmd: list[str], cwd: Path, timeout: int = 60) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=timeout)


def _default_branch(repo: Path) -> str | None:
    r = _run(["git", "symbolic-ref", "refs/remotes/origin/HEAD"], repo)
    if r.returncode != 0:
        return None
    return r.stdout.strip().rsplit("/", 1)[-1]


def check_commits_behind(repo: Path) -> int | None:
    r = _run(["git", "remote", "get-url", "origin"], repo)
    if r.returncode != 0 or not r.stdout.strip():
        return None
    try:
        _run(["git", "fetch", "--quiet"], repo, timeout=90)
    except subprocess.TimeoutExpired:
        return None
    branch = _default_branch(repo) or "main"
    r = _run(["git", "rev-list", "--count", f"HEAD..origin/{branch}"], repo)
    if r.returncode != 0:
        return None
    try:
        return int(r.stdout.strip())
    except ValueError:
        return None


def check_unpushed_days(repo: Path) -> int:
    branch = _default_branch(repo)
    if not branch:
        return 0
    r = _run(["git", "log", f"origin/{branch}..HEAD", "--format=%ct"], repo)
    if r.returncode != 0 or not r.stdout.strip():
        return 0
    timestamps = [int(line) for line in r.stdout.strip().splitlines() if line.strip()]
    if not timestamps:
        return 0
    import time
    oldest = min(timestamps)
    return int((time.time() - oldest) / 86400)


def check_tests(repo: Path) -> tuple[bool, str] | None:
    if repo.name in THIRD_PARTY_MARKERS:
        return None
    has_tests = (repo / "tests").is_dir() or any(repo.glob("test_*.py"))
    if not has_tests:
        return None
    # Solo se corre si el repo tiene su propio .venv -- sin eso no hay forma
    # fiable de saber con qué intérprete/dependencias se supone que corren
    # sus tests (visto en real: 4 falsos positivos en el primer chequeo,
    # incluido un repo sin ningún test de Python, solo scripts de bash).
    python = repo / ".venv" / "bin" / "python"
    if not python.exists():
        return None
    try:
        r = _run([str(python), "-m", "pytest", "-q"], repo, timeout=120)
    except (subprocess.TimeoutExpired, FileNotFoundError) as e:
        return False, f"no se pudo ejecutar: {e}"
    ok = r.returncode == 0
    ultima_linea = (r.stdout.strip().splitlines() or [""])[-1]
    return ok, ultima_linea


def check_repo(repo: Path) -> RepoStatus:
    status = RepoStatus(name=repo.name)
    try:
        status.commits_behind = check_commits_behind(repo)
        status.unpushed_days = check_unpushed_days(repo)
        status.tests = check_tests(repo)
    except Exception as e:
        status.error = str(e)
    return status


def check_site(url: str, timeout: float = 10) -> bool:
    try:
        r = httpx.get(url, timeout=timeout, follow_redirects=True)
        return r.status_code < 400
    except httpx.HTTPError:
        return False


UNPUSHED_ALERT_DAYS = 3


def build_report(code_dir: Path, site_checks: dict[str, str]) -> str:
    repos = find_repos(code_dir)
    statuses = [check_repo(r) for r in repos]

    problemas = []
    for s in statuses:
        if s.error:
            problemas.append(f"⚠️ {s.name}: error comprobando el repo ({s.error})")
            continue
        if s.commits_behind and s.commits_behind > 0:
            problemas.append(f"📦 {s.name}: {s.commits_behind} commits detrás del remoto")
        if s.unpushed_days >= UNPUSHED_ALERT_DAYS:
            problemas.append(f"📤 {s.name}: trabajo sin subir desde hace {s.unpushed_days} días")
        if s.tests is not None and not s.tests[0]:
            problemas.append(f"🔴 {s.name}: tests en rojo — {s.tests[1]}")

    for name, url in site_checks.items():
        if not check_site(url):
            problemas.append(f"🔴 {name} no responde ({url})")

    if not problemas:
        return f"✅ Ecosistema sano — {len(repos)} repos revisados, todo al día."

    lines = [f"🔧 <b>Informe de ecosistema</b> ({len(repos)} repos revisados)"]
    lines.extend(problemas)
    return "\n".join(lines)


def send_telegram(token: str, chat_id: str, text: str) -> None:
    httpx.post(
        f"https://api.telegram.org/bot{token}/sendMessage",
        json={"chat_id": chat_id, "text": text, "parse_mode": "HTML"},
        timeout=10,
    )


def main() -> None:
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--code-dir", default=str(Path.home() / "code"))
    parser.add_argument("--site", action="append", default=[],
                         help="nombre=url, repetible, p. ej. --site 'espacio-latente=https://espacio-latente.com'")
    args = parser.parse_args()

    site_checks = {}
    for item in args.site:
        name, _, url = item.partition("=")
        if name and url:
            site_checks[name] = url

    report = build_report(Path(args.code_dir), site_checks)
    print(report)

    token = os.environ.get("WATCHDOG_TELEGRAM_TOKEN")
    chat_id = os.environ.get("WATCHDOG_TELEGRAM_CHAT_ID")
    if token and chat_id:
        send_telegram(token, chat_id, report)


if __name__ == "__main__":
    main()
