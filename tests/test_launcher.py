from pathlib import Path
import subprocess
import sys
import venv

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.skipif(sys.platform != 'win32',reason='Windows launcher')
@pytest.mark.parametrize('installed',[True,False])
def test_actual_powershell_dependency_probe_never_requires_network(tmp_path,installed):
    interpreter = Path(sys.executable)
    if not installed:
        venv.EnvBuilder(with_pip=False).create(tmp_path / 'empty')
        interpreter = tmp_path / 'empty' / 'Scripts' / 'python.exe'
    # Execute just the dependency probe, not the policy-blocked .ps1 file.
    probe = next(line for line in (ROOT / 'start.ps1').read_text(encoding='utf-8').splitlines()
                 if line.startswith('& $tmbPython -c'))
    script = "$ErrorActionPreference='Stop'; $tmbPython='" + str(interpreter).replace("'","''") + "'; " + probe + '; exit $LASTEXITCODE'
    result = subprocess.run(['powershell.exe','-NoProfile','-Command',script],capture_output=True,text=True,timeout=20)
    assert result.returncode == (0 if installed else 1),result.stderr
    assert not result.stderr.strip()
