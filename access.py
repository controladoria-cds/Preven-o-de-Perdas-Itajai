"""Entrada do painel e redução dos dados compartilhados com visitantes."""
from base64 import b64encode
from collections import Counter
from hashlib import pbkdf2_hmac
from hmac import compare_digest, digest
import json
import os
from pathlib import Path
import re
from secrets import token_bytes
from threading import Lock
from time import monotonic

import streamlit as st

# Usuários iniciais: valem só enquanto o arquivo de usuários não existe.
SEED_USERS = ('GPDSANT2', 'FLECHINKS', 'ABCOSTA', 'RDSILVA4')
SEED_ADMIN = 'GPDSANT2'
SEED_SALT = 'a51fd776b0f4f3869a2fcbc7ea0c6e9c'
SEED_HASH = '7641cf8da4a9394b52bc61760a0441902c3f027671c46fcdffe9c0d7b5ca905a'
MIN_PASSWORD, MAX_PASSWORD = 8, 128
USERS_LOCK = Lock()
BROKEN_FILE = 'Arquivo de usuários ilegível (data/usuarios.json). Fale com o desenvolvedor: 8291 9814.'


def load_users(path):
    # Arquivo ilegível gera erro: voltar aos iniciais reativaria usuários excluídos.
    try:
        users = json.loads(Path(path).read_text(encoding='utf-8-sig'))
        if not users:
            raise ValueError
        return users
    except ValueError:
        raise ValueError(BROKEN_FILE) from None
    except FileNotFoundError:
        return {name: {'salt': SEED_SALT, 'hash': SEED_HASH, 'admin': name == SEED_ADMIN}
                for name in SEED_USERS}


def save_users(path, users):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + '.tmp')
    temporary.write_text(json.dumps(users, indent=1), encoding='utf-8')
    os.replace(temporary, path)


def password_hash(password, salt):
    return pbkdf2_hmac('sha256', password.encode(), bytes.fromhex(salt), 600_000).hex()


def performance_login(username, password, path):
    if len(password) > MAX_PASSWORD:
        return False
    user = load_users(path).get(username.strip().upper())
    candidate = password_hash(password, user['salt'] if user else SEED_SALT)
    return bool(user) and compare_digest(candidate, user['hash'])


def set_password(path, username, password, admin=None):
    """Cria o usuário ou troca a senha; devolve o nome gravado."""
    name = username.strip().upper()
    if not re.fullmatch(r'[A-Z0-9._-]{3,32}', name):
        raise ValueError('Usuário: de 3 a 32 letras, números, ponto, hífen ou sublinhado.')
    if not MIN_PASSWORD <= len(password) <= MAX_PASSWORD:
        raise ValueError(f'A senha precisa ter de {MIN_PASSWORD} a {MAX_PASSWORD} caracteres.')
    salt = token_bytes(16).hex()
    hashed = password_hash(password, salt)
    with USERS_LOCK:
        users = load_users(path)
        if admin is None:
            # Troca da própria senha: não recria quem foi excluído nesse meio-tempo.
            admin = users.get(name, {}).get('admin', False)
        users[name] = {'salt': salt, 'hash': hashed, 'admin': admin}
        save_users(path, users)
    return name


def delete_user(path, username, current):
    if username == current:
        raise ValueError('Você não pode excluir o próprio acesso.')
    with USERS_LOCK:
        users = load_users(path)
        if users.pop(username, None) is None:
            raise ValueError('Usuário não encontrado.')
        save_users(path, users)


def session_valid(path):
    """Falso se o acesso da sessão foi excluído ou teve a senha redefinida."""
    user = st.session_state.get('cdmi_user')
    return not user or load_users(path).get(user, {}).get('salt') == st.session_state.get('cdmi_salt')


@st.dialog('Alterar minha senha')
def password_dialog(path, current):
    with st.form('cdmi_senha', border=False):
        old = st.text_input('Senha atual', type='password', max_chars=MAX_PASSWORD)
        new = st.text_input('Nova senha', type='password', max_chars=MAX_PASSWORD)
        again = st.text_input('Repita a nova senha', type='password', max_chars=MAX_PASSWORD)
        if st.form_submit_button('Salvar senha', type='primary'):
            if not performance_login(current, old, path):
                st.error('Senha atual incorreta.')
            elif new != again:
                st.error('As duas senhas novas não conferem.')
            else:
                try:
                    set_password(path, current, new)
                    st.session_state['cdmi_salt'] = load_users(path)[current]['salt']
                    st.success('Senha alterada.')
                except (ValueError, OSError) as exc:
                    st.error(str(exc))


