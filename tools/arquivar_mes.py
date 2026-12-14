"""Arquiva entrada, retornos e Dados Tratados por competência e filial.

Também organiza FKMs já presentes na raiz dos meses antigos do histórico.
Nenhum arquivo existente no destino é sobrescrito.
"""

from __future__ import annotations

import argparse
import hashlib
from pathlib import Path

from src import config
from src.filial_mapping import canonizar_filial_excecao
from tools.filial_fkm import identificar_filial_fkm


RAIZ = Path(config.PROJECT_ROOT).resolve()
HISTORICO = RAIZ / "dados" / "historico"
TRATADOS = Path(config.DIRETORIO_BASE_SAIDA).resolve()
EXTENSOES_RETORNO = {".xls", ".xlsx", ".csv", ".bak"}


def _dentro_da_raiz(caminho):
    caminho.resolve().relative_to(RAIZ)


def _mesmo_conteudo(primeiro, segundo):
    """Permite retomar uma movimentação interrompida sem perder alterações."""
    if primeiro.stat().st_size != segundo.stat().st_size:
        return False

    def resumo(caminho):
        digest = hashlib.sha256()
        with caminho.open("rb") as arquivo:
            for bloco in iter(lambda: arquivo.read(1024 * 1024), b""):
                digest.update(bloco)
        return digest.digest()

    return resumo(primeiro) == resumo(segundo)


def _pasta_filial(historico_mes, filial, pastas_tratadas=()):
    candidatas = [*pastas_tratadas, *(p for p in historico_mes.iterdir() if p.is_dir())] if historico_mes.is_dir() else list(pastas_tratadas)
    for pasta in candidatas:
        if canonizar_filial_excecao(pasta.name) == filial:
            return historico_mes / pasta.name
    return historico_mes / filial


def planejar():
    periodo = config.PASTA_PERIODO
    destino_mes = HISTORICO / periodo
    origem_tratados = TRATADOS / periodo
    pastas_tratadas = list(p for p in origem_tratados.iterdir() if p.is_dir()) if origem_tratados.is_dir() else []
    plano = []

    def incluir(origem, destino):
        _dentro_da_raiz(origem)
        _dentro_da_raiz(destino)
        if origem.resolve() != destino.resolve():
            plano.append((origem, destino))

    if origem_tratados.is_dir():
        for origem in sorted(origem_tratados.rglob("*")):
            if origem.is_file():
                incluir(origem, destino_mes / origem.relative_to(origem_tratados))

    sufixo = f"{config.obter_numero_mes()}{config.ANO[-2:]}"
    entrada = RAIZ / "dados" / "entrada"
    for origem in sorted(entrada.glob(f"*{sufixo}*")):
        if origem.is_file():
            incluir(origem, destino_mes / origem.name)

    retornados = RAIZ / "dados" / "retornados"
    for origem in sorted(retornados.iterdir() if retornados.is_dir() else []):
        if not origem.is_file() or origem.suffix.lower() not in EXTENSOES_RETORNO:
            continue
        filial = identificar_filial_fkm(origem.name) if origem.suffix.lower() in {".xls", ".xlsx"} else None
        pasta = _pasta_filial(destino_mes, filial, pastas_tratadas) if filial else destino_mes
        incluir(origem, pasta / origem.name)

    for historico_mes in sorted(p for p in HISTORICO.iterdir() if p.is_dir()) if HISTORICO.is_dir() else []:
        candidatas = pastas_tratadas if historico_mes == destino_mes else ()
        for origem in sorted(p for p in historico_mes.iterdir() if p.is_file()):
            if origem.suffix.lower() not in {".xls", ".xlsx"}:
                continue
            if origem.name.lower().startswith(("combustivel", "manutencao", "frota")):
                continue
            filial = identificar_filial_fkm(origem.name)
            if filial:
                incluir(origem, _pasta_filial(historico_mes, filial, candidatas) / origem.name)

    destinos = set()
    for origem, destino in plano:
        if destino in destinos:
            raise FileExistsError(f"Duas origens apontam para o mesmo destino; nenhum arquivo foi movido: {destino}")
        if destino.exists() and not _mesmo_conteudo(origem, destino):
            raise FileExistsError(f"Destino contém arquivo diferente; nenhum arquivo foi movido: {destino}")
        destinos.add(destino)
    return plano, origem_tratados


def main(dry_run=False):
    plano, origem_tratados = planejar()
    if not plano:
        print("Nada a arquivar ou reorganizar.")
        return
    print(f"{len(plano)} arquivo(s) para arquivar/reorganizar:")
    for origem, destino in plano:
        print(f"  {origem.relative_to(RAIZ)} -> {destino.relative_to(RAIZ)}")
    if dry_run:
        print("Prévia concluída; nenhum arquivo foi movido.")
        return
    pendentes = []
    movidos = 0
    copias_iguais = 0
    for origem, destino in plano:
        destino.parent.mkdir(parents=True, exist_ok=True)
        try:
            if destino.exists():
                # shutil.move pode copiar e falhar ao excluir uma origem aberta.
                # Só removemos a origem quando a cópia permanece idêntica.
                if not _mesmo_conteudo(origem, destino):
                    raise FileExistsError(f"Destino mudou durante o arquivamento: {destino}")
                origem.unlink()
                copias_iguais += 1
            else:
                # Todos os caminhos estão sob a mesma raiz; rename evita uma
                # cópia parcial quando o Excel mantém o arquivo aberto.
                origem.rename(destino)
                movidos += 1
        except PermissionError as erro:
            pendentes.append((origem, erro))
            print(f"  [PENDENTE] Arquivo em uso: {origem.relative_to(RAIZ)}")
    if origem_tratados.is_dir():
        for pasta in sorted((p for p in origem_tratados.rglob("*") if p.is_dir()), key=lambda p: len(p.parts), reverse=True):
            if not any(pasta.iterdir()):
                pasta.rmdir()
        if not any(origem_tratados.iterdir()):
            origem_tratados.rmdir()
    print(f"Arquivamento: {movidos} movido(s), {copias_iguais} cópia(s) idêntica(s) resolvida(s), {len(pendentes)} pendente(s).")
    if pendentes:
        print("Feche os arquivos em uso e execute o arquivamento novamente.")
        return 1


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true", help="Exibe destinos sem mover arquivos")
    args = parser.parse_args()
    raise SystemExit(main(dry_run=args.dry_run) or 0)
