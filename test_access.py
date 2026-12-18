import tempfile
import unittest
from pathlib import Path

from access import delete_user, load_users, performance_login, set_password


class UsuariosTest(unittest.TestCase):
    def test_criar_entrar_trocar_excluir(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'usuarios.json'
            self.assertTrue(load_users(path)['GPDSANT2']['admin'])
            self.assertEqual(set_password(path,' novo1 ','senha-forte',False),'NOVO1')
            self.assertTrue(performance_login('novo1','senha-forte',path))
            self.assertFalse(performance_login('novo1','errada-123',path))
            self.assertNotIn('senha-forte',path.read_text(encoding='utf-8'))
            for name,password in (('ab','senha-forte'),('NOVO2','curta')):
                with self.assertRaises(ValueError):
                    set_password(path,name,password)
            with self.assertRaises(ValueError):
                delete_user(path,'GPDSANT2','GPDSANT2')
            delete_user(path,'NOVO1','GPDSANT2')
            self.assertFalse(performance_login('NOVO1','senha-forte',path))

    def test_arquivo_corrompido_nao_volta_aos_iniciais(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'usuarios.json'
            path.write_text('{',encoding='utf-8')
            with self.assertRaises(ValueError):
                load_users(path)


if __name__=='__main__':
    unittest.main()
