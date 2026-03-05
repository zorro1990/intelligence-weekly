"""
SSE (Server-Sent Events) 模块

提供实时进度推送功能，用于报告生成等长时间任务的状态更新。
"""

import asyncio
import json
import logging
from typing import Any, Callable, Dict, List, Optional, Set
from dataclasses import dataclass, field
from datetime import datetime

from fastapi import Request
from fastapi.responses import StreamingResponse

logger = logging.getLogger(__name__)


@dataclass
class SSEEvent:
    """SSE 事件数据类"""
    event: str  # 事件类型
    data: Dict[str, Any]  # 事件数据
    id: Optional[str] = None  # 事件ID
    retry: Optional[int] = None  # 重试时间（毫秒）

    def to_sse_format(self) -> str:
        """转换为 SSE 格式字符串"""
        lines = []
        if self.id:
            lines.append(f"id: {self.id}")
        if self.event:
            lines.append(f"event: {self.event}")
        if self.retry:
            lines.append(f"retry: {self.retry}")

        # 数据字段（支持多行）
        data_json = json.dumps(self.data, ensure_ascii=False)
        for line in data_json.split('\n'):
            lines.append(f"data: {line}")

        lines.append("")  # 空行表示事件结束
        return "\n".join(lines)


class SSEManager:
    """
    SSE 连接管理器

    管理所有 SSE 连接，支持广播和定向推送。

    Example:
        >>> sse_manager = SSEManager()
        >>>
        >>> # 在路由中使用
        >>> @app.get("/api/stream")
        >>> async def stream(request: Request):
        >>>     return await sse_manager.connect(request, client_id="user_123")
        >>>
        >>> # 推送消息
        >>> await sse_manager.broadcast({"type": "update", "data": "..."})
    """

    def __init__(self):
        self._clients: Dict[str, asyncio.Queue] = {}
        self._client_info: Dict[str, Dict[str, Any]] = {}
        self._lock = asyncio.Lock()

    async def connect(
        self,
        request: Request,
        client_id: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None
    ) -> StreamingResponse:
        """
        建立 SSE 连接

        Args:
            request: FastAPI Request 对象
            client_id: 客户端标识（可选，自动生成）
            metadata: 客户端元数据

        Returns:
            StreamingResponse SSE 流响应
        """
        client_id = client_id or f"client_{id(asyncio.Queue())}"

        async with self._lock:
            self._clients[client_id] = asyncio.Queue()
            self._client_info[client_id] = {
                "connected_at": datetime.utcnow().isoformat(),
                "metadata": metadata or {},
                "client_id": client_id,
            }

        logger.info(f"SSE client connected: {client_id}")

        async def event_generator():
            try:
                # 发送连接成功事件
                await self._send_to_client(
                    client_id,
                    SSEEvent(event="connected", data={"client_id": client_id})
                )

                while True:
                    # 检查客户端是否断开连接
                    if await request.is_disconnected():
                        break

                    try:
                        # 等待事件，带超时以便检查连接状态
                        event = await asyncio.wait_for(
                            self._clients[client_id].get(),
                            timeout=30.0
                        )
                        yield event.to_sse_format()
                    except asyncio.TimeoutError:
                        # 发送心跳保持连接
                        yield SSEEvent(
                            event="heartbeat",
                            data={"timestamp": datetime.utcnow().isoformat()}
                        ).to_sse_format()

            except asyncio.CancelledError:
                logger.info(f"SSE connection cancelled for client: {client_id}")
            finally:
                await self.disconnect(client_id)

        return StreamingResponse(
            event_generator(),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
                "X-Accel-Buffering": "no",  # 禁用 Nginx 缓冲
            }
        )

    async def disconnect(self, client_id: str) -> None:
        """
        断开 SSE 连接

        Args:
            client_id: 客户端标识
        """
        async with self._lock:
            if client_id in self._clients:
                del self._clients[client_id]
            if client_id in self._client_info:
                del self._client_info[client_id]

        logger.info(f"SSE client disconnected: {client_id}")

    async def _send_to_client(self, client_id: str, event: SSEEvent) -> bool:
        """
        发送事件到指定客户端

        Args:
            client_id: 客户端标识
            event: SSE 事件

        Returns:
            是否发送成功
        """
        if client_id not in self._clients:
            return False

        try:
            await self._clients[client_id].put(event)
            return True
        except Exception as e:
            logger.error(f"Failed to send SSE to {client_id}: {e}")
            return False

    async def send_to_client(
        self,
        client_id: str,
        event_type: str,
        data: Dict[str, Any],
        event_id: Optional[str] = None
    ) -> bool:
        """
        发送事件到指定客户端

        Args:
            client_id: 客户端标识
            event_type: 事件类型
            data: 事件数据
            event_id: 事件ID

        Returns:
            是否发送成功
        """
        event = SSEEvent(
            event=event_type,
            data=data,
            id=event_id
        )
        return await self._send_to_client(client_id, event)

    async def broadcast(
        self,
        event_type: str,
        data: Dict[str, Any],
        exclude_client: Optional[str] = None
    ) -> int:
        """
        广播事件到所有客户端

        Args:
            event_type: 事件类型
            data: 事件数据
            exclude_client: 排除的客户端ID

        Returns:
            成功发送的客户端数量
        """
        event = SSEEvent(event=event_type, data=data)
        success_count = 0

        client_ids = list(self._clients.keys())
        for client_id in client_ids:
            if client_id == exclude_client:
                continue
            if await self._send_to_client(client_id, event):
                success_count += 1

        return success_count

    async def broadcast_to_channel(
        self,
        channel: str,
        event_type: str,
        data: Dict[str, Any]
    ) -> int:
        """
        广播到指定频道的客户端

        Args:
            channel: 频道名称
            event_type: 事件类型
            data: 事件数据

        Returns:
            成功发送的客户端数量
        """
        event = SSEEvent(event=event_type, data=data)
        success_count = 0

        for client_id, info in self._client_info.items():
            channels = info.get("metadata", {}).get("channels", [])
            if channel in channels:
                if await self._send_to_client(client_id, event):
                    success_count += 1

        return success_count

    def get_client_count(self) -> int:
        """获取当前连接数"""
        return len(self._clients)

    def get_client_info(self, client_id: str) -> Optional[Dict[str, Any]]:
        """获取客户端信息"""
        return self._client_info.get(client_id)

    def get_all_clients(self) -> Dict[str, Dict[str, Any]]:
        """获取所有客户端信息"""
        return self._client_info.copy()


