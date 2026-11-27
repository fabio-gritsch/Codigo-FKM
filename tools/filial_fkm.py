"""Identificação conservadora da filial de um FKM retornado/arquivado."""

import re
import unicodedata

from src.filiais_tratadas import FILIAIS_VALIDAS


def identificar_filial_fkm(nome_arquivo):
    nome = unicodedata.normalize("NFKD", str(nome_arquivo).upper())
    nome = "".join(c for c in nome if not unicodedata.combining(c))
    nome = re.sub(r"[^A-Z0-9]+", " ", nome)
    palavras = set(nome.split())
    if "CWB" in palavras or "CURITIBA" in palavras:
        if "DIR" in palavras or "DIRETORIA" in palavras:
            return "GRITSCH - CWB (DIR)"
        return "GRITSCH - CWB (BASE)"
    if "DIR" in palavras and "FKM" in palavras:
        return "GRITSCH - CWB (DIR)"
    if "SAO" in palavras or ("SP" in palavras and "PERUS" in palavras):
        return "GRITSCH - SÃO (BASE)"
    encontrados = []
    for filial in FILIAIS_VALIDAS:
        codigo = filial.removeprefix("GRITSCH - ").split(" (")[0]
        if codigo in palavras:
            encontrados.append(filial)
    return encontrados[0] if len(encontrados) == 1 else None
