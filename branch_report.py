"""Resumo gerencial do período. As figuras recebem apenas dados agregados."""
from collections import defaultdict
from datetime import date, datetime, timedelta
from html import escape

from core import date_value, digest, filter_records, ident, norm, number

NAVY='#123863'
BLUE='#397ab7'
LIGHT_BLUE='#68a2d1'
INK='#1b344b'
KPI_LABELS=(
    ('Cargas auditadas','audited',None,None),
    ('Peso auditado','audited_kg','kg',None),
    ('Anomalias','anomalies',None,None),
    ('Peso das anomalias','anomaly_kg','kg',None),
    ('Testes de aderência','tests',None,'Meta 15'),
    ('Perda contida','prevented','R$',None),
    ('Acuracidade','accuracy','%','Meta 95%'),
)
RANK_LABELS={
    'checkers':'Top 5 conferentes',
    'pickers':'Top 5 separadores',
    'plates':'Top 5 placas',
}


def format_value(value,unit=None,*,cents=False):
    if value is None:
        return 'Sem base'
    if unit=='%':
        return f'{value*100:.2f}%'.replace('.',',')
    decimals=2 if unit=='kg' or (unit=='R$' and cents) else 0
    display=f'{value:,.{decimals}f}'.translate(str.maketrans(',.','.,'))
    if unit=='kg':
        return display+' kg'
    if unit=='R$':
        return 'R$'+display
    return display


def br_date(day):
    return date.fromisoformat(day).strftime('%d/%m/%Y')


def _top(groups, by_errors=False):
    return sorted(
        ((name,round(counts[0]),round(counts[1]) if counts[1] is not None else None)
         for name,counts in groups.items() if counts[0]>0 or (counts[1] or 0)>0),
        key=lambda row: (-(row[2] or 0),-row[1],row[0]) if by_errors else (-row[1],-(row[2] or 0),row[0])
    )[:5]


def _legacy_days(records,start,end):
    latest={}
    by_day={}
    for row in records:
        if row['group']!='legacy_ref' or not row.get('valid'):
            continue
        raw=row.get('raw',{})
        if 'Contagem Auditoria' not in raw or 'Contagem Exp' not in raw:
            continue
        day=date_value(raw.get('Data Ajustada'))[:10]
        if not day or day<start or day>end:
            continue
        revision=row.get('import_id',0)
        if day not in latest or revision>latest[day]:
            latest[day]=revision
            by_day[day]=[]
        if revision==latest[day]:
            by_day[day].append(raw)
    return by_day


def short_label(value):
    label=' '.join(value.split())
    return label if len(label)<=12 else label[:11].rstrip()+'…'


def _item_description(row):
    return next((str(row[field]).strip() for field in ('description','Descrição','DESCRIÇÃO','DESCRICAO',
                 'PRODUTO','Produto','Nm Item','NM ITEM') if row.get(field)),'')


def _financial_series(rows):
    daily=defaultdict(float)
    items=defaultdict(float)
    partial=defaultdict(float)
    descriptions={}
    for day,item,kind,value,description in rows:
        daily[day]+=value
        if item:
            items[item]+=value
            if description:
                descriptions.setdefault(item,description)
        if kind in ('SOBRA','FALTA'):
            partial[kind]+=value
    return {
        'prevented_daily':[(day,round(value,2)) for day,value in sorted(daily.items()) if round(value,2)],
        'items':[(item,round(value,2)) for item,value in sorted(items.items(),key=lambda pair:(-pair[1],pair[0]))[:5] if round(value,2)],
        'item_descriptions':descriptions,
        'partial':[(kind.title(),round(partial[kind],2)) for kind in ('SOBRA','FALTA') if kind in partial],
    }


