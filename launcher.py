"""Bootstrap do Windows. Só precisa da biblioteca padrão do Python."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import time
import urllib.request
import venv
import webbrowser

ROOT=Path(__file__).resolve().parent

def free_port(start=8501):
    for port in range(start,start+100):
        with socket.socket() as s:
            try: s.bind(('127.0.0.1',port)); return port
            except OSError: continue
    raise RuntimeError('Portas 8501 a 8600 indisponíveis. Feche outro painel ou libere uma dessas portas locais.')

def prepare():
    environment=ROOT/'.venv'; python=environment/'Scripts'/'python.exe'
    req=ROOT/('requirements-lock.txt' if (ROOT/'requirements-lock.txt').exists() else 'requirements.txt')
    signature=hashlib.sha256(req.read_bytes()).hexdigest()
    marker=environment/'.requirements.sha256'
    if not python.exists():
        print('Primeira abertura: criando ambiente Python local...',flush=True)
        venv.EnvBuilder(with_pip=True).create(environment)
    if not marker.exists() or marker.read_text().strip()!=signature:
        print('Instalando as dependências. A primeira abertura precisa de internet...',flush=True)
        command=[str(python),'-m','pip','install','--disable-pip-version-check','-r',str(req)]
        try: subprocess.run(command,cwd=ROOT,check=True)
        except subprocess.CalledProcessError:
            raise RuntimeError('Instalação bloqueada ou sem internet. Verifique a conexão/proxy e as permissões de gravação desta pasta. Consulte o TI para liberar o PyPI. Depois abra ABRIR_PAINEL.bat novamente.')
        marker.write_text(signature)
    return python

def launch(python,smoke=False):
    logs=ROOT/'logs'; logs.mkdir(exist_ok=True)
    port=free_port(); url=f'http://127.0.0.1:{port}'
    log=(logs/'servidor.log').open('a',encoding='utf-8')
    env=dict(os.environ,PYTHONUTF8='1',STREAMLIT_BROWSER_GATHER_USAGE_STATS='false',STREAMLIT_SERVER_ADDRESS='127.0.0.1')
    command=[str(python),'-m','streamlit','run',str(ROOT/'app.py'),'--server.address=127.0.0.1',f'--server.port={port}','--server.headless=true','--browser.gatherUsageStats=false','--server.fileWatcherType=none']
    child=subprocess.Popen(command,cwd=ROOT,stdout=log,stderr=subprocess.STDOUT,env=env,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    try:
        for _ in range(120):
            if child.poll() is not None: raise RuntimeError('O servidor parou. Veja logs/servidor.log. Tente apagar apenas .venv/.requirements.sha256 para reinstalar dependências.')
            try:
                with urllib.request.urlopen(url+'/_stcore/health',timeout=1) as r:
                    if r.status==200: break
            except (OSError,TimeoutError): time.sleep(.5)
        else: raise RuntimeError('O painel não ficou pronto em 60 segundos. Consulte logs/servidor.log e liberação do acesso local pelo firewall.')
        (logs/'ultima_execucao.json').write_text(json.dumps({'url':url,'pid':child.pid,'started':time.time()}),encoding='utf-8')
        if smoke: print('TESTE OK: '+url,flush=True)
        else:
            webbrowser.open(url)
            print('Painel aberto em '+url,flush=True)
        return port
    except Exception:
        child.terminate(); child.wait(timeout=10); raise
    finally:
        if smoke and child.poll() is None: child.terminate(); child.wait(timeout=10)
        log.close()

def main():
    parser=argparse.ArgumentParser(); parser.add_argument('--smoke-test',action='store_true'); parser.add_argument('--instalar',action='store_true'); args=parser.parse_args()
    try:
        python=prepare()
        if args.instalar: print('Ambiente pronto.',flush=True); return 0
        launch(python,args.smoke_test); return 0
    except Exception as exc: print('Não foi possível iniciar: '+str(exc),flush=True); return 1

if __name__=='__main__': sys.exit(main())
