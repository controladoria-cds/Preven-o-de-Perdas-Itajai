"""Leitura local, normalização, persistência transacional e indicadores rastreáveis."""
from __future__ import annotations
import datetime as dt
import hashlib
import io
import json
import math
from pathlib import Path
import re
import sqlite3
import unicodedata
import zipfile
from collections import Counter, defaultdict
from contextlib import contextmanager
from dataclasses import dataclass

def norm(value):
    return re.sub(r'[^A-Z0-9]+', ' ', unicodedata.normalize('NFKD', str(value or '')).encode('ascii', 'ignore').decode().upper()).strip()

def ident(v):
    if v is None or (isinstance(v, float) and math.isnan(v)): return ''
    if isinstance(v, (int,float)): return str(int(v)) if float(v).is_integer() else str(v)
    s=str(v).strip()
    return s[:-2] if re.fullmatch(r'\d+\.0',s) else s

def number(v):
    if v is None or isinstance(v,bool): return None
    if isinstance(v,(int,float)): return float(v) if math.isfinite(v) else None
    s=str(v).replace('R$', '').replace('kg','').replace('°C','').replace('\xa0','').replace(' ','').strip()
    if not s or s.startswith(('#','=')): return None
    if ',' in s: s=s.replace('.','').replace(',','.')
    try: return float(s)
    except (ValueError,TypeError): return None

def plate_value(v):
    s=ident(v)
    return re.sub(r'[^A-Z0-9]','',str(s).upper()) if s else s

def adjusted_date(stamp):
    # Fechamento: Dt Faturamento + 1 dia quando a hora é maior que 10 (10h59 fica no dia; 11h00 vai ao seguinte)
    try:
        d=dt.datetime.fromisoformat(str(stamp).strip())
    except ValueError: return str(stamp or '')
    if len(str(stamp).strip())<=10: return str(stamp)
    return ((d+dt.timedelta(days=1)) if d.hour>10 else d).date().isoformat()

def date_value(v):
    if v in (None,''): return ''
    if isinstance(v,dt.date): return v.isoformat(sep=' ') if isinstance(v,dt.datetime) else v.isoformat()
    if isinstance(v,(int,float)):
        if 1 <= v <= 120000: return (dt.datetime(1899,12,30)+dt.timedelta(days=v)).isoformat(sep=' ')
        return ''
    try:
        import pandas as pd

        s=str(v).strip()
        return pd.to_datetime(s,dayfirst=not bool(re.match(r'^\d{4}-',s)),errors='raise').isoformat(sep=' ')
    except (ValueError,TypeError,OverflowError): return ''

def serializable(v):
    if v is None: return None
    if isinstance(v,dt.date): return v.isoformat()
    if isinstance(v,float) and not math.isfinite(v): return None
    if hasattr(v,'item'): return v.item()
    return v

def dumps(v): return json.dumps(v,ensure_ascii=False,default=serializable,sort_keys=True)
def digest(v): return hashlib.sha256((v if isinstance(v,bytes) else dumps(v).encode('utf-8'))).hexdigest()

GROUPS={
 'wyms_aud':'WYMS – tela DLG0406119W (auditoria)', 'wyms_det':'WYMS – tela DLG0406120W (detalhe da auditoria)',
 'wyms_conf':'WYMS – tela DLG0406132W (conferente)', 'wyms_sep':'WYMS – tela DLG0406107W (separador)',
 'hash_aud':'HashData – Check List Auditoria', 'hash_legacy':'HashData – histórico da aba Base',
 'hash_det':'HashData – Check List Erros de Expedicao', 'test_collect':'HashData – Check List Teste de Aderencia',
 'test_result':'Teste de Aderência – resultado manual (opcional)', 'cold':'Planilha PRÉ FRIO.xlsx',
 'returns':'Devolução – relatório LFTG0171', 'return_det':'Devolução – tela DLG0403035W (anomalias físicas)',
 'return_ref':'Devolução – relatório LEMG0148', 'scale':'WYMS – tela DLG0501107W (histórico de pesagem)', 'sample':'HashData – Amostragem CDMI',
 'rounds':'HashData – Rondas', 'billing':'Planilha Expedido Mes.xlsx (faturamento)', 'items':'Planilha Base Itens.xlsx (itens e embalagens)',
 'costs':'Planilha Custo Item.xlsx (custo por kg)', 'links':'Equivalências HashData × WYMS (planilha manual)',
 'legacy_ref':'Fechamento – Base para conciliação',
 'drivers':'Planilha Frete viagem Placa OE.xlsx (OE, viagem, motorista)',
 'users':'WYMS – tela DLG0102001W (usuários: matrícula e nome)',
}
# Onde retirar cada base: aparece no help da tela de importação e em CABECALHOS_BASES.md.
SOURCES={
 'wyms_aud':'Exportar a tela DLG0406119W do WYMS. Aba esperada: DLG0406119W.',
 'wyms_det':'Exportar a tela DLG0406120W do WYMS. Aba esperada: DLG0406120W.',
 'wyms_conf':'Exportar a tela DLG0406132W do WYMS. Aba esperada: DLG0406132W.',
 'wyms_sep':'Exportar a tela DLG0406107W do WYMS por trimestre ou mês (semestre e ano inteiro não geram). Aceita .xlsx ou .csv. Aba esperada: DLG0406107W.',
 'hash_aud':'Exportação HashData. Ex.: "Check List Auditoria - <período>.xlsx", aba Coleta.',
 'hash_det':'Exportação HashData. Ex.: "Check List Erros de Expedicao - <período>.xlsx", aba Coleta. Colunas 1 a 6 viram uma linha por divergência.',
 'test_collect':'Exportação HashData. Ex.: "Check List Teste de Aderencia - <período>.xlsx", aba Coleta.',
 'test_result':'Opcional: o resultado já sai da devolução. Use só se tiver a aba BD TESTE DE ADERÊNCIA.',
 'cold':'Arquivo "PRÉ FRIO.xlsx", aba Plan1. STATUS com fórmula é recalculado pela temperatura.',
 'returns':'Relatório LFTG0171 (devolução). Aba esperada: LFTG0171.',
 'return_det':'Tela DLG0403035W (anomalias físicas da devolução).',
 'return_ref':'Relatório LEMG0148 (peso de referência da devolução). Aba esperada: LEMG0148.',
 'scale':'Exportar a tela DLG0501107W do WYMS (histórico de pesagem). Separa expedição e devolução; OE da expedição liga à auditoria, CARGA da devolução liga ao DLG0403035W.',
 'sample':'Exportação HashData. Ex.: "Amostragem CDMI - <período>.xlsx", aba Coleta.',
 'rounds':'Exportação HashData de Rondas, aba Coleta.',
 'billing':'Arquivo "Expedido Mes.xlsx" (ex.: aba Relatório 2).',
 'items':'Arquivo "Base Itens.xlsx" (ex.: aba Planilha1).',
 'costs':'Arquivo "Custo Item.xlsx", aba CUSTO GERAL, com os meses nas colunas.',
 'links':'Planilha manual com ID HashData, ID WYMS e evidência do vínculo.',
 'drivers':'Arquivo "Frete viagem Placa OE.xlsx", aba OE. Liga OE, viagem e motorista.',
 'users':'Exportar a tela DLG0102001W do WYMS (.csv ou .xlsx). LOGIN = matrícula, NOME = nome. Dá nome a separador e conferente; só essas duas colunas são guardadas.',
}
# Envio em lote: trecho do nome do arquivo (ou da aba) -> grupo. Ordem importa: o primeiro que casar vence.
FILE_HINTS=[('DLG0406119W','wyms_aud'),('DLG0406120W','wyms_det'),('DLG0406132W','wyms_conf'),('DLG0406107W','wyms_sep'),
 ('DLG0403035W','return_det'),('DLG0501107W','scale'),('LFTG0171','returns'),('LEMG0148','return_ref'),
 ('CHECK LIST AUDITORIA','hash_aud'),('ERROS DE EXPEDICAO','hash_det'),('TESTE DE ADERENCIA','test_collect'),
 ('AMOSTRAGEM','sample'),('RONDA','rounds'),('PRE FRIO','cold'),('EXPEDIDO','billing'),
 ('BASE ITENS','items'),('CUSTO ITEM','costs'),('FRETE','drivers'),('DLG0102001W','users')]
def guess_group(name,sheet_names=()):
    for text in [name,*sheet_names]:
        t=norm(text)
        for hint,group in FILE_HINTS:
            if hint in t: return group
    return None