def _legacy_overview(by_day):
    fields={'audited':'Contagem Auditoria','audited_kg':'Peso Auditado Ajust',
            'anomalies':'Qnt Anomalias','anomaly_kg':'Peso Anomalias',
            'tests':'Contagem teste','errors':'Contagem Erro','shipped':'Contagem Exp'}
    total=defaultdict(float)
    present=set()
    daily={}
    ranks={key:defaultdict(lambda:[0.,0.]) for key in RANK_LABELS}
    financial=[]
    for day,rows in sorted(by_day.items()):
        counts=defaultdict(float)
        for row in rows:
            for key,field in fields.items():
                value=number(row.get(field))
                if value is not None:
                    present.add(key)
                    counts[key]+=value
                    total[key]+=value
            for key,field,error_field in (
                ('checkers','Conferente','Qnt Anomalia Conferente'),
                ('pickers','Separador','Qnt Anomalia Separador'),
                ('plates','Cd Placa Veiculo','Contagem de Anomalia'),
            ):
                name=ident(row.get(field))
                if name and norm(name) not in ('SEM ANOMALIA','VAZIO','N/A','-','TOTAL','TOTAL GERAL','TOTAIS'):
                    ranks[key][name][0]+=number(row.get(fields['audited'])) or 0
                    value=number(row.get(error_field))
                    if value is not None:
                        ranks[key][name][1]+=value
            kind=norm(row.get('Tp Div'))
            value=number(row.get('R$'))
            if (norm(row.get('Analise de R$'))=='OK' and norm(row.get('Resp Erro'))=='SEPARADOR'
                    and kind in ('FALTA','SOBRA') and value is not None):
                financial.append((day,ident(row.get('Item')),kind,value,_item_description(row)))
        daily[day]=[round(counts[key]) for key in ('shipped','audited','errors')]
    values={key:(total[key] if key in ('audited_kg','anomaly_kg') else round(total[key]))
            if key in present else None for key in fields}
    coverage=values['audited']/values['shipped'] if values['audited'] is not None and values['shipped'] else None
    error_rate=total['errors']/total['audited'] if 'errors' in present and total['audited'] else None
    values.update(prevented=round(sum(entry[3] for entry in financial),2) if financial else None,
                  accuracy=1-error_rate if error_rate is not None else None)
    return dict(
        values=values,coverage=coverage,error_rate=error_rate,daily=daily,source='Fechamento histórico • data ajustada',
        source_start=min(by_day),source_end=max(by_day),
        counts_note='Cobertura = cargas auditadas ÷ expedidas. Erros localizados = erros de sobra ÷ auditorias.',
        ranking_note='Conferentes por volume auditado. Separadores e placas por anomalias registradas nos respectivos campos do fechamento.',
        financial_note='Valores salvos no fechamento, nas divergências de sobra e falta com análise de R$ igual a OK e responsabilidade do separador.',
        rank={key:_top(groups,by_errors=key!='checkers') for key,groups in ranks.items()},
        **_financial_series(financial),
    )


def _operational_overview(report):
    audits=report['audits']
    anomalies=report['anomalies']
    values=report['values']
    rank={key:defaultdict(lambda:[set(),set()]) for key in RANK_LABELS}
    event_by_key={row['event_key']:row for row in audits}
    error_events={event_by_key[row['parent_key']]['consolidated_key']
                  for row in anomalies if row.get('parent_key') in event_by_key}
    daily=defaultdict(lambda: [0,set(),0])
    for row in report['loads']:
        if row.get('date'):
            daily[row['date'][:10]][0]+=1
    for row in audits:
        key=row['consolidated_key']
        if row.get('date'):
            daily[row['date'][:10]][1].add(key)
        for field,labels in (
            ('checkers',row.get('checkers',[])),
            ('pickers',row.get('pickers',[])),
            ('plates',[row.get('plate')]),
        ):
            for name in filter(None,labels):
                audited,errors=rank[field][name]
                audited.add(key)
                if key in error_events:
                    errors.add(key)
    for entry in report['located']:
        if entry['date']:
            daily[entry['date']][2]+=1
    financial=[]
    if values['prevented'] is not None:
        for row in anomalies:
            if norm(row.get('process'))=='EXPEDICAO' and row.get('date') and row.get('confirmed_value') is not None:
                value,share=row['confirmed_value'],row.get('shortage_share')
                parts=[(norm(row.get('kind')),value)] if share is None else [('FALTA',value*share),('SOBRA',value*(1-share))]
                description=_item_description(row.get('raw',{})) or _item_description(row)
                financial.extend((row['date'][:10],row.get('item'),kind,part,description) for kind,part in parts if part)
    summary=dict(audited=values['audited_loads'],audited_kg=values['audited_kg'],
                 anomalies=values['anomalies'],anomaly_kg=values['anomaly_kg'],tests=values['tests'],
                 prevented=round(sum(entry[3] for entry in financial),2) if financial else None,
                 accuracy=values['accuracy'])
    return dict(
        values=summary,coverage=values['coverage'],
        error_rate=len(error_events)/values['audits'] if values['audits'] and values['anomalies'] is not None else None,
        daily={day:[shipped if values['billed_loads'] is not None else None,
                    len(audited) if values['audits'] is not None else None,
                    errors if values['anomalies'] is not None else None]
               for day,(shipped,audited,errors) in sorted(daily.items())},
        source='Bases operacionais • datas originais',
        source_start=min(daily,default=None),source_end=max(daily,default=None),
        counts_note='Cobertura = interseção das cargas faturadas e auditadas ÷ faturadas. Erros localizados = auditorias com anomalia vinculada ÷ auditorias. No gráfico, os erros são itens divergentes (1 por item em cada auditoria).',
        ranking_note='Uma mesma auditoria pode aparecer para mais de um participante. O vínculo indica participação na auditoria.',
        financial_note='Prevenção de expedição exige peso, custo vigente e regra de inclusão validada.',
        rank={field:_top({label:(len(buckets[0]),len(buckets[1]) if values['anomalies'] is not None else None)
                           for label,buckets in groups.items()},by_errors=field!='checkers')
              for field,groups in rank.items()},
        **_financial_series(financial),
    )


