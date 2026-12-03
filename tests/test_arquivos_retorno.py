from pathlib import Path

from tools.validar_retorno_fkms import listar_arquivos_retorno


def test_retorno_atual_aceita_xls_e_xlsx(tmp_path):
    pasta = tmp_path / "retornados"
    pasta.mkdir()
    for nome in ("FKM 1126 MGA.xls", "FKM 1126 FLN.xlsx", "~$FKM 1126 FLN.xlsx"):
        (pasta / nome).write_bytes(b"teste")

    encontrados = {Path(caminho).name for caminho in listar_arquivos_retorno(pasta)}

    assert encontrados == {"FKM 1126 MGA.xls", "FKM 1126 FLN.xlsx"}


def test_historico_ignora_planilhas_geradas_mas_le_fkm_xlsx(tmp_path):
    filial = tmp_path / "historico" / "Novembro 2026" / "GRITSCH - MGA"
    filial.mkdir(parents=True)
    for nome in (
        "FKM 1126 MGA.xlsx", "Combustivel - GRITSCH MGA.xlsx",
        "Frota - GRITSCH MGA.xlsx", "Manutencao - GRITSCH MGA.xlsx",
    ):
        (filial / nome).write_bytes(b"teste")

    encontrados = listar_arquivos_retorno(filial.parent)

    assert len(encontrados) == 1
    assert encontrados[0].endswith("FKM 1126 MGA.xlsx")