ALIASES={
 'audit_id':['ID AUDITORIA','IDENTIFICADOR AUDITORIA','DLG0406119W','DLG0406120W','DLG0406132W','ID'],
 'date':['DATA','DATA HORA ABERTURA DE PESO','DATA COLETA','DATA DE INÍCIO','DT FATURAMENTO NFS','DATA DA AMOSTRA','DT ENTRADA SAIDA','DT ATUALIZACAO','DLG0403035W'],
 'end':['FIM AUDITORIA','FIM DE CONFERENCIA'], 'oe':['OE','NR ORDEM EMBARQUE TRC','NR ORDEM EMBARQUE','NUMERO OE','INFORME A OE','INFORME A OE ORDEM DE EMBARQUE','CARGA EXP'],
 'oe_trip':['OE / VIAGEM'], 'load':['CARGA','CARGA EXPEDIÇÃO WYMS N°'], 'trip':['VIAGEM','VIAGEM LTCC N°','CD VIAGEM TRANSPORTE'], 'ref_trip':['CD ORDEM CARGA REFERENCIA'],
 'plate':['PLACA','CD PLACA VEICULO','PLACA DO VEÍCULO','PLACA CARRETA','CD PLACA'],
 'agent':['AGENTE','AUDITOR','AGENTE DE PREVENÇÃO','NOME DO AGENTE DE PREVENÇÃO'],
 'checker':['CONFERENTE'], 'picker':['SEPARADOR','ID SEPARADOR'],
 'process':['PROCESSO PRIMARIO','PROCESSO','TIPO DA CARGA'], 'vehicle':['TIPO VEICULO','TIPOLOGIA','TP FATURAMENTO'],
 'status':['STATUS'], 'kind':['TIPO DE OPERACAO','TP DIV','TIPO DIVERGÊNCIA','TIPO','TIPO DIVERGENCIA'],
 'item':['ITEM','CD ITEM','CODIGO DO PRODUTO','COD PRODUTO','COD PRODUTO','COD PRODUTO','COD, PRODUTO','CODIGO PRODUTO','COD. PRODUTO','PRODUTO'],
 'description':['DESCRIÇÃO','NM ITEM','DESCRIÇÃO - ITEM'], 'qty':['QTD','QUANTIDADE','QNT','QTD UN'],
 'weight':['PESO AUDITADO','QT PESO BRUTO','PESO AUDITADO','PESO','QT PESO'],
 'nf':['NF','CD NF','CD NOTA FISCAL'], 'nf_ref':['NF DE REF','CD NF REF'], 'branch':['FILIAL','CD FILIAL'],
 'carrier':['TRANSPORTADORA','TRANSPORTADOR','NM TRANSPORTADOR','TRANSP RED.'],
 'temp':['PRÉ FRIO','TEMPERATURA'], 'result':['RESULTADO'], 'value':['VALOR R$','R$'],
 'reason':['DS MOTIVO DEVOLUCAO','MOTIVO','CD MOTIVO'],
 'note_weight':['PESO NF','PESO LÍQUIDO NF','QT PESO NOTA','QT PESO'],
 'received_weight':['PESO LÍQUIDO RECEBIDO','QT PESO RECEBIDO','QNT RECEBIDA'],
 'scale_diff':['PESO DE DIVERGENCIA'], 'conf_item':['CONFERIDO PRODUTO'], 'aud_item':['AUDITADO PRODUTO'],
 'conf_qty':['CONFERIDO QTD'], 'aud_qty':['AUDITADO QTD'],
 'conf_weight':['CONFERIDO PESO TOTAL'], 'aud_weight':['AUDITADO PESO TOTAL'],
 'conf_pallet':['CONFERIDO PALLET'], 'aud_pallet':['AUDITADO PALLET'],
 'conf_production':['CONFERIDO DATA DE PRODUÇÃO'], 'aud_production':['AUDITADO DATA DE PRODUÇÃO'],
 'sif':['SIF','SIF ORIGEM'], 'primary_pack':['PESO EMB PRIM','QT PESO EMB PRIMARIA','KG PRIM'],
 'secondary_pack':['PESO EMB SEC','QT PESO EMB SECUNDARIA','KG SEC'],
 'cost':['CUSTO KG','CUSTO POR KG'], 'valid_from':['VIGENCIA INICIO','INICIO VIGENCIA','PERIODO INICIO'],
 'valid_to':['VIGENCIA FIM','FIM VIGENCIA','PERIODO FIM'], 'cost_origin':['ORIGEM CUSTO','ORIGEM'],
 'reference_weight':['MÉDIA BRUTO','PESO REFERENCIA','PESO BRUTO CX'], 'net_reference':['MÉDIA LIQUIDO','KG MED'], 'exception':['ITEM COM EXCEÇÃO'],
 'audit_count':['QNT AUDITORIAS','CONTAGEM AUDITORIA'], 'anomaly_count':['QNT ANOMALIAS','CONTAGEM DE ANOMALIA'],
 'anomaly_weight':['PESO ANOMALIAS'], 'prevented':['PREVENIDO R$'], 'responsible':['RESP ERRO'],
 'driver':['NM MOTORISTA','MOTORISTA'], 'driver_code':['CD MOTORISTA'],
 'login':['LOGIN'], 'user_name':['NOME'], 'hash_id':['HASHDATA ID'], 'wyms_id':['WYMS ID'], 'evidence':['EVIDENCIA','CRITERIO COMPROVADO'],
}
NUM_FIELDS={'scale_diff','qty','weight','temp','value','note_weight','received_weight','conf_qty','aud_qty','conf_weight','aud_weight','primary_pack','secondary_pack','cost','reference_weight','net_reference','audit_count','anomaly_count','anomaly_weight','prevented'}
DATE_FIELDS={'date','end','valid_from','valid_to','conf_production','aud_production'}
FIELDS={
 'wyms_aud':['audit_id','date','end','load','oe_trip','plate','agent','checker','status','kind','process','weight'],
 'wyms_det':['audit_id','date','status','conf_item','aud_item','conf_qty','aud_qty','conf_weight','aud_weight','conf_pallet','aud_pallet','conf_production','aud_production'],
 'wyms_conf':['audit_id','date','end','load','plate','agent','checker','process'],
 'wyms_sep':['date','load','oe_trip','picker','item','weight','qty','status'],
 'hash_aud':['audit_id','date','end','oe','load','trip','plate','agent','checker','picker','process','vehicle','weight'],
 'hash_legacy':['date','oe','plate','agent','checker','picker','process','vehicle','weight','audit_count','anomaly_count','anomaly_weight','prevented','responsible'],
 'hash_det':['audit_id','date','oe','plate','agent','checker','picker','process','kind','item','qty','weight','value','responsible'],
 'test_collect':['audit_id','date','oe','load','trip','plate','agent','item','qty'],
 'test_result':['audit_id','date','oe','load','trip','nf','plate','agent','carrier','status','result','item','qty','weight','value'],
 'cold':['date','oe','plate','temp','vehicle','status'],
 'returns':['date','nf','nf_ref','branch','item','plate','carrier','reason','note_weight','received_weight','value'],
 'return_det':['date','nf','load','item','plate','note_weight','received_weight','kind','value'],
 'scale':['date','plate','kind','oe','load','note_weight','scale_diff'],
 'return_ref':['date','nf','branch','trip','ref_trip','item','plate','note_weight','received_weight','kind','status','reason'],
 'sample':['audit_id','date','agent','item','sif','qty','weight','reference_weight'],
 'rounds':['audit_id','date','agent','location','situation','recurring'],
 'billing':['date','oe','load','trip','plate','weight','vehicle','nf','nf_ref','item','branch','carrier'],
 'items':['item','sif','primary_pack','secondary_pack','reference_weight','net_reference','exception','description'],
 'costs':['item','sif','cost','valid_from','valid_to','cost_origin'],
 'links':['hash_id','wyms_id','evidence'],
 'legacy_ref':['date','oe','plate','vehicle','weight','audit_count','anomaly_count','anomaly_weight','prevented'],
 'drivers':['oe','trip','plate','driver','driver_code'],
 'users':['login','user_name'],
}
REQUIRED={g:['date'] for g in GROUPS}
REQUIRED.update(drivers=['oe'],rounds=['audit_id','date','situation'],wyms_aud=['audit_id','date'],wyms_det=['audit_id'],wyms_conf=['audit_id'],wyms_sep=['load','picker'],items=['item'],costs=['item','cost','valid_from','valid_to'],links=['hash_id','wyms_id','evidence'],users=['login','user_name'])

def auto_mapping(headers,group):
    lookup={norm(c):c for c in headers}
    result={}
    for f in FIELDS[group]:
        for alias in ALIASES.get(f,[f]):
            if norm(alias) in lookup: result[f]=lookup[norm(alias)]; break
    if group=='wyms_aud' and 'DLG0406119W' in headers: result['audit_id']='DLG0406119W'
    if group=='scale': result['date']=lookup.get(norm('DATA HORA ABERTURA DE PESO'),result.get('date',''))
    if group=='wyms_conf': result['audit_id']=lookup.get('DLG0406132W',result.get('audit_id',''))
    if group=='wyms_sep':
        result['date']=lookup.get('DATA DE CRIACAO',result.get('date',''))
        result['status']=lookup.get('DLG0406107W',result.get('status',''))
    if group=='test_collect': result.pop('item',None)  # blocos são tratados separadamente
    if group=='rounds':
        fields={'date':'DATA','location':'LOCAL','situation':'SITUAÇÃO','recurring':'RECORRENTE'}
        return {**result,**{key:lookup[norm(label)] for key,label in fields.items() if norm(label) in lookup}}
    if group=='sample': result['date']=lookup.get('DATA DA AMOSTRA',result.get('date',''))
    return {k:v for k,v in result.items() if v}

def workbook_kind(blob,name):
    if str(name).lower().endswith('.csv'): return 'csv'
    if not blob.startswith(b'PK'): raise ValueError('O conteúdo não é uma planilha Excel compatível. Use .xlsx, .xlsm, .xlsb ou .csv.')
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        names=set(z.namelist())
        if 'xl/workbook.bin' in names: return 'xlsb'
        if 'xl/workbook.xml' in names: return 'xlsx'
    raise ValueError('Arquivo Excel sem estrutura reconhecida.')

def csv_rows(blob):
    """CSV vira aba única: utf-8 (com ou sem BOM) ou latin-1 (export WYMS); separador ';' ou ','."""
    import csv

    try: text=blob.decode('utf-8-sig')
    except UnicodeDecodeError: text=blob.decode('latin-1')
    first=next((l for l in text.splitlines() if l.strip()),'')
    sep=';' if first.count(';')>=first.count(',') else ','
    return ([v if v.strip() else None for v in row] for row in csv.reader(io.StringIO(text,newline=''),delimiter=sep))

def sheets(blob,name):
    kind=workbook_kind(blob,name)
    if kind=='csv': return [Path(name).stem]
    if kind=='xlsb':
        import pandas as pd

        with pd.ExcelFile(io.BytesIO(blob),engine='calamine') as x: return x.sheet_names
    import openpyxl

    w=openpyxl.load_workbook(io.BytesIO(blob),read_only=True,data_only=True,keep_links=False)
    result=w.sheetnames; w.close(); return result

def detect_header(blob,name,sheet):
    preview=read_sheet(blob,name,sheet,1,limit=15,raw_preview=True)[1]
    best=(0,1)
    words={'DATA','ID','OE','PLACA','AGENTE','CARGA','ITEM','DT FATURAMENTO NFS','COD PRODUTO','CD ITEM','DLG0406119W','DLG0406120W','DLG0406132W','DLG0406107W','NM MOTORISTA','CD PLACA VEICULO'}
    for i,r in enumerate(preview,1):
        score=sum(norm(v) in words for v in r.values())
        if score>best[0]: best=(score,i)
    return best[1]