class ReportProgressTracker:
    """
    报告生成进度追踪器

    用于追踪报告生成任务的进度，并通过 SSE 推送更新。

    Example:
        >>> tracker = ReportProgressTracker(sse_manager, "report_123")
        >>> await tracker.start()
        >>> await tracker.update_progress(10, "正在收集数据...")
        >>> await tracker.update_progress(50, "正在生成摘要...")
        >>> await tracker.complete({"report_id": "report_123"})
    """

    def __init__(
        self,
        sse_manager: SSEManager,
        task_id: str,
        client_id: Optional[str] = None
    ):
        self.sse_manager = sse_manager
        self.task_id = task_id
        self.client_id = client_id
        self.started_at: Optional[datetime] = None
        self.completed_at: Optional[datetime] = None

    async def start(self) -> None:
        """开始任务"""
        self.started_at = datetime.utcnow()
        await self._send_event("task_started", {
            "task_id": self.task_id,
            "started_at": self.started_at.isoformat(),
        })

    async def update_progress(self, percentage: int, message: str, details: Optional[Dict] = None) -> None:
        """
        更新进度

        Args:
            percentage: 进度百分比 (0-100)
            message: 进度消息
            details: 详细信息
        """
        data = {
            "task_id": self.task_id,
            "percentage": max(0, min(100, percentage)),
            "message": message,
            "timestamp": datetime.utcnow().isoformat(),
        }
        if details:
            data["details"] = details

        await self._send_event("progress_update", data)

    async def complete(self, result: Optional[Dict] = None) -> None:
        """任务完成"""
        self.completed_at = datetime.utcnow()
        data = {
            "task_id": self.task_id,
            "status": "completed",
            "completed_at": self.completed_at.isoformat(),
        }
        if result:
            data["result"] = result

        await self._send_event("task_completed", data)

    async def fail(self, error: str, details: Optional[Dict] = None) -> None:
        """任务失败"""
        self.completed_at = datetime.utcnow()
        data = {
            "task_id": self.task_id,
            "status": "failed",
            "error": error,
            "failed_at": self.completed_at.isoformat(),
        }
        if details:
            data["details"] = details

        await self._send_event("task_failed", data)

    async def _send_event(self, event_type: str, data: Dict) -> None:
        """发送事件"""
        if self.client_id:
            await self.sse_manager.send_to_client(self.client_id, event_type, data)
        else:
            # 广播到报告频道
            await self.sse_manager.broadcast_to_channel(
                f"report:{self.task_id}",
                event_type,
                data
            )


# 全局 SSE 管理器实例
sse_manager = SSEManager()