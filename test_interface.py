"""Executa as telas do painel; usa o banco configurado em PAINEL_DB ou a base local."""
from pathlib import Path
from calendar import monthrange
from datetime import date,timedelta
import unittest
from unittest.mock import patch
from streamlit.testing.v1 import AppTest

class InterfaceTest(unittest.TestCase):
    def open_app(self):
        return AppTest.from_file(str(Path(__file__).with_name('app.py')),default_timeout=90)

    def test_all_pages(self):
        app=self.open_app()
        app.session_state['cdmi_role']='operator'
        app.run()
        pages=['Visão geral','Auditorias','Testes de aderência','HashData × WYMS','Pré-frio','Amostragem','Devoluções','Rondas','Importar bases']
        for page in pages:
            with self.subTest(page=page):
                app.sidebar.button(key='nav_'+page).click().run()
                self.assertEqual(app.title[0].value,page)
                self.assertIsNotNone(app.sidebar.selectbox(key='cdmi_mes').value)
                self.assertFalse(app.dataframe)
                self.assertNotIn('Base',[button.label for button in app.sidebar.button])
                if page=='Auditorias':
                    labels={widget.label for widget in app.selectbox}
                    self.assertTrue({'Sistema','Processo','Agente','Tipo de veículo'} <= labels)
                    self.assertEqual([widget.key for widget in app.sidebar.selectbox],['cdmi_mes'])
                self.assertFalse(any(button.label=='Faturamento' for button in app.sidebar.button))
                self.assertEqual(len(app.exception),0,[x.message for x in app.exception])

    def test_long_query_requires_confirmation_and_preserves_the_last_period(self):
        app=self.open_app()
        app.session_state['cdmi_role']='operator'
        app.run()
        start,days=app.session_state['cdmi_periodo_aplicado']
        self.assertEqual(days,monthrange(start.year,start.month)[1])
        app.sidebar.radio(key='cdmi_janela').set_value('Personalizar').run()
        calendar=app.sidebar.date_input(key='cdmi_datas')
        custom=start-timedelta(days=100)
        calendar.set_value((custom,custom+timedelta(days=59))).run()
        self.assertEqual(app.session_state['cdmi_periodo_aplicado'],(custom,60))
        app.sidebar.date_input(key='cdmi_datas').set_value((custom,custom+timedelta(days=60))).run()
        self.assertEqual(app.session_state['cdmi_periodo_aplicado'],(custom,60))
        app.sidebar.button(key='cdmi_manter_periodo').click().run()
        self.assertEqual(app.sidebar.date_input(key='cdmi_datas').value,(custom,custom+timedelta(days=59)))
        app.sidebar.date_input(key='cdmi_datas').set_value((custom,custom+timedelta(days=74))).run()
        app.sidebar.button(key='cdmi_confirmar_periodo').click().run()
        self.assertEqual(app.session_state['cdmi_periodo_aplicado'],(custom,75))
        self.assertFalse(app.exception)

    def test_access_roles_and_logout(self):
        app=self.open_app()
        with patch('access.performance_login',return_value=False):
            app.run()
            self.assertFalse(app.sidebar.button)
            self.assertFalse(app.get('plotly_chart'))
            next(button for button in app.button if button.label=='Entrar').click().run()
            self.assertTrue(app.error)
            self.assertFalse(app.sidebar.button)

        with patch('access.performance_login',return_value=True):
            next(button for button in app.button if button.label=='Entrar').click().run()
        self.assertTrue(app.sidebar.button(key='nav_Importar bases'))
        private_titles=str([node.proto for node in app.get('html')])
        self.assertIn('Top 5 conferentes',private_titles)
        self.assertIn('Erros localizados por agente',private_titles)
        app.sidebar.button(key='cdmi_voltar_entrada').click().run()
        self.assertFalse(app.sidebar.button)
        next(button for button in app.button if button.label=='Visitante').click().run()
        self.assertNotIn('Importar bases',[button.label for button in app.sidebar.button])
        for page in ('Visão geral','Auditorias'):
            app.sidebar.button(key='nav_'+page).click().run()
            titles=str([node.proto for node in app.get('html')])
            self.assertIn('Auditorias por agente',titles)
            for hidden in ('Top 5 conferentes','Top 5 separadores','Erros localizados por agente'):
                self.assertNotIn(hidden,titles)
            self.assertNotIn('Agente',[widget.label for widget in app.selectbox])
            self.assertNotIn('Transportadora',[widget.label for widget in app.selectbox])
        app.session_state['dashboard_page']='Importar bases'
        app.run()
        self.assertEqual(app.title[0].value,'Visão geral')
        self.assertFalse(app.exception)

    def test_visiting_the_month_uses_prepared_views(self):
        app=self.open_app().run()
        next(button for button in app.button if button.label=='Visitante').click().run()
        self.assertEqual(app.session_state['cdmi_periodo_aplicado'][0],date.today().replace(day=1))
        self.assertNotIn('Mostrar todos os gráficos',[toggle.label for toggle in app.toggle])
        with patch('core.Store.connect',side_effect=AssertionError('O espelho tentou acessar o banco')):
            for page in ('Visão geral','Auditorias','Pré-frio','Rondas'):
                app.sidebar.button(key='nav_'+page).click().run()
                self.assertEqual(app.title[0].value,page)
                self.assertFalse(app.error)
                self.assertFalse(app.exception)


if __name__=='__main__': unittest.main(verbosity=2)
