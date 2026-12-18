# Cabeçalhos das bases

- Importe só os relatórios brutos, sem análise prévia no Excel. Pode subir vários meses e vários arquivos de uma vez (campo "Vários arquivos de uma vez": a base é reconhecida pelo nome do arquivo ou da aba, `core.FILE_HINTS`).
- 1ª opção = nome recomendado; as demais também são reconhecidas. `*` = obrigatório.
- Linha do cabeçalho detectada sozinha; mapeamento ajustável na tela de importação.
- Aceita `.xlsx`, `.xlsm`, `.xlsb` e `.csv` (separador `;` ou `,`, utf-8 ou latin-1; vira uma aba com o nome do arquivo).
- Validados com arquivos reais: Check List Auditoria, Erros de Expedição, Teste de Aderência, Amostragem, Base Itens, Custo Item (meses em colunas), Expedido Mes, Pré-frio, Frete viagem placa OE.
- Erros de Expedição: colunas `... 1` a `... 6` viram uma linha por divergência automaticamente.
- Pré-frio: coluna STATUS pode estar com fórmula sem valor salvo; o painel recalcula pela temperatura.

## WYMS – tela DLG0406119W (auditoria) (`wyms_aud`)

- Origem: Exportar a tela DLG0406119W do WYMS. Aba esperada: DLG0406119W.
- *`audit_id`: ID AUDITORIA / IDENTIFICADOR AUDITORIA / DLG0406119W
- *`date`: DATA / DATA COLETA / DATA DE INÍCIO
- `end`: FIM AUDITORIA / FIM DE CONFERENCIA
- `load`: CARGA / CARGA EXPEDIÇÃO WYMS N°
- `oe_trip`: OE / VIAGEM
- `plate`: PLACA / CD PLACA VEICULO / PLACA DO VEÍCULO
- `agent`: AGENTE / AUDITOR / AGENTE DE PREVENÇÃO
- `checker`: CONFERENTE
- `status`: STATUS
- `kind`: TP DIV / TIPO DIVERGÊNCIA / TIPO
- `process`: PROCESSO PRIMARIO / PROCESSO / TIPO DA CARGA
- `weight`: PESO AUDITADO / QT PESO BRUTO

## WYMS – tela DLG0406120W (detalhe da auditoria) (`wyms_det`)

- Origem: Exportar a tela DLG0406120W do WYMS. Aba esperada: DLG0406120W.
- *`audit_id`: ID AUDITORIA / IDENTIFICADOR AUDITORIA / DLG0406119W
- `date`: DATA / DATA COLETA / DATA DE INÍCIO
- `status`: STATUS
- `conf_item`: CONFERIDO PRODUTO
- `aud_item`: AUDITADO PRODUTO
- `conf_qty`: CONFERIDO QTD
- `aud_qty`: AUDITADO QTD
- `conf_weight`: CONFERIDO PESO TOTAL
- `aud_weight`: AUDITADO PESO TOTAL
- `conf_pallet`: CONFERIDO PALLET
- `aud_pallet`: AUDITADO PALLET
- `conf_production`: CONFERIDO DATA DE PRODUÇÃO
- `aud_production`: AUDITADO DATA DE PRODUÇÃO

## WYMS – tela DLG0406132W (conferente) (`wyms_conf`)

- Origem: Exportar a tela DLG0406132W do WYMS. Aba esperada: DLG0406132W.
- *`audit_id`: ID AUDITORIA / IDENTIFICADOR AUDITORIA / DLG0406119W
- `date`: DATA / DATA COLETA / DATA DE INÍCIO
- `end`: FIM AUDITORIA / FIM DE CONFERENCIA
- `load`: CARGA / CARGA EXPEDIÇÃO WYMS N°
- `plate`: PLACA / CD PLACA VEICULO / PLACA DO VEÍCULO
- `agent`: AGENTE / AUDITOR / AGENTE DE PREVENÇÃO
- `checker`: CONFERENTE
- `process`: PROCESSO PRIMARIO / PROCESSO / TIPO DA CARGA

