"""Testes isolados: nenhum dado sintético é escrito na base de produção."""
import datetime as dt
import tempfile
import unittest
from pathlib import Path
from core import *

def row(group,**fields):
    base=dict(group=group,valid=True,issues=[],source_file='teste.xlsx',source_sheet='Base',source_line=2,raw={},options={},date='2026-04-10 12:00:00')
    base.update(fields); base.setdefault('system','WYMS' if group.startswith('wyms') else 'HashData' if group.startswith(('hash','test')) else '')
    return base

from core import drop_legacy_repeats

class RulesTest(unittest.TestCase):
    def test_csv_semicolon_latin1(self):
        blob='Título\nDATA;SEPARADOR;PESO\n03/04/2026;José;1.234,56\n;;\n'.encode('latin-1')
        self.assertEqual(sheets(blob,'DLG0406107W_jan.csv'),['DLG0406107W_jan'])
        self.assertEqual(detect_header(blob,'x.csv','x'),2)
        headers,rows=read_sheet(blob,'x.csv','x',2)
        self.assertEqual(headers,['DATA','SEPARADOR','PESO'])
        self.assertEqual(len(rows),1)
        self.assertEqual((rows[0]['SEPARADOR'],number(rows[0]['PESO']),date_value(rows[0]['DATA'])[:10]),('José',1234.56,'2026-04-03'))
        self.assertEqual(read_sheet('A,B\n1,2\n'.encode(),'y.csv','y')[0],['A','B'])

    def test_br_numbers_dates_and_zero_identifiers(self):
        self.assertEqual(number('1.234,56'),1234.56)
        self.assertEqual(number('0'),0)
        self.assertEqual(ident('0000123'),'0000123')
        self.assertEqual(date_value(46023)[:10],'2026-01-01')
        self.assertEqual(date_value('03/04/2026')[:10],'2026-04-03')
        self.assertIsNone(number('#N/A'))

    def test_display_agents_use_names_across_sources_and_preserve_raw(self):
        records=[
            row('wyms_aud',agent='FSILVA7-FABIO DA SILVA',raw={'AUDITOR':'FSILVA7-FABIO DA SILVA'}),
            row('hash_aud',agent='FÁBIO DA SILVA'),
            row('test_result',agent='FSILVA7'),
            row('wyms_conf',agent='ANUNES-ANA NUNES'),
            row('sample',agent='Ana Nunes'),
            row('sample',agent='Maria-Clara Gonçalves'),
            row('test_result',agent='12345'),
        ]
        names=standardize_agents(records)
        self.assertEqual([entry['agent'] for entry in names],[
            'FÁBIO DA SILVA','FÁBIO DA SILVA','FÁBIO DA SILVA','ANA NUNES','ANA NUNES','MARIA-CLARA GONÇALVES','',
        ])
        self.assertEqual(names[0]['raw'],records[0]['raw'])
        self.assertEqual(records[0]['agent'],'FSILVA7-FABIO DA SILVA')

    def test_branch_report_uses_adjusted_date_latest_snapshot_and_saved_values(self):
        from branch_report import overview_data

        record={'Data Ajustada':'02/04/2026','Contagem Exp':10,'Contagem Auditoria':2,
                'Contagem Erro':1,'Qnt Anomalias':3,'Peso Auditado Ajust':12.4,
                'Peso Anomalias':1.8,'Contagem teste':2,'Analise de R$':'OK',
                'Resp Erro':'SEPARADOR','Tp Div':'SOBRA','R$':15,'Item':'16'}
        records=[
            row('legacy_ref',import_id=1,raw=dict(record,**{'R$':1000})),
            row('legacy_ref',import_id=2,raw=record),
            row('legacy_ref',import_id=2,raw=dict(record,**{'Data Ajustada':'03/04/2026','R$':0})),
            row('legacy_ref',import_id=2,raw=dict(record,**{'Data Ajustada':'04/04/2026','R$':99,'Resp Erro':'CONFERENTE'})),
        ]
        overview=overview_data(records,{},'2026-04-01','2026-04-30')
        self.assertEqual(overview['coverage'],0.2)
        self.assertEqual(overview['values']['accuracy'],0.5)
        self.assertEqual(overview['values']['prevented'],15)
        self.assertEqual(overview['prevented_daily'],[('2026-04-02',15)])
        self.assertEqual(overview['partial'],[('Sobra',15)])

    def test_prepared_metrics_match_direct_calculation(self):
        records=[row('cold',record_id=1,date='2026-04-10',temp=2,plate='TESTE')]
        filters={'start':'2026-04-01','end':'2026-04-30'}
        self.assertEqual(metrics(records,{'cold'},filters),
                         metrics(records,{'cold'},filters,prepared=prepare_metrics(records)))

    def test_cold_empty_zero_and_threshold(self):
        for value,status in [(None,''),(0,'OK'),(-2,'OK'),(.1,'FORA DA META')]:
            r=normalize_row('cold',{'d':'01/04/2026','t':value},{'date':'d','temp':'t'})
            self.assertEqual(r['status'],status)
        self.assertEqual(normalize_row('cold',{'d':'01/04/2026','t':2},{'date':'d','temp':'t'},{'temp_limit':3})['status'],'OK')

    def test_wyms_details_and_responsibles_do_not_multiply(self):
        records=[row('wyms_aud',audit_id='10',load='20',oe_trip='30',status='FINALIZADO')]
        records += [row('wyms_det',audit_id='10',conf_item=str(i),aud_item=str(i),conf_weight=10,aud_weight=9,is_anomaly=True,difference=-1) for i in range(4)]
        records += [row('wyms_conf',audit_id='10',checker=str(i)) for i in range(2)]
        records += [row('wyms_sep',load='20',oe_trip='30',picker=str(i)) for i in range(3)]
        aa,aux,conflicts=build_audits(records)
        self.assertEqual(len(aa),1); self.assertEqual(len(aux),9); self.assertEqual(len(aa[0]['checkers']),2); self.assertEqual(len(aa[0]['pickers']),3); self.assertEqual(conflicts,[])

    def test_separador_ambiguous_load_not_attached(self):
        records=[row('wyms_aud',audit_id=str(i),load='20',status='FINALIZADO') for i in range(2)]+[row('wyms_sep',load='20',picker='X')]
        aa,aux,conflicts=build_audits(records)
        self.assertEqual(aux[0]['link_status'],'ambíguo'); self.assertTrue(conflicts)

    def test_plate_alone_never_links(self):
        aa,aux,conflicts=build_audits([row('hash_aud',audit_id='x',plate='ABC1234',oe='1'),row('hash_det',plate='ABC1234',oe='2')])
        self.assertEqual(aux[0]['link_status'],'ausente')

    def test_overlap_requires_evidence_and_counts_once(self):
        records=[row('hash_aud',audit_id='H',oe='1'),row('wyms_aud',audit_id='W',load='2',status='FINALIZADO')]
        r=metrics(records,{'hash_aud','wyms_aud'})['values']
        self.assertEqual(r['audits'],2)
        records.append(row('links',hash_id='H',wyms_id='W',evidence='ID conferido no documento X'))
        r=metrics(records,{'hash_aud','wyms_aud','links'})['values']
        self.assertEqual(r['audits'],1); self.assertEqual(r['hash_count'],1); self.assertEqual(r['wyms_count'],1)

    def test_billing_repeated_load_weight(self):
        rs=[row('billing',oe='0001',plate='ABC1234',nf=str(n),weight=100,grain='carga') for n in range(4)]
        loads,issues=billing_loads(rs)
        self.assertEqual(len(loads),1); self.assertEqual(loads[0]['total_weight'],100); self.assertFalse(issues)

    def test_billing_nf_and_item_nf_grain(self):
        for grain in ('nf','item_nf'):
            rs=[row('billing',oe='1',nf='11',item='01',weight=40,grain=grain),row('billing',oe='1',nf='12',item='02',weight=60,grain=grain)]
            loads,_=billing_loads(rs+rs)
            self.assertEqual(loads[0]['total_weight'],100)

    def test_billing_conflict_no_silent_weight_choice(self):
        rs=[row('billing',oe='1',weight=40,grain='carga'),row('billing',oe='1',weight=60,grain='carga')]
        loads,issues=billing_loads(rs); self.assertIsNone(loads[0]['total_weight']); self.assertTrue(issues)

    def test_coverage_same_period_and_billing_universe(self):
        rs=[row('billing',oe='1',plate='ABC',weight=100),row('billing',oe='2',plate='DEF',weight=80),row('hash_aud',audit_id='H',oe='1',plate='ABC'),row('hash_aud',audit_id='X',oe='99',plate='X')]
        r=metrics(rs,{'billing','hash_aud'},{'start':'2026-04-01','end':'2026-04-30'})
        self.assertEqual(r['values']['coverage'],.5)
        rs[2]['date']='2026-03-31'; self.assertEqual(metrics(rs,{'billing','hash_aud'},{'start':'2026-04-01','end':'2026-04-30'})['values']['coverage'],0)

    def test_missing_base_vs_zero(self):
        self.assertIsNone(metrics([],set())['values']['billed_loads'])
        self.assertEqual(metrics([],{'billing'})['values']['billed_loads'],0)
        self.assertIsNone(metrics([],{'billing'})['values']['coverage'])
        self.assertIsNone(metrics([],{'wyms_aud'})['values']['wyms_share'])

    def test_hash_form_blocks(self):
        raw={'d':'01/04/2026','ID':'H','CODIGO PRODUTO 1':'001','QUANTIDADE PRODUTO 1':2,'TIPO DIVERGENCIA 1':'SOBRA','CODIGO PRODUTO 2':'002','QUANTIDADE PRODUTO 2':3}
        r=normalize_row('hash_det',raw,{'date':'d','audit_id':'ID'})
        self.assertEqual(len(r['blocks']),2); self.assertEqual(r['blocks'][0]['item'],'001')

    def test_hash_legacy_markers_and_distributed_weight(self):
        records=[row('hash_legacy',date='2026-01-02',oe='1',checker='C',audit_count=1.00001,weight=50),row('hash_legacy',date='2026-01-02',oe='1',checker='C',audit_count=0,weight=50)]
        aa,_,_=build_audits(records)
        self.assertEqual(len(aa),1); self.assertEqual(aa[0]['weight'],100)

    def test_hash_raw_replaces_same_day_history(self):
        rs=[row('hash_aud',audit_id='H',oe='1'),row('hash_legacy',oe='1',audit_count=1.0001)]
        self.assertEqual(len(build_audits(rs)[0]),1)

    def test_adherence_result_not_counted_twice(self):
        rs=[row('test_collect',audit_id='H',oe='1',plate='ABC'),row('test_result',oe='1',plate='ABC',result='RETORNOU',value=50),row('test_result',oe='1',plate='ABC',result='RETORNOU',value=50,item='2')]
        r=metrics(rs,{'test_collect','test_result'})
        self.assertEqual(r['values']['tests'],1); self.assertTrue(all(s['link_status']=='vinculado' for s in r['test_results']))
        self.assertIsNone(r['values']['prevented'])

    def test_kg_estimado_por_caixa(self):
        items=[{'group':'items','valid':True,'item':'A','net_reference':6.0},{'group':'items','valid':True,'item':'B','net_reference':4.8}]
        line=lambda ci,cq,ai,aq:{'group':'wyms_det','is_anomaly':True,'parent_key':'W:1','conf_item':ci,'conf_qty':cq,'aud_item':ai,'aud_qty':aq,'conf_weight':0.0,'aud_weight':0.0,'difference':0.0,'item':ci if ci!='0' else ai,'date':'2026-07-01'}
        # linhas desalinhadas: A 5 conferido x B 3 auditado, depois B 3 conferido x A 4 auditado -> líquido: A -1 cx, B 0
        out=value_anomalies(items,[line('A',5,'B',3),line('B',3,'A',4)],[])
        self.assertEqual(sum(r['divergent_kg'] for r in out),6.0)
        self.assertTrue(all(r['kg_estimated'] for r in out))
        out=value_anomalies(items,[{'group':'hash_det','item':'B','qty':2,'date':'2026-03-01'}],[])
        self.assertEqual(out[0]['divergent_kg'],9.6)
        out=value_anomalies(items,[line('A',5,'X',3)],[])  # item sem peso na Base Itens: mantém o kg informado
        self.assertEqual((out[0]['divergent_kg'],out[0]['kg_estimated']),(0.0,False))
        out=value_anomalies(items,[line('A',50,'0',0)],[])  # nada auditado: auditoria incompleta, não estima
        self.assertEqual((out[0]['divergent_kg'],out[0]['kg_estimated']),(0.0,False))

    def test_value_cost_and_fallback_separate(self):
        aux=[row('hash_det',parent_key='H',link_status='vinculado',item='01',kind='SOBRA',weight=2)]
        costs=[row('costs',item='01',cost=12,valid_from='2026-04-01',valid_to='2026-04-30',cost_origin='Cadastro abril')]
        r=value_anomalies(costs,aux,['SOBRA'])[0]
        self.assertEqual(r['confirmed_value'],24); self.assertEqual(r['estimated_10kg'],20)
        r=value_anomalies([],aux,['SOBRA'])[0]; self.assertIsNone(r['confirmed_value']); self.assertEqual(r['estimated_10kg'],20)
        r=value_anomalies(costs,aux,[])[0]; self.assertEqual(r['confirmed_value'],24)  # sem tipos escolhidos = todos
        r=value_anomalies(costs,aux,['FALTA'])[0]; self.assertIsNone(r['confirmed_value'])

    def test_cost_ambiguous_and_outside_period(self):
        aux=[row('hash_det',parent_key='H',link_status='vinculado',item='01',kind='SOBRA',weight=2)]
        costs=[row('costs',item='01',cost=n,valid_from='2026-04-01',valid_to='2026-04-30') for n in [10,12]]
        self.assertIsNone(value_anomalies(costs,aux,['SOBRA'])[0]['confirmed_value'])

    def test_sample_distinct_collections_and_valid_pairs(self):
        rs=[row('sample',audit_id=i,item='01',sif='1',pairs=[{'box':1,'scale':10,'label':9},{'box':2,'scale':12,'label':None}]) for i in ['A','B']]
        rr=sample_analysis(rs); self.assertEqual(len(rr),2); self.assertEqual(rr[0]['valid_pairs'],1); self.assertEqual(rr[0]['difference'],1)
        self.assertIsNone(rr[0]['net_scale_mean'])

    def test_sample_packaging_item_sif(self):
        rs=[row('sample',audit_id='A',item='01',sif='S1',pairs=[{'box':1,'scale':10,'label':9}]),row('items',item='01',sif='S1',primary_pack=.1,secondary_pack=.3)]
        self.assertAlmostEqual(sample_analysis(rs)[0]['net_scale_mean'],9.6)

    def test_return_matching_nf_item_plate(self):
        rs=[row('returns',nf='001',item='01',plate='ABC',note_weight=10),row('return_det',nf='001',item='01',plate='ABC',received_weight=9),row('return_det',nf='001',item='02',plate='ABC',received_weight=5)]
        r=return_links(rs)[0]; self.assertEqual(r['physical_difference_kg'],-1)

    def test_store_idempotency_replacement_and_transaction_rollback(self):
        with tempfile.TemporaryDirectory() as folder:
            s=Store(Path(folder)/'test.sqlite3')
            b=Batch('cold','a.xlsx','Plan1',[{'d':'01/04/2026','t':1}],{'date':'d','temp':'t'},'abc',{})
            s.process([b]); s.process([b]); self.assertEqual(len(s.records()),1)
            b2=Batch('cold','a.xlsx','Plan1',[{'d':'01/04/2026','t':2}],b.mapping,'def',{})
            with self.assertRaises(ValueError): s.process([b2])
            self.assertEqual(s.records()[0]['temp'],1)
            s.process([b2],replace=True); self.assertEqual(s.records()[0]['temp'],2)
            broken=Batch('cold','bad.xlsx','Plan1',[{'d':'sem data'}],{'date':'d'},'broken',{})
            with self.assertRaises(ValueError): s.process([b,broken],replace=True)
            self.assertEqual(s.records()[0]['temp'],2)
            s.recalculate(); self.assertEqual(s.records()[0]['temp'],2)
            self.assertEqual(s.mapping('cold')['mapping'],b.mapping)

    def test_rounds_follow_shift_day_and_deduplicate(self):
        from operational import round_counts

        records=[
            dict(group='rounds',valid=True,audit_id='1',date='2026-12-04 06:00:00',situation='Câmaras limpas'),
            dict(group='rounds',valid=True,audit_id='2',date='2026-12-06 03:00:00',situation='Geração de avarias'),
            dict(group='rounds',valid=True,audit_id='3',date='2026-12-07 06:01:00',situation='Câmaras sujas'),
        ]
        situations,daily,outside=round_counts(records+[records[0]],'2026-12-01','2026-12-08')
        self.assertEqual(daily,{'2026-12-01':0,'2026-12-02':0,'2026-12-03':1,'2026-12-04':0,
                                '2026-12-06':0,'2026-12-07':1,'2026-12-08':0})
        self.assertEqual(dict(situations),{'CÂMARAS LIMPAS':1,'CÂMARAS SUJAS':1})
        self.assertEqual(outside,1)

    def test_agent_error_follows_next_weighing_of_the_plate(self):
        from operational import agent_errors

        def scale(day,kind,oe='',load=''):
            return dict(group='scale',valid=True,plate='ABC1D23',date=day,kind=kind,oe=oe,load=load)
        def back(load,kind='FALTA',item='1',boxes=-3):
            return dict(group='return_det',valid=True,load=load,kind=kind,item=item,date='2026-12-14',
                        raw={'QTD NF CX':'10','QTD REC CX':str(10+boxes)})
        audits=[dict(agent='Agente A',oe='X',date='2026-12-13'),dict(agent='Agente B',oe='Z',date='2026-12-13')]
        records=[scale('2026-12-13 08','EXPEDIÇÃO','X'),scale('2026-12-13 09','EXPEDIÇÃO','X'),scale('2026-12-14 07','DEVOLUÇÃO',load='Y'),
                 scale('2026-12-14 09','EXPEDIÇÃO','Z'),scale('2026-12-15 09','EXPEDIÇÃO','W'),scale('2026-12-16 09','DEVOLUÇÃO',load='V'),
                 back('Y'),back('Y',item='2',kind='SOBRA'),back('Y',item='3',kind='DANIFICADO'),back('V')]
        errors,pending=agent_errors(audits,records,'2026-12-01','2026-12-31')
        self.assertEqual((dict(errors),pending),({'Agente A':2},0))
        # saldo zerado, danificado e falta compensada por sobra não contam
        ignored=[back('Y',item='4',boxes=0),back('Y',item='5',kind='SOBRA - DANIFICADO',boxes=5),
                 back('Y',item='6',boxes=-2),back('Y',item='6',kind='SOBRA',boxes=2)]
        errors,_=agent_errors(audits,records+ignored,'2026-12-01','2026-12-31')
        self.assertEqual(dict(errors),{'Agente A':2})
        # devolução ligada só pela tabela de devoluções auditadas (NF/placa) também conta
        table=[dict(agent='Agente C',oe='Q',date='2026-12-01',event_key='WYMS:7',consolidated_key='WYMS:7')]
        extra=back('T',item='8')
        errors,_=agent_errors(audits+table,records+[extra],'2026-12-01','2026-12-31',
                              audited_returns=[dict(extra,audit_key='WYMS:7')])
        self.assertEqual(dict(errors),{'Agente A':2,'Agente C':1})
        # a linha LEMG0148 do mesmo item do 035W não conta de novo
        physical=dict(back('T',item='9'),nf='N9')
        ref=dict(group='return_ref',valid=True,nf='N9',item='9',kind='FALTA',date='2026-12-14',
                 raw={'Qt Volume Nota':'10','Qt Volume Recebido':'7'},audit_key='WYMS:7')
        errors,_=agent_errors(audits+table,records+[physical],'2026-12-01','2026-12-31',audited_returns=[ref])
        self.assertEqual(dict(errors),{'Agente A':2})
        # dois lotes com 1 caixa cada somam 2 e contam
        lots=[back('Y',item='10',boxes=-1),back('Y',item='10',boxes=-1)]
        lots[0]['raw']['Lote']='1'
        errors,_=agent_errors(audits,records+lots,'2026-12-01','2026-12-31')
        self.assertEqual(dict(errors),{'Agente A':3})
        # placa TSP informada: nada dela vira erro
        errors,pending=agent_errors(audits,records,'2026-12-01','2026-12-31',ignored_plates=['ABC1D23'])
        self.assertEqual((dict(errors),pending),({},0))
        other=audits+[dict(agent='Agente B',oe='X',date='2026-12-13')]
        for filters in ({},{'agent':'Agente A'}):
            errors,pending=agent_errors(other,records,'2026-12-01','2026-12-31',filters)
            self.assertEqual((dict(errors),pending),({},2))
        # completa carga/TSP: a carga devolvida Y é informada como sendo da OE Z, não da última expedição da placa
        manual=[dict(oe='Z',load='Y')]
        errors,pending=agent_errors(audits,records,'2026-12-01','2026-12-31',overrides=manual)
        self.assertEqual((dict(errors),pending),({'Agente B':2},0))

    def test_absurd_divergence_is_ignored(self):
        from core import absurd

        line=lambda nf,got:dict(group='return_det',raw={'QTD NF CX':nf,'QTD REC CX':got})
        self.assertTrue(absurd(line('0','1.001,0')))
        self.assertFalse(absurd(line('0','1000')))
        self.assertTrue(absurd(dict(group='wyms_det',aud_qty=1500,conf_qty=0)))
        self.assertFalse(absurd(dict(group='wyms_det',aud_qty=1500,conf_qty=1490)))

    def test_wyms_detail_inherits_audit_process(self):
        from core import build_audits
        audit=dict(group='wyms_aud',valid=True,system='WYMS',audit_id='1',process='EXPEDICAO')
        detail=dict(group='wyms_det',valid=True,audit_id='1')
        self.assertEqual(build_audits([detail,audit])[1][0]['process'],'EXPEDICAO')

    def test_all_import_groups_normalize_and_commit(self):
        with tempfile.TemporaryDirectory() as folder:
            s=Store(Path(folder)/'test.sqlite3'); batches=[]
            for g in GROUPS:
                raw={'date':'2026-04-10 03:00:00','situation':'Observação','audit_id':'1','load':'2','picker':'3','item':'0001','cost':10,'valid_from':'2026-04-01','valid_to':'2026-04-30','oe':'7','login':'L','user_name':'N','hash_id':'H','wyms_id':'W','evidence':'Documento confirmado'}
                mapping={f:f for f in REQUIRED[g]}
                batches.append(Batch(g,g+'.xlsx','Base',[raw],mapping,g,{}))
            s.process(batches); self.assertEqual(s.groups(),set(GROUPS)); self.assertEqual(len(s.records()),len(GROUPS))

    def test_csv_formula_injection_neutralized(self):
        b=csv_bytes([{'name':'=HYPERLINK("x")'}]).decode('utf-8-sig')
        self.assertIn("'=HYPERLINK",b)

    def test_monthly_costs_do_not_invent_period(self):
        headers,rs=expand_monthly_costs(['Cd Item','01/01/2025','Colunas7','MÉDIA'],[{'_line':3,'Cd Item':'01','01/01/2025':10,'Colunas7':12,'MÉDIA':11}])
        self.assertEqual(len(rs),1); self.assertEqual(rs[0]['VIGENCIA FIM'],'2025-01-31'); self.assertEqual(rs[0]['CUSTO KG'],10)

    def test_wide_errors_become_one_row_per_divergence(self):
        headers=['ID','PESO AUDITADO','TIPO DIVERGENCIA 1','CODIGO PRODUTO 1','QUANTIDADE PRODUTO 1','QUEM ERROU 1?','INSERIR MAIS PRODUTO ?','TIPO DIVERGENCIA 2','CODIGO PRODUTO 2','QUANTIDADE PRODUTO 2','QUEM ERROU 2?']
        raw={'_line':2,'ID':'a','PESO AUDITADO':100,'TIPO DIVERGENCIA 1':'FALTA','CODIGO PRODUTO 1':'7','QUANTIDADE PRODUTO 1':'2','QUEM ERROU 1?':'SEPARADOR','TIPO DIVERGENCIA 2':None}
        new,rs=expand_wide_errors(headers,[raw])
        self.assertEqual(len(rs),1); self.assertEqual(rs[0]['TIPO DIVERGENCIA'],'FALTA'); self.assertEqual(rs[0]['RESP ERRO'],'SEPARADOR')
        self.assertNotIn('weight',auto_mapping(new,'hash_det'))
        self.assertEqual(expand_wide_errors(['ID'],[{'ID':1}]),(['ID'],[{'ID':1}]))

    def test_raw_exports_map_and_cold_ignores_unsaved_status_formula(self):
        m=auto_mapping(['Cd Filial','Nr Ordem Embarque ','Cd Viagem Transporte','Cd Placa Veiculo','Nm Motorista','Cd Motorista'],'drivers')
        self.assertEqual((m['oe'],m['driver'],m['plate']),('Nr Ordem Embarque ','Nm Motorista','Cd Placa Veiculo'))
        m=auto_mapping(['ITEM','DESCRIÇÃO - ITEM','KG PRIM','KG SEC','KG MED','PESO BRUTO CX'],'items')
        self.assertEqual((m['primary_pack'],m['net_reference']),('KG PRIM','KG MED'))
        raw={'_line':24,'_errors':['F24: fórmula sem resultado salvo'],'DATA':'2026-03-09','PRÉ  FRIO':1.5}
        r=normalize_row('cold',raw,{'date':'DATA','temp':'PRÉ  FRIO'},{'temp_limit':0})
        self.assertEqual((r['issues'],r['status']),([],'FORA DA META'))

    def test_adherence_result_is_derived_from_returns(self):
        def rec(g,**k): return dict(group=g,valid=True,issues=[],**k)
        collect=rec('test_collect',audit_id='T1',oe='100',plate='Outro(a)... - ABC1D23',date='2026-03-01 10:00:00',blocks=[{'item':'111'}])
        records=[collect,rec('drivers',oe='100',trip='V9',driver='JOAO'),rec('return_ref',trip='V9',nf='N1'),
                 rec('returns',nf='N1',plate='ABC1D23',item='222',date='2026-03-02 08:00:00',carrier='TRANSP')]
        _,res=test_flow(records)
        self.assertEqual((res[0]['result'],res[0]['driver']),('RETORNOU','JOAO'))
        self.assertIn('item trocado',res[0]['link_criterion'])
        _,res=test_flow([collect,rec('returns',nf='X',plate='ZZZ9Z99',item='1',date='2026-04-01')])
        self.assertEqual(res[0]['result'],'NAO RETORNOU')
        _,res=test_flow([collect,rec('returns',nf='X',plate='ZZZ9Z99',item='1',date='2026-03-05')])
        self.assertEqual(res[0]['result'],'AGUARDANDO')
        legacy=rec('test_result',audit_id='T1',oe='100',plate='ABC1D23',date='2026-03-01 10:00:00',result='NAO RETORNO'+'U')
        _,res=test_flow([collect,legacy,rec('drivers',oe='100',driver='JOAO')],[{'oe':'100'}])
        self.assertEqual((res[0]['result'],res[0]['driver'],res[0]['manual']),('RETORNOU','JOAO',True))
        _,res=test_flow([collect,rec('returns',nf='X',plate='ZZZ9Z99',item='1',date='2026-04-01')],[{'oe':'100','note':'voltou'}])
        self.assertEqual((res[0]['result'],res[0]['manual']),('RETORNOU',True))

    def test_same_id_update_other_filename_is_controlled(self):
        with tempfile.TemporaryDirectory() as folder:
            s=Store(Path(folder)/'test.sqlite3')
            mapping={'audit_id':'id','date':'d','load':'c'}
            a=Batch('wyms_aud','old.xlsx','Base',[{'id':'1','d':'01/04/2026','c':'A'}],mapping,'old',{})
            b=Batch('wyms_aud','new.xlsx','Base',[{'id':'1','d':'01/04/2026','c':'B'}],mapping,'new',{})
            s.process([a]);s.process([b],replace=True)
            self.assertEqual(len(s.records()),1);self.assertEqual(s.records()[0]['load'],'B')

    def test_form_and_derived_anomalies_cannot_overlap(self):
        with tempfile.TemporaryDirectory() as folder:
            s=Store(Path(folder)/'test.sqlite3');mapping={'date':'d','oe':'o'}
            a=Batch('hash_det','a.xlsm','Macro erros',[{'d':'01/04/2026','o':'01'}],mapping,'a',{})
            b=Batch('hash_det','a.xlsm','Anomalias Auditorias',[{'d':'01/04/2026','o':'01'}],mapping,'b',{})
            with self.assertRaises(ValueError):s.process([a,b])
            self.assertEqual(s.records(),[])

    def test_launcher_uses_another_port_when_busy(self):
        from launcher import free_port
        import socket
        with socket.socket() as occupied:
            occupied.bind(('127.0.0.1',0)); start=occupied.getsockname()[1]
            self.assertNotEqual(free_port(start),start)

