import pytest

from app.password_policy import password_problem
from app.scripts import qa_users
from app.scripts.tool_target import ToolTargetError


@pytest.mark.parametrize("code", ["pruebas", "pruebas-qa", "qa", "qa-carga-1"])
def test_acepta_solo_empresas_de_pruebas(code):
    assert qa_users.ensure_test_company(code) == code


@pytest.mark.parametrize("code", [None, "", "corestream-demo", "acme-01", "qaz", "pruebasx", "mi-qa"])
def test_rechaza_empresas_que_no_son_de_pruebas(code):
    with pytest.raises(ToolTargetError):
        qa_users.ensure_test_company(code)


def test_la_contrasena_generada_cumple_la_regla_y_varia():
    values = {qa_users.generate_password() for _ in range(20)}
    assert len(values) == 20
    assert all(password_problem(v) is None and len(v) == 24 for v in values)


def test_correo_sintetico_por_empresa():
    assert qa_users.qa_email("pruebas-qa", 7) == "qa-007@pruebas-qa.example.com"