## WYMS – tela DLG0406107W (separador) (`wyms_sep`)

- Origem: Exportar a tela DLG0406107W do WYMS por trimestre ou mês (semestre e ano inteiro não geram). Aceita .xlsx ou .csv. Aba esperada: DLG0406107W.
- Tela de importação: campos "1º" a "4º trimestre" e "Mês avulso"; todos caem neste grupo.
- `date`: DATA / DATA COLETA / DATA DE INÍCIO
- *`load`: CARGA / CARGA EXPEDIÇÃO WYMS N°
- `oe_trip`: OE / VIAGEM
- *`picker`: SEPARADOR / ID SEPARADOR
- `item`: ITEM / CD ITEM / CODIGO DO PRODUTO
- `weight`: PESO AUDITADO / QT PESO BRUTO
- `qty`: QTD / QUANTIDADE / QNT
- `status`: STATUS

## HashData – Check List Auditoria (`hash_aud`)

- Origem: Exportação HashData. Ex.: "Check List Auditoria - <período>.xlsx", aba Coleta.
- `audit_id`: ID AUDITORIA / IDENTIFICADOR AUDITORIA / DLG0406119W
- *`date`: DATA / DATA COLETA / DATA DE INÍCIO
- `end`: FIM AUDITORIA / FIM DE CONFERENCIA
- `oe`: OE / NR ORDEM EMBARQUE TRC / NR ORDEM EMBARQUE
- `load`: CARGA / CARGA EXPEDIÇÃO WYMS N°
- `trip`: VIAGEM / VIAGEM LTCC N° / CD VIAGEM TRANSPORTE
- `plate`: PLACA / CD PLACA VEICULO / PLACA DO VEÍCULO
- `agent`: AGENTE / AUDITOR / AGENTE DE PREVENÇÃO
- `checker`: CONFERENTE
- `picker`: SEPARADOR / ID SEPARADOR
- `process`: PROCESSO PRIMARIO / PROCESSO / TIPO DA CARGA
- `vehicle`: TIPO VEICULO / TIPOLOGIA / TP FATURAMENTO
- `weight`: PESO AUDITADO / QT PESO BRUTO

## HashData – Check List Erros de Expedicao (`hash_det`)

- Origem: Exportação HashData. Ex.: "Check List Erros de Expedicao - <período>.xlsx", aba Coleta. Colunas 1 a 6 viram uma linha por divergência.
- `audit_id`: ID AUDITORIA / IDENTIFICADOR AUDITORIA / DLG0406119W
- *`date`: DATA / DATA COLETA / DATA DE INÍCIO
- `oe`: OE / NR ORDEM EMBARQUE TRC / NR ORDEM EMBARQUE
- `plate`: PLACA / CD PLACA VEICULO / PLACA DO VEÍCULO
- `agent`: AGENTE / AUDITOR / AGENTE DE PREVENÇÃO
- `checker`: CONFERENTE
- `picker`: SEPARADOR / ID SEPARADOR
- `process`: PROCESSO PRIMARIO / PROCESSO / TIPO DA CARGA
- `kind`: TP DIV / TIPO DIVERGÊNCIA / TIPO
- `item`: ITEM / CD ITEM / CODIGO DO PRODUTO
- `qty`: QTD / QUANTIDADE / QNT
- `weight`: PESO AUDITADO / QT PESO BRUTO
- `value`: VALOR R$ / R$
- `responsible`: RESP ERRO

## HashData – Check List Teste de Aderencia (`test_collect`)

