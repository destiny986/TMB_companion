import ipaddress
import json
import socket
import subprocess
import sys


def discover_adapters():
    adapters = []
    if sys.platform == 'win32':
        script = ("[Console]::OutputEncoding=[System.Text.Encoding]::UTF8; "
                  "$routes=@(Get-NetRoute -AddressFamily IPv4 -DestinationPrefix '0.0.0.0/0' -ErrorAction SilentlyContinue); "
                  "@(Get-NetIPConfiguration | Where-Object { $_.NetAdapter.Status -eq 'Up' } | "
                  "ForEach-Object { $cfg=$_; "
                  "$metric=($routes | Where-Object InterfaceIndex -eq $cfg.InterfaceIndex | "
                  "ForEach-Object { $_.RouteMetric + $_.InterfaceMetric } | Measure-Object -Minimum).Minimum; "
                  "foreach($addr in $_.IPv4Address) { "
                  "[pscustomobject]@{name=$cfg.InterfaceAlias;ip=$addr.IPAddress;"
                  "gateway=[bool]$cfg.IPv4DefaultGateway;metric=if($null -ne $metric){[int]$metric}else{2147483647}} } }) | ConvertTo-Json -Compress")
        try:
            result = subprocess.run(['powershell.exe', '-NoProfile', '-Command', script],
                                    capture_output=True, timeout=10, creationflags=subprocess.CREATE_NO_WINDOW)
            if result.returncode == 0:
                parsed = json.loads(result.stdout.decode('utf-8-sig'))
                adapters = parsed if isinstance(parsed, list) else [parsed] if parsed else []
        except (OSError, subprocess.TimeoutExpired, ValueError):
            pass
    if not adapters:
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
                # UDP connect selects a route; no packet or internet request is sent.
                sock.connect(('192.0.2.1', 9))
                adapters = [{'name':'Локальная сеть', 'ip':sock.getsockname()[0], 'gateway':True}]
        except OSError:
            pass
    return adapters


def connection_info(port, adapters):
    addresses, seen = [], set()
    for adapter in sorted(adapters, key=lambda a: (not a.get('gateway', False), a.get('metric', 2147483647))):
        try:
            ip = ipaddress.IPv4Address(adapter['ip'])
        except (ValueError, KeyError):
            continue
        if ip.is_loopback or ip.is_unspecified or ip.is_link_local or str(ip) in seen:
            continue
        seen.add(str(ip))
        addresses.append({'name':adapter['name'], 'ip':str(ip), 'url':f'http://{ip}:{port}/'})
    return {'local_url':f'http://127.0.0.1:{port}/', 'addresses':addresses}