def latest_closed_month(records):
    bounds=defaultdict(set)
    for row in records:
        if row['group']=='legacy_ref' and row.get('valid'):
            day=date_value(row.get('raw',{}).get('Data Ajustada'))[:10]
            if day:
                bounds[day[:7]].add(day)
    complete=[]
    for month,days in bounds.items():
        first=date.fromisoformat(month+'-01')
        final=(first.replace(day=28)+timedelta(days=4)).replace(day=1)-timedelta(days=1)
        if first.isoformat() in days and final.isoformat() in days:
            complete.append(first)
    return max(complete,default=None)


RETURNED='Retornou'
NOT_RETURNED='Não retornou'
UNKNOWN='Sem resultado conclusivo'
ADHERENCE_LABELS={'test_plates':'Testes aplicados por placa',
                  'test_carriers':'Testes aplicados por transportador',
                  'test_return':'Percentual de retorno'}
COLD_LABELS={'cold_plates':'Top 5 placas auditadas × temperatura média',
             'cold_outside':'Percentual fora da meta'}


def _return_status(results):
    if results=={'RETORNOU'}:
        return RETURNED
    if results=={'NAO RETORNOU'}:
        return NOT_RETURNED
    return UNKNOWN


def adherence_data(report,history=None,carrier_filter=None):
    if history is not None:
        entries=[]
        for rows in history.values():
            for row in rows:
                count=number(row.get('Contagem teste')) or 0
                if count>0:
                    entries.append((ident(row.get('Cd Placa Veiculo')),ident(row.get('Transportadora')),
                                    _return_status({norm(row.get('Resultado'))}),count))
        source='Controles registrados no fechamento.'
    else:
        controls={}
        for row in report['test_collections']:
            key=row.get('audit_id') or digest([row.get('oe'),row.get('date'),row.get('plate')])
            controls[(True,key)]=({row.get('plate')},{row.get('carrier')},set())
        for row in report['test_results']:
            linked=row.get('collection_id')
            key=(True,linked) if linked else (False,row.get('oe'),row.get('date','')[:10],row.get('plate'))
            plates,carriers,outcomes=controls.setdefault(key,(set(),set(),set()))
            plates.add(row.get('plate'))
            carriers.add(row.get('carrier'))
            outcomes.add(norm(row.get('result')))
        entries=[]
        for plates,carriers,outcomes in controls.values():
            plates.discard(None)
            plates.discard('')
            carriers.discard(None)
            carriers.discard('')
            entries.append((next(iter(plates)) if len(plates)==1 else '',
                            next(iter(carriers)) if len(carriers)==1 else '',_return_status(outcomes),1))
        source=('Coletas vinculadas e controles históricos identificados por OE, data e placa. '
                'Depois do fim da LFTG0171 vale a DLG0403035W, que só registra devolução com divergência.')
    plates=defaultdict(lambda:defaultdict(float))
    carriers=defaultdict(lambda:defaultdict(float))
    outcomes=defaultdict(float)
    for plate,carrier,status,count in entries:
        if carrier_filter and carrier!=carrier_filter:
            continue
        plates[plate or 'Placa não identificada'][status]+=count
        carriers[carrier or 'Transportador não identificado'][status]+=count
        outcomes[status]+=count
    return {'plates':plates,'carriers':carriers,'outcomes':outcomes,
            'note':source+' O percentual usa apenas resultados conclusivos.'}


def cold_chart_data(rows,limit):
    temperatures=[row for row in rows if row.get('temp') is not None]
    plates=defaultdict(list)
    for row in temperatures:
        if row.get('plate'):
            plates[row['plate']].append(row['temp'])
    top=sorted(plates.items(),key=lambda entry:(-len(entry[1]),entry[0]))[:5]
    return {'plates':[(plate,len(values),sum(values)/len(values)) for plate,values in top],
            'outside':sum(row['temp']>limit for row in temperatures),
            'measured':len(temperatures),'limit':limit}


