from base64 import b64encode
from collections import Counter, defaultdict
from calendar import monthrange
from html import escape
from math import ceil
from pathlib import Path
import os
import datetime as dt
import json
import logging
from textwrap import shorten
from secrets import token_hex
import streamlit as st

ROOT=Path(__file__).resolve().parent
DB=Path(os.environ.get('PAINEL_DB',str(ROOT/'data'/'painel.sqlite3')))
ASSETS=ROOT/'assets'
st.set_page_config(page_title='Painel de Prevenção de Perdas | CDMI Itajaí',
                   page_icon=str(ASSETS/'painel.ico'),layout='wide')

from access import (end_session, entry_screen, load_users, password_dialog, session_valid, users_dialog,
                    visitor_adherence, visitor_audits, visitor_overview)
USERS=DB.with_name('usuarios.json')

role=st.session_state.get('cdmi_role')
if role not in ('operator','visitor'):
    entry_screen(ASSETS,USERS)
    st.stop()

def require_access():
    # Acesso excluído ou redefinido encerra a sessão aberta na próxima interação.
    try:
        valid=session_valid(USERS)
    except (ValueError,OSError) as exc:
        st.error(str(exc))
        st.stop()
    if not valid:
        end_session()
        st.rerun()


require_access()

operator=role=='operator'

st.html(ASSETS/'painel.css')

with st.spinner('Abrindo o painel…'):
    import pandas as pd
    from core import *
    from branch_report import (
        ADHERENCE_LABELS,COLD_LABELS,RANK_LABELS,adherence_data,adherence_figures,
        br_date,cold_chart_data,cold_figures,format_value,overview_data,overview_figures,prevented_chart_title,
        render_html,render_kpis,team_figure,
    )
    from landing import read_landing, save_landing
    from mirror_view import View, render_view
    from operational import agent_errors, audit_counts, round_counts, round_shift_day


def database_revision(path):
    versions=[]
    for file in (path,path.with_name(path.name+'-wal')):
        try:
            stat=file.stat()
        except FileNotFoundError:
            versions.append(None)
        else:
            versions.append((stat.st_ino,stat.st_size,stat.st_mtime_ns,stat.st_ctime_ns))
    return tuple(versions)

@st.cache_resource(show_spinner=False,max_entries=1)
def dashboard_snapshot(path,revision):
    store=Store(path)
    records=standardize_agents(store.records())
    dates=[r['date'][:10] for r in records if r.get('date') and r['group'] not in ('costs','items','legacy_ref','rounds')]
    dates.extend(day for row in records if row['group']=='rounds' and row['valid']
                 if (day:=round_shift_day(row['date'])))
    return store,records,store.groups(),min(dates,default=None),max(dates,default=None)

@st.cache_resource(show_spinner=False,max_entries=2)
def dashboard_metrics(path,revision,kinds,statuses):
    store,data,*_=dashboard_snapshot(path,revision)
    return prepare_metrics(data,{'eligible_kinds':kinds,'eligible_statuses':statuses,'test_overrides':store.setting('test_overrides',[])})


# Trate os registros compartilhados como somente leitura durante a exibição.
database_path=str(DB.resolve())
revision=database_revision(DB)
today=dt.date.today()
this_month=today.strftime('%Y-%m')
MENU={
    'Resumo':{'Visão geral':'space_dashboard'},
    'Qualidade':{'Auditorias':'fact_check','Testes de aderência':'assignment_turned_in',
                 'HashData × WYMS':'compare_arrows','Amostragem':'science'},
    'Operação':{'Pré-frio':'ac_unit','Devoluções':'assignment_return','Rondas':'shield'},
    'Gestão':{'Importar bases':'upload_file'},
}
PAGES={label:icon for group in MENU.values() for label,icon in group.items()}


MONTH_NAMES=('Janeiro','Fevereiro','Março','Abril','Maio','Junho','Julho','Agosto','Setembro','Outubro','Novembro','Dezembro')


