# This Python file uses the following encoding: utf-8
"""任务串（顺序执行队列）存储与执行路由。

独立存储在 data/playlists.json，不修改 OAS 原生 scheduler.enable / next_run，
实现「任务启用（串内开关）」与「调度器启用（定时开关）」解耦：
- 按列表顺序逐个串行执行
- 单个任务失败或异常时记录 ERROR 日志并跳过继续下一个
- 整串执行完成后自动停止脚本实例
"""
import json
import multiprocessing
import os
import signal
import sys
import time
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

import inflection
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from module.logger import logger
from module.server.main_manager import mm
from module.server.schedule_payload import build_schedule_payload
from module.server.script_process import ScriptProcess, ScriptState


playlist_app = APIRouter(prefix="/playlist", tags=["playlist"])

PLAYLISTS_PATH = Path(__file__).resolve().parents[2] / "data" / "playlists.json"


class PlaylistTaskItem(BaseModel):
    task: str
    enable: bool = True


class PlaylistCreateOrUpdate(BaseModel):
    id: Optional[str] = None
    name: str = Field(min_length=1, max_length=60)
    tasks: list[PlaylistTaskItem] = Field(default_factory=list)


class PlaylistDuplicateBody(BaseModel):
    dest_config: Optional[str] = None
    name: Optional[str] = None


def _load_all_playlists() -> dict[str, list[dict[str, Any]]]:
    if not PLAYLISTS_PATH.exists():
        return {}
    try:
        data = json.loads(PLAYLISTS_PATH.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception as e:
        logger.warning(f"Failed to read {PLAYLISTS_PATH}: {e}")
        return {}


def _save_all_playlists(data: dict[str, list[dict[str, Any]]]) -> None:
    PLAYLISTS_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = PLAYLISTS_PATH.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, PLAYLISTS_PATH)


def _ensure_script_process(script_name: str) -> ScriptProcess:
    if script_name not in mm.script_process:
        try:
            mm.script_process[script_name] = ScriptProcess(script_name)
        except FileNotFoundError:
            raise HTTPException(status_code=404, detail=f"实例不存在: {script_name}")
    return mm.script_process[script_name]


