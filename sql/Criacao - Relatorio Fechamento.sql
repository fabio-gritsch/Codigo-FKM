/*
VIEW referencia.dbo.torre_vw_FechamentoManutencao (SQL Server / Bluefleet)

Fonte da planilha "Manutencao MMAA.xlsx" (src/extrair_dados_bluefleet.py) e da
manutenção da Torre (src/torre_dados.py).

Este arquivo é a cópia exata da view em produção, lida do banco em 02/12/2026 com
OBJECT_DEFINITION, já com as duas correções abaixo. A versão anterior deste
arquivo era um script antigo, diferente da view real: tinha #UsuariosFiliais e
listas manuais de placa (PET, CXJ, PMW) e não tinha a regra da MATRIZ. Ela
continua no histórico do git (commit 249983c).

Correções aplicadas no banco em 02/12/2026. São as duas linhas "LIKE 'REFER%'"
do CASE da FILIAL, logo depois da regra de VEÍCULOS VENDIDOS:
1. WHEN b.MovFilialDestino LIKE 'REFER%': veículo movimentado para uma
   REFERÊNCIA fica na REFERÊNCIA, e o filtro final (FILIAL LIKE 'GRITSCH -%')
   o tira do FKM. Precisa vir antes da regra da MATRIZ: sem isso, veículo
   cadastrado na MATRIZ ou na CWB (DIR) e operando numa REFERÊNCIA era cobrado
   da Gritsch (Nov/2026: TAX-1C54, TBD-5E32, TBE-3C56 = R$ 5.373,40).
2. WHEN b.UnidadeDeFaturamento LIKE 'REFER%': nota faturada numa REFERÊNCIA
   também sai do FKM, mesmo sem movimentação do veículo
   (Nov/2026: SEK-8H47 = R$ 2.625,00).

Ao alterar a view no banco, atualize este arquivo junto. Do CREATE em diante,
ele deve bater linha a linha com o resultado de
    SELECT OBJECT_DEFINITION(OBJECT_ID('referencia.dbo.torre_vw_FechamentoManutencao'));
trocando CREATE OR ALTER por CREATE. Por isso a explicação fica aqui, e não em
comentários dentro da view.

Observações:
- As views torre_vw_kpitorre e torre_vw_FechamentoDiretoria repetem esta
  regra de FILIAL e receberam as mesmas duas correções em 02/12/2026. Ao
  mudar a regra aqui, mude lá também. Este repositório não usa nenhuma das duas.
- A view junta dbo.Veiculos pela PLACA, não pelo IdVeiculo. Em 02/12/2026 havia
  8 placas repetidas em dbo.Veiculos, sem item de manutenção nos últimos 24
  meses. Se uma delas tiver manutenção, os itens saem em dobro.
- O FKM filtra o mês por NF.DataCriacao (data de lançamento da nota).
*/

USE referencia;
GO

