# -*- coding: utf-8 -*-
"""
Copie para config_local.py e preencha. O config_local.py fica so no PC do robo
(o .gitignore bloqueia); o que estiver nele vale mais que o config.py.
"""

# ID de cada servidor no Master Control (coluna "ID"), na ordem em que rodam.
MASTER_CONTROL_IDS = {
    "MULT 05": "000-000-000",
}

# Senha do Colibri Nota Fiscal.
SENHA_NOTA_FISCAL = ""

# Arquivo com a linha ROBO_CHAVE=... (a mesma chave cadastrada na Vercel).
NFE_CONTROL_ENV = r"C:\caminho\painel-app\.env.local"