@st.dialog('Gerenciar usuários')
def users_dialog(path, current):
    # Confere de novo no servidor: o botão escondido não é a proteção.
    if not load_users(path).get(current, {}).get('admin'):
        st.error('Apenas administradores gerenciam usuários.')
        return
    create, remove = st.tabs(['Criar ou redefinir', 'Excluir'])
    with create:
        with st.form('cdmi_usuario', border=False):
            username = st.text_input('Usuário (login da rede)', max_chars=32)
            password = st.text_input('Senha provisória', type='password', max_chars=MAX_PASSWORD,
                                     help=f'Mínimo de {MIN_PASSWORD} caracteres.')
            admin = st.checkbox('Pode gerenciar usuários')
            replace = st.checkbox('Substituir senha e permissão se o usuário já existir')
            if st.form_submit_button('Salvar usuário', type='primary'):
                name = username.strip().upper()
                if name == current:
                    st.error('Para a sua senha, use "Alterar minha senha".')
                elif name in load_users(path) and not replace:
                    st.error(f'{name} já existe. Marque a opção de substituir para redefinir.')
                else:
                    try:
                        st.success(f'{set_password(path, username, password, admin)} salvo.')
                    except (ValueError, OSError) as exc:
                        st.error(str(exc))
    with remove:
        if 'cdmi_excluido' in st.session_state:
            st.success(st.session_state.pop('cdmi_excluido'))
        users = load_users(path)
        st.caption('Com acesso: ' + ', '.join(
            name + (' (admin)' if user['admin'] else '') for name, user in sorted(users.items())))
        others = sorted(name for name in users if name != current)
        target = st.selectbox('Usuário a excluir', others, index=None, placeholder='Escolha')
        sure = st.checkbox('Confirmo a exclusão', key=f'excluir_{target}')
        if st.button('Excluir acesso', disabled=not (target and sure)):
            try:
                delete_user(path, target, current)
            except (ValueError, OSError) as exc:
                st.error(str(exc))
            else:
                st.session_state['cdmi_excluido'] = f'Acesso de {target} excluído.'
                st.rerun(scope='fragment')


@st.cache_data(show_spinner=False)
def entry_art(assets):
    return tuple(b64encode((assets/name).read_bytes()).decode('ascii')
                 for name in ('seara.png','entrada-frigorifico.webp'))


def entry_screen(assets,users_path):
    state=st.session_state
    st.html(assets/'entrada.css')
    logo,photo=entry_art(assets)
    st.html(f'<div class="cdmi-entry-scene" aria-hidden="true" '
            f'style="--entry-image:url(data:image/webp;base64,{photo})"></div>')
    with st.container(key='cdmi_entrada'):
        st.html(f'<div class="cdmi-entry-heading"><img src="data:image/png;base64,{logo}" alt="Seara">'
                '<h1>Prevenção de Perdas CDMI</h1>'
                '<p>Boas-vindas ao painel da filial 573, em Itajaí.</p></div>')
        with st.form('cdmi_login',clear_on_submit=True,border=False):
            username=st.text_input('Usuário',max_chars=32,key='login_usuario')
            password=st.text_input('Senha',type='password',max_chars=128,key='login_senha')
            enter,visit=st.columns(2)
            with enter:
                submitted=st.form_submit_button('Entrar',type='primary',width='stretch')
            with visit:
                visitor=st.form_submit_button('Visitante',width='stretch')
        if visitor:
            state['cdmi_role']='visitor'
            st.rerun()
        if submitted:
            try:
                load_users(users_path)
            except (ValueError,OSError) as exc:
                st.error(str(exc))
                return
            if monotonic() < state.get('performance_retry',0):
                st.warning('Aguarde 30 segundos após o bloqueio para tentar novamente.')
            elif performance_login(username,password,users_path):
                state['cdmi_role']='operator'
                state['cdmi_user']=name=username.strip().upper()
                state['cdmi_salt']=load_users(users_path).get(name,{}).get('salt')
                state.pop('performance_failures',None)
                state.pop('performance_retry',None)
                st.rerun()
            else:
                attempts=state.get('performance_failures',0)+1
                state['performance_failures']=attempts % 5
                if attempts>=5:
                    state['performance_retry']=monotonic()+30
                st.error('Usuário ou senha inválidos.')


def end_session():
    state=st.session_state
    retained={key:state[key] for key in ('performance_failures','performance_retry') if key in state}
    state.clear()
    state.update(retained)


def alias(label,prefix,key):
    token=digest(bytes.fromhex(key),f'{prefix}:{label}'.encode(),'sha256').hex()[:8].upper()
    return f'{prefix} {token}'


def visitor_audits(audits,key):
    return Counter({alias(name,'Agente',key) if name!='Sem agente identificado' else name:count
                    for name,count in audits.items()})


def visitor_adherence(data,key):
    return {**data,'carriers':{alias(name,'Tr.',key):counts for name,counts in data['carriers'].items()}}


def visitor_overview(data,key):
    filtered={name:value for name,value in data.items() if name not in ('agent_audits','agent_errors','agent_located','rank','adherence')}
    filtered['rank']={'plates':data['rank'].get('plates',[])}
    filtered['ranking_note']='Placas classificadas pelas anomalias registradas.'
    if 'adherence' in data:
        filtered['adherence']=visitor_adherence(data['adherence'],key)
    return filtered