def read_sheet(blob,name,sheet,header=1,limit=None,raw_preview=False):
    """Pare após 200 linhas sem entradas (não percorre formatação até 1 milhão)."""
    kind=workbook_kind(blob,name)
    if kind=='csv':
        source=((i,vals,[]) for i,vals in enumerate(csv_rows(blob),1))
        close=lambda:None
    elif kind=='xlsb':
        import pandas as pd

        df=pd.read_excel(io.BytesIO(blob),sheet_name=sheet,header=None,engine='calamine',dtype=object,nrows=(limit+header if limit else None)).where(lambda x:x.notna(),None)
        source=((i+1,list(row),[]) for i,row in enumerate(df.itertuples(index=False,name=None)))
        close=lambda:None
    else:
        import openpyxl

        w=openpyxl.load_workbook(io.BytesIO(blob),read_only=True,data_only=True,keep_links=False)
        wf=openpyxl.load_workbook(io.BytesIO(blob),read_only=True,data_only=False,keep_links=False)
        def rows():
            for i,(cells,fcells) in enumerate(zip(w[sheet].iter_rows(),wf[sheet].iter_rows()),1):
                values=[]; errors=[]
                for j,(c,f) in enumerate(zip(cells,fcells)):
                    v=c.value
                    if c.data_type=='e': errors.append(f'{c.coordinate}: {v}'); v=None
                    if f.data_type=='f' and v is None: errors.append(f'{f.coordinate}: fórmula sem resultado salvo')
                    if isinstance(v,(int,float)) and re.fullmatch(r'0{2,}',c.number_format or ''): v=str(int(v)).zfill(len(c.number_format))
                    values.append(v)
                yield i,values,errors
        source=rows()
        def close(): w.close(); wf.close()
    headers=[]; result=[]; empty=0
    try:
        for lineno,vals,errors in source:
            if raw_preview:
                result.append({str(i):serializable(v) for i,v in enumerate(vals)})
                if limit and len(result)>=limit: break
                continue
            if lineno<header: continue
            if lineno==header:
                counts=defaultdict(int)
                for i,v in enumerate(vals):
                    h=' '.join(str(v or f'Coluna {i+1}').split()); counts[h]+=1
                    headers.append(h if counts[h]==1 else f'{h} [{counts[h]}]')
                continue
            raw={h:serializable(v) for h,v in zip(headers,vals)}
            meaningful=[v for h,v in raw.items() if norm(h) not in ('STATUS','COLUNA 1') and not norm(h).startswith(('CONTAGEM','COTAGEM'))]
            if not any(v not in (None,'') for v in meaningful):
                empty+=1
                if empty>=200: break
                continue
            empty=0
            if norm(next(iter(raw.values()),'')) in ('TOTAL','TOTAL GERAL','TOTAIS'): continue
            result.append({'_line':lineno,'_errors':errors,**raw})
            if limit and len(result)>=limit: break
    finally: close()
    return headers,result

@dataclass
class Batch:
    group:str
    name:str
    sheet:str
    rows:list
    mapping:dict
    fingerprint:str
    options:dict

def expand_monthly_costs(headers,rows):
    """Só converte colunas com mês/ano explícito; médias não viram vigência."""
    import pandas as pd

    months={}
    for h in headers:
        if not re.match(r'^(\d{1,2}/\d{1,2}/\d{2,4}|\d{4}-\d{2}-\d{2})',str(h)): continue
        parsed=date_value(h)
        if parsed:
            start=pd.Timestamp(parsed).replace(day=1)
            months[h]=(str(start.date()),str((start+pd.offsets.MonthEnd(0)).date()))
    expanded=[]
    for raw in rows:
        for h,(start,end) in months.items():
            if number(raw.get(h)) is not None:
                expanded.append(dict(raw,**{'CUSTO KG':raw[h],'VIGENCIA INICIO':start,'VIGENCIA FIM':end,'ORIGEM CUSTO':'Coluna '+h}))
    return list(headers)+['CUSTO KG','VIGENCIA INICIO','VIGENCIA FIM','ORIGEM CUSTO'],expanded

def expand_wide_errors(headers,rows):
    """Erros de Expedição bruto do HashData: até 6 divergências por linha (colunas '... 1' a '... 6') viram uma linha por divergência."""
    pattern=re.compile(r'^(TIPO DIVERGENCIA|CODIGO PRODUTO|QUANTIDADE PRODUTO|QUEM ERROU) ?(\d)\??$')
    blocks={}
    for h in headers:
        m=pattern.match(norm(h))
        if m: blocks.setdefault(int(m.group(2)),{})[m.group(1)]=h
    if not any('TIPO DIVERGENCIA' in b for b in blocks.values()): return headers,rows
    used={h for b in blocks.values() for h in b.values()}
    names={'TIPO DIVERGENCIA':'TIPO DIVERGENCIA','CODIGO PRODUTO':'CODIGO PRODUTO','QUANTIDADE PRODUTO':'QUANTIDADE','QUEM ERROU':'RESP ERRO'}
    # o peso da carga não é peso da anomalia: renomeia para não mapear em 'weight'
    base=[('PESO AUDITADO DA CARGA' if norm(h)=='PESO AUDITADO' else h) for h in headers if h not in used and not norm(h).startswith('INSERIR MAIS')]
    out=[]
    for raw in rows:
        common={('PESO AUDITADO DA CARGA' if norm(h)=='PESO AUDITADO' else h):raw.get(h) for h in headers if h not in used and not norm(h).startswith('INSERIR MAIS')}
        common['_line']=raw.get('_line'); common['_errors']=raw.get('_errors',[])
        for n in sorted(blocks):
            b=blocks[n]
            if not any(raw.get(h) not in (None,'') for h in b.values()): continue
            out.append(dict(common,**{names[k]:raw.get(h) for k,h in b.items()},**{'BLOCO DIVERGENCIA':n}))
    return base+list(names.values())+['BLOCO DIVERGENCIA'],out

def reduce_wyms(group,rows,mapping):
    """Exports WYMS completos: linhas CANCELADO saem (contavam como auditoria/anomalia) e o DLG0406107W,
    uma linha por caixa, vira uma linha por carga + OE/viagem + separador, com os itens dele separados por ";".
    Retorna (linhas, quantas foram ignoradas)."""
    if not group.startswith('wyms'): return rows,0
    status=mapping.get('status'); item=mapping.get('item'); seen={}; out=[]
    for r in rows:
        if status and norm(r.get(status))=='CANCELADO': continue
        if group=='wyms_sep':
            key=tuple(ident(r.get(mapping.get(f))) for f in ('load','oe_trip','picker'))
            if key in seen:
                seen[key][1].add(ident(r.get(item)))
                continue
            r=dict(r); seen[key]=(r,{ident(r.get(item))})
        out.append(r)
    if item:
        for r,items in seen.values(): r[item]=';'.join(sorted(items-{''}))
    return out,len(rows)-len(out)

def normalize_row(group,raw,mapping,options=None):
    options=options or {}
    r={'group':group,'issues':list(raw.get('_errors',[])),'source_line':raw.get('_line')}
    for f,col in mapping.items():
        v=raw.get(col)
        r[f]=number(v) if f in NUM_FIELDS else date_value(v) if f in DATE_FIELDS else plate_value(v) if f=='plate' else ident(v)
        if f in NUM_FIELDS and v not in (None,'') and r[f] is None: r['issues'].append(f'{f}: número inválido ({v})')
        if f in DATE_FIELDS and v not in (None,'') and not r[f]: r['issues'].append(f'{f}: data inválida ({v})')
    if group=='rounds' and r.get('date'):
        stamp=raw.get(mapping.get('date'))
        has_time = re.search(r'\d{1,2}:\d{2}',str(stamp))
        if not has_time and not (isinstance(stamp,(int,float)) and stamp%1):
            r['date']=''
            r['issues'].append('DATA de Rondas: informe data e horário da ocorrência')
    for f in REQUIRED[group]:
        if r.get(f) in (None,''): r['issues'].append(f'Campo obrigatório ausente: {f}')
    r['system']='WYMS' if group.startswith('wyms') else 'HashData' if group.startswith(('hash','test','rounds')) else ''
    # base de usuários traz CPF, e-mail e telefone: guarda só as colunas mapeadas
    r['raw']={k:v for k,v in raw.items() if k in mapping.values() or k.startswith('_')} if group=='users' else raw
    r['options']=options
    if group=='billing': r['grain']=options.get('grain','carga')  # Expedido Mes com NF repete o peso da carga em cada nota
    if group in ('returns','return_det','return_ref'):
        a,b=r.get('received_weight'),r.get('note_weight')
        r['difference']=a-b if a is not None and b is not None else None
    if group=='cold':
        temp=r.get('temp')
        # STATUS é recalculado pela temperatura: fórmula sem valor salvo na planilha não invalida a linha
        if temp is not None: r['issues']=[i for i in r['issues'] if 'fórmula sem resultado salvo' not in i]
        r['status']='' if temp is None else 'FORA DA META' if temp>options.get('temp_limit',0) else 'OK'
    if group=='wyms_det':
        a,b=r.get('aud_weight'),r.get('conf_weight')
        r['difference']=a-b if a is not None and b is not None else None
        diffs=[]
        for field,label in [('item','Produto'),('qty','Quantidade'),('weight','Peso'),('pallet','Palete'),('production','Data de produção')]:
            a,b=r.get('aud_'+field),r.get('conf_'+field)
            if a is not None and b is not None and a!=b: diffs.append(label)
        r['divergence_fields']=', '.join(diffs)
        r['is_anomaly']=norm(r.get('status')) not in ('OK','SEM DIVERGENCIA','') or bool(diffs)
        r['item']=next((i for i in (r.get('conf_item'),r.get('aud_item')) if i not in (None,'','0')),r.get('conf_item') or r.get('aud_item'))
    if group=='sample':
        r['pairs']=[]; nr={norm(k):v for k,v in raw.items()}
        for n in range(1,6):
            bal=number(nr.get(f'PESO BALANCA CAIXA {n}')); etq=number(nr.get(f'PESO ETIQUETA CAIXA {n}'))
            if bal is not None or etq is not None: r['pairs'].append({'box':n,'scale':bal,'label':etq})
        if not r['pairs'] and r.get('weight') is not None: r['pairs']=[{'box':1,'scale':r['weight'],'label':r.get('reference_weight')}]
    # Repetições do formulário viram linhas ligadas ao ID original.
    if group in ('hash_det','test_collect'):
        nr={norm(k):v for k,v in raw.items()}; blocks=[]
        for n in range(1,11):
            item=nr.get(f'CODIGO PRODUTO {n}',nr.get(f'ITEM {n}'))
            if ident(item):
                qty=nr.get(f'QUANTIDADE PRODUTO {n}',nr.get(f'QUANTIDADE DO ITEM {n}'))
                blocks.append({'block':n,'item':ident(item),'qty':number(qty),'kind':ident(nr.get(f'TIPO DIVERGENCIA {n}')),'responsible':ident(nr.get(f'QUEM ERROU {n}'))})
        if blocks: r['blocks']=blocks
    r['valid']=not any(x.startswith('Campo obrigatório') for x in r['issues'])
    return r

