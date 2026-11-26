from pathlib import Path
import importlib.util
import json
import os
import sys
import zipfile

import pytest

ROOT = Path(__file__).resolve().parents[1]


def load_launcher():
    spec = importlib.util.spec_from_file_location('serve_game',ROOT / 'serve_game.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def local_project(tmp_path,monkeypatch):
    project = tmp_path / 'project with spaces'
    project.mkdir()
    wheels = tmp_path / 'wheels'
    wheels.mkdir()
    wheel = wheels / 'tmb_bootstrap_test-1.0.0-py3-none-any.whl'
    with zipfile.ZipFile(wheel,'w') as package:
        package.writestr('tmb_bootstrap_test/__init__.py','VALUE = 1\n')
        metadata = 'tmb_bootstrap_test-1.0.0.dist-info/'
        package.writestr(metadata+'METADATA','Metadata-Version: 2.1\nName: tmb-bootstrap-test\nVersion: 1.0.0\n')
        package.writestr(metadata+'WHEEL','Wheel-Version: 1.0\nGenerator: test\nRoot-Is-Purelib: true\nTag: py3-none-any\n')
        package.writestr(metadata+'RECORD','')
    (project / 'requirements.txt').write_text('tmb-bootstrap-test==1.0.0\n',encoding='utf-8')
    monkeypatch.setenv('PIP_NO_INDEX','1')
    monkeypatch.setenv('PIP_FIND_LINKS',str(wheels))
    monkeypatch.setenv('PIP_DISABLE_PIP_VERSION_CHECK','1')
    return project


def test_fresh_environment_installs_dependencies_and_reuses_offline(tmp_path,monkeypatch):
    launcher = load_launcher()
    project = local_project(tmp_path,monkeypatch)
    python = launcher.prepare_environment(project)
    assert python.is_file()
    assert launcher.requirements_satisfied(python,project / 'requirements.txt')
    (project / 'requirements.txt').write_text('tmb-bootstrap-test==2.0.0\n',encoding='utf-8')
    assert not launcher.requirements_satisfied(python,project / 'requirements.txt')
    (project / 'requirements.txt').write_text('tmb-bootstrap-test==1.0.0\n',encoding='utf-8')
    # A prepared launch must not need pip, even with no package index available.
    packages = project / 'venv' / ('Lib/site-packages' if os.name == 'nt' else f'lib/python{sys.version_info.major}.{sys.version_info.minor}/site-packages')
    (packages / 'pip').rename(packages / 'pip-disabled')
    assert launcher.prepare_environment(project) == python


def test_launcher_forwards_arguments_cwd_and_exit_status(tmp_path,monkeypatch):
    launcher = load_launcher()
    project = local_project(tmp_path,monkeypatch)
    (project / 'main.py').write_text(
        'import sys,json,pathlib\n'
        'pathlib.Path("invocation.json").write_text(json.dumps({"args":sys.argv[1:],"cwd":str(pathlib.Path.cwd()),"python":sys.executable}))\n'
        'sys.exit(7)\n',encoding='utf-8')
    result = launcher.run(project,['--port','8123','--no-browser'])
    assert result == 7
    invocation = json.loads((project / 'invocation.json').read_text())
    assert invocation['args'] == ['--port','8123','--no-browser']
    assert Path(invocation['cwd']) == project
    assert Path(invocation['python']).parent.parent == project / 'venv'
