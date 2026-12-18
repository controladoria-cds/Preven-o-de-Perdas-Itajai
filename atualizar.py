"""Importação sem interface: lê a pasta de fontes, mostra arquivo/base/período e importa.

Uso: python atualizar.py [--listar] [--pasta CAMINHO] [--substituir]
Pasta de fontes: --pasta > env PAINEL_FONTES > config_local.json {"fontes": ...} > ..\\Bases Automação.
Reimportar o mesmo arquivo não duplica (impressão digital). Falha = rollback; o painel mantém a última carga.
"""
import argparse, datetime as dt, json, os, sys
from pathlib import Path
from core import (Batch, FIELDS, GROUPS, REQUIRED, Store, auto_mapping, detect_header, digest, expand_monthly_costs,
                  expand_wide_errors, guess_group, normalize_row, norm, read_sheet, reduce_wyms, sheets)

ROOT = Path(__file__).resolve().parent
DB = Path(os.environ.get('PAINEL_DB', str(ROOT / 'data' / 'painel.sqlite3')))
EXT = {'.xlsx', '.xlsm', '.xlsb', '.csv'}
PREFERRED = {'wyms_aud': 'DLG0406119W', 'wyms_det': 'DLG0406120W', 'wyms_conf': 'DLG0406132W', 'wyms_sep': 'DLG0406107W',
             'hash_aud': 'Coleta', 'hash_det': 'Coleta', 'test_collect': 'Base HASHDATA', 'test_result': 'BD TESTE DE ADERÊNCIA',
             'cold': 'Plan1', 'returns': 'LFTG0171', 'return_det': 'Anomalias Devolução', 'return_ref': 'LEMG0148',
             'sample': 'HashData', 'rounds': 'Coleta', 'billing': 'Faturamento', 'items': 'Base Item', 'costs': 'CUSTO GERAL', 'drivers': 'OE'}


def source_dir(arg=None):
    if arg: return Path(arg)
    if os.environ.get('PAINEL_FONTES'): return Path(os.environ['PAINEL_FONTES'])
    cfg = ROOT / 'config_local.json'
    if cfg.exists():
        try: return Path(json.loads(cfg.read_text(encoding='utf-8'))['fontes'])
        except (ValueError, KeyError): pass
    return ROOT.parent / 'Bases Automação'


def discover(folder):
    return sorted(p for p in folder.rglob('*') if p.is_file() and p.suffix.lower() in EXT and not p.name.startswith('~$'))


def plan(path, store, settings):
    """Devolve (batch_args | None, linha_de_relatório)."""
    blob = path.read_bytes(); names = sheets(blob, path.name)
    group = guess_group(path.name, names)
    row = {'Arquivo': path.name, 'Base': GROUPS.get(group, '—'), 'Aba': '', 'Período': '', 'Situação': ''}
    if not group: row['Situação'] = 'ignorado: base não reconhecida'; return None, row
    saved = store.mapping(group)
    chosen = next((s for s in names if s == saved.get('sheet')), None) or next((s for s in names if norm(s) == norm(PREFERRED.get(group, ''))), None) or (names[0] if len(names) == 1 else None)
    if not chosen: row['Situação'] = 'ignorado: aba não identificada ' + str(names); return None, row
    row['Aba'] = chosen
    header = detect_header(blob, path.name, chosen)
    headers, preview = read_sheet(blob, path.name, chosen, header, limit=80)
    monthly = False
    if group == 'costs':
        monthly = len(expand_monthly_costs(headers, preview[:1])[1]) > 1
        if monthly: headers, preview = expand_monthly_costs(headers, preview)
    if group == 'hash_det': headers, preview = expand_wide_errors(headers, preview)
    mapping = auto_mapping(headers, group)
    for field, col in saved.get('mapping', {}).items():
        if col in headers: mapping[field] = col
    mapping = {f: c for f, c in mapping.items() if c in headers and f in FIELDS[group]}
    missing = [f for f in REQUIRED[group] if not mapping.get(f)]
    if missing: row['Situação'] = 'ignorado: campo sem associação ' + ', '.join(missing); return None, row
    options = {'header': header, 'monthly_costs': monthly}
    if group == 'billing': options['grain'] = saved.get('options', {}).get('grain', 'carga')
    if group == 'cold': options['temp_limit'] = settings.get('temp_limit', 0.0)
    days = sorted(r['date'][:10] for r in (normalize_row(group, r, mapping, options) for r in preview) if r.get('date'))
    row['Período'] = (days[0] + ' a ' + days[-1] + ' (prévia)') if days else 'não identificado'
    row['Situação'] = 'pronto'
    return (group, path.name, chosen, blob, mapping, options), row


def load(args):
    headers, rows = read_sheet(args[3], args[1], args[2], args[5]['header'])
    group, name, sheet, blob, mapping, options = args
    if options.get('monthly_costs'): _, rows = expand_monthly_costs(headers, rows)
    if group == 'hash_det': _, rows = expand_wide_errors(headers, rows)
    rows, ignored = reduce_wyms(group, rows, mapping)
    return Batch(group, name, sheet, rows, mapping, digest(blob), options), ignored


def main():
    ap = argparse.ArgumentParser(); ap.add_argument('--listar', action='store_true'); ap.add_argument('--pasta'); ap.add_argument('--substituir', action='store_true')
    a = ap.parse_args()
    folder = source_dir(a.pasta)
    if not folder.is_dir(): print('Pasta de fontes não encontrada: ' + str(folder) + '\nDefina PAINEL_FONTES ou config_local.json {"fontes": "..."}'); return 2
    store = Store(DB); settings = store.setting('rules', {}) or {}
    print('Pasta de fontes: ' + str(folder)); ready, lines = [], []
    for p in discover(folder):
        try: args, row = plan(p, store, settings)
        except Exception as exc: args, row = None, {'Arquivo': p.name, 'Base': '—', 'Aba': '', 'Período': '', 'Situação': 'erro de leitura: ' + str(exc)[:80]}
        lines.append(row)
        if args: ready.append(args)
    for r in lines: print(f"{r['Situação'][:7]:7} | {r['Arquivo'][:44]:44} | {r['Base'][:30]:30} | {r['Aba'][:20]:20} | {r['Período']}")
    print(f'{len(ready)} de {len(lines)} arquivos prontos.')
    if a.listar or not ready: return 0
    try:
        loaded, notes = [], []
        for args in ready:
            batch, ignored = load(args); loaded.append(batch)
            if ignored: notes.append(f'{args[1]}: {ignored} linhas canceladas/repetidas ignoradas')
        report = []; msgs = store.process(loaded, replace=a.substituir, report=report)
    except Exception as exc:
        store.log_failure([(g, n, s) for g, n, s, *_ in ready], str(exc))
        print('FALHA: ' + str(exc) + '\nNada foi alterado; o painel segue com a última carga válida.'); return 1
    for m in msgs + notes: print(m)
    for r in report: print(f"{r['Arquivo'][:40]:40} lidas={r['Linhas lidas']} válidas={r['Válidas']} pendências={r['Com pendência']}")
    print('Atualização concluída em ' + dt.datetime.now().strftime('%d/%m/%Y %H:%M')); return 0


if __name__ == '__main__': sys.exit(main())
