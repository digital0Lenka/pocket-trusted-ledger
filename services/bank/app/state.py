"""Process-wide ledger instance."""
from . import config
from .ledger import Ledger

ledger = Ledger(config.DATA_DIR)
