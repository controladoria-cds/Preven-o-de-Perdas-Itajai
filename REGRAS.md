# Regras e pendências (auditoria 11/12/2026 contra o roteiro)

## Corrigido (testado, 49 testes OK)
- Data ajustada do faturamento: +1 dia se hora > 10 (10h59 fica, 11h00 vai ao dia seguinte). `core.adjusted_date`; data original em `date_original`.
- Placa normalizada (maiúscula, sem hífen/espaço): `core.plate_value`.
- Cabeçalho: quebras de linha/espaços múltiplos viram um espaço.
- Peso auditado sem peso na coleta: peso faturado da OE rateado entre as auditorias da OE (antes contava a OE inteira por evento).
- Ranking: "Total", "Total Geral" e "Totais" não entram nas categorias.

## Fontes e BATs (14/12/2026)
- `INSTALAR.bat`, `Atualizar-Dados.bat` (`atualizar.py`) e `Abrir-Painel.bat`; pasta de fontes configurável.
- Teste em banco temporário: 21 de 21 arquivos importados, rc=0. Período da listagem é só das 80 primeiras linhas.
- Pré-frio: 389 de 622 linhas sem temperatura preenchida na origem.

## Pendente: depende de decisão operacional
- Valor prevenido: operacional usa kg × R$/kg; roteiro pede soma do R$ com Analise de R$ = OK. Comprovar equivalência.
- % erros (qualquer anomalia) × acuracidade (só sobra) usam critérios diferentes; escolher um.
- Pré-frio: limite padrão 0 °C marca quase tudo FORA DA META. Definir limite por tipologia.
- Devolução: "peso devolvido" usa peso da nota; roteiro quer confirmar nota × recebido.
- Aderência: origem de Retornou/Não retornou ainda não confirmada.
- kg de anomalia usa valor absoluto; roteiro pede preservar sinal.

## Pendente: falta implementar
- Tabela de reconciliação Excel × app (indicador, fonte/célula, Excel, app, diferença, causa).
- Drill-down dos cartões; amostragem por item/SIF; devolução: clientes distintos e top itens/motivos/clientes.
- Fontes ausentes: Controle Testes Realizado.xlsm e Analise de Variancia.xlsx (conferir com valor salvo).

## Repetidos entre planilhas antigas e brutos (14/12/2026)
- Feito no cálculo (`core.drop_legacy_repeats`); o banco não perde registro.
- Antigo = arquivo `Analise...`, `Anomalias de Expedi...` ou `Pasta2`.
- Devolução 035W: carga+item. LEMG0148: nota+item. Erros HashData: OE+item. Custo: item+mês. Itens: item+SIF. Separador: carga.
- Consulta de OEs com erro: separador é quem separou o item na carga (DLG0406107W; sem o item, só se a carga teve um único separador); conferente é o da auditoria.
- Vale o bruto; o que só o antigo tinha (R$, placa, item com exceção) passa para o novo.
- Peso de referência diferente entre `Analise de Variancia` e `Base Itens`: vale `Base Itens` (conferir).
- Pode sobrar repetido escrito de forma diferente nas duas fontes; não conciliado com o Excel.

## Erros de expedição e erros por agente (14/12/2026)
- Divergência WYMS herda o processo da auditoria e entra no R$ de Erros de expedição.
- WYMS: auditado menor que conferido = falta; maior = sobra. Item trocado divide o valor nas duas partes; o total não muda.
- "Erros confirmados por agente" = falta/sobra na devolução (035W) das cargas que o agente auditou, pela data da devolução.
- Ligação: na pesagem (0501107W), o lançamento seguinte da placa após a expedição, se for DEVOLUÇÃO, dá o código de carga da devolução. Se for EXPEDIÇÃO, não há devolução.
- Duas expedições antes da devolução só em completa carga e TSP: informar OE + carga da devolução em Devoluções (`return_overrides`); vale sobre o automático.
- Sem informação manual, vale a última expedição antes da devolução (inclusive com três ou mais).
- Entram também os itens da tabela de devoluções auditadas (NF, viagem, placa+item) que a pesagem não ligou.
- Conta 1 erro por item quando o saldo (caixas recebidas − nota) é de 1 cx ou mais em módulo; só falta e sobra, sem danificado.
- A tabela de devoluções auditadas não muda com a ligação manual.
- Placas TSP cadastradas em Devoluções (`tsp_plates`) não geram erro do agente. Análise própria de TSP: pendente.
- Linha com mais de 1.000 caixas de divergência fica fora de todas as contas (`core.absurd`; devolução 035W/LEMG0148, WYMS, erros HashData). O banco não muda.

## Erros localizados e consulta por OE
- Erro localizado = 1 por item divergente (saldo ≥ 1 caixa) de cada auditoria, não por linha/palete. Auditoria com auditado/conferido fora de 0,5–1,5 fica fora.
- Vale para: linha "Erros" do gráfico diário, "Divergências por item", "Erros localizados por agente" e "Consulta de OEs com erro" (aba Auditorias).
- "Erros por agente" continua pela devolução.
- Meses de "Fechamento histórico" usam a contagem do fechamento no gráfico; a consulta usa sempre a contagem acima.

## Retorno do teste de aderência
- Depois da última data da LFTG0171 vale a devolução física (DLG0403035W), ignorando FALTA sem peso recebido. Sem registro nela conta como não retornou (confirmado pelo usuário em 14/12).

## Filtro Transportadora em Devoluções
- Balança e cargas auditadas não têm transportadora: vale a da NF na LFTG0171; sem NF, a principal da placa (estimativa).
