"""Exercise the PowerShell entry point without installing packages or starting a game."""
import json
import shutil
import subprocess
import sys
import venv
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.skipif(sys.platform != 'win32', reason='Windows launcher')
@pytest.mark.parametrize('exit_code', [0, 7])
@pytest.mark.parametrize('arguments, expected', [
    ([], ['--port', '8000']),
    (['-Port', '8123', '-NoBrowser'], ['--port', '8123', '--no-browser']),
])
def test_powershell_uses_shared_launcher_and_preserves_arguments_and_exit_status(
        tmp_path, monkeypatch, exit_code, arguments, expected):
    project = tmp_path / 'project with spaces'
    project.mkdir()
    shutil.copyfile(ROOT / 'start.ps1', project / 'start.ps1')
    # A prepared environment without pip must still reach the shared launcher.
    venv.EnvBuilder(with_pip=False).create(project / 'venv')
    (project / 'serve_game.py').write_text(
        'import json, pathlib, sys\n'
        'pathlib.Path("invocation.json").write_text(json.dumps({\n'
        '    "args": sys.argv[1:], "cwd": str(pathlib.Path.cwd())}))\n'
        f'sys.exit({exit_code})\n', encoding='utf-8')
    monkeypatch.setenv('PIP_NO_INDEX', '1')
    result = subprocess.run(
        ['powershell.exe', '-NoProfile', '-ExecutionPolicy', 'Bypass',
         '-File', str(project / 'start.ps1'), *arguments],
        cwd=tmp_path, capture_output=True, text=True, timeout=20)
    assert result.returncode == exit_code, result.stderr
    invocation = json.loads((project / 'invocation.json').read_text())
    assert invocation == {'args': expected, 'cwd': str(project)}
    assert not result.stderr.strip()
