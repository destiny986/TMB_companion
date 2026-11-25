"""Run the companion on this PC and advertise its LAN addresses."""
import argparse
from pathlib import Path
import socket
import threading
import webbrowser

ROOT = Path(__file__).resolve().parent


def main():
    parser = argparse.ArgumentParser(description='Too Many Bones — локальный компаньон')
    parser.add_argument('--port', type=int, default=8000, help='TCP порт (по умолчанию 8000)')
    parser.add_argument('--no-browser', action='store_true', help='Не открывать браузер на ПК')
    parser.add_argument('--db', type=Path, default=ROOT / 'instance' / 'game.sqlite3', help='Файл сохранения')
    parser.add_argument('--data', type=Path, default=ROOT / 'Data', help='Каталог карт')
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error('Порт должен быть от 1 до 65535.')
    try:
        with socket.socket() as probe:
            probe.bind(('0.0.0.0', args.port))
    except OSError:
        parser.error(f'Порт {args.port} занят или недоступен. Укажите другой через --port.')
    import uvicorn
    from tmb.app import create_app
    from tmb.network import connection_info, discover_adapters
    adapters = discover_adapters()
    info = connection_info(args.port, adapters)
    try:
        app = create_app(args.data.resolve(), args.db.resolve(), args.port, lambda: adapters)
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    print('\nTMB Companion', flush=True)
    print('PC: ' + info['local_url'], flush=True)
    for address in info['addresses']:
        print(f"LAN ({address['name']}): {address['url']}", flush=True)
    if not info['addresses']:
        print('LAN address not found. Connect this PC to the local network.', flush=True)
    print('Stop: Ctrl+C\n', flush=True)
    if not args.no_browser:
        timer = threading.Timer(1, webbrowser.open, args=(info['local_url'],))
        timer.daemon = True
        timer.start()
    uvicorn.run(app, host='0.0.0.0', port=args.port, workers=1, ws='websockets-sansio', log_level='warning')


if __name__ == '__main__':
    main()