def overview_data(records,report,start,end,temp_limit=0,*,audit_scope=False):
    history=None if audit_scope else _legacy_days(records,start,end)
    data=_legacy_overview(history) if history else _operational_overview(report)
    descriptions=data['item_descriptions']
    missing={item for item,_ in data['items'] if item not in descriptions}
    if missing:
        for row in records:
            if row['group'] not in ('items','costs','hash_det','legacy_ref'):
                continue
            raw=row.get('raw',{})
            item=row.get('item') or ident(raw.get('Item'))
            if item in missing:
                name=_item_description(row) or _item_description(raw)
                if name:
                    descriptions[item]=name
                    missing.remove(item)
                    if not missing:
                        break
    data.update(start=start,end=end)
    if audit_scope:
        return data
    cold=filter_records([r for r in records if r['group']=='cold' and r.get('valid')],start=start,end=end)
    data.update(adherence=adherence_data(report,history if history else None),
                cold=cold_chart_data(cold,temp_limit))
    return data


def _figure(traces,height=280,barmode='group'):
    import plotly.graph_objects as go

    return go.Figure(data=traces,layout=go.Layout(
        template='plotly_white',autosize=True,height=height,barmode=barmode,
        margin=dict(l=10,r=35,t=24,b=10),font=dict(size=12),
        paper_bgcolor='rgba(0,0,0,0)',plot_bgcolor='rgba(0,0,0,0)',
        separators=',.',legend=dict(orientation='h',y=-.16),hoverlabel=dict(namelength=-1),
        xaxis=dict(automargin=True),yaxis=dict(automargin=True),
    ))


def _series_colors(length):
    from plotly.colors import n_colors

    return n_colors('rgb(18, 56, 99)','rgb(69, 133, 188)',max(length,2),colortype='rgb')[:length]


def _bars(items,name,money=False,height=240):
    if not items:
        return None
    import plotly.graph_objects as go

    labels,values=zip(*reversed(items))
    figure=_figure([go.Bar(x=values,y=labels,name=name,orientation='h',
                    marker_color=_series_colors(len(values)),text=[format_value(value,'R$' if money else None) for value in values],
                    textposition='outside',textfont=dict(size=11),cliponaxis=False)],height)
    figure.update_xaxes(rangemode='tozero',tickprefix='R$ ' if money else None)
    if money:
        figure.update_xaxes(range=[min(0,min(values)*1.35),max(0,max(values)*1.35)])
    return figure


def team_figure(counts,label):
    pairs=counts.most_common()
    figure=_bars(pairs[::-1],label,height=max(260,34*len(pairs)+60)) if pairs else None
    if figure is not None:
        figure.update_yaxes(type='category',autorange='reversed')
        figure.update_traces(meta={'category':'Agente'})
    return figure


def _gauge(value,target=None):
    if value is None:
        return None
    import plotly.graph_objects as go

    trace=go.Indicator(mode='gauge+number',value=value*100,
        number=dict(suffix='%',valueformat='.2f',font=dict(size=36)),
        gauge=dict(axis=dict(range=[0,100],tickvals=[0,25,50,75,100],tickfont=dict(size=10)),
                   bar=dict(color=BLUE,thickness=.65),
                   steps=[dict(range=[0,100],color='rgba(87,137,180,.15)')],
                   bgcolor='rgba(0,0,0,0)',borderwidth=0))
    if target is not None:
        trace.update(gauge_threshold=dict(value=target, line=dict(color='#c06d24',width=3), thickness=.85))
    figure=_figure([trace],170)
    figure.update_layout(margin=dict(l=35,r=35,t=20,b=16))
    return figure


def adherence_figures(data):
    import plotly.graph_objects as go

    statuses=(RETURNED,NOT_RETURNED,UNKNOWN)
    colors=(NAVY,BLUE,LIGHT_BLUE)
    figures={}
    for field,key in (('plates','test_plates'),('carriers','test_carriers')):
        buckets=data[field]
        names=sorted(buckets,key=lambda name:(sum(buckets[name].values()),name),reverse=False)
        if not names:
            continue
        traces=[]
        for status,color in zip(statuses,colors):
            values=[buckets[name].get(status,0) for name in names]
            if any(values):
                traces.append(go.Bar(x=values,y=names,name=status,orientation='h',marker_color=color,
                                     text=[str(round(v)) if v else '' for v in values],
                                     textposition='auto',hovertemplate='%{y}<br>%{x:.0f}<extra>%{fullData.name}</extra>'))
        figures[key]=_figure(traces,max(260,34*len(names)+110),barmode='stack')
        if field=='carriers':
            figures[key].update_yaxes(type='category',tickmode='array',tickvals=names,ticktext=[short_label(name) for name in names])
            figures[key].update_traces(meta={'category':'Transportador'})
    done=[data['outcomes'].get(status,0) for status in statuses[:2]]
    if sum(done):
        fraction=done[0]/sum(done)
        figures['test_return']=_figure([go.Pie(labels=list(statuses[:2]),values=done,hole=.67,sort=False,
            marker=dict(colors=list(colors[:2])),textinfo='none',
            hovertemplate='%{label}<br>%{value:.0f} testes · %{percent}<extra></extra>')],255)
        figures['test_return'].add_annotation(x=.5,y=.5,text=format_value(fraction,'%'),showarrow=False,font=dict(size=25))
    return figures