- Origem: Exportação HashData. Ex.: "Check List Teste de Aderencia - <período>.xlsx", aba Coleta.
- `audit_id`: ID AUDITORIA / IDENTIFICADOR AUDITORIA / DLG0406119W
- *`date`: DATA / DATA COLETA / DATA DE INÍCIO
- `oe`: OE / NR ORDEM EMBARQUE TRC / NR ORDEM EMBARQUE
- `load`: CARGA / CARGA EXPEDIÇÃO WYMS N°
- `trip`: VIAGEM / VIAGEM LTCC N° / CD VIAGEM TRANSPORTE
- `plate`: PLACA / CD PLACA VEICULO / PLACA DO VEÍCULO
- `agent`: AGENTE / AUDITOR / AGENTE DE PREVENÇÃO
- `item`: ITEM / CD ITEM / CODIGO DO PRODUTO
- `qty`: QTD / QUANTIDADE / QNT

## Teste de Aderência – resultado manual (opcional) (`test_result`)

- Origem: Opcional: o resultado já sai da devolução. Use só se tiver a aba BD TESTE DE ADERÊNCIA.
- `audit_id`: ID AUDITORIA / IDENTIFICADOR AUDITORIA / DLG0406119W
- *`date`: DATA / DATA COLETA / DATA DE INÍCIO
- `oe`: OE / NR ORDEM EMBARQUE TRC / NR ORDEM EMBARQUE
- `load`: CARGA / CARGA EXPEDIÇÃO WYMS N°
- `trip`: VIAGEM / VIAGEM LTCC N° / CD VIAGEM TRANSPORTE
- `nf`: NF / CD NF / CD NOTA FISCAL
- `plate`: PLACA / CD PLACA VEICULO / PLACA DO VEÍCULO
- `agent`: AGENTE / AUDITOR / AGENTE DE PREVENÇÃO
- `carrier`: TRANSPORTADORA / TRANSPORTADOR / NM TRANSPORTADOR
- `status`: STATUS
- `result`: RESULTADO
- `item`: ITEM / CD ITEM / CODIGO DO PRODUTO
- `qty`: QTD / QUANTIDADE / QNT
- `weight`: PESO AUDITADO / QT PESO BRUTO
- `value`: VALOR R$ / R$

## Planilha PRÉ FRIO.xlsx (`cold`)

- Origem: Arquivo "PRÉ FRIO.xlsx", aba Plan1. STATUS com fórmula é recalculado pela temperatura.
- *`date`: DATA / DATA COLETA / DATA DE INÍCIO
- `oe`: OE / NR ORDEM EMBARQUE TRC / NR ORDEM EMBARQUE
- `plate`: PLACA / CD PLACA VEICULO / PLACA DO VEÍCULO
- `temp`: PRÉ FRIO / TEMPERATURA
- `vehicle`: TIPO VEICULO / TIPOLOGIA / TP FATURAMENTO
- `status`: STATUS

## Devolução – relatório LFTG0171 (`returns`)

- Origem: Relatório LFTG0171 (devolução). Aba esperada: LFTG0171.
- *`date`: DATA / DATA COLETA / DATA DE INÍCIO
- `nf`: NF / CD NF / CD NOTA FISCAL
- `nf_ref`: NF DE REF / CD NF REF
- `branch`: FILIAL / CD FILIAL
- `item`: ITEM / CD ITEM / CODIGO DO PRODUTO
- `plate`: PLACA / CD PLACA VEICULO / PLACA DO VEÍCULO
- `carrier`: TRANSPORTADORA / TRANSPORTADOR / NM TRANSPORTADOR
- `reason`: DS MOTIVO DEVOLUCAO / MOTIVO / CD MOTIVO
- `note_weight`: PESO LÍQUIDO NF / QT PESO NOTA / QT PESO
- `received_weight`: PESO LÍQUIDO RECEBIDO / QT PESO RECEBIDO / QNT RECEBIDA
- `value`: VALOR R$ / R$

## Devolução – tela DLG0403035W (anomalias físicas) (`return_det`)