def select_period(min_date,max_date):
    first_month=min_date.year*12+min_date.month-1
    last_month=max_date.year*12+max_date.month-1
    months=[dt.date(month//12,month%12+1,1) for month in range(last_month,first_month-1,-1)]
    default=today.replace(day=1)
    state=st.session_state
    active=state.get('cdmi_periodo_aplicado',(default,monthrange(default.year,default.month)[1]))
    first=min_date.replace(day=1)
    latest=months[0]
    last=max_date.replace(day=monthrange(latest.year,latest.month)[1])
    if not first<=active[0]<=active[0]+dt.timedelta(days=active[1]-1)<=last:
        active=(default,monthrange(default.year,default.month)[1])
    state['cdmi_periodo_aplicado']=active

    def end_of(period):
        return period[0]+dt.timedelta(days=period[1]-1)

    def restore_period():
        current=state['cdmi_periodo_aplicado']
        state['cdmi_janela']=state.get('cdmi_modo_aplicado','Por mês')
        state['cdmi_datas']=(current[0],end_of(current))
        month=current[0].replace(day=1)
        state['cdmi_mes']=month if month in months else default

    kind=st.radio('Janela de consulta',('Por mês','Personalizar'),horizontal=True,key='cdmi_janela')
    if kind=='Personalizar':
        if 'cdmi_mes' in state:
            state['cdmi_mes']=state['cdmi_mes']
        dates=st.date_input('De / até',value=(active[0],end_of(active)),min_value=first,
                            max_value=last,format='DD/MM/YYYY',key='cdmi_datas')
        proposed=(dates[0],(dates[1]-dates[0]).days+1) if len(dates)==2 else None
    else:
        if 'cdmi_datas' in state:
            del state['cdmi_datas']
        month=active[0].replace(day=1)
        if state.get('cdmi_mes',month) not in months:
            state['cdmi_mes']=default
        month=st.selectbox('Mês de início',months,index=months.index(month if month in months else default),
                           key='cdmi_mes',format_func=lambda value: f'{MONTH_NAMES[value.month-1]} de {value.year}')
        proposed=(month,monthrange(month.year,month.month)[1])

    if proposed:
        start,days=proposed
        if days>60 and proposed!=active:
            st.warning(f'Filtrar {days} dias, de {br_date(start.isoformat())} a {br_date(end_of(proposed).isoformat())}?')
            confirm,cancel=st.columns(2)
            if confirm.button('Confirmar',key='cdmi_confirmar_periodo',type='primary'):
                state['cdmi_periodo_aplicado']=proposed
                state['cdmi_modo_aplicado']=kind
                st.rerun()
            cancel.button('Manter atual',key='cdmi_manter_periodo',on_click=restore_period)
        else:
            active=state['cdmi_periodo_aplicado']=proposed
            state['cdmi_modo_aplicado']=kind
    start,end=active[0],end_of(active)
    return start,end


def sidebar(min_date,max_date):
    pages={label:icon for label,icon in PAGES.items() if operator or label!='Importar bases'}
    if st.session_state.get('dashboard_page') not in pages:
        st.session_state['dashboard_page']='Visão geral'
    compact=st.session_state.get('menu_compacto',False)
    with st.sidebar, st.container(key='cdmi_menu'):
        logo=b64encode((ASSETS/'seara.png').read_bytes()).decode('ascii')
        st.html(f'<div class="st-key-cdmi_marca"><img class="logo-seara" src="data:image/png;base64,{logo}" alt="Seara"><strong>Prevenção de Perdas CDMI</strong></div>')
        with st.container(key='menu_compacto' if compact else 'menu_expandido'):
            with st.container(key='cdmi_controles'):
                def toggle_menu():
                    st.session_state['menu_compacto']=not compact

                menu_label='Expandir menu' if compact else 'Recolher menu'
                st.button(menu_label,icon=f':material/{"chevron_right" if compact else "chevron_left"}:',
                          help=menu_label,key='menu_largura',type='tertiary',width='stretch',on_click=toggle_menu)
                with st.container(key='cdmi_periodo'):
                    # Rótulo fixo: se mudasse, o Streamlit fecharia a caixa a cada escolha.
                    with st.popover('Período',icon=':material/date_range:',help='Período de consulta' if compact else None,width='stretch'):
                        period=select_period(min_date,max_date)
                    dates=[br_date(day.isoformat()) for day in period]
                    st.caption('  \n'.join(date[:5] for date in dates) if compact else ' a '.join(dates))
            with st.container(key='cdmi_paginas'):
                for group,items in MENU.items():
                    shown=[label for label in items if label in pages]
                    if shown:
                        st.html(f'<p class="cdmi-grupo">{group}</p>')
                    for label in shown:
                        active=label==st.session_state['dashboard_page']
                        st.button(label,key='nav_'+label,help=label,icon=f':material/{items[label]}:',width='stretch',
                                  type='primary' if active else 'tertiary',
                                  on_click=lambda target=label: st.session_state.update(dashboard_page=target))
            with st.container(key='cdmi_tema'):
                with st.popover('Configurações',icon=':material/settings:',help='Configurações' if compact else None,width='stretch'):
                    user=st.session_state.get('cdmi_user')
                    if operator and user:
                        st.markdown('**Acesso**')
                        st.caption(f'Conectado como {user}')
                        if st.button('Alterar minha senha',icon=':material/key:',width='stretch',key='cdmi_senha_abrir'):
                            password_dialog(USERS,user)
                        if load_users(USERS).get(user,{}).get('admin') and st.button(
                                'Gerenciar usuários',icon=':material/group:',width='stretch',key='cdmi_usuarios_abrir'):
                            users_dialog(USERS,user)
                    st.markdown('**Desenvolvedor**')
                    st.caption('Gabriel Pelegrini Dal Santo  \nContato: 8291 9814')
            with st.container(key='cdmi_sair'):
                if not operator and not compact:
                    st.caption('Modo visitante')
                st.button('Sair',icon=':material/logout:',help='Voltar à entrada',width='stretch',
                          type='tertiary',key='cdmi_voltar_entrada',on_click=end_session)
    return st.session_state.get('dashboard_page','Visão geral'),period


def filter_options(page,records,operator):
    audit_groups={'wyms_aud','wyms_conf','hash_aud','hash_legacy'}
    groups,fields={
        'Auditorias':(audit_groups,('system','process','agent','carrier','vehicle')),
        'HashData × WYMS':(audit_groups,('system','process','agent','carrier','vehicle')),
        'Testes de aderência':({'test_collect','test_result'},('agent','carrier')),
        'Pré-frio':({'cold'},('vehicle',)),
        'Devoluções':({'returns'},('carrier',)),
        'Amostragem':({'sample'},('agent',)),
    }[page]
    if not operator:
        fields=tuple(field for field in fields if field not in ('agent','carrier'))
    options={field:set() for field in fields}
    for row in records:
        if row['group'] in groups:
            for field in fields:
                if row.get(field):
                    options[field].add(str(row[field]))
    if page=='Auditorias':
        shown=[field for field in fields if options[field] or field!='carrier']
    else:
        shown=[field for field in fields if options[field]]
    return {field:sorted(options[field]) for field in shown}


def process_filters(page,options):
    labels={'system':'Sistema','process':'Processo','agent':'Agente',
            'carrier':'Transportadora','vehicle':'Tipo de veículo'}
    shown=[field for field in labels if field in options]
    if not shown:
        return {}
    remembered=st.session_state.setdefault('filtros_por_aba',{})
    previous=remembered.get(page,{})
    selected={}
    with st.expander('Filtros da aba',expanded=page=='Auditorias'):
        for col,field in zip(st.columns(min(len(shown),5)),shown):
            choices=[None]+sorted(options[field])
            value=previous.get(field)
            with col:
                value=st.selectbox(labels[field],choices,index=choices.index(value) if value in choices else 0,
                                   format_func=lambda option: option if option is not None else 'Todos',
                                   disabled=not options[field],key=f'filtro_{page}_{field}')
            if value is not None:
                selected[field]=value
    remembered[page]=selected
    return selected


@st.cache_resource(show_spinner=False,max_entries=8)
def overview_summary(path,version,rules_json,start,end,audit_filters=()):
    store,source,groups,*_=dashboard_snapshot(path,version)
    rules=json.loads(rules_json)
    prepared=dashboard_metrics(path,version,tuple(rules.get('eligible_kinds',[])),
                               tuple(rules.get('eligible_statuses',[])))
    criteria={'start':start,'end':end,**dict(audit_filters)}
    report=metrics(source,groups,criteria,rules,prepared=prepared)
    data=overview_data(source,report,start,end,rules.get('temp_limit',0.0),audit_scope=bool(audit_filters))
    errors,pending=agent_errors(prepared['audits'],source,start,end,dict(audit_filters),store.setting('return_overrides',[]),
                                prepared['audited_returns'],store.setting('tsp_plates',[]))
    return {**data,'operational_values':report['values'],'agent_audits':audit_counts(report['audits']),
            'agent_located':Counter(e['agent'] or 'Sem agente identificado' for e in report['located']),
            'agent_errors':errors,'agent_errors_pending':pending}


def fmt(v,unit=''):
    if v is None: return 'Sem base'
    if unit=='%': return f'{v*100:.1f}%'.replace('.',',')
    if unit=='R$': return format_value(v,'R$')
    return f'{v:,.0f}'.replace(',','.') if unit=='' else f'{v:,.2f}'.replace(',','X').replace('.',',').replace('X','.')+' '+unit

def periods(freq,filters):
    import pandas as pd

    return pd.period_range(filters['start'],filters['end'],freq=freq)


def result_chart(view,figure,filters,freq=None,height=320):
    from plotly.colors import n_colors

    bars=[trace for trace in figure.data if trace.type=='bar']
    palettes=[('rgb(25, 61, 106)','rgb(52, 112, 172)'),
              ('rgb(63, 111, 160)','rgb(115, 162, 207)')]
    for index,trace in enumerate(bars):
        horizontal=trace.orientation=='h'
        values=trace.x if horizontal else trace.y
        palette=palettes[min(index,1)]
        gradient=n_colors(*palette,max(len(values),2),colortype='rgb')[:len(values)]
        trace.update(marker=dict(color=gradient,line=dict(color='#527eaa',width=.6)),
                     text=[f'{value:,.0f}'.replace(',','.') if value or len(bars)==1 else '' for value in values],
                     texttemplate='%{text}',textposition='outside',textfont=dict(size=12),
                     constraintext='none',cliponaxis=False)
        solid=isinstance(trace.meta,dict) and trace.meta.get('solid')
        if figure.layout.barmode=='stack':
            trace.update(text=None,texttemplate=None,textposition='none')
        if index and not solid:
            trace.update(marker_pattern_shape='/')
    points=[trace for trace in figure.data if trace.type=='scatter']
    for index,trace in enumerate(points):
        palette=palettes[min(index,1)]
        gradient=n_colors(*palette,max(len(trace.x),2),colortype='rgb')[:len(trace.x)]
        trace.update(marker=dict(color=gradient,line=dict(color='#527eaa',width=.7)))
    figure.update_layout(height=height,separators=',.',margin=dict(l=8,r=34,t=38,b=10),
                         legend=dict(orientation='h',y=1.08,yanchor='bottom'))
    figure.update_xaxes(automargin=True,title_standoff=10)
    figure.update_yaxes(automargin=True,title_standoff=8)
    if freq:
        import pandas as pd

        dates=periods(freq,filters).to_timestamp()
        daily=freq=='D'
        weekly=freq=='W-SUN'
        step='M1' if freq=='M' else (7 if weekly or len(dates)>45 else 1)*86400000
        padding=dt.timedelta(days=15 if freq=='M' else 3.5 if weekly else .5)
        full=[dates[0]-padding,dates[-1]+padding]
        shown=full
        slider=False  # sem barra de histórico: mostra o período filtrado inteiro
        if slider:
            plotted=[pd.Timestamp(value).normalize() for trace in figure.data for value in trace.x if value is not None]
            latest=min(dates[-1],max(plotted,default=dates[-1]))
            offset=dt.timedelta(days=(7 if weekly else 1)*23)
            left=max(dates[0],latest-offset)
            right=min(dates[-1],left+offset)
            shown=[left-padding,right+padding]
        figure.update_xaxes(type='date',tickmode='linear',dtick=step,tick0=dates[0].isoformat(),
                            tickformat='%m/%Y' if freq=='M' else '%d/%m',
                            tickangle=-90,tickfont=dict(size=10),range=[item.isoformat() for item in shown],
                            rangeslider=dict(visible=slider,range=[item.isoformat() for item in full],thickness=.12))
    view.chart(figure,None)


def events_by_period(rows,key,label,filters,freq='M'):
    import pandas as pd

    frame=pd.DataFrame(({'Data':row.get('date'),'Chave':key(row)} for row in rows),columns=['Data','Chave'])
    dates=pd.to_datetime(frame['Data'],format='mixed',errors='coerce').dt.to_period(freq)
    counts=frame.groupby(dates)['Chave'].nunique().reindex(periods(freq,filters),fill_value=0)
    return pd.DataFrame({'Período':counts.index.to_timestamp(),label:counts.to_numpy()})




def cold_rows(records,filters,settings):
    criteria={key:value for key,value in filters.items() if key in ('start','end','vehicle')}
    rows=filter_records([r for r in records if r['group']=='cold' and r['valid']],**criteria)
    limit=settings.get('temp_limit',0.0)
    return [dict(row,status='' if row.get('temp') is None else 'FORA DA META' if row['temp']>limit else 'OK')
            for row in rows]


def card(view,label,value,unit='',help=None): view.metric(label,fmt(value,unit),help=help)
@st.fragment
def details(rows,label,key):
    require_access()
    if not st.toggle(label,key='details_'+key):
        return
    if not rows:
        st.info('Nenhum registro para os filtros selecionados.')
        return
    st.download_button('Baixar CSV',csv_bytes(rows),key+'.csv','text/csv',key='download_'+key,on_click='ignore')
    source_rows={}
    for row in rows:
        if row.get('record_id'):
            source_rows.setdefault(row['record_id'],row)
    if source_rows:
        selected=st.selectbox('Origem do registro',source_rows,index=None,placeholder='Selecione um registro',key='source_'+key)
        if selected is not None:
            row=source_rows[selected]
            st.json({'arquivo':row.get('source_file'),'aba':row.get('source_sheet'),'linha':row.get('source_line'),'valores_originais':row.get('raw')})

@st.cache_data(show_spinner=False,max_entries=35)
def cached_sheets(blob,name): return sheets(blob,name)
@st.cache_data(show_spinner=False,max_entries=70)
def cached_preview(blob,name,sheet,header): return read_sheet(blob,name,sheet,header,limit=80)
@st.cache_data(show_spinner=False,max_entries=70)
def cached_header(blob,name,sheet): return detect_header(blob,name,sheet)

LABELS={'audit_id':'ID da auditoria / coleta','date':'Data do evento','end':'Fim da auditoria','oe':'Ordem de embarque (OE)','oe_trip':'OE / viagem (identificador misto WYMS)','load':'Carga WYMS','trip':'Viagem','ref_trip':'Viagem de origem (carga de referência)','plate':'Placa','agent':'Agente / auditor','checker':'Conferente','picker':'Separador','process':'Processo','vehicle':'Tipo de veículo','weight':'Peso (kg)','kind':'Tipo de divergência / auditoria','item':'Código do item','qty':'Quantidade','temp':'Temperatura (°C)','cost':'Custo por kg (R$)','valid_from':'Início da vigência','valid_to':'Fim da vigência','primary_pack':'Embalagem primária (kg)','secondary_pack':'Embalagem secundária (kg)','status':'Status','nf':'NF','nf_ref':'NF de referência','branch':'Filial','carrier':'Transportadora','result':'Resultado','value':'Valor (R$)','reason':'Motivo','note_weight':'Peso da nota (kg)','received_weight':'Peso físico recebido (kg)','description':'Descrição','sif':'SIF','cost_origin':'Origem do custo','reference_weight':'Peso bruto de referência (kg)','net_reference':'Peso líquido de referência (kg)','exception':'Exceção por SIF','audit_count':'Contagem histórica de auditorias','anomaly_count':'Contagem histórica de anomalias','anomaly_weight':'Peso histórico de anomalias','prevented':'Prevenção histórica (R$)','responsible':'Responsável','hash_id':'ID HashData','wyms_id':'ID WYMS','evidence':'Evidência do vínculo','scale_diff':'Divergência de peso na balança (kg)','login':'Matrícula (LOGIN)','user_name':'Nome'}
for prefix,label in [('conf','Conferido'),('aud','Auditado')]:
    for suffix,desc in [('item','produto'),('qty','quantidade'),('weight','peso (kg)'),('pallet','palete'),('production','data de produção')]: LABELS[prefix+'_'+suffix]=label+' – '+desc

def import_screen():
    st.write('Selecione os arquivos, confira as abas e associe os campos. Depois clique em **Processar bases**.')
    st.info('Importe só os relatórios brutos (HashData, LFTG0171, LEMG0148, DLG0403035W...), sem análise prévia no Excel. Pode subir vários meses e vários arquivos de uma vez. As abas de resumo e tabelas dinâmicas não entram como eventos.')
    tabs=st.tabs(['Selecionar bases','Histórico e pendências','Metas e regras'])
    with tabs[0]:
        batches=[]; problems=[]  # problems: arquivos que não vão entrar inteiros no processamento
        def add_upload(group,slot,ix,upload):
            blob=upload.getvalue(); key=f'{group}{slot}_{ix}_{digest(blob)[:10]}'
            try:
                names=cached_sheets(blob,upload.name); saved=store.mapping(group)
                defaults=[s for s in names if s==saved.get('sheet')]
                if not defaults:
                    preferred={'wyms_aud':'DLG0406119W','wyms_det':'DLG0406120W','wyms_conf':'DLG0406132W','wyms_sep':'DLG0406107W','hash_aud':'Coleta','hash_det':'Coleta','test_collect':'Base HASHDATA','test_result':'BD TESTE DE ADERÊNCIA','cold':'Plan1','returns':'LFTG0171','return_det':'Anomalias Devolução','return_ref':'LEMG0148','sample':'HashData','rounds':'Coleta','billing':'Faturamento','items':'Base Item','costs':'CUSTO GERAL','drivers':'OE'}.get(group)
                    defaults=[s for s in names if norm(s)==norm(preferred)] or (names if len(names)==1 else [])
                selected=st.multiselect('Abas de '+upload.name,names,default=defaults,key=key+'_sheets')
                if not selected: problems.append({'Arquivo':upload.name,'Aba':'','Base':GROUPS[group],'Erro':'Nenhuma aba selecionada'})
                for sheet in selected:
                    sk=key+'_'+sheet
                    header=st.number_input('Linha do cabeçalho · '+sheet,1,100,value=cached_header(blob,upload.name,sheet),key=sk+'_header')
                    headers,preview=cached_preview(blob,upload.name,sheet,int(header))
                    monthly=False
                    if group=='costs':
                        monthly=st.checkbox('Custos com meses nas colunas (somente datas explícitas)',value=len(expand_monthly_costs(headers,preview[:1])[1])>1,key=sk+'_monthly')
                        if monthly: headers,preview=expand_monthly_costs(headers,preview)
                    if group=='hash_det': headers,preview=expand_wide_errors(headers,preview)
                    if preview:
                        with st.expander('Prévia · '+sheet):
                            index=st.selectbox('Linha da planilha',range(min(6,len(preview))),
                                format_func=lambda pos: str(preview[pos].get('_line',pos+1)),key=sk+'_preview')
                            st.json({k:v for k,v in preview[index].items() if not k.startswith('_')},expanded=False)
                    suggested=auto_mapping(headers,group)
                    for field,col in saved.get('mapping',{}).items():
                        if col in headers: suggested[field]=col
                    mapping={}
                    with st.expander('Associar campos · '+sheet):
                        cols=st.columns(2)
                        for i,field in enumerate(FIELDS[group]):
                            options=['Não informado']+headers
                            chosen=suggested.get(field,'Não informado')
                            with cols[i%2]:
                                val=st.selectbox(LABELS.get(field,{'location':'Local','situation':'Situação','recurring':'Recorrente'}.get(field,field))+(' *' if field in REQUIRED[group] else ''),options,index=options.index(chosen) if chosen in options else 0,key=sk+'_'+field)
                                if val!='Não informado': mapping[field]=val
                    options={'header':int(header),'monthly_costs':monthly}
                    if group=='billing':
                        options['grain']=st.selectbox('O peso representa', ['carga','nf','item_nf'],format_func=lambda v:{'carga':'Carga inteira (peso repetido entre NFs)','nf':'Cada NF (somar NFs únicas)','item_nf':'Item da NF (somar pares únicos)'}[v],key=sk+'_grain')
                    if group=='cold': options['temp_limit']=settings.get('temp_limit',0.0)
                    missing=[f for f in REQUIRED[group] if not mapping.get(f)]
                    normalized=[normalize_row(group,r,mapping,options) for r in preview]
                    days=sorted(r['date'][:10] for r in normalized if r.get('date'))
                    st.caption(f'Prévia: {sum(r["valid"] for r in normalized)} linhas válidas em até 80. Período da prévia: '+(days[0]+' a '+days[-1] if days else 'não identificado')+'. A contagem completa é registrada no processamento.')
                    if missing:
                        # fica fora do lote para não travar os demais arquivos
                        st.warning('Pendências de layout: '+', '.join(missing))
                        problems.append({'Arquivo':upload.name,'Aba':sheet,'Base':GROUPS[group],'Erro':'Não importado: associe '+', '.join(LABELS.get(f,f) for f in missing)})
                    else: batches.append((group,upload.name,sheet,blob,mapping,options))
            except Exception as exc:
                st.error(f'{upload.name}: {exc}')
                problems.append({'Arquivo':upload.name,'Aba':'','Base':GROUPS[group],'Erro':'Não lido: '+str(exc)})
        with st.container(border=True):
            st.markdown('**Vários arquivos de uma vez**')
            bulk=st.file_uploader('Selecione todos os relatórios juntos; a base de cada um é reconhecida pelo nome do arquivo ou da aba.',type=['xlsx','xlsm','xlsb','csv'],accept_multiple_files=True,key='upload_bulk')
            choices=[g for g in GROUPS if g not in ('hash_legacy','legacy_ref')]
            for ix,upload in enumerate(bulk or []):
                try: guess=guess_group(upload.name,cached_sheets(upload.getvalue(),upload.name))
                except Exception: guess=None
                group=st.selectbox('Base de '+upload.name,choices,index=choices.index(guess) if guess in choices else None,format_func=GROUPS.get,placeholder='Não reconhecida: escolha a base',key=f'bulk_group_{ix}_{upload.name}')
                if group: add_upload(group,'_bulk',ix,upload)
                else: problems.append({'Arquivo':upload.name,'Aba':'','Base':'','Erro':'Base não reconhecida: escolha a base'})
        st.caption('Ou envie base por base:')
        sections=[('Auditoria – WYMS (telas DLG04061xxW)',['wyms_aud','wyms_det','wyms_conf',('wyms_sep','_t1','1º trimestre (jan–mar)'),('wyms_sep','_t2','2º trimestre (abr–jun)'),('wyms_sep','_t3','3º trimestre (jul–set)'),('wyms_sep','_t4','4º trimestre (out–dez)'),('wyms_sep','_mes','Mês avulso')]),('Auditoria – HashData (Check List Auditoria e Erros de Expedicao)',['hash_aud','hash_det']),('Teste de Aderência – HashData',['test_collect','test_result']),('Pré-frio – PRÉ FRIO.xlsx',['cold']),('Devolução – LFTG0171, LEMG0148, DLG0403035W e pesagem DLG0501107W',['returns','return_det','return_ref','scale']),('Amostragem – HashData',['sample']),('Rondas – HashData',['rounds']),('Faturamento – Expedido Mes.xlsx',['billing']),('Cadastros – Base Itens, Custo Item, Frete e Usuários',['items','costs','drivers','users','links'])]
        for section,groups in sections:
            with st.expander(section):
                for item in groups:
                    # campos extras caem no mesmo grupo; slot separa as chaves dos widgets
                    group,slot,period=item if isinstance(item,tuple) else (item,'','')
                    label=GROUPS[group]+(' · '+period if period else '')
                    tip=(f'Relatório de {period.split(" (")[0].lower()}. ' if period else '')+SOURCES.get(group,'')
                    uploads=st.file_uploader(label,type=['xlsx','xlsm','xlsb','csv'],accept_multiple_files=True,key='upload_'+group+slot,help=tip or None)
                    for ix,upload in enumerate(uploads or []): add_upload(group,slot,ix,upload)
        replace=st.checkbox('Substituir versões anteriores',help='Substitui versões anteriores do arquivo/aba e IDs de auditoria coincidentes. Detalhes recebidos substituem a fotografia anterior desses IDs; o histórico fica preservado.')
        if not batches: st.caption('Selecione ao menos uma planilha para processar.')
        if st.button('Processar bases',type='primary',disabled=not batches):
            try:
                with st.spinner('Lendo e cruzando as bases na máquina…'):
                    loaded=[]; ignored={}
                    for group,name,sheet,blob,mapping,options in batches:
                        headers,rows=read_sheet(blob,name,sheet,options['header'])
                        if options.get('monthly_costs'): _,rows=expand_monthly_costs(headers,rows)
                        if group=='hash_det': _,rows=expand_wide_errors(headers,rows)
                        rows,ignored[name,sheet]=reduce_wyms(group,rows,mapping)
                        loaded.append(Batch(group,name,sheet,rows,mapping,digest(blob),options))
                    report=[]
                    msgs=store.process(loaded,replace=replace,report=report)
                    msgs+=[f'{n} / {s}: {k} linhas canceladas ou repetidas (uma por caixa) ignoradas.' for (n,s),k in ignored.items() if k]
            except Exception as exc:
                store.log_failure([(g,n,s) for g,n,s,*_ in batches],str(exc))
                st.error('Processamento não concluído: '+str(exc))
            else:
                dashboard_snapshot.clear()
                refresh_after_change()
                st.session_state['last_import_messages']=msgs
                st.session_state['last_import_report']=[dict(r,Erro=r['Principais pendências'] or 'Linhas sem os campos obrigatórios') for r in report if r['Válidas']<r['Linhas lidas'] or r['Com pendência']]
                st.rerun()
        for msg in st.session_state.get('last_import_messages',[]): st.success(msg)
        with st.container(border=True):
            st.markdown('**Erros de importação**')
            if problems: st.dataframe(problems,hide_index=True,column_order=['Arquivo','Erro','Base','Aba'])
            partial=st.session_state.get('last_import_report',[])
            if partial:
                st.caption('Último processamento: planilhas importadas com linhas inválidas ou com pendências')
                st.dataframe(partial,hide_index=True,column_order=['Arquivo','Erro','Linhas lidas','Válidas','Com pendência','Base','Aba'])
            if not problems and not partial: st.caption('Nenhum erro: todas as planilhas selecionadas e processadas entraram completas.')
    with tabs[1]:
        st.subheader('Histórico de importações')
        history=store.history().to_dict('records')
        if history:
            index=st.selectbox('Arquivo e aba importados',range(len(history)),
                format_func=lambda pos: ' · '.join(str(history[pos].get(field) or '') for field in ('filename','sheet','created')))
            entry=history[index]
            st.caption(f"{entry['status']} · {entry['valid_rows']} linhas válidas · {entry['issues']} pendências")
        else:
            st.caption('Ainda não há importações registradas.')
        if st.button('Recalcular bases importadas'):
            store.recalculate(); dashboard_snapshot.clear(); refresh_after_change(); st.success('Bases recalculadas a partir dos valores originais e mapeamentos de cada importação.'); st.rerun()
        pending=[r for r in records if r.get('issues')]
        details(pending,'Pendências de leitura e campos','pending')
        validation_file=ROOT/'VALIDACAO.md'
        if validation_file.exists():
            st.download_button('Baixar relatório de validação e conciliação',validation_file.read_bytes(),
                               validation_file.name,'text/markdown',on_click='ignore')
        st.caption('Arquivo, aba e linha permanecem em cada registro. Falhas de processamento preservam a última importação concluída.')
    with tabs[2]:
        with st.form('settings'):
            st.write('Metas e regras exigem a mesma definição de universo e período do indicador antigo.')
            acc=st.number_input('Meta de acuracidade (%)',0.0,100.0,float(settings.get('accuracy_target',95.0)))
            test_target=st.number_input('Meta de testes de aderência',0,100000,int(settings.get('test_target',15)))
            periods=['A confirmar','Semanal','Mensal','No período filtrado']
            test_period=st.selectbox('Periodicidade da meta de testes',periods,index=periods.index(settings.get('test_period','A confirmar')))
            limit=st.number_input('Limite do pré-frio (°C)',value=float(settings.get('temp_limit',0.0)))
            st.caption('Acima do limite: FORA DA META. Medição vazia permanece sem status.')
            evidence=st.text_area('Evidência da validação (arquivo, indicador, filtros e critério)',settings.get('evidence',''))
            accuracy_validated=st.checkbox('Calcular acuracidade (HashData: auditoria com sobra; WYMS: auditoria com divergência)',value=settings.get('accuracy_validated',True))
            prevention_validated=st.checkbox('Calcular perda contida (kg divergente × custo/kg do mês)',value=settings.get('prevention_validated',True))
            kinds=st.text_input('Tipos que entram na perda contida, separados por vírgula (vazio = todos)',','.join(settings.get('eligible_kinds',[])))
            statuses=st.text_input('Status elegíveis, separados por vírgula (vazio = todos)',','.join(settings.get('eligible_statuses',[])))
            if st.form_submit_button('Salvar regras'):
                store.save_setting('rules',dict(accuracy_target=acc,test_target=test_target,test_period=test_period,temp_limit=limit,evidence=evidence,accuracy_validated=accuracy_validated,prevention_validated=prevention_validated,eligible_kinds=[s.strip() for s in kinds.split(',') if s.strip()],eligible_statuses=[s.strip() for s in statuses.split(',') if s.strip()]))
                refresh_after_change()
                st.rerun()
        st.warning('R$ 10/kg é estimativa de conciliação histórica. Fica fora do valor confirmado. Aderência WYMS não participa do fluxo de testes HashData.')

def chart_title(view,title):
    alignment=' chart-title-left' if title in ('Erros de expedição','Expedidas × auditadas × erros') else ''
    view.html(f'<h3 class="chart-title{alignment}">{escape(title)}</h3>')


def process_chart(view,key,title,figure):
    chart_title(view,title)
    if figure is None:
        view.caption('Sem dados para este gráfico no período.')
    else:
        view.chart(figure,key,title)


def chart_group(view,prefix,labels,figures):
    with view.container(key=prefix+'_charts'):
        for column,(key,label) in zip(view.columns(len(labels)),labels.items()):
            with column:
                process_chart(view,prefix+'_'+key,label,figures.get(key))


OVERVIEW_GAUGES={'coverage':'% auditado','error_rate':'% erros localizados','accuracy':'Acuracidade'}
OVERVIEW_FINANCIAL={'items':'Top 5 itens mais pontuados','partial':'Divergência parcial · sobra e falta'}


def audit_sections(view,prefix,charts,summary,target,operator):
    if prefix=='overview':
        view.header('Auditorias')
    chart_group(view,prefix+'_gauges',OVERVIEW_GAUGES,charts)
    view.caption(f"Meta de acuracidade · {target:g}%")
    process_chart(view,prefix+'_activity','Expedidas × auditadas × erros',charts.get('activity'))
    view.caption(summary['counts_note'])
    ranks=RANK_LABELS if operator else {'plates':RANK_LABELS['plates']}
    chart_group(view,prefix+'_rankings',ranks,charts)
    view.caption(summary['ranking_note'])

    view.header('Erros de expedição')
    process_chart(view,prefix+'_prevented_daily',prevented_chart_title(summary['start'],summary['end']),
                  charts.get('prevented_daily'))
    chart_group(view,prefix+'_financial',OVERVIEW_FINANCIAL,charts)
    view.caption(summary['financial_note'])


def count_bars(counts,label,date_axis=False,color=None):
    if not counts:
        return None
    import plotly.graph_objects as go

    points=list(counts.items()) if date_axis else counts.most_common()
    names,values=zip(*points)
    if date_axis:
        names=[br_date(day) for day in names]
    figure=go.Figure(go.Bar(x=names,y=values,name=label,text=[value or '' for value in values],textposition='outside',
                            cliponaxis=False))
    figure.update_layout(height=345,margin=dict(l=12,r=12,t=15,b=5))
    if color: figure.update_traces(meta={'solid':color})
    figure.update_yaxes(range=[0,max(1,max(values))*1.22],tickformat='d')
    if date_axis:
        figure.update_yaxes(dtick=max(1,ceil(max(values)/8)))
        figure.update_xaxes(type='category',title='Data do turno',tickmode='array',tickvals=names,
                            ticktext=[day[:5] for day in names],
                            tickangle=-90,automargin=True)
    else:
        figure.update_xaxes(type='category',tickangle=-30,automargin=True)
    return figure


def rounds_screen(view,records,filters,operator):
    situations,daily,outside=round_counts(records,filters.get('start'),filters.get('end'),public=not operator)
    if not situations:
        view.info('Nenhum registro do 3º turno no período. Confira o filtro e a importação da aba Coleta.')
    view.caption('As rondas até 06h pertencem ao dia de início do turno. São considerados os turnos de domingo a sexta.')
    if outside:
        view.caption(f'{outside} registro(s) do turno de sábado ficaram fora dos gráficos.')
    figure=None
    if situations:
        import plotly.graph_objects as go

        aliases={'FALTA DE RECOLHA DE CANTONEIRAS':'Cantoneiras pendentes',
                 'GERACAO DE AVARIAS':'Avarias',
                 'CAMARAS LIMPAS':'Câmaras limpas',
                 'CAMARAS SUJAS':'Câmaras sujas'}
        full,values=zip(*situations.most_common())
        labels=[aliases.get(norm(name),shorten(name.capitalize(),width=23,placeholder='…')) for name in full]
        figure=go.Figure(go.Bar(x=values,y=full,name='Registros',orientation='h',text=values,
                                textposition='outside',cliponaxis=False))
        figure.update_layout(height=max(210,48+32*len(full)),margin=dict(l=8,r=24,t=10,b=15))
        figure.update_yaxes(title=None,autorange='reversed',tickmode='array',tickvals=full,
                            ticktext=labels,automargin=True,showgrid=False)
        figure.update_xaxes(range=[0,max(values)*1.2],tickformat='d',dtick=max(1,ceil(max(values)/8)))
        bad={'Cantoneiras pendentes','Avarias','Câmaras sujas'}
        figure.update_traces(meta={'category':'Situação','solid':['#b44b08' if label in bad else '#3a80b8' for label in labels]})
    process_chart(view,'round_situations','Situações registradas',figure)
    process_chart(view,'round_daily','Rondas por dia de turno',count_bars(daily,'Rondas',date_axis=True,color='#3a80b8'))


def team_charts(view,prefix,summary,operator,public_key):
    view.header('Equipe de prevenção')
    audits=summary['agent_audits']
    if not operator:
        counts=visitor_audits(audits,public_key)
        process_chart(view,prefix+'_team_audits','Auditorias por agente',team_figure(counts,'Auditorias'))
        return

    process_chart(view,prefix+'_team_audits','Auditorias por agente',team_figure(audits,'Auditorias'))
    col_located,col_errors=view.columns(2)
    with col_located:
        process_chart(view,prefix+'_team_located','Erros localizados por agente',team_figure(summary['agent_located'],'Erros'))
    with col_errors:
        process_chart(view,prefix+'_team_errors','Erros por agente',team_figure(summary['agent_errors'],'Erros'))
    view.caption('Localizados: itens divergentes que o agente achou na auditoria, pela data da auditoria.')
    view.caption('Erros por agente: itens com falta ou sobra de 1 caixa ou mais (sem danificado) na devolução das cargas que o agente auditou, pela data da devolução.')
    if summary['agent_errors_pending']:
        view.info(f"{summary['agent_errors_pending']} divergência(s) de devolução em carga auditada por mais de um agente.")


@st.fragment
def report_download(data):
    require_access()
    restricted=st.checkbox('Incluir nomes e indicadores restritos no HTML',key='exportacao_restrita') if operator else False
    report_key=(database_path,revision,data['start'],data['end'],dark_mode,role,restricted)
    if st.button('Preparar HTML para compartilhar',icon=':material/html:',key='prepare_overview_html'):
        logo=b64encode((ASSETS/'seara.png').read_bytes()).decode('ascii')
        with st.spinner('Preparando o relatório…'):
            source,*_=dashboard_snapshot(database_path,revision)
            settings=source.setting('rules',{})
            data=overview_summary(database_path,revision,dumps(settings),data['start'],data['end'],())
            if restricted:
                team={'team_audits':data['agent_audits'],'team_located':data['agent_located'],'team_errors':data['agent_errors']}
                document=render_html(data,logo,dark=dark_mode,targets=settings,team=team)
            else:
                key=visitor_key or token_hex(16)
                team={'team_audits':visitor_audits(data['agent_audits'],key)}
                document=render_html(visitor_overview(data,key),logo,dark=dark_mode,targets=settings,team=team)
        st.session_state['overview_html']=(report_key,document)
    saved=st.session_state.get('overview_html')
    if saved and saved[0]==report_key:
        suffix='_restrito' if restricted else ''
        filename=f"Painel_CDMI_{data['start']}_a_{data['end']}{suffix}.html"
        st.download_button('Baixar HTML restrito' if restricted else 'Baixar HTML',
                           saved[1],file_name=filename,mime='text/html',on_click='ignore',
                           icon=':material/download:',type='primary')


PAGE_BASES={'Visão geral':['hash_aud','hash_det','wyms_aud','wyms_det','billing'],'Auditorias':['hash_aud','hash_det','wyms_aud','wyms_det'],
            'HashData × WYMS':['hash_aud','hash_det','wyms_aud'],'Testes de aderência':['test_collect','test_result'],'Pré-frio':['cold'],
            'Devoluções':['returns','return_det','return_ref','scale'],'Amostragem':['sample'],'Rondas':['rounds']}

def stale_bases(records,page,end,newest):
    """Bases da página que param mais de 7 dias antes do fim do período: explica mês vazio sem olhar a importação."""
    last={}
    for r in records:
        if r['group'] in PAGE_BASES.get(page,()) and r.get('valid') and r.get('date'): last[r['group']]=max(last.get(r['group'],''),r['date'][:10])
    limit=(dt.date.fromisoformat(min(end,newest))-dt.timedelta(days=7)).isoformat()
    return [f'{GROUPS[g]} até {br_date(day)}' for g,day in sorted(last.items(),key=lambda x:x[1]) if day<limit]

@st.cache_data(show_spinner=False,max_entries=24)
def build_page(path,version,page,criteria,operator,public_key,grain='Mensal'):
    store,records,available,_,newest=dashboard_snapshot(path,version)
    settings=store.setting('rules',{})
    filters=dict(criteria)
    view=View()
    if newest and filters.get('end') and (old:=stale_bases(records,page,filters['end'],newest)):
        view.caption('Base sem dados recentes, reimporte: '+'; '.join(old)+'.')
    if page=='Rondas':
        rounds_screen(view,records,filters,operator)
        return view.nodes

    if page in ('Visão geral','Auditorias'):
        audit_filters=tuple((key,value) for key,value in criteria if key not in ('start','end'))
        summary=overview_summary(path,version,dumps(settings),filters['start'],filters['end'],audit_filters)
        if summary['source_start']:
            view.caption(f"{summary['source']} · Registros de {br_date(summary['source_start'])} a {br_date(summary['source_end'])}")
        target=float(settings.get('accuracy_target',95))
        if page=='Visão geral':
            with view.container('overview_kpis'),view.expander('Indicadores do período'):
                view.html(render_kpis(summary,settings))
        else:
            view.caption('Indicadores das bases operacionais')
            for col,label,key,unit in zip(view.columns(4),
                ['Auditorias realizadas','Cargas únicas auditadas','Peso auditado','Divergências por item'],
                ['audits','audited_loads','audited_kg','anomalies'],['','','kg','']):
                with col: card(view,label,summary['operational_values'][key],unit)
        shown=summary if operator else visitor_overview(summary,public_key)
        charts=overview_figures(shown,target)
        prefix='overview' if page=='Visão geral' else 'tab_audit'
        audit_sections(view,prefix,charts,shown,target,operator)
        team_charts(view,prefix,summary,operator,public_key)
        if page=='Visão geral':
            view.header('Testes de aderência')
            chart_group(view,'overview_adherence',ADHERENCE_LABELS,charts)
            view.caption(summary['adherence']['note'])
            view.header('Pré-frio')
            chart_group(view,'overview_cold',COLD_LABELS,charts)
            cold=summary['cold']
            if cold['measured']:
                view.caption(f"Limite de {cold['limit']:g} °C · {cold['outside']} de {cold['measured']} medições fora da meta.")
        return view.nodes

    if page!='Pré-frio':
        prepared=dashboard_metrics(path,version,tuple(settings.get('eligible_kinds',[])),
                                   tuple(settings.get('eligible_statuses',[])))
        report=metrics(records,available,filters,settings,prepared=prepared)
        v=report['values']
    if page in ('HashData × WYMS','Pré-frio','Amostragem'):
        import pandas as pd

    if page=='HashData × WYMS':
        cols=view.columns(4)
        for col,label,key,unit in zip(cols,['Auditorias HashData','Auditorias WYMS','Participação WYMS','Eventos consolidados'],
            ['hash_count','wyms_count','wyms_share','audits'],['','','%','']):
            with col: card(view,label,v[key],unit)
        systems={'HashData':bool({'hash_aud','hash_legacy'} & available),'WYMS':'wyms_aud' in available}
        for system,loaded in systems.items():
            if not loaded: view.info(system+': base ainda não importada.')
        chart_title(view,'Auditorias por sistema, dia a dia')
        freq='D'
        rows=report['audits']
        series=[]
        for system,loaded in systems.items():
            if loaded and filters.get('system',system)==system:
                counts=events_by_period([row for row in rows if row['system']==system],
                                        lambda row: row['event_key'],'Auditorias',filters,freq)
                series.append(counts.assign(Sistema=system))
        if series:
            import plotly.express as px

            figure=px.bar(pd.concat(series,ignore_index=True),x='Período',y='Auditorias',
                          color='Sistema',barmode='group')
            for trace in figure.data:
                trace.meta={'solid':{'HashData':'#174577','WYMS':'#3a80b8'}[trace.name]}
            result_chart(view,figure,filters,freq=freq)
        view.caption('No consolidado, a equivalência comprovada conta como uma auditoria. A comparação mantém a atividade de cada sistema.')

    elif page=='Testes de aderência':
        cols=view.columns(3)
        with cols[0]: card(view,'Coletas únicas',v['tests'])
        with cols[1]: card(view,'Não retornaram',sum(norm(row.get('result'))=='NAO RETORNOU' for row in report['test_results']) if 'test_collect' in available else None)
        with cols[2]: card(view,'Valor dos resultados',v['test_value'],'R$')
        adherence=adherence_data(report,carrier_filter=filters.get('carrier'))
        if not operator:
            adherence=visitor_adherence(adherence,public_key)
        chart_group(view,'tab_adherence',ADHERENCE_LABELS,adherence_figures(adherence))
        view.caption(adherence['note'])
        period_rule=settings.get('test_period','A confirmar')
        target=settings.get('test_target',15)
        if period_rule=='A confirmar':
            view.caption(f'Meta de {target} testes com periodicidade a confirmar.')
        elif period_rule=='No período filtrado' and v['tests'] is not None:
            card(view,'Atingimento da meta',v['tests']/target if target else None,'%')

    elif page=='Pré-frio':
        rows=cold_rows(records,filters,settings)
        limit=settings.get('temp_limit',0.0)
        measured=[row for row in rows if row.get('temp') is not None and row.get('date')]
        a,b,c=view.columns(3)
        with a: card(view,'Medições',len(measured) if 'cold' in available else None)
        with b: card(view,'Fora da meta',sum(row['status']=='FORA DA META' for row in measured) if 'cold' in available else None)
        with c: card(view,'Temperatura média',sum(row['temp'] for row in measured)/len(measured) if measured else None,'°C')
        cold=cold_chart_data(measured,limit)
        chart_group(view,'tab_cold',COLD_LABELS,cold_figures(cold))
        if cold['measured']:
            view.caption(f"Limite de {limit:g} °C · {cold['outside']} de {cold['measured']} medições fora da meta.")
        if measured:
            import plotly.express as px

            chart_title(view,'Temperaturas por dia')
            thermal=pd.DataFrame(measured,columns=['date','temp','status','plate','oe'])
            thermal=thermal.sort_values('date')
            thermal['date']=pd.to_datetime(thermal['date'].str[:10])
            figure=px.scatter(thermal,x='date',y='temp',color='status',symbol='status',hover_data=['plate','oe'],
                              labels={'date':'Dia','temp':'Temperatura (°C)','status':'Status'})
            for trace in figure.data:
                trace.meta={'solid':'#b44b08' if trace.name=='FORA DA META' else '#2f8f83'}
            figure.add_hline(y=limit,line_dash='dash',annotation_text=f'Limite: {limit:g} °C')
            span=thermal['temp'].max()-thermal['temp'].min()
            figure.update_yaxes(dtick=1 if span<=8 else 2 if span<=20 else 5)
            result_chart(view,figure,filters,freq='D',height=420)

    elif page=='Devoluções':
        rows=report['returns']
        until=max((r['date'][:10] for r in records if r['group']=='returns' and r.get('date')),default='')
        based='returns' in available and (bool(rows) or filters['start']<=until)  # fora da base não é zero
        a,b,c=view.columns(3)
        with a: card(view,'NFs de devolução',len({(row.get('branch'),row.get('nf')) for row in rows}) if based else None)
        with b: card(view,'Peso das notas',sum(row['note_weight'] for row in rows) if based and all(row.get('note_weight') is not None for row in rows) else None,'kg')
        with c: card(view,'Diferença física − nota',sum(row['physical_difference_kg'] for row in rows) if rows and all(row.get('physical_difference_kg') is not None for row in rows) else None,'kg')
        if 'returns' in available and not rows:
            view.info('Nenhuma NF de devolução no período.' if based else
                      f'A LFTG0171 vai só até {br_date(until)}: sem NF neste período. Balança e cargas auditadas abaixo vêm de outras bases.')
        if 'returns' in available and rows:
            import pandas as pd
            import plotly.express as px

            chart_title(view,'Peso devolvido por transportador, dia a dia')
            frame=pd.DataFrame([{'Período':row.get('date'),'Transportadora':row.get('carrier') or 'Sem transportadora',
                                 'Peso devolvido (kg)':row.get('note_weight') or 0} for row in rows if row.get('date')],
                               columns=['Período','Transportadora','Peso devolvido (kg)'])
            frame['Peso devolvido (kg)']=pd.to_numeric(frame['Peso devolvido (kg)'],errors='coerce').fillna(0)
            frame['Período']=pd.to_datetime(frame['Período'].str[:10])
            frame['Transportadora']=frame['Transportadora'].map(lambda name: shorten(str(name).title(),width=22,placeholder='…'))
            top=frame.groupby('Transportadora')['Peso devolvido (kg)'].sum().nlargest(5).index
            frame['Transportadora']=frame['Transportadora'].where(frame['Transportadora'].isin(top),'Outras')
            frame=frame.groupby(['Período','Transportadora'],as_index=False)['Peso devolvido (kg)'].sum()
            figure=px.bar(frame,x='Período',y='Peso devolvido (kg)',color='Transportadora',barmode='stack')
            shades=iter(['#213c55','#5b7f9c','#7f98ad','#9fb1c0','#3a80b8'])
            for trace in figure.data:
                trace.meta={'solid':'#aab4bc' if trace.name=='Outras' else next(shades)}
            result_chart(view,figure,filters,freq='D',height=420)
        # balança e cargas auditadas não trazem transportadora: vale a NF; sem NF, a principal da placa na LFTG0171
        carrier=filters.get('carrier')
        by_nf,uses=defaultdict(set),defaultdict(Counter)
        for r in records:
            if r['group']=='returns' and r.get('carrier'):
                if r.get('nf'): by_nf[r['nf']].add(r['carrier'])
                if r.get('plate'): uses[r['plate']][r['carrier']]+=1
        owner={plate:c.most_common(1)[0][0] for plate,c in uses.items()}  # placa roda por várias: não contar em dobro
        of_carrier=lambda items:[row for row in items if not carrier or
            (carrier in by_nf[row['nf']] if row.get('nf') in by_nf else owner.get(row.get('plate'))==carrier)]
        if carrier:
            view.caption('Balança e cargas auditadas: estimativa pela NF ou, sem NF, pela transportadora principal da placa na LFTG0171.')
        if 'scale' in available:
            weighed=[row for row in of_carrier(report.get('scale',[])) if norm(row.get('kind')).startswith('DEV')]
            a,b=view.columns(2)
            with a: card(view,'Devoluções pesadas na balança',len({row.get('load') or row.get('plate') for row in weighed}))
            with b: card(view,'Divergência na balança (devolução)',sum(row.get('scale_diff') or 0 for row in weighed),'kg')
        audited=of_carrier(report.get('audited_returns',[]))
        if {'return_det','return_ref'}&available:
            chart_title(view,'Devoluções de cargas auditadas')
            view.caption('Balança: divergência da pesagem DLG0501107W na saída (OE) e na volta (carga). Ligação pela NF do Expedido Mes (OE auditada até 30 dias antes), pela viagem de origem do LEMG0148 ou, sem elas, por placa + item conferido no WYMS em até 7 dias.')
            a,b=view.columns(2)
            with a: card(view,'NFs devolvidas de carga auditada',len({row['nf'] for row in audited if row.get('nf')}))
            with b: card(view,'Diferença física',sum(row.get('difference') or 0 for row in audited),'kg')
            if audited:
                kg=lambda v:'' if v is None else f'{v:,.2f}'.replace(',','X').replace('.',',').replace('X','.')
                view.table([{'Devolução':br_date(row['date'][:10]),'NF':row.get('nf'),'Item':row.get('item'),'Tipo':row.get('kind'),
                             'Dif. (kg)':kg(row.get('difference')),'Placa':row.get('plate') or '—','OE':row.get('audit_oe'),'Auditoria':br_date(row['audit_date'][:10]),'Dias':row['days_after'],'Ligação':row['link'],'Balança saída (kg)':kg(row.get('scale_out')),'Balança volta (kg)':kg(row.get('scale_in')),
                             **({'Auditor':row.get('audit_agent'),'Conferente':', '.join(row.get('audit_checkers') or [])} if operator else {})}
                            for row in sorted(audited,key=lambda row:row['date'],reverse=True)])

    elif page=='Amostragem':
        rows=[row for row in report['samples'] if row.get('date')]
        valid=[row for row in rows if row['difference'] is not None]
        a,b,c=view.columns(3)
        with a: card(view,'Coletas distintas',len(rows) if 'sample' in available else None)
        with b: card(view,'Pares válidos',sum(row['valid_pairs'] for row in rows) if 'sample' in available else None)
        with c: card(view,'Diferença média por coleta',sum(row['difference'] for row in valid)/len(valid) if valid else None,'kg')
        if valid:
            import plotly.express as px

            chart_title(view,'Diferença de peso por dia')
            hover=['item','sif','agent'] if operator else ['item','sif']
            sample_points=pd.DataFrame(valid,columns=['date','difference',*hover])
            sample_points=sample_points.sort_values('date')
            sample_points['date']=sample_points['date'].map(lambda value: br_date(value[:10]))
            figure=px.scatter(sample_points,x='date',y='difference',hover_data=hover,
                              labels={'date':'Dia','difference':'Diferença média (kg)','item':'Item','sif':'SIF','agent':'Agente'})
            figure.add_hline(y=0,line_dash='dash')
            figure.update_xaxes(type='category',categoryorder='array',
                                categoryarray=sample_points['date'].drop_duplicates(),tickangle=-90)
            result_chart(view,figure,filters)
    return view.nodes


def month_criteria(today):
    end=today.replace(day=monthrange(today.year,today.month)[1])
    return (('end',end.isoformat()),('start',today.replace(day=1).isoformat()))


def warm_landing():
    version=database_revision(DB)
    store,source,groups,first,last=dashboard_snapshot(database_path,version)
    criteria=month_criteria(today)
    period=dict(criteria)
    key=token_hex(16)
    content={}
    for role in ('visitor','operator'):
        allowed=role=='operator'
        filters={name:filter_options(name,source,allowed) for name in FILTERED_PAGES}
        pages={}
        for name in PAGES:
            if name=='Importar bases':
                continue
            try:
                pages[name]=build_page(database_path,version,name,criteria,allowed,None if allowed else key)
            except Exception:
                logging.getLogger(__name__).exception('Falha ao preparar uma aba do espelho: %s',name)
        content[role]={'pages':pages,'filters':filters}
    has_data=any(row['valid'] and row['group'] not in ('items','costs') and
                 period['start']<=(row.get('date') or '')[:10]<=period['end'] for row in source)
    with store.connect() as connection:
        last_import=connection.execute("SELECT MAX(created) FROM imports WHERE status='concluído'").fetchone()[0]
    snapshot={'bounds':[sorted(groups),first,last],'roles':content,'alias_key':key,
              'has_data':has_data,'last_import':last_import}
    return snapshot,save_landing(database_path,version,this_month,snapshot)


def refresh_after_change():
    with st.spinner('Preparando o espelho do mês atual…'):
        try:
            _,saved=warm_landing()
        except Exception:
            logging.getLogger(__name__).exception('Falha ao preparar o espelho após atualização da base')
            saved=False
    if not saved:
        st.session_state['mirror_save_failed']=True


def load_landing():
    saved=read_landing(database_path,revision,this_month)
    if saved:
        try:
            bounds=saved['bounds']
            profiles=saved['roles']
            if len(bounds)==3 and saved['alias_key'] and all(
                isinstance(profiles[key]['pages'],dict) and
                all(isinstance(profiles[key]['filters'][tab],dict) for tab in FILTERED_PAGES)
                for key in ('operator','visitor')
            ):
                return saved
        except (TypeError,KeyError):
            pass
    with st.spinner('Preparando o espelho do mês atual…'):
        snapshot,_=warm_landing()
    return snapshot


def return_manager():
    """Operador: casos de completa carga/TSP em que a devolução não é da última expedição da placa."""
    store,records,*_=dashboard_snapshot(database_path,revision)
    st.subheader('Devolução de completa carga e TSP')
    st.caption('Use quando a placa fez duas expedições antes da devolução: informe a OE a que a carga devolvida pertence.')
    overrides=store.setting('return_overrides',[])
    scale=[r for r in records if r['group']=='scale' and r['valid']]
    with st.form('devolucao_manual',clear_on_submit=True):
        oe=st.text_input('OE da expedição')
        load=st.text_input('Carga da devolução')
        send=st.form_submit_button('Ligar devolução à OE',type='primary')
    if send:
        oe,load=ident(oe),ident(load)
        if not oe or not load: st.error('Informe a OE e a carga da devolução.')
        elif not any(r.get('oe')==oe and norm(r.get('kind')).startswith('EXP') for r in scale): st.error('OE não encontrada como expedição na pesagem (DLG0501107W).')
        elif not any(r.get('load')==load and r['group'] in ('scale','return_det') and not norm(r.get('kind')).startswith('EXP') for r in records): st.error('Carga de devolução não encontrada na pesagem nem na DLG0403035W.')
        elif any(o['load']==load for o in overrides): st.warning('Essa carga já está ligada a uma OE. Remova antes de trocar.')
        else:
            store.save_setting('return_overrides',overrides+[{'oe':oe,'load':load,'by':st.session_state.get('cdmi_user',''),
                                                              'at':dt.datetime.now().isoformat(timespec='minutes')}])
            dashboard_snapshot.clear(); refresh_after_change(); st.rerun()
    for index,item in enumerate(overrides):
        out=next((r for r in scale if r.get('oe')==item['oe'] and norm(r.get('kind')).startswith('EXP')),{})
        back=next((r for r in scale if r.get('load')==item['load'] and norm(r.get('kind')).startswith('DEV')),{})
        left,right=st.columns([5,1],vertical_alignment='center')
        left.write(f"OE {item['oe']} → carga {item['load']} · placa {out.get('plate') or back.get('plate') or '-'}"
                   f" · saída {br_date(out['date'][:10]) if out.get('date') else '-'} · volta {br_date(back['date'][:10]) if back.get('date') else '-'}")
        if right.button('Remover',key=f'return_override_{index}'):
            store.save_setting('return_overrides',overrides[:index]+overrides[index+1:])
            dashboard_snapshot.clear(); refresh_after_change(); st.rerun()


    st.subheader('Placas TSP desconsideradas')
    st.caption('A devolução dessas placas não vira erro do agente. Separe por vírgula.')
    plates=store.setting('tsp_plates',[])
    with st.form('placas_tsp'):
        text=st.text_area('Placas',value=', '.join(plates))
        save=st.form_submit_button('Salvar placas')
    if save:
        chosen=sorted({plate for part in text.replace(';',',').replace('\n',',').split(',') if (plate:=plate_value(part))})
        store.save_setting('tsp_plates',chosen)
        dashboard_snapshot.clear(); refresh_after_change(); st.rerun()


@st.fragment
def error_lookup(operator):
    require_access()
    import pandas as pd
    from branch_report import _item_description

    st.subheader('Consulta de OEs com erro')
    # só lê o banco quando aberta: a aba abre pelo espelho, sem consultar a base
    if not st.toggle('Abrir consulta',key='erro_abrir'):
        return
    store,records,*_=dashboard_snapshot(database_path,revision)
    rules=store.setting('rules',{})
    found=dashboard_metrics(database_path,revision,tuple(rules.get('eligible_kinds',[])),
                            tuple(rules.get('eligible_statuses',[])))['located']
    months=sorted({e['date'][:7] for e in found if e['date']},reverse=True)
    if not months:
        st.caption('Nenhum erro localizado nas auditorias importadas.')
        return
    first,second=st.columns(2)
    month=first.selectbox('Mês/ano',months,format_func=lambda m:m[5:]+'/'+m[:4],key='erro_mes')
    in_month=[e for e in found if e['date'].startswith(month)]
    day=second.selectbox('Dia',['Todos']+sorted({e['date'] for e in in_month}),
                         format_func=lambda d:d if d=='Todos' else br_date(d),key='erro_dia_'+month)
    groups=defaultdict(list)
    for entry in in_month:
        if day in ('Todos',entry['date']): groups[entry['date'],entry['oe']].append(entry)
    keys=sorted(groups,key=lambda k:(k[0],-len(groups[k]),k[1]))
    table=[{'Data':br_date(k[0]),'OE':k[1] or 'Sem OE','Erros':len(groups[k]),
            **({'Agente':', '.join(sorted({e['agent'] for e in groups[k] if e['agent']}))} if operator else {})} for k in keys]
    st.caption('A consulta usa só o mês e o dia acima; os filtros da aba não se aplicam.')
    # uma tabela embaixo da outra: lado a lado os nomes de agente e produto ficavam cortados
    st.caption(f'{len(keys)} OE(s) · {sum(len(v) for v in groups.values())} erro(s). Marque uma linha para ver os itens.')
    picked=st.dataframe(pd.DataFrame(table),hide_index=True,on_select='rerun',selection_mode='single-row',height=min(35*len(keys)+38,248),
                        key=f'erro_tabela_{month}_{day}').selection.rows
    if picked and picked[0]<len(keys):
        names={r['item']:text for r in records if r['group']=='items' and (text:=_item_description(r) or _item_description(r.get('raw',{})))}
        number_or_dash=lambda value:'—' if value is None else f'{value:g}'
        date,oe=keys[picked[0]]
        st.caption(f'OE {oe or "sem número"} · {br_date(date)}')
        st.dataframe(pd.DataFrame([{'Item':e['item'],'Produto':names.get(e['item'],'Sem descrição'),
            **({'Conferente':e.get('checker') or '—','Separador':e.get('picker') or '—'} if operator else {}),
            'Conferido':number_or_dash(e['conferred']),'Auditado':number_or_dash(e['audited']),
            'Diferença (cx)':number_or_dash(e['qty']),'Tipo':e['kind'].title(),'Sistema':e['system']}
            for e in groups[date,oe]]),hide_index=True)


def adherence_manager(period):
    """Operador: lista testes sem retorno (com motorista) e marca OEs que voltaram fora do relatório."""
    store,*_=dashboard_snapshot(database_path,revision)
    rules=store.setting('rules',{})
    prepared=dashboard_metrics(database_path,revision,tuple(rules.get('eligible_kinds',[])),tuple(rules.get('eligible_statuses',[])))
    rows=filter_records(prepared['results'],start=str(period[0]),end=str(period[1]))
    failed=[r for r in rows if norm(r.get('result')) in ('NAO RETORNOU','AGUARDANDO')]
    st.subheader('Testes sem retorno identificado no período')
    if failed:
        st.dataframe(pd.DataFrame([{'Data':br_date(r['date'][:10]),'Situação':'Aguardando devolução' if norm(r.get('result'))=='AGUARDANDO' else 'Não retornou','OE':r.get('oe'),'Placa':r.get('plate'),
                                    'Motorista':r.get('driver') or 'Sem motorista no frete','Transportadora':r.get('carrier'),
                                    'Critério':r.get('link_criterion')} for r in sorted(failed,key=lambda r:r['date'])]),
                     hide_index=True,width='stretch')
    else:
        st.caption('Nenhum teste sem retorno no período.')
    st.subheader('Marcar OE como retornada')
    st.caption('Use quando a mercadoria voltou e a devolução não está no relatório. O motorista deixa de ser contado como falha.')
    overrides=store.setting('test_overrides',[])
    known={r.get('oe') for r in prepared['collections']}
    with st.form('retorno_manual',clear_on_submit=True):
        oe=st.text_input('OE do teste')
        note=st.text_input('Observação (opcional)')
        send=st.form_submit_button('Marcar como retornada',type='primary')
    if send:
        oe=ident(oe)
        if not oe: st.error('Informe a OE.')
        elif oe not in known: st.error('Não há teste de aderência importado para essa OE.')
        elif any(ident(o['oe'])==oe for o in overrides): st.warning('Essa OE já está marcada como retornada.')
        else:
            store.save_setting('test_overrides',overrides+[{'oe':oe,'note':note.strip(),'by':st.session_state.get('cdmi_user',''),
                                                            'at':dt.datetime.now().isoformat(timespec='minutes')}])
            dashboard_snapshot.clear(); refresh_after_change(); st.rerun()
    for index,item in enumerate(overrides):
        left,right=st.columns([5,1],vertical_alignment='center')
        left.write(f"OE {item['oe']}"+(f" · {item['note']}" if item.get('note') else '')+f" · {item.get('by','')} em {item.get('at','')[:16].replace('T',' ')}")
        if right.button('Remover',key=f'override_remove_{index}'):
            store.save_setting('test_overrides',overrides[:index]+overrides[index+1:])
            dashboard_snapshot.clear(); refresh_after_change(); st.rerun()


FILTERED_PAGES=('Auditorias','HashData × WYMS','Testes de aderência','Pré-frio','Devoluções','Amostragem')
try:
    with st.spinner('Abrindo o painel…'):
        landing=load_landing()
except Exception:
    logging.getLogger(__name__).exception('Falha ao abrir o espelho')
    st.error('Não foi possível preparar o painel neste momento. Tente abrir novamente.')
    st.stop()

available,first_day,last_day=landing['bounds']
min_date=min(dt.date.fromisoformat(first_day),today) if first_day else today.replace(day=1)
max_date=max(dt.date.fromisoformat(last_day),today) if last_day else today
page,period=sidebar(min_date,max_date)
dark_mode=st.context.theme.type=='dark'
st.title(page)

if page=='Importar bases':
    if operator:
        store,records,available,*_=dashboard_snapshot(database_path,revision)
        settings=store.setting('rules',{})
        if st.session_state.pop('mirror_save_failed',False):
            st.warning('As bases foram atualizadas. O espelho será refeito na próxima abertura.')
        import_screen()
    st.stop()

visitor_key=None if operator else landing['alias_key']
profile=landing['roles'][role]
filters={'start':str(period[0]),'end':str(period[1])}
if page in FILTERED_PAGES:
    filters.update(process_filters(page,profile['filters'][page]))
grain='Mensal'
criteria=tuple(sorted(filters.items()))
is_current=criteria==month_criteria(today)
if is_current:
    if landing.get('last_import'):
        imported=dt.datetime.fromisoformat(landing['last_import'])
        st.caption(f"Última importação · {imported:%d/%m/%Y às %H:%M}")
    if not landing['has_data']:
        st.info('Aguardando a primeira importação do mês.')
if page=='Visão geral':
    report_download(filters)
ready=profile['pages'].get(page) if is_current and grain=='Mensal' else None
if ready is None:
    with st.spinner('Atualizando a consulta…'):
        try:
            ready=build_page(database_path,revision,page,criteria,operator,visitor_key,grain)
        except Exception:
            logging.getLogger(__name__).exception('Falha ao preparar consulta: %s',page)
            st.error('Não foi possível montar esta consulta. Confira o período e tente novamente.')
            st.stop()
render_view(ready,dark_mode)
if page=='Auditorias':
    error_lookup(operator)
if operator and page=='Testes de aderência':
    adherence_manager(period)
if operator and page=='Devoluções':
    return_manager()