def cold_figures(data):
    import plotly.graph_objects as go
    from plotly.subplots import make_subplots

    figures={}
    if data['plates']:
        labels,counts,temperatures=zip(*data['plates'])
        figure=make_subplots(specs=[[{'secondary_y':True}]])
        figure.add_trace(go.Bar(x=labels,y=counts,name='Medições',marker_color=_series_colors(len(labels)),
                                text=counts,textposition='outside',cliponaxis=False),secondary_y=False)
        figure.add_trace(go.Scatter(x=labels,y=temperatures,name='Temperatura média',mode='lines+markers',
                    line=dict(color=LIGHT_BLUE,width=2),hovertemplate='%{x}<br>%{y:.1f} °C<extra></extra>'),secondary_y=True)
        figure.update_layout(template='plotly_white',height=280,margin=dict(l=12,r=12,t=28,b=12),
                             legend=dict(orientation='h',y=-.2),separators=',.',
                             paper_bgcolor='rgba(0,0,0,0)',plot_bgcolor='rgba(0,0,0,0)')
        figure.update_xaxes(type='category',tickangle=-25,automargin=True)
        figure.update_yaxes(title_text='Medições',rangemode='tozero',secondary_y=False,automargin=True)
        figure.update_yaxes(title_text='°C',showgrid=False,secondary_y=True,automargin=True)
        figures['cold_plates']=figure
    if data['measured']:
        figures['cold_outside']=_gauge(data['outside']/data['measured'])
    return figures


def prevented_chart_title(start,end):
    days=(date.fromisoformat(end)-date.fromisoformat(start)).days+1
    return 'Prevenido por mês' if days>40 else 'Prevenido dia a dia'