- Origem: Tela DLG0403035W (anomalias físicas da devolução).
- *`date`: DATA / DATA COLETA / DATA DE INÍCIO
- `nf`: NF / CD NF / CD NOTA FISCAL
- `load`: CARGA / CARGA EXPEDIÇÃO WYMS N°
- `item`: ITEM / CD ITEM / CODIGO DO PRODUTO
- `plate`: PLACA / CD PLACA VEICULO / PLACA DO VEÍCULO
- `note_weight`: PESO LÍQUIDO NF / QT PESO NOTA / QT PESO
- `received_weight`: PESO LÍQUIDO RECEBIDO / QT PESO RECEBIDO / QNT RECEBIDA
- `kind`: TP DIV / TIPO DIVERGÊNCIA / TIPO
- `value`: VALOR R$ / R$

## Devolução – relatório LEMG0148 (`return_ref`)

- Origem: Relatório LEMG0148 (peso de referência da devolução). Aba esperada: LEMG0148.
- `ref_trip`: Cd Ordem Carga Referencia (viagem de origem; liga ao Frete → OE auditada).
- *`date`: DATA / DATA COLETA / DATA DE INÍCIO
- `nf`: NF / CD NF / CD NOTA FISCAL
- `branch`: FILIAL / CD FILIAL
- `trip`: VIAGEM / VIAGEM LTCC N° / CD VIAGEM TRANSPORTE
- `item`: ITEM / CD ITEM / CODIGO DO PRODUTO
- `plate`: PLACA / CD PLACA VEICULO / PLACA DO VEÍCULO
- `note_weight`: PESO LÍQUIDO NF / QT PESO NOTA / QT PESO
- `received_weight`: PESO LÍQUIDO RECEBIDO / QT PESO RECEBIDO / QNT RECEBIDA
- `kind`: TP DIV / TIPO DIVERGÊNCIA / TIPO
- `status`: STATUS
- `reason`: DS MOTIVO DEVOLUCAO / MOTIVO / CD MOTIVO

## HashData – Amostragem CDMI (`sample`)

- Origem: Exportação HashData. Ex.: "Amostragem CDMI - <período>.xlsx", aba Coleta.
- `audit_id`: ID AUDITORIA / IDENTIFICADOR AUDITORIA / DLG0406119W
- *`date`: DATA / DATA COLETA / DATA DE INÍCIO
- `agent`: AGENTE / AUDITOR / AGENTE DE PREVENÇÃO
- `item`: ITEM / CD ITEM / CODIGO DO PRODUTO
- `sif`: SIF / SIF ORIGEM
- `qty`: QTD / QUANTIDADE / QNT
- `weight`: PESO AUDITADO / QT PESO BRUTO
- `reference_weight`: MÉDIA BRUTO / PESO REFERENCIA / PESO BRUTO CX

## HashData – Rondas (`rounds`)

- Origem: Exportação HashData de Rondas, aba Coleta.
- *`audit_id`: ID AUDITORIA / IDENTIFICADOR AUDITORIA / DLG0406119W
- *`date`: DATA / DATA COLETA / DATA DE INÍCIO
- `agent`: AGENTE / AUDITOR / AGENTE DE PREVENÇÃO
- `location`: LOCAL (qualquer nome; mapear na tela)
- *`situation`: SITUACAO (qualquer nome; mapear na tela)
- `recurring`: RECORRENTE (qualquer nome; mapear na tela)

## Planilha Expedido Mes.xlsx (faturamento) (`billing`)

- Origem: Arquivo "Expedido Mes.xlsx" (ex.: aba Relatório 2).
- *`date`: DATA / DATA COLETA / DATA DE INÍCIO
- `oe`: OE / NR ORDEM EMBARQUE TRC / NR ORDEM EMBARQUE
- `load`: CARGA / CARGA EXPEDIÇÃO WYMS N°
- `trip`: VIAGEM / VIAGEM LTCC N° / CD VIAGEM TRANSPORTE
- `plate`: PLACA / CD PLACA VEICULO / PLACA DO VEÍCULO
- `weight`: PESO AUDITADO / QT PESO BRUTO
- `vehicle`: TIPO VEICULO / TIPOLOGIA / TP FATURAMENTO
- `nf`: NF / CD NF / CD NOTA FISCAL
- `nf_ref`: NF DE REF / CD NF REF
- `item`: ITEM / CD ITEM / CODIGO DO PRODUTO
- `branch`: FILIAL / CD FILIAL
- `carrier`: TRANSPORTADORA / TRANSPORTADOR / NM TRANSPORTADOR

