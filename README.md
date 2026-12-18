# Painel de Prevenção de Perdas | CDMI Itajaí

Abra **ABRIR_PAINEL.bat** com duplo clique. O painel inicia somente em **127.0.0.1** e abre o navegador quando estiver pronto. Na primeira abertura cria `.venv` e instala dependências; depois reutiliza o ambiente. Não precisa de administrador. Requer Python 3.12 ou 3.13 (validado em 3.12) e internet para a primeira instalação.

## Atalhos

- `INSTALAR.bat`: cria `.venv` e instala dependências.
- `Atualizar-Dados.bat`: importa a pasta de fontes sem abrir o painel. `--listar` só mostra arquivo, base, aba e período; `--substituir` troca versões anteriores; `--pasta CAMINHO` muda a origem.
- `Abrir-Painel.bat` (ou `ABRIR_PAINEL.bat`): abre o painel.
- Pasta de fontes: `..\Bases Automação` por padrão; mude com a variável `PAINEL_FONTES` ou `config_local.json` `{"fontes": "C:/..."}`.

## Uso

1. Abra **Importar bases** e solte todos os arquivos em **Vários arquivos de uma vez** (a base de cada um é reconhecida pelo nome; confira ou escolha). Também dá para enviar base por base nos grupos abaixo.
2. Escolha uma ou mais abas, confira a linha de cabeçalho, prévia e associação de campos. O mapeamento é salvo por grupo/código de tela.
3. Clique em **Processar bases**. O painel passa a usar a última importação concluída.
4. Escolha o mês de início na barra lateral. A janela padrão tem 30 dias a partir do dia 1. Em Personalizar, escolha as datas inicial e final no calendário. Períodos acima de 60 dias só são aplicados após confirmação. As abas de processo têm seus próprios filtros. O menu pode ser recolhido para mostrar só os ícones. Abra Configurações na lateral para alternar entre claro e escuro. Consulte os resultados gráficos nas abas. Em Histórico e pendências, na importação, você pode consultar a origem dos registros com pendência e exportá-los em CSV.

As bases reais fornecidas já foram importadas com sua origem identificada. Os testes sintéticos ficam em bancos temporários. Consulte **VALIDACAO.md**, **VALIDACAO_DADOS_REAIS.json** e as conciliações por OE em CSV.

Na Visão geral, use Preparar HTML para compartilhar e depois Baixar HTML. O arquivo contém gráficos e indicadores agregados do período.

## Arquivos aceitos

`.xlsx`, `.xlsm`, `.xlsb` e `.csv` (separador `;` ou `,`, utf-8 ou latin-1; vira uma aba única). O conteúdo é verificado para escolher o leitor. Arquivos são lidos sem alterar o original, executar macros ou atualizar consultas. XLSB usa valores salvos. Fórmulas sem resultado e erros de células XLSX/XLSM ficam como pendências. A leitura para após 200 linhas consecutivas sem entradas úteis, evitando o fim da área formatada. Tabelas com intervalos vazios maiores devem ser separadas em importações.

| Grupo | Abas / campos principais |
|---|---|
| Auditoria WYMS | DLG0406119W, DLG0406120W, DLG0406132W e DLG0406107W, cada código em seu campo |
| Auditoria HashData | Macro Auditoria: coleta; Base: histórico tratado; não são somadas para a mesma OE/data |
| Divergências HashData | Anomalias Auditorias **ou** Macro erros. Formulários com vários produtos viram linhas por bloco |
| Aderência HashData | Base HASHDATA e BD TESTE DE ADERÊNCIA, cabeçalho na linha 6 do controle |
| Pré-frio | Plan1: data, placa, OE e temperatura em °C |
| Devolução | LFTG0171, Anomalias Devolução e LEMG0148 |
| Amostragem | HashData, Base Item e Base Itens Exceção. Amostras é referência calculada e não cria novas coletas |
| Faturamento | Faturamento; selecione se o peso representa carga, NF ou item da NF |
| Itens / custos | Itens e embalagens por item/SIF; custo por kg, início/fim de vigência e origem |
| Equivalências | HASHDATA ID, WYMS ID, EVIDENCIA. Só cadastre correspondência comprovada entre as auditorias |

Custos podem vir no formato longo ou com meses nas colunas. Nesse caso, ative a opção correspondente. Somente colunas com datas explícitas viram vigências; médias e nomes genéricos não recebem período presumido. Custos de 2025 não valorizam divergências de 2026.

## Regras e pendências

