"""Self-check mínimo del informe de ecosistema (mockeado, sin red ni git real)."""
from pathlib import Path
from unittest.mock import patch

from svc_watchdog.ecosystem import RepoStatus, build_report, check_tests


def test_check_tests_sin_carpeta_tests_devuelve_none(tmp_path):
    assert check_tests(tmp_path) is None


def test_check_tests_sin_venv_propio_no_se_ejecuta(tmp_path):
    # Sin .venv no hay forma fiable de saber con qué intérprete correr los
    # tests -- mejor no comprobar que dar un falso positivo (visto en real).
    (tmp_path / "test_algo.py").write_text("def test_x(): assert True\n")
    assert check_tests(tmp_path) is None


def test_check_tests_con_venv_propio_se_ejecuta(tmp_path):
    (tmp_path / "test_algo.py").write_text("def test_x(): assert True\n")
    (tmp_path / ".venv" / "bin").mkdir(parents=True)
    (tmp_path / ".venv" / "bin" / "python").touch()
    with patch("svc_watchdog.ecosystem._run") as run:
        run.return_value.returncode = 0
        run.return_value.stdout = "1 passed in 0.01s"
        ok, resumen = check_tests(tmp_path)
    assert ok is True
    assert "passed" in resumen


def test_build_report_todo_sano(tmp_path):
    repo = tmp_path / "repo-a"
    repo.mkdir()
    (repo / ".git").mkdir()
    with patch("svc_watchdog.ecosystem.check_repo") as check_repo, \
         patch("svc_watchdog.ecosystem.check_site", return_value=True):
        check_repo.return_value = RepoStatus(name="repo-a")
        report = build_report(tmp_path, {"espacio-latente": "https://espacio-latente.com"})
    assert "✅" in report
    assert "1 repos revisados" in report


def test_build_report_detecta_problemas():
    with patch("svc_watchdog.ecosystem.find_repos", return_value=[Path("/x/repo-b")]), \
         patch("svc_watchdog.ecosystem.check_repo") as check_repo, \
         patch("svc_watchdog.ecosystem.check_site", return_value=False):
        check_repo.return_value = RepoStatus(name="repo-b", commits_behind=834, unpushed_days=5,
                                              tests=(False, "2 failed"))
        report = build_report(Path("/x"), {"espacio-latente": "https://espacio-latente.com"})
    assert "834 commits" in report
    assert "5 días" in report
    assert "tests en rojo" in report
    assert "espacio-latente no responde" in report
