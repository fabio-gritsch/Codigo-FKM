import io
import json
import urllib.error

from tools import relatorio_manutencao


def test_acoes_da_torre_filtram_competencia_e_preservam_categorias(monkeypatch):
    monkeypatch.setenv("TORRE_API_TOKEN", "token-de-teste")
    payload = {"itens": [
        {"competencia": "2026-11-01", "placa": "ABC1D23", "filial": "GOI",
         "pecas_servico": "Revisão", "acao": "Negociação", "descricao": "Desconto obtido",
         "orcamento_original": 1200, "orcamento_final": 900},
        {"data_ocorrido": "2026-11-20", "placa": "DEF4G56", "filial": "LDB",
         "pecas_servico": "Troca de peça", "acao": "Não autorizado",
         "orcamento_original": 800, "orcamento_final": 0},
        {"competencia": "2026-10-01", "placa": "GHI7J89", "filial": "CTB",
         "orcamento_original": 500, "orcamento_final": 400},
        {"competencia": "2026-11-01", "placa": "KLM1N23", "filial": "POA",
         "orcamento_original": 500, "orcamento_final": None},
    ]}

    def responder(requisicao, timeout):
        assert requisicao.full_url.endswith("?de=2026-11&ate=2026-11")
        assert requisicao.get_header("X-api-token") == "token-de-teste"
        assert timeout == 20
        return io.BytesIO(json.dumps(payload).encode("utf-8"))

    monkeypatch.setattr(relatorio_manutencao.urllib.request, "urlopen", responder)
    acoes, aviso, disponivel = relatorio_manutencao._acoes("2026-11")

    assert disponivel and aviso is None
    assert [(item["placa"], item["diferenca"], item["categoria"]) for item in acoes] == [
        ("ABC1D23", 300, "Redução de orçamento"),
        ("DEF4G56", 800, "Evitado/adiado"),
    ]


def test_sem_token_ou_acesso_nao_vira_economia_zero(monkeypatch):
    monkeypatch.delenv("TORRE_API_TOKEN", raising=False)
    acoes, aviso, disponivel = relatorio_manutencao._acoes("2026-11")
    assert acoes == [] and not disponivel and "TORRE_API_TOKEN" in aviso

    monkeypatch.setenv("TORRE_API_TOKEN", "token-invalido")

    def negar(requisicao, timeout):
        raise urllib.error.HTTPError(requisicao.full_url, 401, "Unauthorized", {}, io.BytesIO())

    monkeypatch.setattr(relatorio_manutencao.urllib.request, "urlopen", negar)
    acoes, aviso, disponivel = relatorio_manutencao._acoes("2026-11")
    assert acoes == [] and not disponivel and "inválido" in aviso
    assert "token-invalido" not in aviso
