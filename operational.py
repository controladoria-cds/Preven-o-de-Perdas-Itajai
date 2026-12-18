from collections import Counter, defaultdict
from datetime import datetime, time, timedelta

from core import box_balance, filter_records, norm


def round_shift_day(value):
    if len(value or '') <= 10:
        return None
    moment = datetime.fromisoformat(value)
    day = moment.date() - timedelta(days=1) if moment.time() <= time(6) else moment.date()
    return day.isoformat()


def round_counts(records, start, end, *, public=False):
    observations = Counter()
    coverage = []
    daily = Counter()
    outside = 0
    seen = set()
    for row in reversed(records):
        if row['group'] != 'rounds' or not row['valid'] or row['audit_id'] in seen:
            continue
        seen.add(row['audit_id'])
        day = round_shift_day(row['date'])
        if not day:
            continue
        coverage.append(day)
        if datetime.fromisoformat(day).weekday() == 5:
            if (not start or day >= start) and (not end or day <= end):
                outside += 1
            continue
        if (start and day < start) or (end and day > end):
            continue
        daily[day] += 1
        label = row['situation'].strip()
        if norm(label).startswith('OUTRO A') and ' - ' in label:
            label = label.split(' - ',1)[1]
        label=label.upper()
        if public:
            safe_labels={'CAMARAS LIMPAS':'CÂMARAS LIMPAS','CAMARAS SUJAS':'CÂMARAS SUJAS',
                         'FALTA DE RECOLHA DE CANTONEIRAS':'FALTA DE RECOLHA DE CANTONEIRAS',
                         'GERACAO DE AVARIAS':'GERAÇÃO DE AVARIAS','PALETE SEM LASTRO':'PALETE SEM LASTRO',
                         'PLATAFORMA':'PLATAFORMA'}
            label=safe_labels.get(norm(label),'OUTRAS SITUAÇÕES')
        observations[label] += 1
    if not coverage:
        return observations, {}, outside
    first = datetime.fromisoformat(start or min(coverage)).date()
    last = datetime.fromisoformat(end or max(coverage)).date()
    days = (first+timedelta(days=offset) for offset in range((last-first).days+1))
    return observations, {day.isoformat():daily[day.isoformat()] for day in days if day.weekday()!=5}, outside


def audit_counts(rows):
    chosen={}
    for row in rows:
        key=row['consolidated_key']
        if key not in chosen or key==row['event_key']:
            chosen[key]=row
    return Counter(row.get('agent') or 'Sem agente identificado' for row in chosen.values())


