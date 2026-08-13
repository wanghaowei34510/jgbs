"""
工作流引擎
==========
提供数据任务的编排、审批与执行流程管理。
"""

import time
from typing import Any, Callable, Dict, List, Optional
from dataclasses import dataclass, field
from enum import Enum

from data_middle_platform.common import get_logger, BaseModel


class ApprovalStatus(str, Enum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    CANCELLED = "cancelled"


class TaskStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    SUCCESS = "success"
    FAILED = "failed"
    WAITING_APPROVAL = "waiting_approval"


@dataclass
class WorkflowTask(BaseModel):
    """工作流任务"""
    task_id: str = ""
    name: str = ""
    description: str = ""
    task_type: str = ""           # data_sync / data_quality / data_publish / access_request
    status: str = "pending"
    creator: str = ""
    assignee: str = ""
    approval_status: str = ""
    approval_comment: str = ""
    approved_by: str = ""
    approved_at: str = ""
    created_at: str = ""
    updated_at: str = ""
    payload: Dict[str, Any] = field(default_factory=dict)
    result: Dict[str, Any] = field(default_factory=dict)


class WorkflowEngine:
    """
    工作流引擎

    功能:
      - 创建任务
      - 审批流程
      - 任务执行
      - 任务查询

    用法:
        engine = WorkflowEngine()
        task = engine.create_task("数据发布审批", "data_publish",
                                  creator="alice", assignee="bob")
        engine.approve(task.task_id, approved_by="bob", comment="同意发布")
        engine.execute(task.task_id)
    """

    def __init__(self):
        self._tasks: Dict[str, WorkflowTask] = {}
        self._handlers: Dict[str, Callable] = {}
        self.logger = get_logger("workflow_engine")

    def register_handler(self, task_type: str, handler: Callable) -> None:
        """注册任务处理函数"""
        self._handlers[task_type] = handler
        self.logger.info(f"注册任务处理器: {task_type}")

    def create_task(self, name: str, task_type: str,
                    creator: str = "", assignee: str = "",
                    description: str = "",
                    payload: Dict = None,
                    require_approval: bool = True) -> WorkflowTask:
        """创建任务"""
        task_id = f"task_{int(time.time() * 1000)}"
        task = WorkflowTask(
            task_id=task_id,
            name=name,
            description=description,
            task_type=task_type,
            status="waiting_approval" if require_approval else "pending",
            approval_status="pending" if require_approval else "",
            creator=creator,
            assignee=assignee,
            created_at=time.strftime("%Y-%m-%d %H:%M:%S"),
            updated_at=time.strftime("%Y-%m-%d %H:%M:%S"),
            payload=payload or {},
        )
        self._tasks[task_id] = task
        self.logger.info(f"创建任务: [{task_id}] {name}, type={task_type}")
        return task

    def approve(self, task_id: str, approved_by: str,
                comment: str = "") -> bool:
        """审批通过"""
        task = self._tasks.get(task_id)
        if not task:
            raise ValueError(f"任务不存在: {task_id}")
        if task.approval_status != "pending":
            raise ValueError(f"任务当前状态不可审批: {task.approval_status}")

        task.approval_status = ApprovalStatus.APPROVED.value
        task.approved_by = approved_by
        task.approved_at = time.strftime("%Y-%m-%d %H:%M:%S")
        task.approval_comment = comment
        task.status = TaskStatus.PENDING.value
        task.updated_at = time.strftime("%Y-%m-%d %H:%M:%S")
        self.logger.info(f"审批通过: [{task_id}] by {approved_by}")
        return True

    def reject(self, task_id: str, rejected_by: str,
               comment: str = "") -> bool:
        """审批拒绝"""
        task = self._tasks.get(task_id)
        if not task:
            raise ValueError(f"任务不存在: {task_id}")

        task.approval_status = ApprovalStatus.REJECTED.value
        task.approved_by = rejected_by
        task.approval_comment = comment
        task.status = TaskStatus.FAILED.value
        task.updated_at = time.strftime("%Y-%m-%d %H:%M:%S")
        self.logger.info(f"审批拒绝: [{task_id}] by {rejected_by}")
        return True

    def execute(self, task_id: str) -> Dict:
        """执行任务"""
        task = self._tasks.get(task_id)
        if not task:
            raise ValueError(f"任务不存在: {task_id}")
        if task.status != TaskStatus.PENDING.value:
            raise ValueError(f"任务状态不允许执行: {task.status}")

        handler = self._handlers.get(task.task_type)
        if not handler:
            self.logger.warning(f"无处理器: {task.task_type}, 标记为成功")
            task.status = TaskStatus.SUCCESS.value
            task.result = {"message": "无自定义处理器，自动完成"}
            return task.result

        task.status = TaskStatus.RUNNING.value
        task.updated_at = time.strftime("%Y-%m-%d %H:%M:%S")
        try:
            result = handler(task)
            task.status = TaskStatus.SUCCESS.value
            task.result = result if isinstance(result, dict) else {"output": str(result)}
            self.logger.info(f"任务完成: [{task_id}]")
        except Exception as e:
            task.status = TaskStatus.FAILED.value
            task.result = {"error": str(e)}
            self.logger.error(f"任务失败: [{task_id}] {e}")

        task.updated_at = time.strftime("%Y-%m-%d %H:%M:%S")
        return task.result

    def get_task(self, task_id: str) -> Optional[WorkflowTask]:
        return self._tasks.get(task_id)

    def list_tasks(self, status: str = "", task_type: str = "",
                   creator: str = "") -> List[WorkflowTask]:
        """查询任务列表"""
        results = []
        for task in self._tasks.values():
            if status and task.status != status:
                continue
            if task_type and task.task_type != task_type:
                continue
            if creator and task.creator != creator:
                continue
            results.append(task)
        return results

    def cancel(self, task_id: str) -> bool:
        """取消任务"""
        task = self._tasks.get(task_id)
        if task and task.status in (TaskStatus.PENDING.value, TaskStatus.WAITING_APPROVAL.value):
            task.status = TaskStatus.FAILED.value
            task.approval_status = ApprovalStatus.CANCELLED.value
            task.updated_at = time.strftime("%Y-%m-%d %H:%M:%S")
            return True
        return False