CREATE OR ALTER VIEW [dbo].[torre_vw_FechamentoManutencao] AS
WITH Mapeamento AS (
    SELECT DescricaoCompleta, NaturezaVinculada
    FROM (VALUES
        ('01.01 - DIREÇÃO', '03.03 - MANUTENÇÃO DE VEÍCULOS'),
        ('01.02 - FREIOS', '03.03 - MANUTENÇÃO DE VEÍCULOS'),
        ('01.03 - INJEÇÃO E ALIMENTAÇÃO', '03.03 - MANUTENÇÃO DE VEÍCULOS'),
        ('01.04 - MOTOR', '03.03 - MANUTENÇÃO DE VEÍCULOS'),
        ('01.05 - SUSPENSÃO', '03.03 - MANUTENÇÃO DE VEÍCULOS'),
        ('01.06 - TRANSMISSÃO', '03.03 - MANUTENÇÃO DE VEÍCULOS'),
        ('01.07 - AR-CONDICIONADO', '03.03 - MANUTENÇÃO DE VEÍCULOS'),
        ('01.08 - MANUTENÇÃO PREVENTIVA', '03.03 - MANUTENÇÃO DE VEÍCULOS'),
        ('01.09 - MANUTENÇÃO CORRETIVA', '03.03 - MANUTENÇÃO DE VEÍCULOS'),
        ('02.01 - ADITIVOS E FLUIDOS', '03.03 - MANUTENÇÃO DE VEÍCULOS'),
        ('02.02 - ARLA', '02.02 - ARLA'),
        ('02.03 - FILTROS', '03.03 - MANUTENÇÃO DE VEÍCULOS'),
        ('02.04 - ÓLEOS E LUBRIFICANTES', '03.03 - MANUTENÇÃO DE VEÍCULOS'),
        ('03.01 - BATERIA', '03.03 - MANUTENÇÃO DE VEÍCULOS'),
        ('03.02 - LANTERNAS E FARÓIS', '03.02 - LATARIA E PINTURA'),
        ('03.03 - RASTREAMENTO E MONITORAMENTO DE VEÍCULO', '04.01 - RASTREAMENTO E MONITORAMENTO DE VEÍCULO'),
        ('03.04 - SISTEMA ELÉTRICO', '03.03 - MANUTENÇÃO DE VEÍCULOS'),
        ('04.01 - ALINHAMENTO E BALANCEAMENTO', '03.03 - MANUTENÇÃO DE VEÍCULOS'),
        ('04.02 - PNEUS', '03.05 - RODAS E PNEUS'),
        ('04.03 - RODAS', '03.05 - RODAS E PNEUS'),
        ('05.01 - ACESSÓRIOS DE VEÍCULOS', '03.04 - ACESSÓRIOS DE VEÍCULOS'),
        ('05.02 - LATARIA E PINTURA', '03.02 - LATARIA E PINTURA'),
        ('05.03 - LAVAGEM E HIGIENIZAÇÃO', '03.01 - LAVAGEM'),
        ('05.04 - VIDROS E PARABRISAS', '03.03 - MANUTENÇÃO DE VEÍCULOS'),
        ('05.05 - DEDETIZAÇÃO DE VEÍCULO', '07.07 - DEDETIZAÇÃO DE VEÍCULO'),
        ('06.01 - IPVA (ANUAL)', '07.02 - IPVA (ANUAL)'),
        ('06.02 - IPVA (AQUISIÇÃO DE VEÍCULOS)', '07.06 - IPVA (AQUISIÇÃO DE VEÍCULOS)'),
        ('06.03 - LICENCIAMENTO', '07.03 - LICENCIAMENTO'),
        ('07.01 - SEGURO DE VEÍCULOS (FACULTATIVO)', '06.01 - SEGURO DE VEÍCULOS (FACULTATIVO)'),
        ('07.02 - VMI', '15.11 - REEMBOLSO CLIENTE (AVARIAS)'),
        ('08.01 - ASSISTÊNCIA 24 HORAS', '05.03 - ASSISTÊNCIA 24 HORAS'),
        ('08.02 - COMBUSTÍVEL', '02.01 - COMBUSTÍVEL'),
        ('08.03 - ESTACIONAMENTO', '08.01 - ESTACIONAMENTO'),
        ('08.04 - FRETES E CARRETOS', '05.01 - FRETES E CARRETOS'),
        ('08.05 - GUINCHO', '05.03 - ASSISTÊNCIA 24 HORAS'),
        ('08.06 - SERVIÇO DE DESLOCAMENTO', '16.01 - TAXI'),
        ('08.07 - SUBLOCAÇÃO DE VEÍCULOS', '09.01 - SUBCONTRATAÇÃO DE LOCAÇÃO DE VEÍCULOS'),
        ('03.03 - MANUTENÇÃO DE VEÍCULOS', '03.03 - MANUTENÇÃO DE VEÍCULOS'),
        ('09.02 - MÃO DE OBRA - PREVENTIVA', '03.03 - MANUTENÇÃO DE VEÍCULOS'),
        ('03.01 - LAVAGEM', '03.01 - LAVAGEM'),
        ('09.01 - MÃO DE OBRA - CORRETIVA', '03.03 - MANUTENÇÃO DE VEÍCULOS'),
        ('15.03 - TAXAS DIVERSAS', '15.03 - TAXAS DIVERSAS'),
        ('03.06 - MANUTENÇÃO PREVENTIVA', '03.03 - MANUTENÇÃO DE VEÍCULOS'),
        ('03.22 - VIDROS E PARABRISAS', '03.03 - MANUTENÇÃO DE VEÍCULOS'),
        ('03.07 - ADITIVOS E FLUÍDOS', '03.03 - MANUTENÇÃO DE VEÍCULOS'),
        ('03.10 - BATERIA', '03.03 - MANUTENÇÃO DE VEÍCULOS'),
        ('04.01 - RASTREAMENTO E MONITORAMENTO DE VEÍCULO', '04.01 - RASTREAMENTO E MONITORAMENTO DE VEÍCULO'),
        ('05.03 - ASSISTÊNCIA 24 HORAS', '05.03 - ASSISTÊNCIA 24 HORAS'),
        ('03.02 - LATARIA E PINTURA', '03.02 - LATARIA E PINTURA'),
        ('03.04 - ACESSÓRIOS DE VEÍCULOS', '03.04 - ACESSÓRIOS DE VEÍCULOS'),
        ('03.05 - RODAS E PNEUS', '03.05 - RODAS E PNEUS'),
        ('09.01 - SUBLOCAÇÃO DE VEÍCULOS', '09.01 - SUBCONTRATAÇÃO DE LOCAÇÃO DE VEÍCULOS'),
        ('05.05 - GUINCHO', '05.03 - ASSISTÊNCIA 24 HORAS'),
        ('05.01 - FRETES E CARRETOS', '05.01 - FRETES E CARRETOS'),
        ('07.06 - IPVA (AQUISIÇÃO DE VEÍCULOS)', '07.06 - IPVA (AQUISIÇÃO DE VEÍCULOS)')
    ) AS v(DescricaoCompleta, NaturezaVinculada) 
), 
FILIAIS_OP AS (
    SELECT IdFilialOperacional, MIN(FilialOperacional) AS FilialOperacional
    FROM dbo.Veiculos
    WHERE IdFilialOperacional IS NOT NULL
    GROUP BY IdFilialOperacional 
), 
BASE AS (
    SELECT
        OS.IdItemOrdemServico,
        OS.IdNF,
        NF.NumeroNF,
        NF.TipoOrdemCompra,
        OS.OrdemServico,
        OS.Ocorrencia,
        OS.OrdemCompra,
        OS.Placa,
        OS.DescricaoItem,
        OS.TipoItem,
        OS.Tipo,
        NF.TipoNF,
        OS.IdGrupoDespesa,
        OS.GrupoDespesa,
        GP.CodigoCompleto,
        GP.DescricaoCompleta,
        MAP.NaturezaVinculada,
        OS.Quantidade,
        OS.ValorUnitario,
        OS.ValorTotal,
        OS.SituacaoOrdemServico,
        NF.IdUnidadeDeFaturamento,
        NF.UnidadeDeFaturamento,
        VC.IdFilialOperacional,
        VC.FilialOperacional,
        OS.IdVeiculo,
        VC.SituacaoVeiculo,
        OS.CriadoPor,
        OS.DataCriacaoOrdemServico,
        OS.DataCriacaoOcorrencia,
        NF.DataEmissao,
        NF.DataEntrada,
        OS.SituacaoOcorrencia,
        NF.IdFornecedor,
        OS.Fornecedor,
        LC.Natureza AS NaturezaFinanceira,
        NF.DataCriacao,
        OS.IdOcorrencia,
        OC.IdContratoComercial,
        CO.UnidadeDeFaturamento AS UnidadeDeFaturamentoContrato,
        m.unidade_movimentada,
        m.Unidade_de_Destino AS MovFilialDestino,
        HV.DataVenda,
        OC.IdFilialOperacional AS IdFilialOperacionalOcorrencia,
        FO.FilialOperacional AS FilialOperacionalOcorrencia,
        OC.OdometroAtual AS OdometroAberturaOcorrencia,
        OSH.OdometroConfirmado AS OdometroConfirmadoOS
    FROM dbo.ItensOrdemServico AS OS
    /* Subquery otimizada mantendo os últimos 24 meses como histórico padrão da View */
    INNER JOIN (
        SELECT * FROM dbo.NotasFiscais
        WHERE DataCriacao >= DATEADD(month, DATEDIFF(month, 0, GETDATE()) - 24, 0) 
    ) AS NF ON NF.IdNF = OS.IdNF
    INNER JOIN dbo.GruposDespesa AS GP ON GP.IdGrupoDespesas = OS.IdGrupoDespesa
    INNER JOIN dbo.Veiculos AS VC ON VC.Placa = OS.Placa
    INNER JOIN dbo.NaturezasFinanceiras AS LC ON GP.IdNaturezaFinanceira = LC.IdNaturezaFinanceira
    LEFT JOIN dbo.OcorrenciasManutencao AS OC ON OC.IdOcorrencia = OS.IdOcorrencia
    LEFT JOIN dbo.ContratosComerciais AS CO ON CO.IdContratoComercial = OC.IdContratoComercial
    LEFT JOIN Mapeamento AS MAP ON UPPER(TRIM(GP.DescricaoCompleta)) = UPPER(TRIM(MAP.DescricaoCompleta))
    LEFT JOIN FILIAIS_OP AS FO ON FO.IdFilialOperacional = OC.IdFilialOperacional
    LEFT JOIN (
        SELECT Placa, MIN(UltimaAtualizacao) AS DataVenda
        FROM dbo.HistoricoSituacaoVeiculos
        WHERE SituacaoVeiculo = 'Vendido'
        GROUP BY Placa
    ) HV ON HV.Placa = OS.Placa
    OUTER APPLY (
        SELECT TOP 1 Unidade_de_Destino, unidade_movimentada
        FROM dbo.Movimentos
        WHERE Placa = OS.Placa
          AND Data_da_movimentação <= OS.DataCriacaoOcorrencia
          AND unidade_movimentada = 'OPERAÇÃO'
        ORDER BY Data_da_movimentação DESC
    ) m
    OUTER APPLY (
        SELECT TOP 1 o2.OdometroConfirmado
        FROM dbo.OrdensServico AS o2
        WHERE o2.IdOrdemServico = OS.IdOrdemServico
        ORDER BY o2.OrdemServicoCriadaEm DESC
    ) OSH
), 
DADOS_CALCULADOS AS (
    SELECT
        b.*,
        CASE
            WHEN b.DataVenda IS NOT NULL AND b.DataCriacaoOcorrencia >= b.DataVenda
                THEN 'VEÍCULOS VENDIDOS'
            WHEN b.MovFilialDestino LIKE 'REFER%' THEN b.MovFilialDestino
            WHEN b.UnidadeDeFaturamento LIKE 'REFER%' THEN b.UnidadeDeFaturamento
            WHEN b.FilialOperacional IN ('GRITSCH - MATRIZ','GRITSCH - CWB (DIR)')
                THEN 'GRITSCH - MATRIZ' 
            WHEN b.UnidadeDeFaturamentoContrato IS NOT NULL
                THEN b.UnidadeDeFaturamentoContrato
            WHEN b.MovFilialDestino IS NOT NULL
                THEN b.MovFilialDestino
            WHEN b.FilialOperacionalOcorrencia IS NOT NULL
                THEN b.FilialOperacionalOcorrencia
            WHEN b.MovFilialDestino IS NULL
             AND b.UnidadeDeFaturamento IS NOT NULL
             AND b.UnidadeDeFaturamento NOT LIKE '%MATRIZ%'
             AND b.UnidadeDeFaturamento <> b.FilialOperacional
                THEN b.FilialOperacional
            WHEN b.SituacaoVeiculo LIKE '%Disponível para Venda%'
                THEN b.FilialOperacional
            WHEN b.SituacaoVeiculo LIKE '%Vendido%'
                THEN 'VEÍCULOS VENDIDOS'
            WHEN b.FilialOperacional LIKE '%DEFINIR%' THEN
                CASE
                    WHEN (b.UnidadeDeFaturamento LIKE '%REF%' OR b.UnidadeDeFaturamentoContrato LIKE '%REF%')
                        THEN 'RATEIO - REF'
                    ELSE 'GRITSCH - MATRIZ'
                END
            ELSE b.FilialOperacional
        END AS FILIAL_PREVIA
    FROM BASE b 
), 
AJUSTE_FINAL AS (
    SELECT
        dc.*,
        CASE
            WHEN dc.FILIAL_PREVIA IN ('GRITSCH - MATRIZ','GRITSCH - CWB (DIR)') THEN 'GRITSCH - MATRIZ'
            WHEN dc.FILIAL_PREVIA = 'GRITSCH - CWB (ECT)' THEN 'GRITSCH - CWB (BASE)'
            ELSE dc.FILIAL_PREVIA
        END AS FILIAL,
        CASE
            WHEN UPPER(TRIM(dc.TipoItem)) = 'PRODUTO' AND UPPER(dc.DescricaoItem) LIKE '%LAMPADA%'
                THEN '03.03 - MANUTENÇÃO DE VEÍCULOS'
            WHEN dc.NaturezaVinculada = '03.05 - RODAS E PNEUS'
             AND ((UPPER(TRIM(dc.TipoItem)) = 'PRODUTO' AND UPPER(dc.DescricaoItem) LIKE '%PNEU%')
               OR (UPPER(TRIM(dc.TipoItem)) = 'SERVIÇO' AND UPPER(dc.DescricaoItem) LIKE '%RECAPAR%'))
                THEN '03.05 - RODAS E PNEUS'
            WHEN dc.NaturezaVinculada = '03.05 - RODAS E PNEUS'
                THEN '03.03 - MANUTENÇÃO DE VEÍCULOS'
            ELSE dc.NaturezaVinculada
        END AS Natureza_Correta
    FROM DADOS_CALCULADOS dc 
) 
SELECT
    IdItemOrdemServico,             
    IdNF, NumeroNF, TipoOrdemCompra, OrdemServico, Ocorrencia, OrdemCompra, Placa,
    DescricaoItem, TipoItem, Tipo, TipoNF, IdGrupoDespesa, GrupoDespesa, CodigoCompleto,
    DescricaoCompleta, Quantidade, ValorUnitario, ValorTotal, SituacaoOrdemServico,
    IdUnidadeDeFaturamento, UnidadeDeFaturamento, IdFilialOperacional, FilialOperacional,
    IdVeiculo, SituacaoVeiculo, CriadoPor, DataCriacaoOrdemServico, DataCriacaoOcorrencia,
    DataEmissao, DataEntrada, SituacaoOcorrencia, IdFornecedor, Fornecedor,
    NaturezaFinanceira, DataCriacao, IdOcorrencia, IdContratoComercial, UnidadeDeFaturamentoContrato,
    MovFilialDestino, DataVenda,
    IdFilialOperacionalOcorrencia,
    FilialOperacionalOcorrencia,
    OdometroAberturaOcorrencia,
    OdometroConfirmadoOS,
    FILIAL,
    Natureza_Correta 
FROM AJUSTE_FINAL 
WHERE Natureza_Correta IN (
    '03.03 - MANUTENÇÃO DE VEÍCULOS',
    '03.05 - RODAS E PNEUS',
    '03.02 - LATARIA E PINTURA'
)
AND FILIAL LIKE 'GRITSCH -%';
GO