MAX_BOXES=1000  # divergência acima disso é erro de digitação/leitura, não perda

def box_balance(row):
    """Caixas recebidas menos caixas da nota (035W ou LEMG0148); None quando o relatório não traz."""
    raw = row.get('raw', {})
    def boxes(column):
        text = str(raw.get(column) if raw.get(column) is not None else '').strip()
        if ',' in text:
            text = text.replace('.', '').replace(',', '.')
        try:
            return float(text) if text else None
        except ValueError:
            return None
    for invoice, received in (('QTD NF CX', 'QTD REC CX'), ('Qt Volume Nota', 'Qt Volume Recebido')):
        sent, back = boxes(invoice), boxes(received)
        if sent is not None or back is not None:
            return (back or 0) - (sent or 0)
    return boxes('DIF, CAIXAS')


def absurd(row):
    group=row.get('group')
    if group in ('return_det','return_ref'): boxes=box_balance(row)
    elif group=='wyms_det': boxes=(row.get('aud_qty') or 0)-(row.get('conf_qty') or 0)
    elif group=='hash_det': boxes=row.get('qty')
    else: return False
    return abs(boxes or 0)>MAX_BOXES

# Planilhas de análise antigas repetem o que os relatórios brutos já trazem.
LEGACY_FILES=('Analise','Anomalias de Expedi','Pasta2')
# grupo: (campos que identificam o registro, um antigo por um novo?)
REPEAT_KEYS={'return_det':(('load','item'),True),'return_ref':(('nf','item'),True),'hash_det':(('oe','item'),True),
    'costs':(('item','valid_from'),True),'items':(('item','sif'),False),'wyms_sep':(('load',),False)}

def drop_legacy_repeats(rows):
    """Tira do cálculo o registro antigo que existe no bruto; o que só o antigo tinha passa para o novo. O banco não muda."""
    def key(r):
        fields=REPEAT_KEYS[r['group']][0]
        parts=[str(r.get(f) or '').strip().upper().removesuffix('.0').lstrip('0') for f in fields]
        if 'valid_from' in fields: parts[1]=parts[1][:7]
        return (r['group'],*parts) if parts[0] and (parts[-1] or fields[-1]=='sif') else None
    legacy=lambda r:str(r.get('source_file','')).startswith(LEGACY_FILES)
    new=defaultdict(list)
    for r in rows:
        if r.get('group') in REPEAT_KEYS and r.get('valid') and not legacy(r) and key(r): new[key(r)].append(r)
    used=set(); kept=[]
    for r in rows:
        if r.get('group') not in REPEAT_KEYS or not r.get('valid') or not legacy(r): kept.append(r); continue
        found=new.get(key(r),[]) if key(r) else []
        if REPEAT_KEYS[r['group']][1]:
            free=[n for n in found if id(n) not in used]
            found=[max(free,key=lambda n:sum(n.get(f)==v for f,v in r.items() if f!='raw'))] if free else []
        if not found: kept.append(r); continue
        for n in found:
            used.add(id(n))
            for field,value in r.items():
                if field!='issues' and not (r['group']=='wyms_sep' and field=='item') and value not in (None,'',[]) and n.get(field) in (None,'',[]): n[field]=value
    return kept

class Store:
    def __init__(self,path):
        self.path=Path(path); self.path.parent.mkdir(parents=True,exist_ok=True)
        with self.connect() as c:
            c.executescript('''CREATE TABLE IF NOT EXISTS imports(id INTEGER PRIMARY KEY,created TEXT,group_name TEXT,filename TEXT,sheet TEXT,fingerprint TEXT,valid_rows INTEGER,issues INTEGER,status TEXT,message TEXT);
            CREATE TABLE IF NOT EXISTS records(id INTEGER PRIMARY KEY,slot TEXT,import_id INTEGER,group_name TEXT,payload TEXT);
            CREATE INDEX IF NOT EXISTS records_group ON records(group_name);
            CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY,value TEXT);
            CREATE TABLE IF NOT EXISTS versions(import_id INTEGER,slot TEXT,payload TEXT);
            CREATE TABLE IF NOT EXISTS mappings(group_name TEXT PRIMARY KEY,value TEXT);''')
    @contextmanager
    def connect(self):
        c=sqlite3.connect(self.path,timeout=30)
        try:
            with c: yield c
        finally: c.close()
    def setting(self,key,default=None):
        with self.connect() as c: r=c.execute('SELECT value FROM settings WHERE key=?',(key,)).fetchone()
        return json.loads(r[0]) if r else default
    def save_setting(self,key,value):
        with self.connect() as c: c.execute('INSERT OR REPLACE INTO settings VALUES (?,?)',(key,dumps(value)))
    def mapping(self,group):
        with self.connect() as c: r=c.execute('SELECT value FROM mappings WHERE group_name=?',(group,)).fetchone()
        return json.loads(r[0]) if r else {}
    def history(self):
        import pandas as pd

        with self.connect() as c: return pd.read_sql_query('SELECT * FROM imports ORDER BY id DESC',c)
    def log_failure(self,inputs,message):
        with self.connect() as c:
            for group,name,sheet in inputs:
                c.execute('INSERT INTO imports(created,group_name,filename,sheet,valid_rows,issues,status,message) VALUES (?,?,?,?,?,?,?,?)',(dt.datetime.now().isoformat(),group,name,sheet,0,1,'falhou',str(message)))
    def groups(self):
        with self.connect() as c: return {r[0] for r in c.execute("SELECT DISTINCT group_name FROM imports WHERE status='concluído'")}
    def records(self,groups=None):
        with self.connect() as c:
            query='SELECT id,import_id,payload FROM records'; args=[]
            if groups: query+=' WHERE group_name IN ('+','.join('?' for _ in groups)+')'; args=list(groups)
            rows=c.execute(query,args).fetchall()
        return [r for r in drop_legacy_repeats([dict(json.loads(s),record_id=i,import_id=b) for i,b,s in rows]) if not absurd(r)]
    def process(self,batches,replace=False,report=None):
        """report: lista opcional que recebe, por arquivo/aba, linhas lidas, válidas e principais pendências."""
        prepared=[]
        # Normalize tudo antes de alterar o histórico ativo.
        for b in batches:
            missing=[f for f in REQUIRED[b.group] if not b.mapping.get(f)]
            if missing: raise ValueError(f'{b.name}/{b.sheet}: associe os campos {", ".join(missing)}.')
            records=[normalize_row(b.group,raw,b.mapping,b.options) for raw in b.rows]
            if records and not any(r['valid'] for r in records): raise ValueError(f'{b.name}/{b.sheet}: nenhuma linha válida. A base anterior foi preservada.')
            slot=dumps([b.group,b.name,b.sheet])
            # o separador passou a guardar os itens: o mesmo arquivo precisa ser relido
            fp=digest([b.fingerprint,b.mapping,b.options]+(['itens'] if b.group=='wyms_sep' else []))
            prepared.append((b,records,slot,fp))
            if report is not None:
                top=Counter(re.sub(r'\s*\(.*$','',i) for r in records for i in r['issues']).most_common(3)
                report.append({'Arquivo':b.name,'Aba':b.sheet,'Base':GROUPS[b.group],'Linhas lidas':len(records),
                               'Válidas':sum(r['valid'] for r in records),'Com pendência':sum(bool(r['issues']) for r in records),
                               'Principais pendências':'; '.join(f'{k} ({n})' for k,n in top)})
        # A aba tratada e o formulário de erros representam os mesmos eventos.
        active=self.records(['hash_det']) if any(b.group=='hash_det' for b in batches) else []
        incoming=[dict(r,source_sheet=b.sheet,source_file=b.name) for b,rs,_,_ in prepared if b.group=='hash_det' for r in rs]
        representations=defaultdict(set)
        for r in active+incoming:
            role='formulario' if norm(r.get('source_sheet'))=='MACRO ERROS' else 'tratada' if norm(r.get('source_sheet'))=='ANOMALIAS AUDITORIAS' else ''
            if role and r.get('oe') and r.get('date'): representations[(r['oe'],r['date'][:10])].add(role)
        if any(len(v)>1 for v in representations.values()):
            raise ValueError('Macro erros e Anomalias Auditorias se sobrepõem. Importe apenas uma representação das divergências de cada OE/data.')
        messages=[]
        with self.connect() as c:
            if replace:
                incoming_keys=defaultdict(set)
                incoming_slots={slot for _,_,slot,_ in prepared}
                for b,rs,slot,fp in prepared:
                    if b.group in ('wyms_aud','hash_aud','wyms_det','wyms_conf','rounds'):
                        incoming_keys[b.group].update(r['audit_id'] for r in rs if r.get('audit_id'))
                for rid,slot,iid,g,payload in c.execute('SELECT id,slot,import_id,group_name,payload FROM records').fetchall():
                    if g in incoming_keys and slot not in incoming_slots and json.loads(payload).get('audit_id') in incoming_keys[g]:
                        c.execute('INSERT INTO versions VALUES (?,?,?)',(iid,slot,payload))
                        c.execute('DELETE FROM records WHERE id=?',(rid,))
            for b,records,slot,fp in prepared:
                # Mesma fotografia ativa + mesmo mapeamento: operação idempotente.
                last=c.execute("SELECT fingerprint FROM imports WHERE group_name=? AND filename=? AND sheet=? AND status='concluído' ORDER BY id DESC LIMIT 1",(b.group,b.name,b.sheet)).fetchone()
                if last and last[0]==fp:
                    active_count=c.execute('SELECT COUNT(*) FROM records WHERE slot=?',(slot,)).fetchone()[0]
                    if active_count==len(records):
                        messages.append(f'{b.name} / {b.sheet}: já importado, sem duplicação.'); continue
                exists=c.execute('SELECT COUNT(*) FROM records WHERE slot=?',(slot,)).fetchone()[0]
                # mesmo arquivo e mapeamento, só o formato do separador mudou: relê sem exigir substituição
                same_file=b.group=='wyms_sep' and last and last[0]==digest([b.fingerprint,b.mapping,b.options])
                if exists and not replace and not same_file: raise ValueError(f'{b.name}/{b.sheet}: versão diferente já importada. Ative a substituição controlada.')
                c.execute('INSERT INTO imports(created,group_name,filename,sheet,fingerprint,valid_rows,issues,status,message) VALUES (?,?,?,?,?,?,?,?,?)',(dt.datetime.now().isoformat(),b.group,b.name,b.sheet,fp,sum(r['valid'] for r in records),sum(len(r['issues']) for r in records),'concluído',dumps({'mapping':b.mapping,'options':b.options})))
                iid=c.execute('SELECT last_insert_rowid()').fetchone()[0]
                c.execute('INSERT INTO versions SELECT import_id,slot,payload FROM records WHERE slot=?',(slot,))
                c.execute('DELETE FROM records WHERE slot=?',(slot,))
                for r in records:
                    r.update(source_file=b.name,source_sheet=b.sheet)
                    c.execute('INSERT INTO records(slot,import_id,group_name,payload) VALUES (?,?,?,?)',(slot,iid,b.group,dumps(r)))
                c.execute('INSERT OR REPLACE INTO mappings VALUES (?,?)',(b.group,dumps({'mapping':b.mapping,'sheet':b.sheet,'header':b.options.get('header',1)})))
                messages.append(f'{b.name} / {b.sheet}: {sum(r["valid"] for r in records)} linhas válidas; {sum(bool(r["issues"]) for r in records)} com pendências.')
        return messages
    def recalculate(self):
        with self.connect() as c:
            for rid,raw in c.execute('SELECT id,payload FROM records').fetchall():
                old=json.loads(raw); mapping=self._mapping_for_import(c,c.execute('SELECT import_id FROM records WHERE id=?',(rid,)).fetchone()[0])
                new=normalize_row(old['group'],old['raw'],mapping,old.get('options'))
                new.update(source_file=old['source_file'],source_sheet=old['source_sheet'])
                c.execute('UPDATE records SET payload=? WHERE id=?',(dumps(new),rid))
    def _mapping_for_import(self,c,iid):
        return json.loads(c.execute('SELECT message FROM imports WHERE id=?',(iid,)).fetchone()[0])['mapping']

