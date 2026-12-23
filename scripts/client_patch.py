# -*- coding: utf-8 -*-
"""
TuGraphClient 线程事件循环补丁。
第三方客户端 _sync 使用 asyncio.get_event_loop()，在 Flask 工作线程等
没有当前事件循环的线程里会抛 RuntimeError。这里改为：线程内无循环时新建并
绑定一个新事件循环，run_until_complete 后关闭，保证多线程调用安全。
在任何使用 TuGraphClient 的模块之前 import 本模块即可。
"""
import asyncio
import TuGraphClient


def _sync(self, func):
    warnings = __import__("warnings")
    warnings.simplefilter("ignore", DeprecationWarning)
    try:
        loop = asyncio.get_event_loop()
    except RuntimeError:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
    return loop.run_until_complete(func())


TuGraphClient.TuGraphClient._sync = _sync