class GuessGroupTest(unittest.TestCase):
    def test_reconhece_base_pelo_nome_ou_aba(self):
        cases={'Check List Auditoria - 2026-04-01T030000Z.xlsx':'hash_aud','Check List Erros de Expedicao - x.xlsx':'hash_det',
               'Check List Teste de Aderencia - x.xlsx':'test_collect','Amostragem CDMI - x.xlsx':'sample','PRÉ FRIO.xlsx':'cold',
               'Expedido Mes.xlsx':'billing','Base Itens.xlsx':'items','Custo Item.xlsx':'costs','Frete viagem Placa OE.xlsx':'drivers',
               'dlg0406107w_jan.csv':'wyms_sep','LFTG0171.xlsx':'returns'}
        for name,group in cases.items(): self.assertEqual(guess_group(name),group,name)
        self.assertEqual(guess_group('export.xlsx',['DLG0406119W']),'wyms_aud')
        self.assertIsNone(guess_group('qualquer.xlsx',['Plan1']))

class ImportReportTest(unittest.TestCase):
    def test_conferente_so_matricula_recebe_nome(self):
        rows=standardize_agents([{'checker':'0438000662-JOSE JONAS'},{'checker':'438000662'},{'checker':'0438000999'}])
        self.assertEqual([r['checker'] for r in rows],['JOSE JONAS','JOSE JONAS','0438000999'])

    def test_wyms_ignora_cancelado_e_caixas_repetidas(self):
        m={'status':'S','load':'C','oe_trip':'O','picker':'P'}
        rows=[{'S':'FINALIZADO','C':'1','O':'9','P':'A'},{'S':'FINALIZADO','C':'1','O':'9','P':'A'},{'S':'CANCELADO','C':'1','O':'9','P':'B'},{'S':'FINALIZADO','C':'1','O':'9','P':'C'}]
        out,ignored=reduce_wyms('wyms_sep',rows,m)
        self.assertEqual(([r['P'] for r in out],ignored),(['A','C'],2))
        self.assertEqual(len(reduce_wyms('wyms_det',rows,m)[0]),3)
        self.assertEqual(reduce_wyms('cold',rows,m),(rows,0))
        boxes=[{'C':'1','O':'9','P':'A','I':i} for i in ('7','8','7')]
        self.assertEqual(reduce_wyms('wyms_sep',boxes,dict(m,item='I'))[0][0]['I'],'7;8')

    def test_erro_leva_separador_do_item_e_conferente(self):
        audit={'event_key':'WYMS:1','consolidated_key':'WYMS:1','system':'WYMS','date':'2026-11-05','checkers':['CONF'],'pickers':['ANA','BIA']}
        det=lambda item:{'group':'wyms_det','parent_key':'WYMS:1','conf_item':item,'conf_qty':10,'aud_item':item,'aud_qty':11}
        aux=[det('7'),det('99'),{'group':'wyms_sep','parent_key':'WYMS:1','item':'7;8','picker':'BIA'}]
        found={e['item']:(e['picker'],e['checker']) for e in located_errors([audit],aux,[])}
        self.assertEqual(found,{'7':('BIA','CONF'),'99':('','CONF')})  # dois separadores na carga: não adivinha
        one=dict(audit,pickers=['ANA'])
        self.assertEqual(located_errors([one],[det('99'),{'group':'wyms_sep','parent_key':'WYMS:1','item':'7','picker':'ANA'}],[])[0]['picker'],'')
        self.assertEqual(located_errors([one],[det('99')],[])[0]['picker'],'ANA')

    def test_devolucao_de_carga_auditada(self):
        audit={'event_key':'WYMS:1','date':'2026-09-01 22:00:00','plate':'ABC1234','agent':'A','checkers':['C'],'load':'9'}
        aux=[{'group':'wyms_det','parent_key':'WYMS:1','conf_item':'500','aud_item':'500'}]
        ret=lambda day,item='500',plate='ABC1234':{'group':'return_det','valid':True,'date':day,'plate':plate,'item':item,'nf':'N'}
        out=audited_returns([audit],aux,[ret('2026-09-05'),ret('2026-09-20'),ret('2026-09-05','777'),ret('2026-09-05',plate='XYZ9999'),ret('2026-08-31')])
        self.assertEqual([(r['date'],r['days_after'],r['audit_key'],r['link']) for r in out],[('2026-09-05',4,'WYMS:1','Placa + item')])

    def test_devolucao_ligada_por_nf_e_viagem(self):
        audits=[{'event_key':'H:1','date':'2026-05-01','oe':'700','system':'HashData'},{'event_key':'W:2','date':'2026-05-02','oe_trip':'800','system':'WYMS'}]
        recs=[{'group':'billing','valid':True,'nf':'N1','oe':'700'},{'group':'drivers','valid':True,'trip':'T9','oe':'800'},
              {'group':'return_det','valid':True,'date':'2026-05-10','nf':'N1','item':'1','plate':'X'},
              {'group':'return_ref','valid':True,'date':'2026-05-11','nf':'N1','item':'1'},  # mesma NF+item do 035W: não repete
              {'group':'return_ref','valid':True,'date':'2026-05-12','nf':'N2','item':'2','ref_trip':'T9'},
              {'group':'return_ref','valid':True,'date':'2026-04-30','nf':'N1','item':'3'}]  # antes da auditoria
        out=audited_returns(audits,[],recs)
        self.assertEqual([(r['nf'],r['link'],r['audit_key'],r['days_after']) for r in out],[('N1','NF','H:1',9),('N2','Viagem','W:2',10)])
        recs[2]['load']='C5'
        recs+=[{'group':'scale','valid':True,'kind':'EXPEDIÇÃO','oe':'700','scale_diff':-12.5},{'group':'scale','valid':True,'kind':'DEVOLUÇÃO','load':'C5','scale_diff':3.0}]
        first=audited_returns(audits,[],recs)[0]
        self.assertEqual((first['scale_out'],first['scale_in']),(-12.5,3.0))
        self.assertEqual(guess_group('WYMS-EXPORT-DLG0501107W-1.csv'),'scale')

    def test_relatorio_mostra_linhas_invalidas(self):
        with tempfile.TemporaryDirectory() as folder:
            s=Store(Path(folder)/'test.sqlite3'); report=[]
            b=Batch('cold','f.xlsx','Plan1',[{'d':'01/04/2026','t':'x'},{'d':None,'t':'1'}],{'date':'d','temp':'t'},'a',{})
            s.process([b],report=report)
            self.assertEqual((report[0]['Linhas lidas'],report[0]['Válidas'],report[0]['Com pendência']),(2,1,2))
            self.assertIn('Campo obrigatório ausente: date (1)',report[0]['Principais pendências'])

