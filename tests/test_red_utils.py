from core.red_utils import ip_es_publica


def test_rechaza_loopback():
    assert ip_es_publica("127.0.0.1") is False


def test_rechaza_red_privada():
    assert ip_es_publica("10.0.0.5") is False
    assert ip_es_publica("172.18.0.10") is False
    assert ip_es_publica("192.168.1.1") is False


def test_acepta_ip_publica():
    assert ip_es_publica("8.8.8.8") is True


def test_rechaza_valor_invalido():
    assert ip_es_publica("no-es-una-ip") is False
