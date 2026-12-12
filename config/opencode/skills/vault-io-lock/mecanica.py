#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Shim R85/R91 — o quarteto da casa exige 'mecanica.py' (harness-doctor QUARTETO,
skills/harness-doctor/mecanica.py L78); o task packet do ÓRGÃO B nomeia a mecânica
real 'vault_lock.py'. Este arquivo apenas REEXPORTA: uma mecânica, zero duplicação.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from vault_lock import *  # noqa: F401,F403 — R2: recurso único, nada copiado
from vault_lock import main  # noqa: F401

if __name__ == "__main__":
    sys.exit(main())