def overview_figures(data,accuracy_target=95):
    import plotly.graph_objects as go

    figures={'coverage':_gauge(data['coverage']),'error_rate':_gauge(data['error_rate']),
             'accuracy':_gauge(data['values']['accuracy'],accuracy_target)}
    if data['daily']:
        days=list(data['daily'])
        shipped,audited,errors=zip(*data['daily'].values())
        traces=[]
        for label,values,color in (
            ('Expedidas',shipped,LIGHT_BLUE),('Auditadas',audited,NAVY)
        ):
            if any(value is not None for value in values):
                traces.append(go.Bar(x=days,y=values,name=label,marker_color=color,
                                     text=[format_value(value) if value else '' for value in values],
                                     textposition='outside',textfont=dict(size=9),cliponaxis=False))
        has_errors=any(value is not None for value in errors)
        if traces or has_errors:
            activity=_figure(traces,320)
            activity.update_yaxes(showticklabels=False,showgrid=False,zeroline=False,fixedrange=True)
            if traces:
                highest=max((value for series in (shipped,audited) for value in series if value is not None),default=0)
                activity.update_layout(yaxis=dict(domain=[0,.56] if has_errors else [0,1],
                                                  range=[0,max(1,highest)*1.22]))
            if has_errors:
                highest_error=max((value for value in errors if value is not None),default=0)
                error_scale=max(1,highest_error)
                activity.add_trace(go.Scatter(
                    x=days,y=errors,name='Erros',mode='lines+markers',yaxis='y2',
                    line=dict(width=2.4),marker=dict(size=5),
                    hovertemplate='Data · %{x|%d/%m/%Y}<br>Erros · %{y:,.0f}<extra></extra>',
                ))
                # A linha usa a faixa superior para mostrar inclusive as contagens zero.
                activity.update_layout(yaxis2=dict(anchor='x',domain=[.67,1] if traces else [0,1],
                    showticklabels=False,showgrid=False,zeroline=False,fixedrange=True,
                    range=[-error_scale,4.5*error_scale] if traces else [-.15*error_scale,1.35*error_scale]))
            half_day=timedelta(hours=12)
            axis=dict(type='date',tickformat='%d/%m',tickangle=-45,fixedrange=True,rangeslider_visible=False,
                      showline=True,ticks='outside',ticklen=5,
                      range=[(datetime.fromisoformat(days[0])-half_day).isoformat(),
                             (datetime.fromisoformat(days[-1])+half_day).isoformat()])
            if not traces:
                axis['anchor']='y2'
            if len(days)<=32:
                one_month=days[0][:7]==days[-1][:7]
                axis.update(tickmode='array',tickvals=days,tickangle=0 if one_month else -45,
                            ticktext=[str(int(day[8:10])) if one_month else br_date(day)[:5] for day in days])
                if one_month:
                    month_names=('Jan','Fev','Mar','Abr','Mai','Jun','Jul','Ago','Set','Out','Nov','Dez')
                    axis['title']=f'{month_names[int(days[0][5:7])-1]} de {days[0][:4]}'
            activity.update_xaxes(**axis)
            activity.update_layout(dragmode=False,legend_itemclick=False,legend_itemdoubleclick=False,
                                   legend=dict(y=-.27))
            figures['activity']=activity
    if 'adherence' in data:
        figures.update(adherence_figures(data['adherence']),**cold_figures(data['cold']))
    for key,groups in data['rank'].items():
        if not groups:
            continue
        labels,audited,errors=zip(*reversed(groups))
        traces=[go.Bar(name='Auditadas',y=labels,x=audited,orientation='h',marker_color=NAVY,
                       text=audited,textposition='outside',cliponaxis=False)]
        if any(value is not None for value in errors):
            traces.append(go.Bar(name='Erros / anomalias',y=labels,x=errors,orientation='h',marker_color=LIGHT_BLUE,
                                 text=errors,textposition='outside',cliponaxis=False))
        figures[key]=_figure(traces,265)
        figures[key].update_xaxes(rangemode='tozero')
        # matrícula numérica não pode virar eixo numérico; nome longo é abreviado (completo no hover)
        figures[key].update_yaxes(type='category',tickmode='array',tickvals=list(labels),ticktext=[short_label(str(name)) for name in labels])
        figures[key].update_layout(margin_l=100)
    if data['prevented_daily']:
        monthly=prevented_chart_title(data['start'],data['end'])=='Prevenido por mês'
        periods=dict(data['prevented_daily'])
        if monthly:
            totals=defaultdict(float)
            for day,value in periods.items():
                totals[day[:7]]+=value
            periods={month:round(value,2) for month,value in sorted(totals.items()) if round(value,2)}
        if periods:
            labels=[f'{period[5:7]}/{period[:4]}' if monthly else br_date(period) for period in periods]
            values=list(periods.values())
            figures['prevented_daily']=_figure([go.Scatter(
                x=labels if monthly else [label[:5] for label in labels],
                y=values,mode='lines+markers',name='Prevenido',hovertext=labels,
                line=dict(color=BLUE,width=2.5,shape='spline',smoothing=.7),marker=dict(size=6),
                customdata=[format_value(value,'R$',cents=True) for value in values],
                hovertemplate='%{hovertext}<br>%{customdata}<extra></extra>',
            )],265)
            figures['prevented_daily'].update_xaxes(type='category',tickangle=-90 if monthly else 0)
            figures['prevented_daily'].update_yaxes(tickprefix='R$ ',rangemode='tozero',fixedrange=True)
            figures['prevented_daily'].update_xaxes(fixedrange=True)
            figures['prevented_daily'].update_layout(dragmode=False)
    figures['items']=_bars(data['items'],'Valor por item',money=True)
    if figures['items'] is not None:
        items=figures['items']
        codes=items.data[0].y
        descriptions=[data.get('item_descriptions',{}).get(code,'Sem descrição') for code in codes]
        items.update_yaxes(type='category',tickmode='array',tickvals=codes,
                           ticktext=[f'{code} · {short_label(text)}' for code,text in zip(codes,descriptions)])
        items.update_traces(meta={'category':'Item','detail':'Descrição'},customdata=descriptions)
    figures['partial']=_bars(sorted(data['partial'],key=lambda pair:-pair[1]),'Valor por divergência',money=True)
    return figures