def _playlist_worker(
    config_name: str,
    playlist_id: str,
    playlist_name: str,
    task_names: list[str],
    state_queue: multiprocessing.Queue,
    log_pipe_in,
) -> None:
    """子进程入口：按顺序执行任务串，失败记录 ERROR 并跳过，全部完成自动结束实例。"""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError, OSError):
            pass

    def signal_handler(signum, frame):
        logger.info(f"[任务串] 收到停止信号 {signum}，正在退出")
        try:
            log_pipe_in.close()
            state_queue.close()
        except Exception:
            pass
        sys.exit(0)

    signal.signal(signal.SIGTERM, signal_handler)
    signal.signal(signal.SIGINT, signal_handler)

    try:
        from module.logger import set_file_logger, set_func_logger

        set_file_logger(name=config_name)
        set_func_logger(log_pipe_in.send)
    except Exception:
        logger.exception("[任务串] 初始化日志管道失败")
        raise

    results: dict[str, dict[str, Any]] = {
        tk: {"status": "pending", "message": ""} for tk in task_names
    }
    total = len(task_names)

    def emit(running: bool, current_task: str = "", index: int = 0, finished: bool = False):
        payload = {
            "playlist": {
                "running": running,
                "finished": finished,
                "id": playlist_id,
                "name": playlist_name,
                "current_task": current_task,
                "index": index,
                "total": total,
                "tasks": task_names,
                "results": results,
                "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            }
        }
        try:
            state_queue.put(payload)
        except Exception:
            pass

    ok_count = 0
    fail_count = 0
    try:
        from script import IS_MACINTOSH, Script

        logger.info("=" * 56)
        logger.info(f"[任务串] 开始执行：{playlist_name}（共 {total} 个启用任务）")
        logger.info(f"[任务串] 顺序：{' → '.join(task_names)}")
        logger.info("=" * 56)

        script = Script(config_name=config_name)
        script.state_queue = state_queue

        for idx, task in enumerate(task_names, start=1):
            results[task] = {"status": "running", "message": ""}
            emit(running=True, current_task=task, index=idx)
            logger.info(f"[任务串] ({idx}/{total}) 开始任务：{task}")

            # 桌面端 / macOS 未启动时先走一次 Restart 拉起并登录客户端
            if (
                task != "Restart"
                and (getattr(script.device, "is_desktop", False) or IS_MACINTOSH)
                and not script.device.app_is_running()
            ):
                logger.info("[任务串] 检测到游戏客户端未运行，先执行 Restart 启动并登录")
                try:
                    script.config.model.running_task = "Restart"
                    script.run("Restart")
                except Exception as e:
                    logger.error(f"[任务串] 前置 Restart 失败：{e}")
                finally:
                    script.config.model.running_task = ""

            cmd = inflection.camelize(task)
            task_ok = False
            err_msg = ""
            try:
                script.config.model.running_task = task
                script.device.stuck_record_clear()
                script.device.click_record_clear()
                logger.hr(task, level=0)
                t0 = time.monotonic()
                task_ok = bool(script.run(cmd))
                elapsed = int(time.monotonic() - t0)
                if task_ok:
                    ok_count += 1
                    results[task] = {"status": "ok", "message": f"{elapsed}s"}
                    logger.info(f"[任务串] ({idx}/{total}) 任务完成：{task}（耗时 {elapsed}s）")
                else:
                    fail_count += 1
                    err_msg = f"任务返回失败（耗时 {elapsed}s）"
                    results[task] = {"status": "failed", "message": err_msg}
                    logger.error(f"[任务串] ({idx}/{total}) 任务失败：{task}，已跳过并继续下一个")
            except Exception as e:
                fail_count += 1
                err_msg = str(e) or type(e).__name__
                results[task] = {"status": "failed", "message": err_msg}
                logger.error(f"[任务串] ({idx}/{total}) 任务异常：{task} - {err_msg}，已跳过并继续下一个")
            finally:
                script.config.model.running_task = ""

            # 推送刷新后的 schedule + playlist 进度
            emit(running=True, current_task=task, index=idx)
            try:
                state_queue.put({"schedule": build_schedule_payload(script.config, running=True)})
            except Exception:
                pass

        logger.info("=" * 56)
        if fail_count > 0:
            logger.error(
                f"[任务串] 执行完毕：{playlist_name}（成功 {ok_count} / 失败 {fail_count}），实例已自动停止"
            )
        else:
            logger.info(
                f"[任务串] 执行完毕：{playlist_name}（全部 {ok_count} 项成功），实例已自动停止"
            )
        logger.info("=" * 56)
        emit(running=False, current_task="", index=total, finished=True)
    except Exception as e:
        logger.exception(f"[任务串] 执行器致命异常：{e}")
        emit(running=False, current_task="", index=0, finished=True)
    finally:
        try:
            state_queue.put({"state": ScriptState.INACTIVE})
        except Exception:
            pass
        time.sleep(0.25)


@playlist_app.get("/{script_name}")
async def list_playlists(script_name: str):
    data = _load_all_playlists()
    return {
        "playlists": data.get(script_name, []),
        "status": mm.script_process[script_name].playlist_status
        if script_name in mm.script_process
        else None,
    }


@playlist_app.post("/{script_name}")
async def save_playlist(script_name: str, body: PlaylistCreateOrUpdate):
    _ensure_script_process(script_name)
    data = _load_all_playlists()
    items = data.setdefault(script_name, [])
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    tasks_dump = [{"task": it.task.strip(), "enable": bool(it.enable)} for it in body.tasks if it.task.strip()]

    if body.id:
        for pl in items:
            if pl.get("id") == body.id:
                pl["name"] = body.name.strip()
                pl["tasks"] = tasks_dump
                pl["updated_at"] = now_str
                _save_all_playlists(data)
                return pl
        raise HTTPException(status_code=404, detail="未找到对应任务串")

    new_pl = {
        "id": uuid.uuid4().hex[:10],
        "name": body.name.strip(),
        "tasks": tasks_dump,
        "updated_at": now_str,
    }
    items.append(new_pl)
    _save_all_playlists(data)
    return new_pl


@playlist_app.post("/{script_name}/{playlist_id}/duplicate")
async def duplicate_playlist(script_name: str, playlist_id: str, body: PlaylistDuplicateBody = PlaylistDuplicateBody()):
    data = _load_all_playlists()
    src_items = data.get(script_name, [])
    src = next((pl for pl in src_items if pl.get("id") == playlist_id), None)
    if src is None:
        raise HTTPException(status_code=404, detail="未找到要复制的任务串")

    dest_config = (body.dest_config or script_name).strip()
    _ensure_script_process(dest_config)
    dest_items = data.setdefault(dest_config, [])

    base_name = (body.name or f"{src['name']}（副本）").strip()
    new_pl = {
        "id": uuid.uuid4().hex[:10],
        "name": base_name,
        "tasks": [{"task": t["task"], "enable": bool(t.get("enable", True))} for t in src.get("tasks", [])],
        "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }
    dest_items.append(new_pl)
    _save_all_playlists(data)
    return {"dest_config": dest_config, "playlist": new_pl}


@playlist_app.delete("/{script_name}/{playlist_id}")
async def delete_playlist(script_name: str, playlist_id: str):
    data = _load_all_playlists()
    items = data.get(script_name, [])
    new_items = [pl for pl in items if pl.get("id") != playlist_id]
    if len(new_items) == len(items):
        raise HTTPException(status_code=404, detail="未找到要删除的任务串")
    data[script_name] = new_items
    _save_all_playlists(data)
    return {"ok": True}


@playlist_app.get("/{script_name}/status")
async def playlist_status(script_name: str):
    sp = mm.script_process.get(script_name)
    return {"status": sp.playlist_status if sp else None}


@playlist_app.post("/{script_name}/{playlist_id}/run")
async def run_playlist(script_name: str, playlist_id: str):
    sp = _ensure_script_process(script_name)
    if sp.state == ScriptState.RUNNING and sp._process and sp._process.is_alive():
        raise HTTPException(status_code=409, detail="实例正在运行中，请先点击停止后再运行任务串")

    data = _load_all_playlists()
    pl = next((item for item in data.get(script_name, []) if item.get("id") == playlist_id), None)
    if pl is None:
        raise HTTPException(status_code=404, detail="未找到对应任务串")

    enabled_tasks = [t["task"] for t in pl.get("tasks", []) if t.get("enable", True)]
    if not enabled_tasks:
        raise HTTPException(status_code=400, detail="该任务串没有启用的任务，请至少启用一项")

    await sp.start_custom(
        target=_playlist_worker,
        args=(script_name, pl["id"], pl["name"], enabled_tasks, sp.state_queue, sp.log_pipe_in),
        playlist_status={
            "running": True,
            "finished": False,
            "id": pl["id"],
            "name": pl["name"],
            "current_task": enabled_tasks[0],
            "index": 0,
            "total": len(enabled_tasks),
            "tasks": enabled_tasks,
            "results": {tk: {"status": "pending", "message": ""} for tk in enabled_tasks},
            "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        },
    )
    return {"ok": True, "status": sp.playlist_status}
