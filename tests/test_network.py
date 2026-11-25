from pathlib import Path
from fastapi.testclient import TestClient


def test_connection_uses_gateway_adapter_and_real_port(tmp_path):
    from tmb.app import create_app
    from tmb.network import connection_info
    adapters = [{'name':'VPN','ip':'10.77.1.2','gateway':False},
                {'name':'Ethernet','ip':'192.168.1.121','gateway':True}]
    info = connection_info(8123, adapters)
    assert info['addresses'][0]['url'] == 'http://192.168.1.121:8123/'
    assert info['local_url'] == 'http://127.0.0.1:8123/'
    root = Path(__file__).resolve().parents[1]
    app = create_app(root / 'Data', tmp_path / 'game.sqlite3', port=8123,
                     adapters_provider=lambda: adapters)
    with TestClient(app) as client:
        assert client.get('/api/connection').json() == info
        qr = client.get('/api/connection/qr',params={'ip':'192.168.1.121'})
        assert qr.status_code == 200 and '<svg' in qr.text
        assert qr.headers['content-type'].startswith('image/svg+xml')
        assert client.get('/api/connection/qr',params={'ip':'evil.example'}).status_code == 422


def test_no_network_does_not_offer_loopback_as_join_address():
    from tmb.network import connection_info
    info = connection_info(8000, [])
    assert info['addresses'] == []
    assert info['local_url'] == 'http://127.0.0.1:8000/'


def test_preferred_gateway_uses_effective_route_metric():
    from tmb.network import connection_info
    info = connection_info(8000,[
        {'name':'Ethernet','ip':'192.168.1.2','gateway':True,'metric':100},
        {'name':'WiFi','ip':'192.168.2.2','gateway':True,'metric':25},
    ])
    assert info['addresses'][0]['ip'] == '192.168.2.2'
    assert len(info['addresses']) == 2