def standardize_agents(records):
    """Use a single display name across sources, retaining the original payload."""
    agents={str(row['agent']) for row in records if row.get('agent')}
    clean={raw:' '.join(raw.upper().replace('’',"'").split()) for raw in agents}
    coded=re.compile(r'^([A-Z0-9._]+)\s*[-–—:|]\s*(.+)$')
    numbered=re.compile(r'^(\d+)\s+(.+)$')
    plain={norm(name) for name in clean.values() if not coded.match(name) and not numbered.match(name)}
    aliases=defaultdict(set)
    names_by_raw={}
    for raw,name in clean.items():
        match=coded.match(name) or numbered.match(name)
        if match:
            code,proposed=match.groups()
            if any(c.isdigit() for c in code) or norm(proposed) in plain or ' - ' in name:
                aliases[code].add(norm(proposed))
                name=proposed
        if any(c.isalpha() for c in name) and not any(c.isdigit() for c in name) and '@' not in name:
            names_by_raw[raw]=name

    candidates=defaultdict(set)
    for name in names_by_raw.values():
        candidates[norm(name)].add(name)
    preferred={key:max(names,key=lambda name: (sum(c.isalpha() and not c.isascii() for c in name),name))
               for key,names in candidates.items()}
    display={}
    for raw,name in clean.items():
        matches=aliases.get(name)
        if matches:
            display[raw]=preferred.get(next(iter(matches)),'') if len(matches)==1 else ''
        else:
            display[raw]=preferred.get(norm(names_by_raw.get(raw,'')),'')
    records=[dict(row,agent=display[str(row['agent'])]) if row.get('agent') else row for row in records]
    # DLG0406119W traz só a matrícula do conferente; o nome vem de quem traz "matrícula-nome" (DLG0406132W).
    coded_checker=re.compile(r'^0*(\d{5,})\s*-\s*(.+)$'); bare=re.compile(r'^0*(\d{5,})$')
    checkers={m.group(1):m.group(2).strip() for row in records if (m:=coded_checker.match(str(row.get('checker') or '')))}
    # base de usuários (DLG0102001W) tem prioridade: LOGIN = matrícula de separador/conferente
    checkers.update({m.group(1):str(row['user_name']).strip() for row in records
                     if row.get('group')=='users' and row.get('user_name') and (m:=bare.match(str(row.get('login') or '').strip()))})
    def person(value):
        m=coded_checker.match(str(value)) or bare.match(str(value).strip())
        return (m.group(2).strip() if m.lastindex==2 else checkers.get(m.group(1),value)) if m else value
    return [dict(row,**{f:person(row[f]) for f in ('checker','picker') if row.get(f)}) for row in records]


def audit_key(r):
    if r.get('audit_id'): return r['system']+':'+r['audit_id']
    return r['system']+':'+digest([r.get('date'),r.get('oe'),r.get('plate'),r.get('agent'),r.get('checker')])[:24]

def build_audits(records):
    events={}; conflicts=[]
    raw=[r for r in records if r['group']=='hash_aud' and r['valid']]
    raw_universe={(r.get('oe'),r.get('date','')[:10]) for r in raw}
    # A aba Base distribui o peso entre responsáveis; agrega as parcelas antes de
    # selecionar o marcador de auditoria. Nunca soma as frações auxiliares como eventos.
    legacy=defaultdict(list)
    for r in records:
        if r['group']=='hash_legacy' and r['valid']: legacy[audit_key(r)].append(r)
    legacy_events=[]
    for key,rs in legacy.items():
        markers=[r for r in rs if (r.get('audit_count') or 0)>=0.5]
        if not markers: continue
        chosen=dict(markers[0]); source=chosen['source_file']
        parts=[r for r in rs if r['source_file']==source]
        chosen['weight']=sum(r['weight'] for r in parts if r.get('weight') is not None) if any(r.get('weight') is not None for r in parts) else None
        chosen['legacy_weight_rows']=[r['source_line'] for r in parts]
        legacy_events.append(chosen)
    for r in [r for r in records if r['group']!='hash_legacy']+legacy_events:
        if r['group'] not in ('wyms_aud','hash_aud','hash_legacy') or not r['valid']: continue
        if r['group']=='hash_legacy':
            if (r.get('oe'),r.get('date','')[:10]) in raw_universe: continue
            if (r.get('audit_count') or 0)<0.5: continue
        if r['group']=='wyms_aud' and norm(r.get('status')) not in ('FINALIZADO','CONCLUIDO','REALIZADO','FINALIZADA',''): continue
        key=audit_key(r)
        if key in events:
            previous=events[key]
            incompatible=[f for f in ('date','oe','load','oe_trip','plate','agent') if previous.get(f) and r.get(f) and previous[f]!=r[f]]
            if incompatible: conflicts.append({'tipo':'Auditoria com versões conflitantes','chave':key,'campos':','.join(incompatible),'arquivo':r['source_file'],'linha':r['source_line']})
            continue
        e=dict(r,event_key=key,consolidated_key=key,checkers=[r['checker']] if r.get('checker') else [],pickers=[r['picker']] if r.get('picker') else [])
        events[key]=e
    # Equivalência explícita é a única deduplicação entre sistemas.
    links=[r for r in records if r['group']=='links' and r['valid']]
    left=defaultdict(set); right=defaultdict(set)
    for r in links: left[r['hash_id']].add(r['wyms_id']); right[r['wyms_id']].add(r['hash_id'])
    for r in links:
        h,w='HashData:'+r['hash_id'],'WYMS:'+r['wyms_id']
        if len(left[r['hash_id']])>1 or len(right[r['wyms_id']])>1:
            conflicts.append({'tipo':'Equivalência ambígua','chave':h+' / '+w}); continue
        if h in events and w in events: events[w]['consolidated_key']=h
        else: conflicts.append({'tipo':'Equivalência sem auditoria importada','chave':h+' / '+w})
    wyms_by_load=defaultdict(list)
    hash_by_oe_day=defaultdict(list)
    for event in events.values():
        if event['system']=='WYMS' and event.get('load'):
            wyms_by_load[event['load']].append(event)
        elif event['system']=='HashData' and event.get('oe'):
            hash_by_oe_day[(event['oe'],event.get('date','')[:10])].append(event)
    aux=[]
    for r in records:
        if r['group'] not in ('wyms_det','wyms_conf','wyms_sep','hash_det'): continue
        targets=[]; criterion=''
        if r['group'] in ('wyms_det','wyms_conf'):
            key='WYMS:'+r.get('audit_id',''); targets=[events[key]] if key in events else []; criterion='ID da auditoria'
        elif r['group']=='wyms_sep':
            candidates=wyms_by_load.get(r.get('load'),[])
            if r.get('oe_trip'): candidates=[e for e in candidates if r['oe_trip']==e.get('oe_trip')]
            targets=candidates; criterion='Carga + OE/viagem' if r.get('oe_trip') else 'Carga única no universo importado'
            if not targets: continue  # o export traz todas as cargas; só as auditadas interessam
        else:
            # ID do formulário de anomalias é próprio, não é ID da coleta de auditoria.
            candidates=hash_by_oe_day.get((r.get('oe'),r.get('date','')[:10]),[])
            checker=norm(r['checker']) if r.get('checker') else None
            targets=[e for e in candidates if checker is None or checker==norm(e.get('checker'))]
            criterion='OE + data + conferente quando disponível'
        rr=dict(r,link_status='vinculado' if len(targets)==1 else 'ambíguo' if targets else 'ausente',link_criterion=criterion)
        if len(targets)==1:
            e=targets[0]; rr['parent_key']=e['event_key']
            for f,target in [('checker','checkers'),('picker','pickers')]:
                if r.get(f) and r[f] not in e[target]: e[target].append(r[f])
            if r['group']=='wyms_conf' and not e.get('process'): e['process']=r.get('process','')
            for f in ('date','agent','plate','load','oe','process','vehicle'):
                if not rr.get(f): rr[f]=e.get(f,'')
        else: conflicts.append({'tipo':GROUPS[r['group']]+' – vínculo '+rr['link_status'],'chave':r.get('audit_id') or r.get('load') or r.get('oe'),'arquivo':r['source_file'],'linha':r['source_line']})
        aux.append(rr)
    # WYMS só traz o processo na auditoria (às vezes depois do detalhe): a divergência herda dela.
    by_key={e['event_key']:e for e in events.values()}
    for rr in aux:
        parent=by_key.get(rr.get('parent_key'))
        if parent and not rr.get('process'): rr['process']=parent.get('process','')
    return list(events.values()),aux,conflicts