def render_kpis(data,targets=None):
    targets=targets or {}
    values=data['values']
    cards=[]
    for label,key,unit,_ in KPI_LABELS:
        value=values[key]
        note=''
        if key=='tests':
            target=f'{targets.get("test_target",15):g}'
            note=f'<span class="target" title="Meta de {target} testes" aria-label="Meta de {target} testes">Meta {target}</span>'
        if key=='accuracy':
            target=float(targets.get('accuracy_target',95))
            target_text=format_value(target/100,'%').replace(',00%','%')
            comparison=f'Meta de {target_text}'
            below=False
            if value is not None:
                gap=value*100-target
                below=gap<-.005
                if abs(gap)<.005:
                    comparison+= ' · na meta'
                else:
                    gap_text=f'{abs(gap):.2f}'.replace('.',',')
                    comparison+=f' · {gap_text} p.p. {"abaixo" if below else "acima"}'
            comparison=escape(comparison,quote=True)
            note=f'<span class="target{" below" if below else ""}" title="{comparison}" aria-label="{comparison}">Meta {target_text}</span>'
        formatted=format_value(value,unit)
        unit_caption=''
        if value is not None and unit in ('R$','kg'):
            formatted=formatted.removeprefix('R$ ') if unit=='R$' else formatted.removesuffix(' kg')
            unit_caption=f' <small class="kpi-unit">{unit}</small>'
        cards.append(f'<article class="report-kpi"><span>{label}{unit_caption}</span>'
                     f'<div class="kpi-value"><strong>{formatted}</strong>{note}</div></article>')
    return '<div class="report-kpis">'+''.join(cards)+'</div>'


