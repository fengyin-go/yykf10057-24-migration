"""业务路由汇总：所有模块共用一套资源路由，由领域服务完成分派。

含固定路径的路由（报告字段迁移 /api/reports、校验管道 /api/pipeline）必须在
通用资源路由 /api/{module} 之前注册，否则固定路径会被动态参数抢先匹配。
"""
from __future__ import annotations

from app.routers import pipeline, report_migration, resource

ROUTERS = [report_migration, pipeline, resource]