def billing_loads(records):
    rows=[r for r in records if r['group']=='billing' and r['valid']]; buckets=defaultdict(list); issues=[]
    for r in rows:
        key=(r.get('branch',''),r.get('oe') or ('CARGA:'+r['load'] if r.get('load') else ''))
        if not key[1]: issues.append({'tipo':'Faturamento sem OE/carga','arquivo':r['source_file'],'linha':r['source_line']}); continue
        buckets[key].append(r)
    result=[]
    for key,rs in buckets.items():
        grain={r.get('grain','carga') for r in rs}; weights=[]; seen={}; ambiguous=False
        for r in rs:
            k='carga' if r.get('grain','carga')=='carga' else (r.get('nf') or r.get('nf_ref'),'') if r.get('grain')=='nf' else (r.get('nf') or r.get('nf_ref'),r.get('item'))
            if k!='carga' and not k[0]: ambiguous=True
            w=r.get('weight'); w=round(w,2) if w is not None else None  # 952.18 vs 952.180000000001
            if k in seen and seen[k]!=w: ambiguous=True
            else: seen[k]=w
        if len(grain)>1: ambiguous=True
        weight=None if ambiguous or any(v is None for v in seen.values()) else sum(seen.values())
        if weight is None: issues.append({'tipo':'Peso faturado ausente ou granularidade conflitante','chave':str(key)})
        first=dict(min(rs,key=lambda r:r.get('date',''))); first['date_original']=first.get('date',''); first['date']=adjusted_date(first.get('date',''))
        first.update(load_key=key,total_weight=weight,nfs=sorted({r.get('nf') or r.get('nf_ref') for r in rs if r.get('nf') or r.get('nf_ref')}))
        result.append(first)
    return result,issues

def filter_records(rows,start=None,end=None,system=None,process=None,agent=None,carrier=None,vehicle=None):
    result=[]
    for r in rows:
        day=r.get('date','')[:10]
        if start and (not day or day<str(start)): continue
        if end and (not day or day>str(end)): continue
        if any(v and r.get(f)!=v for f,v in [('system',system),('process',process),('agent',agent),('carrier',carrier),('vehicle',vehicle)]): continue
        result.append(r)
    return result

def test_flow(records,overrides=()):
    """Coletas de aderência + resultado. Sem resultado importado, deriva da devolução:
    OE -> viagem (frete) -> NFs da LEMG0148 -> devoluções (LFTG0171) na mesma placa, qualquer item
    (item trocado conta como retornado). Sem NF, vale placa + até 15 dias + mesmo item.
    `overrides` = OEs marcadas manualmente como retornadas."""
    collect={}; results=[]
    for r in records:
        if r['group']=='test_collect' and r['valid']: collect[r.get('audit_id') or digest([r.get('oe'),r.get('date'),r.get('plate')])]=r
    for r in records:
        if r['group']!='test_result' or not r['valid']: continue
        matches=[(k,c) for k,c in collect.items() if ((r.get('audit_id') and r['audit_id']==c.get('audit_id')) or (r.get('oe') and c.get('oe')==r['oe'] and c.get('date','')[:10]==r.get('date','')[:10] and (not r.get('plate') or r['plate']==c.get('plate'))))]
        results.append(dict(r,collection_id=matches[0][0] if len(matches)==1 else '',link_status='vinculado' if len(matches)==1 else 'ambíguo' if matches else 'ausente',link_criterion='ID ou OE + data + placa'))
    done={r['collection_id'] for r in results if r.get('collection_id')}
    manual={ident(o.get('oe')):o for o in overrides if ident(o.get('oe'))}
    returns=[r for r in records if r['group']=='returns' and r['valid']]
    # A LFTG0171 para antes das outras bases: depois da última data dela vale a devolução física (DLG0403035W), sem falta.
    covered=max((r.get('date','')[:10] for r in returns),default='')
    returns+=[r for r in records if r['group']=='return_det' and r['valid'] and r.get('date','')[:10]>covered
              and (not norm(r.get('kind')).startswith('FALTA') or (r.get('received_weight') or 0)>0)]  # falta parcial voltou
    by_plate=defaultdict(list)
    for r in returns:
        if r.get('plate'): by_plate[r['plate']].append(r)
    nfs_by_trip=defaultdict(set)
    for r in records:
        if r['group']=='return_ref' and r['valid'] and r.get('trip') and r.get('nf'): nfs_by_trip[r['trip']].add(r['nf'])
    by_oe=defaultdict(list)
    for r in records:
        if r['group']=='drivers' and r['valid'] and r.get('oe') and r['oe']!='0': by_oe[r['oe']].append(r)
    last_return=max((r.get('date','')[:10] for r in returns),default='')
    carrier_of={p:next((x['carrier'] for x in rs if x.get('carrier')),'') for p,rs in by_plate.items()}
    for key,c in collect.items():
        if key in done: continue
        oe=c.get('oe') or ''; day=c.get('date','')[:10]
        found_plate=re.search(r'[A-Z]{3}\d[A-Z0-9]\d{2}',str(c.get('plate') or '').upper())  # placa pode vir em texto livre
        plate=found_plate.group(0) if found_plate else (c.get('plate') or '')
        items={b.get('item') for b in c.get('blocks',[]) if b.get('item')}
        drivers=by_oe.get(oe,[])
        trips={d['trip'] for d in drivers if d.get('trip')}|({c['trip']} if c.get('trip') else set())
        nfs=set().union(*(nfs_by_trip[t] for t in trips)) if trips else set()
        found=[]; criterion=''
        if nfs:
            found=[r for r in returns if (r.get('nf') in nfs or r.get('nf_ref') in nfs) and (not plate or not r.get('plate') or r['plate']==plate)]
            if found: criterion='NF da viagem + placa'+('' if any(r.get('item') in items for r in found) else ' (item trocado)')
        if not found and plate and day:
            limit=(dt.date.fromisoformat(day)+dt.timedelta(days=15)).isoformat()
            found=[r for r in by_plate.get(plate,[]) if day<=r.get('date','')[:10]<=limit and r.get('item') in items]
            if found: criterion='Placa + item em até 15 dias'
        override=manual.get(oe)
        if override: status,criterion='RETORNOU','Marcado manualmente'+(': '+override['note'] if override.get('note') else '')
        elif found: status='RETORNOU'
        else:
            # devoluções importadas ainda não cobrem a janela de 15 dias do teste: aguarda em vez de reprovar
            limit=(dt.date.fromisoformat(day)+dt.timedelta(days=15)).isoformat() if day else ''
            status='AGUARDANDO' if not last_return or last_return<limit else 'NAO RETORNOU'
        results.append({'group':'test_result','valid':True,'issues':[],'system':'HashData','audit_id':key,'collection_id':key,
            'oe':oe,'plate':plate,'date':c.get('date',''),'agent':c.get('agent',''),'result':status,'link_status':'derivado',
            'link_criterion':criterion or ('Devoluções ainda não importadas até a janela do teste' if status=='AGUARDANDO' else 'Nenhuma devolução encontrada'),'manual':bool(override),
            'carrier':next((r.get('carrier') for r in found if r.get('carrier')),carrier_of.get(plate,'')),
            'driver':', '.join(sorted({d['driver'] for d in drivers if d.get('driver')})),
            'return_nf':', '.join(sorted({r['nf'] for r in found if r.get('nf')})[:3]),'value':None})
    for r in results:
        # resultados importados (legado) também recebem motorista e marcação manual por OE
        if not r.get('driver'): r['driver']=', '.join(sorted({d['driver'] for d in by_oe.get(r.get('oe') or '',[]) if d.get('driver')}))
        override=manual.get(r.get('oe') or '')
        if override and not r.get('manual'):
            r.update(result='RETORNOU',manual=True,link_criterion='Marcado manualmente'+(': '+override['note'] if override.get('note') else ''))
    return list(collect.values()),results

def sample_analysis(records):
    result=[]; items=[r for r in records if r['group']=='items' and r['valid']]
    seen=set()
    for r in records:
        if r['group']!='sample' or not r['valid']: continue
        key=r.get('audit_id') or digest([r.get('date'),r.get('item'),r.get('sif'),r.get('raw')])
        if key in seen: continue
        seen.add(key); rr=dict(r)
        matches=[i for i in items if i.get('item')==r.get('item')]
        exact=[i for i in matches if norm(i.get('sif'))==norm(r.get('sif')) and i.get('sif')]
        general=[i for i in matches if not i.get('sif')]
        chosen=exact or general
        # Mesma embalagem repetida é equivalente; valores conflitantes não são escolhidos.
        unique={dumps([i.get('primary_pack'),i.get('secondary_pack'),i.get('reference_weight'),i.get('exception')]):i for i in chosen}
        item=next(iter(unique.values())) if len(unique)==1 else None
        if item and norm(item.get('exception'))=='SIM' and not exact: item=None
        pairs=[]
        for p in r.get('pairs',[]):
            q=dict(p); ref=p['label']; q['reference']='etiqueta'
            if ref is None and item and item.get('reference_weight') is not None:
                ref=item['reference_weight']; q['reference']='cadastro '+item['source_file']+'/'+item['source_sheet']
            q['label']=ref
            if p['scale'] is not None and ref is not None: pairs.append(q)
        rr['valid_pairs']=len(pairs)
        rr['scale_mean']=sum(p['scale'] for p in pairs)/len(pairs) if pairs else None
        rr['label_mean']=sum(p['label'] for p in pairs)/len(pairs) if pairs else None
        rr['difference']=rr['scale_mean']-rr['label_mean'] if pairs else None
        rr['reference']='; '.join(sorted({p['reference'] for p in pairs})) or 'Sem referência válida'
        pack=(item.get('primary_pack') or 0)+(item.get('secondary_pack') or 0) if item and item.get('primary_pack') is not None and item.get('secondary_pack') is not None else None
        rr['net_scale_mean']=rr['scale_mean']-pack if rr['scale_mean'] is not None and pack is not None else None
        rr['net_label_mean']=item.get('net_reference') if item else None
        rr['net_difference']=rr['net_scale_mean']-rr['net_label_mean'] if rr['net_scale_mean'] is not None and rr['net_label_mean'] is not None else None
        rr['packaging_kg']=pack
        rr['packaging_origin']=(item['source_file']+'/'+item['source_sheet']+' linha '+str(item['source_line'])) if item else 'Embalagem ausente/ambígua por item e SIF'
        result.append(rr)
    return result

