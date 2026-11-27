import pytest

from src.extrair_dados_bluefleet import qualificar_objeto_dw


def test_qualificar_objeto_dw_usa_schema_migrado(monkeypatch):
    monkeypatch.setenv("DW_SCHEMA", "torre_controle")

    assert (
        qualificar_objeto_dw("torre__gold_truckpag_combustivel")
        == "torre_controle.torre__gold_truckpag_combustivel"
    )


@pytest.mark.parametrize(
    ("variavel", "valor"),
    [
        ("DW_SCHEMA", "torre_controle; DROP SCHEMA public"),
        ("objeto", "torre.gold_truckpag_combustivel"),
    ],
)
def test_qualificar_objeto_dw_rejeita_identificador_invalido(
    monkeypatch, variavel, valor
):
    schema = valor if variavel == "DW_SCHEMA" else "torre_controle"
    objeto = valor if variavel == "objeto" else "torre__gold_truckpag_combustivel"
    monkeypatch.setenv("DW_SCHEMA", schema)

    with pytest.raises(ValueError):
        qualificar_objeto_dw(objeto)
