import pytest
from core.dominio_utils import dominio_seguro


def test_normaliza_a_minusculas():
    assert dominio_seguro("Example-Valido.COM") == "example-valido.com"


def test_rechaza_vacio():
    with pytest.raises(ValueError):
        dominio_seguro("")


def test_rechaza_con_salto_de_linea():
    with pytest.raises(ValueError):
        dominio_seguro("example.com\n.evil.com")


def test_rechaza_guion_al_inicio():
    with pytest.raises(ValueError):
        dominio_seguro("-example.com")


def test_acepta_punycode():
    assert dominio_seguro("xn--mnchen-3ya.de") == "xn--mnchen-3ya.de"