def value_anomalies(records,aux,eligible_kinds=(),eligible_statuses=()):
    costs_by_item=defaultdict(list)
    for r in records:
        if r['group']=='costs' and r['valid']:
            costs_by_item[r.get('item')].append(r)
    eligible_kinds={norm(v) for v in eligible_kinds}
    eligible_statuses={norm(v) for v in eligible_statuses}
    # Sem peso na divergência (HashData; WYMS jul–ago): kg = caixas × peso líquido da caixa (Base Itens), só se o item tiver um valor único.
    nets=defaultdict(set)
    for r in records:
        if r['group']=='items' and r['valid'] and r.get('net_reference'): nets[r.get('item')].add(r['net_reference'])
    box_kg=lambda item:next(iter(nets[item])) if len(nets.get(item,()))==1 else None
    # WYMS: linhas conferido × auditado não ficam alinhadas por item; soma o líquido por auditoria e item e lança uma vez só.
    wyms_net=defaultdict(float); unknown=set(); totals=defaultdict(lambda:[0.0,0.0])
    for r in aux:
        if r['group']!='wyms_det': continue
        totals[r.get('parent_key')][0]+=r.get('conf_qty') or 0; totals[r.get('parent_key')][1]+=r.get('aud_qty') or 0
        if r.get('conf_weight') or r.get('aud_weight'): continue
        for side,sign in (('aud',1),('conf',-1)):
            item,qty=r.get(side+'_item'),r.get(side+'_qty') or 0
            if item in (None,'','0') or not qty: continue
            if box_kg(item) is None: unknown.add((r.get('parent_key'),item))
            else: wyms_net[r.get('parent_key'),item]+=sign*qty*box_kg(item)
    # auditado/conferido fora de 0,5–1,5 = auditoria não feita ou contada em dobro: não estima
    incomplete={k for k,(c,a) in totals.items() if not c or not 0.5<=a/c<=1.5}
    assigned=set()
    result=[]; seen=set()
    for parent in aux:
        if parent['group'] not in ('hash_det','wyms_det'): continue
        if parent['group']=='wyms_det' and not parent.get('is_anomaly'): continue
        blocks=parent.get('blocks') or [{}]
        for block in blocks:
            r=dict(parent,**block)
            key=digest([r['group'],r.get('parent_key') or r.get('audit_id'),r.get('date'),r.get('item'),r.get('qty'),r.get('kind'),r.get('conf_pallet'),r.get('aud_pallet'),r.get('conf_production'),r.get('aud_production'),r.get('block'),r.get('weight'),r.get('difference')])
            if key in seen: continue
            seen.add(key)
            # Quantidade de caixas sem peso unitário não vira kg por aproximação.
            kg=abs(r['difference']) if r.get('difference') is not None else abs(r['weight']) if r.get('weight') is not None and not block else None
            estimated=False; signed=[]
            if r['group']=='wyms_det' and not r.get('conf_weight') and not r.get('aud_weight') and r.get('parent_key') not in incomplete:
                keys={(r.get('parent_key'),i) for i in (r.get('conf_item'),r.get('aud_item')) if i not in (None,'','0')}-assigned
                if not keys&unknown:  # item sem peso na Base Itens: mantém o kg informado
                    kg=round(sum(abs(wyms_net[k]) for k in keys),3); assigned|=keys; estimated=True
                    signed=[wyms_net[k] for k in keys]
            elif kg is None and r.get('qty') and box_kg(r.get('item')) is not None:
                kg=round(abs(r['qty'])*box_kg(r.get('item')),3); estimated=True
            if r['group']=='wyms_det':
                # Auditado menor que o conferido é falta; maior é sobra. Item trocado tem as duas partes.
                if not any(signed):
                    signed=[(r.get('aud_qty') or 0)-(r.get('conf_qty') or 0) or (r.get('aud_weight') or 0)-(r.get('conf_weight') or 0)]
                short=-sum(v for v in signed if v<0); over=sum(v for v in signed if v>0)
                r['shortage_share']=short/(short+over) if short+over else None
            eligible=(not eligible_kinds or norm(r.get('kind')) in eligible_kinds) and (not eligible_statuses or norm(r.get('status')) in eligible_statuses) and r.get('link_status')=='vinculado'
            # o tipo derivado é só para exibir: não muda o que entra no valor prevenido
            if r.get('shortage_share') in (0,1): r['kind']='FALTA' if r['shortage_share'] else 'SOBRA'
            day=r.get('date','')[:10]
            matches=[c for c in costs_by_item.get(r.get('item'),[]) if c.get('valid_from','')[:10]<=day<=c.get('valid_to','')[:10] and (not c.get('sif') or c.get('sif')==r.get('sif'))]
            uniq={dumps([c.get('cost'),c.get('valid_from'),c.get('valid_to'),c.get('cost_origin')]):c for c in matches}
            cost=next(iter(uniq.values())) if len(uniq)==1 else None
            confirmed=kg*cost['cost'] if eligible and kg is not None and cost and cost['cost'] is not None and cost['cost']>=0 else None
            r.update(divergent_kg=kg,kg_estimated=estimated,eligible=eligible,cost_per_kg=cost['cost'] if cost else None,cost_origin=(cost.get('cost_origin') or cost['source_file']) if cost else '',cost_period=(cost['valid_from']+' a '+cost['valid_to']) if cost else '',confirmed_value=confirmed,estimated_10kg=kg*10 if kg is not None else None,valuation_status='confirmado' if confirmed is not None else 'Regra de inclusão/vínculo não validado' if not eligible else 'Peso ou custo válido ausente/ambíguo')
            result.append(r)
    return result

def return_links(records):
    sources=[r for r in records if r['group'] in ('return_det','return_ref') and r['valid']]; out=[]
    index=defaultdict(list)
    for s in sources: index[(s['group'],s.get('nf'),s.get('item'))].append(s)
    for r in records:
        if r['group']!='returns' or not r['valid']: continue
        rr=dict(r)
        for g in ('return_det','return_ref'):
            candidates=list(index.get((g,r.get('nf'),r.get('item')),[]))
            if g=='return_ref' and r.get('nf_ref') and r.get('nf_ref')!=r.get('nf'): candidates+=index.get((g,r['nf_ref'],r.get('item')),[])
            matches=[s for s in candidates if r.get('item') and (not r.get('branch') or not s.get('branch') or r['branch']==s['branch']) and (not s.get('plate') or not r.get('plate') or r['plate']==s['plate'])]
            rr[g+'_link']='vinculado' if len(matches)==1 else 'ambíguo' if matches else 'ausente'
            rr[g+'_criterion']='NF devolução ou NF referência (LEMG) + item + filial/placa disponíveis'
            if g=='return_det' and len(matches)==1:
                rr['physical_load']=matches[0].get('load')
                rr['physical_received_kg']=matches[0].get('received_weight')
                if rr.get('note_weight') is not None and rr['physical_received_kg'] is not None: rr['physical_difference_kg']=rr['physical_received_kg']-rr['note_weight']
                rr['physical_origin']=matches[0]['source_file']+'/'+matches[0]['source_sheet']+':'+str(matches[0]['source_line'])
        out.append(rr)
    return out

def audited_returns(audits,aux,records,window=7,nf_window=30):
    """Devolução de carga auditada. Ordem de ligação:
    NF: NF devolvida está no Expedido Mes → OE → auditoria (WYMS ou HashData) até `nf_window` dias antes;
    Viagem: viagem de origem do LEMG0148 → OE no Frete → auditoria;
    Placa + item: mesma placa, item conferido na auditoria WYMS e devolução física em até `window` dias."""
    events={a['event_key']:a for a in audits}; shipped=defaultdict(list); by_oe=defaultdict(list); oes_by_nf=defaultdict(set); oes_by_trip=defaultdict(set)
    for a in audits:
        for oe in {a.get('oe'),a.get('oe_trip')}-{None,'','0'}: by_oe[oe].append(a)
    for r in aux:
        a=events.get(r.get('parent_key')) if r['group']=='wyms_det' else None
        if not a or not a.get('plate') or not a.get('date'): continue
        for item in {r.get('conf_item'),r.get('aud_item')}-{None,'','0'}: shipped[a['plate'],item].append(a)
    for r in records:
        if not r['valid'] or r.get('oe') in (None,'','0'): continue
        if r['group']=='billing':
            for nf in {r.get('nf'),r.get('nf_ref')}-{None,''}: oes_by_nf[nf].add(r['oe'])
        elif r['group']=='drivers' and r.get('trip'): oes_by_trip[r['trip']].add(r['oe'])
    scale_out={}; scale_in={}  # DLG0501107W: divergência de balança da expedição (por OE) e da devolução (por carga de recebimento)
    for r in sorted((r for r in records if r['group']=='scale'),key=lambda r:r.get('date') or ''):  # repesagem: vale a última
        if r['valid'] and r.get('scale_diff') is not None:
            if norm(r.get('kind')).startswith('EXP') and r.get('oe') not in (None,'','0'): scale_out[r['oe']]=r['scale_diff']
            elif norm(r.get('kind')).startswith('DEV') and r.get('load') not in (None,'','0'): scale_in[r['load']]=r['scale_diff']
    def latest(day,cands,limit):
        found=[a for a in cands if a.get('date') and 0<=(day-dt.date.fromisoformat(a['date'][:10])).days<=limit]
        return max(found,key=lambda a:a['date']) if found else None  # auditoria mais recente antes da devolução
    out=[]; seen=set()
    # 035W primeiro (devolução física); LEMG0148 só acrescenta NF+item que o 035W não tem
    for r in sorted((r for r in records if r['group'] in ('return_det','return_ref') and r['valid'] and r.get('date')),key=lambda r:r['group']!='return_det'):
        key=(r.get('nf'),r.get('item'))
        if r['group']=='return_ref' and key in seen: continue
        day=dt.date.fromisoformat(r['date'][:10]); a=None
        for how,cands,limit in (('NF',[x for oe in oes_by_nf.get(r.get('nf'),()) for x in by_oe.get(oe,())],nf_window),
                                ('Viagem',[x for oe in oes_by_trip.get(r.get('ref_trip'),()) for x in by_oe.get(oe,())],nf_window),
                                ('Placa + item',shipped.get((r.get('plate'),r.get('item')),()) if r['group']=='return_det' else (),window)):
            a=latest(day,cands,limit)
            if a: break
        if not a: continue
        if r['group']=='return_det' and r.get('nf'): seen.add(key)
        out.append(dict(r,link=how,audit_key=a['event_key'],audit_date=a['date'],audit_agent=a.get('agent'),audit_checkers=a.get('checkers',[]),
                        audit_system=a.get('system'),audit_oe=a.get('oe') or a.get('oe_trip'),scale_out=scale_out.get(a.get('oe') or a.get('oe_trip')),scale_in=scale_in.get(r.get('load')),days_after=(day-dt.date.fromisoformat(a['date'][:10])).days))
    return out

