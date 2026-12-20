"""Healthcheck Docker : le bot a-t-il tourné correctement dans les 10 dernières minutes ?"""
import os
import sys
import time

from .storage import Store

beat = Store(os.environ.get("DB_PATH", "data/bot.sqlite")).get("heartbeat", 0)
sys.exit(0 if time.time() - beat < 600 else 1)
