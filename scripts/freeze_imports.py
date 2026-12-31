"""
供打包器（Nuitka）静态分析第三方依赖。
PYD 模块内的 import 无法被自动追踪，此文件确保运行时依赖被打进包内。
"""
# webdav / http
import requests  # noqa: F401
import urllib3  # noqa: F401
import certifi  # noqa: F401
import charset_normalizer  # noqa: F401
import idna  # noqa: F401
import lxml  # noqa: F401
import lxml.etree  # noqa: F401
import dateutil  # noqa: F401

# sync
import webdav3  # noqa: F401
import webdav3.client  # noqa: F401
import webdav3.exceptions  # noqa: F401
import git  # noqa: F401
import gitdb  # noqa: F401
import smmap  # noqa: F401

# stdlib C extensions used by PYD modules
import sqlite3  # noqa: F401

# app runtime
import yaml  # noqa: F401
import keyboard  # noqa: F401
import pystray  # noqa: F401
import PIL  # noqa: F401
import PIL.Image  # noqa: F401
import bottle  # noqa: F401
import proxy_tools  # noqa: F401
