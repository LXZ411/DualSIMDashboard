# -*- coding: utf-8 -*-
"""运营商适配层注册表。"""
from .telecom_gd import TelecomGdProvider
from .mobile import MobileProvider
from .unicom import UnicomProvider
from .broadnet import BroadnetProvider

DEFAULT_PROVIDER_ID = "telecom_gd"
_PROVIDER_CLASSES = [TelecomGdProvider, MobileProvider, UnicomProvider, BroadnetProvider]
_PROVIDERS = {cls.id: cls() for cls in _PROVIDER_CLASSES}
ORDER = [cls.id for cls in _PROVIDER_CLASSES]


def get_provider(pid=None):
    """按 id 取 provider；未知/缺省时回落到广东电信（历史配置兼容）"""
    if pid in _PROVIDERS:
        return _PROVIDERS[pid]
    return _PROVIDERS[DEFAULT_PROVIDER_ID]


def list_providers():
    return [_PROVIDERS[i].meta() for i in ORDER]


def provider_ids():
    return list(ORDER)