class RoteiroRulesTest(unittest.TestCase):
    def test_data_ajustada_10h59_e_11h00(self):
        self.assertEqual(adjusted_date('2026-04-10 10:59:59'),'2026-04-10')
        self.assertEqual(adjusted_date('2026-04-10 11:00:00'),'2026-04-11')
    def test_placa_normalizada(self):
        self.assertEqual(plate_value('abc-1d23 '),'ABC1D23')
    def test_billing_usa_data_ajustada(self):
        loads,_=billing_loads([row('billing',oe='1',branch='1',weight=10.0,date='2026-04-10 11:00:00',grain='carga')])
        self.assertEqual(loads[0]['date'],'2026-04-11'); self.assertEqual(loads[0]['date_original'],'2026-04-10 11:00:00')

class RepetidosTest(unittest.TestCase):
    def test_antigo_repetido_sai_e_valor_exclusivo_fica(self):
        row=lambda file,**k:dict(group='return_det',valid=True,source_file=file,load='10',item='7',issues=[],**k)
        old=[row('Analise de Devolução.xlsx',value=5.0),row('Analise de Devolução.xlsx',value=3.0)]
        new=row('WYMS-EXPORT.csv',value=None)
        kept=drop_legacy_repeats(old+[new])
        self.assertEqual(len(kept),2)  # um antigo tem par no bruto; o outro não
        self.assertEqual(sorted(r['value'] for r in kept),[3.0,5.0])

    def test_item_com_excecao_passa_para_o_cadastro_novo(self):
        old=dict(group='items',valid=True,source_file='Analise de Variancia.xlsx',item='1',exception='SIM')
        new=dict(group='items',valid=True,source_file='Base Itens.xlsx',item='1')
        self.assertEqual(drop_legacy_repeats([old,new]),[new])
        self.assertEqual(new['exception'],'SIM')


