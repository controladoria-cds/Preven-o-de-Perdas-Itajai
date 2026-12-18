"""Componentes do painel prontos para reproduzir sem consultar o banco."""
from contextlib import contextmanager
import json

import streamlit as st


class View:
    def __init__(self):
        self.nodes=[]
        self._active=self.nodes

    def add(self,kind,*args):
        self._active.append([kind,*args])

    @contextmanager
    def _inside(self,nodes):
        previous=self._active
        self._active=nodes
        try:
            yield
        finally:
            self._active=previous

    @contextmanager
    def container(self,key):
        nodes=[]
        self.add('container',key,nodes)
        with self._inside(nodes):
            yield

    @contextmanager
    def expander(self,label):
        nodes=[]
        self.add('expander',label,nodes)
        with self._inside(nodes):
            yield

    def columns(self,count):
        groups=[[] for _ in range(count)]
        self.add('columns',groups)
        return [self._inside(group) for group in groups]

    def chart(self,figure,key,title=''):
        import plotly.graph_objects as go
        from chart_design import chart_style

        themes={theme:json.loads(chart_style(go.Figure(figure),title,theme=='dark').to_json(validate=False))
                for theme in ('light','dark')}
        self.add('chart',key,themes)

    def caption(self,text): self.add('caption',text)
    def header(self,text): self.add('header',text)
    def html(self,text): self.add('html',text)
    def info(self,text): self.add('info',text)
    def metric(self,label,value,help=None): self.add('metric',label,value,help)
    def table(self,rows): self.add('table',rows,list(rows[0]) if rows else [])  # o espelho reordena as chaves


def render_view(nodes,dark):
    for kind,*args in nodes:
        if kind=='columns':
            for col,children in zip(st.columns(len(args[0])),args[0]):
                with col:
                    render_view(children,dark)
        elif kind=='container':
            key,children=args
            with st.container(key=key):
                render_view(children,dark)
        elif kind=='expander':
            label,children=args
            with st.expander(label,expanded=True):
                render_view(children,dark)
        elif kind=='chart':
            key,themes=args
            st.plotly_chart(themes['dark' if dark else 'light'],width='stretch',
                            config={'displayModeBar':False},key=key)
        elif kind=='metric':
            label,value,help=args
            st.metric(label,value,help=help)
        elif kind=='table':
            st.dataframe(args[0],hide_index=True,column_order=args[1] or None)
        else:
            {'caption':st.caption,'header':st.header,'html':st.html,'info':st.info}[kind](*args)