def agent_errors(audits, records, start, end, audit_filters=None, overrides=(), audited_returns=(), ignored_plates=()):
    """Falta/sobra na devolução das cargas auditadas, pelo agente que auditou.

    A devolução ganha outro código de carga: é a pesagem seguinte da placa depois da expedição (DLG0501107W).
    `overrides` = casos de completa carga/TSP (expedição, expedição, devolução) informados à mão:
    a carga da devolução pertence à OE indicada, não à última expedição da placa.
    `ignored_plates` = placas TSP cuja devolução não vira erro do agente."""
    ignored = set(ignored_plates)
    filled = lambda value: value not in (None, '', '0')
    exp = lambda row: norm(row.get('kind')).startswith('EXP')
    plates = defaultdict(list)
    for row in records:
        if row['group']=='scale' and row['valid'] and row.get('plate') and row['plate'] not in ignored and row.get('date'):
            plates[row['plate']].append(row)
    return_loads = defaultdict(set)
    for history in plates.values():
        history.sort(key=lambda row: row['date'])
        for index, row in enumerate(history):
            if not exp(row):
                continue
            trip = (row.get('oe'), row.get('load'))
            # repesagem da mesma expedição não é a próxima viagem
            after = next((n for n in history[index+1:] if not (exp(n) and (n.get('oe'), n.get('load'))==trip)), None)
            if not after or not norm(after.get('kind')).startswith('DEV') or not filled(after.get('load')):
                continue
            for field in ('oe', 'load'):
                if filled(row.get(field)):
                    return_loads[field, row[field]].add(after['load'])
    for item in overrides:
        for loads in return_loads.values():
            loads.discard(item['load'])
    for item in overrides:
        return_loads['oe', item['oe']].add(item['load'])

    # O filtro só decide o que aparece; o dono do erro é o mesmo com ou sem filtro.
    selected = {id(audit) for audit in filter_records(audits, **(audit_filters or {}))}
    # HashData e WYMS vinculados são uma auditoria só, do agente do registro principal (como em audit_counts).
    lead = {a.get('consolidated_key'): a for a in audits
            if a.get('consolidated_key') and a.get('event_key')==a['consolidated_key'] and a.get('agent')}
    agents = defaultdict(set)
    for audit in audits:
        main = lead.get(audit.get('consolidated_key'), audit)
        if not main.get('agent'):
            continue
        for code in (('oe', audit.get('oe')), ('oe', audit.get('oe_trip')), ('load', audit.get('load'))):
            for load in return_loads.get(code, ()):
                agents[load].add((main['agent'], audit.get('date', '')[:10], id(main) in selected))

    # Só falta e sobra, sem danificado; vale o saldo de caixas do item na devolução, de 1 caixa em diante.
    counts = lambda row: norm(row.get('kind')).startswith(('FALTA', 'SOBRA')) and 'DANIF' not in norm(row.get('kind'))
    item_key = lambda row: (row.get('load') or row.get('nf'), row.get('item'))
    returned = [row for row in records if row['group']=='return_det' and row['valid'] and counts(row)
                and row.get('plate') not in ignored]
    # LEMG0148 não tem carga: o mesmo item do 035W é reconhecido por NF + item (vale o 035W, inclusive danificado).
    physical = {(row.get('nf'), row.get('item')) for row in records
                if row['group']=='return_det' and row['valid'] and row.get('nf')}
    extra = [row for row in audited_returns if counts(row) and row.get('plate') not in ignored
             and not (row['group']=='return_ref' and (row.get('nf'), row.get('item')) in physical)]
    balance, seen = defaultdict(float), set()
    for row in returned + [row for row in extra if row['group']=='return_ref']:
        line = (*item_key(row), row.get('nf'), norm(row.get('kind')),
                tuple(sorted((name, str(value)) for name, value in row.get('raw', {}).items() if not name.startswith('_'))))
        if line not in seen:  # só a linha inteira repetida; lotes diferentes somam
            seen.add(line)
            balance[item_key(row)] += box_balance(row) or 0

    # 1º a pesagem (e o que foi informado à mão); a tabela de devoluções auditadas só acrescenta item sem dono.
    linked = defaultdict(set)
    for row in filter_records(returned, start=start, end=end):
        for name, day, chosen in agents.get(row.get('load'), ()):
            if day <= row.get('date', '')[:10]:
                linked[item_key(row)].add((name, chosen))
    by_event = {audit.get('event_key'): audit for audit in audits if audit.get('event_key')}
    manual = {item['load'] for item in overrides}
    added = defaultdict(set)
    for row in filter_records(extra, start=start, end=end):
        audit = by_event.get(row.get('audit_key'))
        if not audit or audit.get('plate') in ignored or row.get('load') in manual or item_key(row) in linked:
            continue
        main = lead.get(audit.get('consolidated_key'), audit)
        if main.get('agent'):
            added[item_key(row)].add((main['agent'], id(main) in selected))

    errors, pending = Counter(), 0
    for key, found in [*linked.items(), *added.items()]:
        if abs(balance[key]) < 1 or not any(chosen for _, chosen in found):
            continue
        names = {name for name, _ in found}
        if len(names)==1:
            errors[names.pop()] += 1
        else:
            pending += 1
    return errors, pending