def render_html(data,logo_data,dark=False,targets=None,*,team=None):
    """Create a self-contained document without a path to any backing store."""
    from plotly.offline import get_plotlyjs
    from chart_design import chart_style

    figures=overview_figures(data, float((targets or {}).get('accuracy_target',95)))
    headings={'activity':'Expedidas × auditadas × erros','prevented_daily':prevented_chart_title(data['start'],data['end']),
              'items':'Top 5 itens mais pontuados','partial':'Divergência parcial · sobra e falta',
              'coverage':'% auditado','error_rate':'% erros localizados','accuracy':'Acuracidade',
              **RANK_LABELS,**ADHERENCE_LABELS,**COLD_LABELS}
    for key,label in (('team_audits','Auditorias por agente'),('team_located','Erros localizados por agente'),('team_errors','Erros por agente')):
        if team is not None and key in team:
            headings[key]=label
            figures[key]=team_figure(team[key],'Auditorias' if key=='team_audits' else 'Erros')
    team_markup=''

    def chart(key):
        figure=figures.get(key)
        content=chart_style(figure,headings[key],dark).to_html(full_html=False,include_plotlyjs=False,
            config={'displayModeBar':False,'responsive':True}) if figure is not None else '<p class="empty">Sem dados para este gráfico no período.</p>'
        class_name='chart chart-left' if key=='activity' else 'chart'
        return f'<article class="{class_name}"><h3>{escape(headings[key])}</h3>{content}</article>'

    coverage=f"{br_date(data['source_start'])} a {br_date(data['source_end'])}" if data['source_start'] else 'Sem registros no período'
    selected=f"{br_date(data['start'])} a {br_date(data['end'])}"
    ranks=''.join(chart(key) for key in RANK_LABELS if key in data['rank'])
    if team:
        team_markup='<section><h2>Equipe de prevenção</h2><div class="grid two">'+''.join(
            chart(key) for key in team if key in headings)+'</div></section>'
    return f"""<!doctype html>
<html lang="pt-BR">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data: blob:; font-src data:">
<title>Prevenção de Perdas CDMI | {selected}</title>
<style>
*{{box-sizing:border-box}} body{{margin:0;background:#eef3f7;color:{INK};font:14px/1.45 system-ui,sans-serif}}
main{{max-width:1420px;margin:auto;padding:24px 32px 40px}} header{{display:flex;align-items:center;gap:20px;background:#102f54;color:#fff;padding:20px 26px;border-radius:7px}}
header img{{width:74px;height:auto}} h1,h2,h3,p{{margin:0}} h1{{font-size:clamp(1.25rem,3vw,2rem);line-height:1.12}} header p{{margin-top:6px;color:#d8e6f3}}
section,details{{margin-top:22px}} h2{{font-size:1.3rem;margin-bottom:10px}} h3{{font-size:.96rem}} .source,.note{{font-size:.84rem;color:#455e74;margin-top:8px}}
details{{background:#fff;border:1px solid #d4e0e9;border-radius:7px}} summary{{cursor:pointer;padding:11px 14px;font-weight:650}}
.kpis{{display:grid;grid-template-columns:repeat(7,minmax(0,1fr));padding:0 14px 12px;gap:10px}} .kpi{{border-top:1px solid #d4e0e9;padding:8px 3px;min-width:0}}
.kpi span,.rates span{{display:block;color:#405b72}} .kpi strong,.rates strong{{display:block;font-size:1.22rem;line-height:1.25;font-variant-numeric:tabular-nums;overflow-wrap:anywhere}}
.kpi small{{color:#405b72}} .rates{{display:flex;gap:32px;margin:4px 0 10px}} .rates strong{{font-size:1.35rem}}
.chart{{min-width:0;background:#fff;border:1px solid #d4e0e9;border-radius:7px;padding:10px 12px 0}} .chart h3{{padding:4px 0 0;text-align:center}} .chart-left h3{{text-align:left}}
.grid{{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:10px;margin-top:10px}} .grid.two{{grid-template-columns:repeat(2,minmax(0,1fr))}} .grid.gauges{{max-width:960px;margin:10px auto}}
.empty{{padding:24px 0;color:#455e74}} footer{{margin-top:18px;color:#455e74;font-size:.83rem}}
@media(max-width:900px){{.kpis{{grid-template-columns:repeat(4,minmax(0,1fr))}}.grid{{grid-template-columns:repeat(2,minmax(0,1fr))}}}}
@media(max-width:640px){{main{{padding:14px}}header{{padding:15px;gap:12px}} header img{{width:55px}} .kpis{{grid-template-columns:repeat(2,minmax(0,1fr))}}.grid,.grid.two{{grid-template-columns:minmax(0,1fr)}}}}
 .report-kpis{{display:grid;grid-template-columns:repeat(auto-fit,minmax(120px,1fr));gap:6px;padding:0 10px 9px}}
.report-kpi{{border:1px solid #d4e0e9;border-radius:5px;padding:5px 7px;min-width:0;display:flex;flex-direction:column;gap:3px;font-size:.77rem;line-height:1.2}}
.kpi-unit{{font-size:.72em;white-space:nowrap}}
.kpi-value{{display:flex;align-items:baseline;gap:4px;flex-wrap:wrap}}
.report-kpi strong{{font-size:1.14rem;line-height:1.12;overflow-wrap:anywhere;font-variant-numeric:tabular-nums}}
.target{{font-size:.68rem;padding:1px .25rem;border-radius:3px;white-space:nowrap;background:#e9f0f7;color:#284c70}}
.target.below{{color:#a43427}}
body.dark{{background:#111a20;color:#eaf2fa}} .dark :is(.chart,details){{background:#1b2b35;border-color:#385367}}
.dark .report-kpi{{border-color:#385367}} .dark :is(.source,.note,.empty,footer){{color:#b9cde1}}
.dark .target{{background:#29435b;color:#d9e9fb}} .dark .target.below{{color:#ffab68}}
@media print{{body{{background:white}}main{{padding:0}}.chart,details{{break-inside:avoid}}header{{print-color-adjust:exact}}}}
</style>
<script>{get_plotlyjs()}</script>
</head>
<body class="{'dark' if dark else 'light'}"><main>
<header><img src="data:image/png;base64,{logo_data}" alt="Seara"><div>
<h1>Prevenção de Perdas CDMI</h1><p>CD Itajaí · Período de {selected}</p></div></header>
<p class="source">{escape(data['source'])} · Registros de {coverage}</p>
<details open><summary>Indicadores do período</summary>{render_kpis(data,targets)}</details>
<section aria-labelledby="auditorias"><h2 id="auditorias">Auditorias</h2>
<div class="grid gauges">{chart('coverage')}{chart('error_rate')}{chart('accuracy')}</div>
{chart('activity')}<p class="note">{escape(data['counts_note'])}</p>
<div class="grid">{ranks}</div><p class="note">{escape(data['ranking_note'])}</p></section>
<section aria-labelledby="expedicao"><h2 id="expedicao">Erros de expedição</h2>
{chart('prevented_daily')}<div class="grid two">{chart('items')}{chart('partial')}</div>
<p class="note">{escape(data['financial_note'])}</p></section>
{team_markup}
<section aria-labelledby="aderencia"><h2 id="aderencia">Testes de aderência</h2>
<div class="grid">{''.join(chart(key) for key in ADHERENCE_LABELS)}</div>
<p class="note">{escape(data['adherence']['note'])}</p></section>
<section aria-labelledby="prefrio"><h2 id="prefrio">Pré-frio</h2>
<div class="grid two">{''.join(chart(key) for key in COLD_LABELS)}</div>
<p class="note">Limite de {data['cold']['limit']:g} °C · {data['cold']['outside']} de {data['cold']['measured']} medições fora da meta.</p></section>
<footer>Relatório gerencial do período indicado.</footer>
</main></body></html>"""