## Planilha Base Itens.xlsx (itens e embalagens) (`items`)

- Origem: Arquivo "Base Itens.xlsx" (ex.: aba Planilha1).
- *`item`: ITEM / CD ITEM / CODIGO DO PRODUTO
- `sif`: SIF / SIF ORIGEM
- `primary_pack`: PESO EMB PRIM / QT PESO EMB PRIMARIA / KG PRIM
- `secondary_pack`: PESO EMB SEC / QT PESO EMB SECUNDARIA / KG SEC
- `reference_weight`: MÉDIA BRUTO / PESO REFERENCIA / PESO BRUTO CX
- `net_reference`: MÉDIA LIQUIDO / KG MED
- `exception`: ITEM COM EXCEÇÃO
- `description`: DESCRIÇÃO / NM ITEM / DESCRIÇÃO - ITEM

## Planilha Custo Item.xlsx (custo por kg) (`costs`)

- Origem: Arquivo "Custo Item.xlsx", aba CUSTO GERAL, com os meses nas colunas.
- *`item`: ITEM / CD ITEM / CODIGO DO PRODUTO
- `sif`: SIF / SIF ORIGEM
- *`cost`: CUSTO KG / CUSTO POR KG
- *`valid_from`: VIGENCIA INICIO / INICIO VIGENCIA / PERIODO INICIO
- *`valid_to`: VIGENCIA FIM / FIM VIGENCIA / PERIODO FIM
- `cost_origin`: ORIGEM CUSTO / ORIGEM

## Equivalências HashData × WYMS (planilha manual) (`links`)

- Origem: Planilha manual com ID HashData, ID WYMS e evidência do vínculo.
- *`hash_id`: HASHDATA ID
- *`wyms_id`: WYMS ID
- *`evidence`: EVIDENCIA / CRITERIO COMPROVADO

## Planilha Frete viagem Placa OE.xlsx (OE, viagem, motorista) (`drivers`)

- Origem: Arquivo "Frete viagem Placa OE.xlsx", aba OE. Liga OE, viagem e motorista.
- *`oe`: OE / NR ORDEM EMBARQUE TRC / NR ORDEM EMBARQUE
- `trip`: VIAGEM / VIAGEM LTCC N° / CD VIAGEM TRANSPORTE
- `plate`: PLACA / CD PLACA VEICULO / PLACA DO VEÍCULO
- `driver`: NM MOTORISTA / MOTORISTA
- `driver_code`: CD MOTORISTA

## WYMS – tela DLG0102001W (usuários: matrícula e nome) (`users`)

- Origem: Exportar a tela DLG0102001W do WYMS (.csv ou .xlsx). LOGIN = matrícula, NOME = nome. Dá nome a separador e conferente; só essas duas colunas são guardadas.
- Colunas: LOGIN* (matrícula), NOME* (nome). As demais (CPF, e-mail, telefone) são descartadas.

## WYMS – tela DLG0501107W (histórico de pesagem) (`scale`)

- Origem: exportar a tela DLG0501107W do WYMS.
- Colunas: DATA/HORA ABERTURA DE PESO*, PLACA, TIPO DE OPERAÇÃO (EXPEDIÇÃO/DEVOLUÇÃO), OE, CARGA, PESO NF, PESO DE DIVERGÊNCIA.
- Expedição liga pela OE à auditoria; devolução liga pela CARGA ao DLG0403035W.

