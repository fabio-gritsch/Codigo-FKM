from pathlib import Path

import pytest

from tools import arquivar_mes


@pytest.fixture
def arquivos_temporarios(tmp_path, monkeypatch):
    periodo = "Novembro 2026"
    monkeypatch.setattr(arquivar_mes, "RAIZ", tmp_path)
    monkeypatch.setattr(arquivar_mes, "HISTORICO", tmp_path / "dados" / "historico")
    monkeypatch.setattr(arquivar_mes, "TRATADOS", tmp_path / "Dados Tratados")
    monkeypatch.setattr(arquivar_mes.config, "PASTA_PERIODO", periodo)
    monkeypatch.setattr(arquivar_mes.config, "ANO", "2026")
    monkeypatch.setattr(arquivar_mes.config, "obter_numero_mes", lambda: "11")
    origem = arquivar_mes.TRATADOS / periodo / "GRITSCH - RVD" / "Combustivel.xlsx"
    destino = arquivar_mes.HISTORICO / periodo / "GRITSCH - RVD" / origem.name
    origem.parent.mkdir(parents=True)
    destino.parent.mkdir(parents=True)
    origem.write_bytes(b"arquivo original")
    return origem, destino


def test_retomada_remove_apenas_copia_idêntica(arquivos_temporarios):
    origem, destino = arquivos_temporarios
    destino.write_bytes(origem.read_bytes())

    assert arquivar_mes.main() is None
    assert not origem.exists()
    assert destino.read_bytes() == b"arquivo original"


def test_destino_diferente_bloqueia_todo_o_plano(arquivos_temporarios):
    origem, destino = arquivos_temporarios
    destino.write_bytes(b"arquivo diferente")

    with pytest.raises(FileExistsError, match="Destino contém arquivo diferente"):
        arquivar_mes.planejar()
    assert origem.read_bytes() == b"arquivo original"
    assert destino.read_bytes() == b"arquivo diferente"


def test_arquivo_em_uso_fica_pendente_sem_criar_copia(arquivos_temporarios, monkeypatch):
    origem, destino = arquivos_temporarios
    renomear_original = Path.rename

    def renomear(caminho, alvo):
        if caminho == origem:
            raise PermissionError("arquivo em uso")
        return renomear_original(caminho, alvo)

    monkeypatch.setattr(Path, "rename", renomear)

    assert arquivar_mes.main() == 1
    assert origem.read_bytes() == b"arquivo original"
    assert not destino.exists()