class LocalizadosTest(unittest.TestCase):
    def test_um_erro_por_item_e_auditoria_incompleta_fora(self):
        audits=[{'event_key':k,'consolidated_key':k,'oe_trip':'OE'+k,'date':'2026-11-06','agent':'ANA','system':'WYMS'} for k in ('1','2')]
        line=lambda key,c,cq,a,aq:{'group':'wyms_det','parent_key':key,'conf_item':c,'conf_qty':cq,'aud_item':a,'aud_qty':aq}
        aux=[line('1','A',3,'0',0),line('1','A',2,'0',0),line('1','B',9,'B',9),line('1','0',0,'C',1),line('1','D',20,'D',20),
             line('2','A',10,'A',1)]  # menos de 50% auditado: auditoria não feita
        found=located_errors(audits,aux,[])
        self.assertEqual({(e['oe'],e['item'],e['kind'],e['qty']) for e in found},{('OE1','A','FALTA',5),('OE1','C','SOBRA',1)})


class AderenciaDevolucaoFisicaTest(unittest.TestCase):
    def test_035w_vale_depois_do_fim_da_lftg(self):
        base={'valid':True,'plate':'ABC1D23','item':'9','nf':'1'}
        records=[{'group':'test_collect','valid':True,'audit_id':'t','oe':'10','plate':'ABC1D23','date':'2026-11-06','blocks':[{'item':'9'}]},
                 dict(base,group='returns',item='1',date='2026-08-15'),dict(base,group='return_det',date='2026-11-08',kind='SOBRA')]
        self.assertEqual(test_flow(records)[1][0]['result'],'RETORNOU')
        records[-1]['kind']='FALTA'; records.append(dict(base,group='return_det',item='1',date='2026-12-01',kind=''))
        self.assertEqual(test_flow(records)[1][0]['result'],'NAO RETORNOU')


if __name__=='__main__': unittest.main(verbosity=2)