def located_errors(audits,aux,anomalies):
    """Erros localizados na auditoria: 1 por item divergente de cada auditoria (não por linha/palete)."""
    events={a['event_key']:a for a in audits}
    lead={a['consolidated_key']:a for a in audits if a['event_key']==a['consolidated_key']}
    sums=defaultdict(lambda:[0.0,0.0]); totals=defaultdict(lambda:[0.0,0.0])
    for r in aux:
        if r['group']!='wyms_det': continue
        for n,side in enumerate(('conf','aud')):
            item,qty=r.get(side+'_item'),r.get(side+'_qty') or 0
            totals[r.get('parent_key')][n]+=qty
            if item not in (None,'','0'): sums[r.get('parent_key'),item][n]+=qty
    # mesmo corte de value_anomalies: auditoria não feita ou contada em dobro não vira erro
    incomplete={k for k,(c,a) in totals.items() if not c or not 0.5<=a/c<=1.5}
    found={key:{'conferred':c,'audited':a,'qty':abs(a-c),'kind':'SOBRA' if a>c else 'FALTA'}
           for key,(c,a) in sums.items() if key[0] not in incomplete and abs(a-c)>=1}
    for r in anomalies:
        if r['group']=='hash_det':
            data=found.setdefault((r.get('parent_key'),r.get('item')),
                                  {'conferred':None,'audited':None,'qty':None,'kind':r.get('kind') or ''})
            if data['conferred'] is None and r.get('qty'): data['qty']=(data['qty'] or 0)+abs(r['qty'])  # soma os lotes do item
    pickers=defaultdict(set)  # (auditoria, item) -> quem separou o item
    for r in aux:
        if r['group'] in ('wyms_sep','hash_det') and r.get('picker'):
            for item in str(r.get('item') or '').split(';'): pickers[r.get('parent_key'),item].add(r['picker'])
    with_items={r.get('parent_key') for r in aux if r['group']=='wyms_sep' and r.get('item')}
    result={}
    for (key,item),data in found.items():
        audit=events.get(key)
        if not audit: continue
        main=lead.get(audit['consolidated_key'],audit)
        entry=result.setdefault((audit['consolidated_key'],item),dict(data,item=item,parent_keys=set(),date=(audit.get('date') or '')[:10],
            oe=audit.get('oe') or audit.get('oe_trip') or audit.get('load') or '',agent=main.get('agent') or '',system=audit['system']))
        entry['parent_keys'].add(key)  # o filtro da aba acha o erro por qualquer evento consolidado
    for (_,item),entry in result.items():
        keys=entry['parent_keys']
        names={n for k in keys for n in pickers.get((k,item),())}
        if not names and not keys & with_items:  # separação sem item nenhum: só afirma se houve um separador só
            everyone={n for k in keys for n in events[k].get('pickers',[])}
            names=everyone if len(everyone)==1 else set()
        entry['picker']=', '.join(sorted(names))
        entry['checker']=', '.join(sorted({n for k in keys for n in events[k].get('checkers',[])}))
    return list(result.values())

def prepare_metrics(records,settings=None):
    settings=settings or {}
    audits,aux,conflicts=build_audits(records)
    loads,billing_issues=billing_loads(records)
    collections,results=test_flow(records,settings.get('test_overrides',()))
    # Check List e DLG0406119W não trazem peso: usa o peso faturado da OE (mesma base do Fechamento).
    by_oe=defaultdict(float)
    for l in loads:
        if l.get('oe') and l.get('total_weight') is not None: by_oe[l['oe']]+=l['total_weight']
    # peso da OE é rateado entre seus eventos de auditoria sem peso (evita contar a mesma carga duas vezes)
    pending=defaultdict(set)
    for a in audits:
        oe=a.get('oe') or a.get('oe_trip')
        if a.get('weight') is None and oe in by_oe: pending[oe].add(a['consolidated_key'])
    for a in audits:
        oe=a.get('oe') or a.get('oe_trip')
        if a.get('weight') is None and oe in by_oe: a['weight']=by_oe[oe]/len(pending[oe]); a['weight_origin']='peso faturado da OE (rateado)'
    anomalies=value_anomalies(records,aux,settings.get('eligible_kinds',[]),settings.get('eligible_statuses',[]))
    return {
        'audits':audits,'aux':aux,'conflicts':conflicts+billing_issues,'loads':loads,
        'collections':collections,'results':results,
        'anomalies':anomalies,'located':located_errors(audits,aux,anomalies),
        'samples':sample_analysis(records),'returns':return_links(records),
        'audited_returns':audited_returns(audits,aux,records),
    }


def metrics(records,available,filters=None,settings=None,prepared=None):
    filters=filters or {}; settings=settings or {}
    prepared=prepare_metrics(records,settings) if prepared is None else prepared
    # Carga faturada é selecionada por sua própria data, e o numerador é sua interseção.
    aa=filter_records(prepared['audits'],**filters)
    billing_filters={k:v for k,v in filters.items() if k in ('start','end','carrier','vehicle')}
    ll=filter_records(prepared['loads'],**billing_filters)
    keys={(r.get('oe'),r.get('plate')) for r in aa if r.get('oe')}
    # OE/VIAGEM do WYMS continua separado: cruzamento só por carga compartilhada.
    wyms_loads={r['load'] for r in aa if r.get('load')}
    wyms_oes={r['oe_trip'] for r in aa if r['system']=='WYMS' and r.get('oe_trip')}  # OE/VIAGEM do WYMS = OE do faturamento
    covered=[r for r in ll if ((r.get('oe'),r.get('plate')) in keys or r.get('load') in wyms_loads or r.get('oe') in wyms_oes)]
    cc=filter_records(prepared['collections'],**{k:v for k,v in filters.items() if k in ('start','end','agent')})
    result_filtered=filter_records(prepared['results'],**{k:v for k,v in filters.items() if k in ('start','end','agent','carrier')})
    parent_keys={r['event_key'] for r in aa}
    av=[r for r in prepared['anomalies'] if r.get('parent_key') in parent_keys]
    located=[e for e in prepared['located'] if e['parent_keys'] & parent_keys]
    counts={s:sum(r['system']==s for r in aa) for s in ('HashData','WYMS')}
    audit_available=bool({'hash_aud','hash_legacy','wyms_aud'} & available)
    weight_known=any(r.get('weight') is not None for r in aa)
    billing_complete=all(r['total_weight'] is not None for r in ll)
    # Não derive o universo faturado de uma seleção de agente ou sistema.
    incompatible_filter=bool(filters.get('process') and filters['process']!='EXPEDIÇÃO')
    coverage=len(covered)/len(ll) if 'billing' in available and audit_available and ll and not incompatible_filter else None
    values={
      'billed_loads':len(ll) if 'billing' in available else None,
      'billed_kg':sum(r['total_weight'] for r in ll) if 'billing' in available and billing_complete else None,
      'audits':len({r['consolidated_key'] for r in aa}) if audit_available else None,
      'audited_loads':len({('oe',r['oe']) if r.get('oe') else ('carga',r['load']) for r in aa if r.get('oe') or r.get('load')}) if audit_available else None,
      'audited_kg':sum(r.get('weight') or 0 for r in {r['consolidated_key']:r for r in aa}.values()) if audit_available and weight_known else None,
      'coverage':coverage,
      'anomalies':len(located) if {'hash_det','wyms_det'} & available else None,
      'anomaly_kg':sum(r['divergent_kg'] for r in av) if {'hash_det','wyms_det'} & available and all(r['divergent_kg'] is not None for r in av) else None,
      'tests':len(cc) if 'test_collect' in available else None,
      'test_value':sum(r['value'] for r in result_filtered if r.get('value') is not None) if 'test_result' in available else None,
      'prevented':sum(r['confirmed_value'] for r in av if r['confirmed_value'] is not None) if settings.get('prevention_validated',True) and ({'hash_det','wyms_det'} & available) else None,
      'accuracy':None,
    }
    if settings.get('accuracy_validated',True) and aa and ({'hash_det','wyms_det'} & available):
        # HashData: mesma definição do Fechamento (auditoria com sobra); WYMS: auditoria com divergência no DLG0406120W.
        unique={r['event_key'] for r in aa}
        errors=len({r.get('parent_key') for r in av if r.get('parent_key') in unique and (r['group']=='wyms_det' or norm(r.get('kind'))=='SOBRA')})
        values['accuracy']=1-errors/len(unique)
    total=sum(counts.values())
    values.update(hash_count=counts['HashData'] if {'hash_aud','hash_legacy'} & available else None,wyms_count=counts['WYMS'] if 'wyms_aud' in available else None,wyms_share=counts['WYMS']/total if total and 'wyms_aud' in available and ({'hash_aud','hash_legacy'} & available) else None)
    return {'values':values,'audits':aa,'loads':ll,'covered':covered,'aux':prepared['aux'],'anomalies':av,'located':located,'conflicts':prepared['conflicts'],'test_collections':cc,'test_results':result_filtered,'samples':filter_records(prepared['samples'],**{k:v for k,v in filters.items() if k in ('start','end','agent')}),'returns':filter_records(prepared['returns'],**{k:v for k,v in filters.items() if k in ('start','end','carrier')}),'audited_returns':filter_records(prepared.get('audited_returns',[]),**{k:v for k,v in filters.items() if k in ('start','end')}),
            'scale':filter_records([r for r in records if r['group']=='scale' and r['valid']],**{k:v for k,v in filters.items() if k in ('start','end')})}

def export_frame(rows):
    import pandas as pd

    flat=[]
    for r in rows:
        row={k:(dumps(v) if isinstance(v,(list,dict)) else v) for k,v in r.items() if k!='raw'}
        flat.append(row)
    return pd.DataFrame(flat)

def csv_bytes(rows):
    df=export_frame(rows)
    # Neutraliza fórmulas no CSV quando aberto pelo Excel.
    for col in df.select_dtypes(include='object'):
        df[col]=df[col].map(lambda v: "'"+v if isinstance(v,str) and v.lstrip().startswith(('=','+','-','@')) else v)
    return df.to_csv(index=False,sep=';',decimal=',').encode('utf-8-sig')