- **Auditorias**: ID único de evento por sistema. Vários itens e responsáveis não multiplicam a contagem. Os IDs do separador não são IDs de auditoria: o vínculo usa carga e OE/viagem quando disponíveis, exigindo candidato único. Placa sozinha não cria vínculo.
- **Histórico HashData**: as parcelas de peso por responsável são somadas antes de selecionar a contagem histórica. Frações auxiliares do Excel não viram auditorias fracionárias. Coletas com ID têm preferência sobre histórico na mesma OE/data.
- **Faturamento**: deduplica na granularidade escolhida. Peso de carga repetido em NFs é contado uma vez. Peso conflitante fica pendente. Uma mesma NF/item repetida com pesos diferentes precisa ser resolvida ou ter sua granularidade ajustada.
- **Cobertura**: interseção de cargas faturadas e auditadas no mesmo período ÷ cargas faturadas. A data original difere da Data Ajustada do turno no legado. OE/VIAGEM WYMS não é convertida em OE sem evidência. Ausência de faturamento ou denominador mostra “Sem base para o cálculo”.
- **HashData × WYMS**: atividade de cada sistema preservada, gráfico semanal/mensal e participação WYMS. Consolidado só remove sobreposição com equivalência comprovada. Fontes recebidas cobrem períodos diferentes.
- **Acuracidade**: fórmula histórica confirmada como `1 − erros de sobra ÷ contagem de auditoria`, mas o universo do legado é diferente da contagem de eventos. A ativação do indicador operacional exige validação e evidência na tela de regras. Meta inicial 95%.
- **Prevenção**: peso divergente elegível × custo válido, com período e origem. Tipos/status elegíveis precisam ser validados. R$ 10/kg fica somente como estimativa no detalhe. Não soma devolução, resultado de teste ou valor do resumo de auditoria novamente. Valores ausentes ou ambíguos não recebem zero presumido.
- **Visão geral gerencial**: usa os campos consolidados do fechamento por Data Ajustada quando há registros do fechamento no intervalo selecionado e informa as datas cobertas. A prevenção histórica soma o R$ salvo para sobra e falta do separador com Analise de R$ igual a OK. Em intervalos sem fechamento, usa as bases operacionais e suas regras de validação.
- **Aderência**: somente HashData, coleta e resultado em etapas separadas. Meta inicial 15 com periodicidade a confirmar; o app só avalia atingimento após configuração. O campo de teste WYMS é preservado e não cria testes HashData.
- **Pré-frio**: sem medição, status vazio; acima do limite editável, FORA DA META; os demais valores, OK. Limite inicial 0 °C.
- **Devolução**: preserva NF de devolução e referência, filial, item e placa. Diferença física = peso recebido − peso da nota. Sem vínculo único, a diferença cruzada fica pendente.
- **Amostragem**: médias dos pares válidos por coleta; etiqueta ou cadastro de referência identificados. Embalagem primária + secundária permite calcular caixa líquida com item/SIF inequívoco. A referência líquida vem do cadastro. Coletas diferentes do mesmo produto continuam distintas.

## Histórico, atualizações e cópia de segurança

Importações idênticas não duplicam registros. Para atualizar a mesma base, marque a substituição controlada. Ela substitui arquivo/aba e IDs de auditoria coincidentes em outros nomes de arquivo; detalhes desses IDs são tratados como nova fotografia. Combine os arquivos complementares no mesmo processamento quando forem fragmentos da mesma fotografia. Versões anteriores ficam em SQLite, tabela `versions`. Falhas fazem rollback e preservam o último conjunto ativo.

Em **Importar bases**, consulte o histórico e use **Recalcular bases importadas** para reaplicar a normalização a partir dos originais guardados. Faça backup de `data/painel.sqlite3` com o painel fechado. A restauração pode ser feita substituindo o arquivo pelo backup; não há exclusão de histórico pela interface.

## Usuários e acesso

- Menu → Configurações: trocar a própria senha; GPDSANT2 (administrador) cria, redefine e exclui usuários.
- Senhas com no mínimo 8 caracteres, gravadas só como hash em `data/usuarios.json`. O arquivo nasce na primeira alteração.
- Administrador sem senha: apagar `data/usuarios.json` volta aos quatro usuários iniciais (desfaz criações e exclusões).
- Desenvolvedor: Gabriel Pelegrini Dal Santo, contato 8291 9814.

## Solução de problemas

- Python ausente: instale Python 3.12 para seu usuário em https://www.python.org/downloads/windows/ e marque Add Python to PATH. Ou defina `PAINEL_PYTHON` com o caminho do executável.
- Instalação bloqueada: verifique internet/proxy e liberação do PyPI com o TI. A primeira instalação pode levar alguns minutos. As próximas aberturas reutilizam o ambiente.
- Porta ocupada: procura automaticamente uma porta livre de 8501 a 8600.
- Falha ao iniciar: veja `logs/servidor.log`. Remova apenas `.venv/.requirements.sha256` para refazer a instalação na próxima abertura.
- Para fechar o servidor: use o PID registrado em `logs/ultima_execucao.json` no Gerenciador de Tarefas. Fechar a aba do navegador não encerra o servidor.

## Testes

Execute `.venv\Scripts\python.exe -m unittest -v test_core` na pasta do projeto. Testes usam bancos temporários e não alteram a produção. `ABRIR_PAINEL.bat -SmokeTest` testa o bootstrap, a escolha de porta e a saúde do servidor sem abrir navegador, encerrando o servidor ao final.

Para executar as oito telas em teste de interface: `.venv\Scripts\python.exe -m unittest -v test_interface`. O teste apenas lê a base. `requirements-lock.txt` fixa também as dependências transitivas do ambiente validado.
- `CABECALHOS_BASES.md`: cabeçalhos aceitos por base (gerado de core.py).
