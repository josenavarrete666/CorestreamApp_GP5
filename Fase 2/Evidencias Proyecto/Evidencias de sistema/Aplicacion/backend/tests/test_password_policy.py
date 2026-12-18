import pytest

from app.password_policy import password_problem


@pytest.mark.parametrize("password", ["Clave-Nueva1!", "Aa1!aaaa", "X" * 60 + "y1!" + "z" * 60])
def test_contrasenas_validas(password):
    assert password_problem(password) is None


@pytest.mark.parametrize(
    "password",
    ["corta1!", "sinmayuscula1!", "SINMINUSCULA1!", "SinNumeros!!", "SinSimbolo123", "Aa1!" + "a" * 130],
)
def test_contrasenas_rechazadas(password):
    assert password_problem(password)
