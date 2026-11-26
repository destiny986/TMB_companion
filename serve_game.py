"""Prepare a local environment and run the game in the caller's terminal."""
from pathlib import Path
import json
import subprocess
import sys

ROOT = Path(__file__).resolve().parent


def requirements_satisfied(python: Path, requirements: Path) -> bool:
    pins = []
    for line in requirements.read_text(encoding='utf-8-sig').splitlines():
        line = line.strip()
        if line and not line.startswith('#'):
            name, separator, version = line.partition('==')
            if not separator or not name or not version:
                raise RuntimeError(f'Expected a pinned dependency in {requirements}: {line}')
            pins.append((name, version))
    probe = (
        'import importlib.metadata as m,json,sys\n'
        'try: ready=all(m.version(name)==version for name,version in json.loads(sys.argv[1]))\n'
        'except m.PackageNotFoundError: ready=False\n'
        'sys.exit(0 if ready else 1)\n'
    )
    result = subprocess.run([str(python), '-c', probe, json.dumps(pins)],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return result.returncode == 0


def prepare_environment(root: Path) -> Path:
    environment = root / 'venv'
    python = environment / ('Scripts/python.exe' if sys.platform == 'win32' else 'bin/python')
    if not python.is_file():
        print('[serve_game] Creating the Python environment...', flush=True)
        subprocess.check_call([sys.executable, '-m', 'venv', str(environment)])
    requirements = root / 'requirements.txt'
    if not requirements_satisfied(python, requirements):
        print('[serve_game] Installing the required dependencies...', flush=True)
        pip = subprocess.run([str(python), '-m', 'pip', '--version'],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if pip.returncode:
            subprocess.check_call([str(python), '-m', 'ensurepip', '--upgrade'])
        subprocess.check_call([str(python), '-m', 'pip', '--disable-pip-version-check',
                               'install', '-r', str(requirements)], cwd=root)
        subprocess.check_call([str(python), '-m', 'pip', 'check'], cwd=root)
    return python


def run(root: Path, arguments: list[str]) -> int:
    if sys.version_info < (3, 11):
        raise RuntimeError('Python 3.11 or newer is required.')
    python = prepare_environment(root)
    return subprocess.call([str(python), str(root / 'main.py'), *arguments], cwd=root)


def main() -> int:
    try:
        return run(ROOT, sys.argv[1:])
    except KeyboardInterrupt:
        return 130
    except (OSError, RuntimeError, subprocess.CalledProcessError) as exc:
        print(f'[serve_game] Startup failed: {exc}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
