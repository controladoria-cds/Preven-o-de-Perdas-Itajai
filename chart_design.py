"""Paleta, formatos e rótulos compartilhados entre o painel e o HTML."""
from collections import Counter, defaultdict
from math import ceil, isfinite
from plotly.colors import hex_to_rgb, n_colors

from core import norm

LIGHT=('#174577','#3a80b8','#5b7f9c','#b44b08','#213c55','#c3cbd2')  # contraste >=3:1 sobre o cinza #e5e8eb
DARK=('#549bea','#83cdf7','#a1bde8','#ffab68','#eaf2fa','#385367')


def _error(label):
    key=norm(label)
    if key.startswith(('SEM ERRO','SEM ANOMALIA','SEM DIVERGENCIA')):
        return False
    return any(fragment in key for fragment in ('ERRO','FORA DA META','NAO RETORNOU','DIVERGENCIA',
                                                'ANOMALIA','FALTA','SOBRA','MAIS PONTUADOS'))


def chart_style(figure,title='',dark=False):
    start,end,reference,warning,ink,grid=DARK if dark else LIGHT
    figure.update_layout(template=None,paper_bgcolor='rgba(0,0,0,0)',plot_bgcolor='rgba(0,0,0,0)',
                         font=dict(color=ink,size=13),separators=',.',
                         hoverlabel=dict(bgcolor='#243d53' if dark else '#fff',
                                         bordercolor=grid,font=dict(color=ink,size=14),namelength=-1))
    figure.update_xaxes(showgrid=False,gridcolor=grid,zerolinecolor=grid,tickfont=dict(color=ink,size=12),
                        title_font=dict(color=ink),linecolor=grid)
    figure.update_yaxes(gridcolor=grid,zerolinecolor=grid,tickfont=dict(color=ink,size=12),
                        title_font=dict(color=ink),linecolor=grid)
    numeric_axes=defaultdict(list)
    tracks=list(figure.data)
    for index,trace in enumerate(tracks):
        label=trace.name or ''
        base=(start,end,reference)[index%3]
        is_error=_error(label) or (len(tracks)==1 and _error(title))
        color=warning if is_error else base
        solid=trace.meta.get('solid') if isinstance(trace.meta,dict) else None
        if solid: color=solid
        if trace.type=='bar':
            horizontal=trace.orientation=='h'
            numbers=trace.x if horizontal else trace.y
            categories=trace.y if horizontal else trace.x
            if len(tracks)==1 and len(numbers) and not solid:
                left='rgb'+str(hex_to_rgb(start))
                right='rgb'+str(hex_to_rgb(end))
                ramp=n_colors(left,right,max(2,len(numbers)),colortype='rgb')[:len(numbers)]
                color=[warning if is_error or _error(category) else shade for category,shade in zip(categories,ramp)]
            category_key='y' if horizontal else 'x'
            number_key='x' if horizontal else 'y'
            category_axis=figure.layout[category_key+'axis'+(getattr(trace,category_key+'axis') or category_key)[1:]]
            axis_key=number_key+'axis'+(getattr(trace,number_key+'axis') or number_key)[1:]
            number_axis=figure.layout[axis_key]
            metadata=trace.meta if isinstance(trace.meta,dict) else {}
            category_title=metadata.get('category') or category_axis.title.text or ('Data' if category_axis.type=='date' else 'Categoria')
            number_title=number_axis.title.text or label or 'Quantidade'
            currency=any('R$' in str(value) for value in (number_title,number_axis.tickprefix)) or 'pontuados' in norm(title).lower()
            numeric_axes[axis_key,currency].append(zip(categories,numbers))
            if currency:
                trace.update(texttemplate=f'R$%{{{number_key}:,.0f}}')
            date_format='%m/%Y' if category_axis.tickformat=='%m/%Y' else '%d/%m/%Y'
            category_format='|'+date_format if category_axis.type=='date' else ''
            if currency:
                number_title=number_title.replace(' (R$)','')
            value_format=':,.2f' if currency else ':,.0f'
            template=f'{category_title} · %{{{category_key}{category_format}}}<br>{number_title} · '
            template+=f'{"R$" if currency else ""}%{{{number_key}{value_format}}}'
            if metadata.get('detail') and trace.customdata is not None:
                template+=f'<br>{metadata["detail"]} · %{{customdata}}'
            template+='<extra></extra>'
            trace.update(marker_color=color,textfont=dict(size=12),outsidetextfont=dict(color=ink,size=12),
                         hovertemplate=template)
            if trace.textposition=='outside':
                trace.update(constraintext='none')
        elif trace.type=='scatter':
            trace.update(line_color=color,marker_color=color)
            modes=(trace.mode or 'lines').split('+')
            if 'lines' in modes:
                if 'text' not in modes:
                    modes.append('text')
                if 'markers' not in modes:
                    modes.append('markers')
                axis_key='yaxis'+(trace.yaxis or 'y')[1:]
                currency=(figure.layout[axis_key].tickprefix or '').strip()=='R$'
                if currency:
                    numeric_axes[axis_key,True].append(zip(trace.x,trace.y))
                elif norm(label)=='ERROS':
                    numeric_axes[axis_key,False].append(zip(trace.x,trace.y))
                temperature='TEMPERATURA' in norm(label)
                decimals=1 if temperature else 0
                labels=[]
                for value in trace.y:
                    if value is None or not isfinite(value):
                        labels.append('')
                        continue
                    text=f'{value:,.{decimals}f}'.translate(str.maketrans(',.','.,'))
                    labels.append('R$'+text if currency else text+' °C' if temperature else text)
                trace.update(mode='+'.join(modes),line_shape='spline',line_smoothing=.65,cliponaxis=False,
                             text=labels,textposition='top center',
                             textfont=dict(color=warning if is_error else ink,size=11))
                if is_error and trace.yaxis=='y2':
                    figure.update_layout(yaxis2_title_font_color=warning,yaxis2_tickfont_color=warning)
            if trace.hovertemplate:
                for source,target in (('plate=','Placa · '),('oe=','OE · '),('date=','Data · '),
                                      ('temperature=','Temperatura · '),('item=','Item · '),
                                      ('sif=','SIF · '),('agent=','Agente · '),('status=','Status · '),
                                      ('Dia=','Dia · '),('Data=','Data · '),('Temperatura (°C)=','Temperatura (°C) · '),
                                      ('Diferença média (kg)=','Diferença média (kg) · ')):
                    trace.hovertemplate=trace.hovertemplate.replace(source,target)
            else:
                x='%{x|%d/%m/%Y}' if figure.layout.xaxis.type=='date' else '%{x}'
                trace.hovertemplate=x+'<br>Valor · %{y:,.2f}<extra></extra>'
        elif trace.type=='pie':
            trace.update(marker_colors=[warning if _error(item) else (start,end,reference)[i%3]
                                        for i,item in enumerate(trace.labels)],
                         hovertemplate='%{label}<br>Testes · %{value:,.0f}<br>Participação · %{percent}<extra></extra>')
        elif trace.type=='indicator':
            trace.update(number_font_color=ink,gauge_bar_color=color,gauge_axis_tickfont_color=ink,
                         gauge_steps=[dict(range=[0,100],color=grid)])
    for (axis_key,currency),series in numeric_axes.items():
        peak=0
        stacked=Counter()
        for points in series:
            for category,value in points:
                if value is not None and isfinite(value):
                    peak=max(peak,abs(value))
                    if figure.layout.barmode in ('stack','relative'):
                        stacked[category]+=abs(value)
        raw_step=max(1,ceil(max(peak,max(stacked.values(),default=0))/6))
        magnitude=10**(len(str(raw_step))-1)
        step=next(magnitude*factor for factor in (1,2,5,10) if magnitude*factor>=raw_step)
        figure.layout[axis_key].update(tickmode='linear',tick0=0,dtick=step,tickformat=',.0f')
        if currency:
            figure.layout[axis_key].update(tickprefix='R$')
    return figure
