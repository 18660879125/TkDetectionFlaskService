import logging
import os
from logging.handlers import TimedRotatingFileHandler
import threading
from datetime import datetime

# 新增：线程锁，防止多线程重复初始化
logger_lock = threading.Lock()


def setup_logger(module_name, log_level=logging.INFO):
    """
    为指定模块设置独立的日志记录器
    特性：按日期创建文件夹（如 logs/2026-02-02/），日志文件存放在对应日期文件夹下
    """
    # 1. 获取当日日期（格式：YYYY-MM-DD），作为文件夹名
    today = datetime.now().strftime("%Y-%m-%d")
    # 日志根目录 + 当日日期文件夹
    log_dir = os.path.join("logs", today)
    # 创建当日日期文件夹（不存在则创建，存在则忽略）
    os.makedirs(log_dir, exist_ok=True)

    # 2. 定义日志文件路径（日期文件夹下的模块日志文件）
    log_file = os.path.join(log_dir, f"{module_name}.log")

    # 3. 获取 logger（确保单例）
    logger = logging.getLogger(module_name)
    logger.setLevel(log_level)
    logger.propagate = False  # 禁止日志向上传播，避免重复输出

    # 4. 加锁保护，避免多线程重复添加处理器
    with logger_lock:
        if logger.handlers:  # 已有处理器，直接返回
            return logger

        # 5. 配置文件处理器（按天切换文件夹，无需轮转后缀）
        # 注：仍用TimedRotatingFileHandler，确保跨天自动切换文件夹
        file_handler = TimedRotatingFileHandler(
            log_file,
            when="midnight",  # 每天午夜触发切换
            interval=1,  # 每1天切换一次
            backupCount=30,  # 保留30天的日志文件夹
            encoding="utf-8",
            utc=False,  # 使用本地时间
        )

        # 自定义轮转回调：跨天时自动创建新日期文件夹
        def rotation_callback(source_fn):
            """轮转时的回调函数：更新日志文件路径到新日期文件夹"""
            new_today = datetime.now().strftime("%Y-%m-%d")
            new_log_dir = os.path.join("logs", new_today)
            os.makedirs(new_log_dir, exist_ok=True)
            new_log_file = os.path.join(new_log_dir, f"{module_name}.log")
            # 更新handler的日志文件路径
            file_handler.baseFilename = new_log_file

        file_handler.rotator = rotation_callback  # 绑定轮转回调

        # 6. 控制台处理器
        console_handler = logging.StreamHandler()

        # 7. 日志格式（含进程/线程ID，便于排查）
        formatter = logging.Formatter(
            "%(asctime)s - %(name)s - %(process)d - %(thread)d - %(levelname)s - %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        )
        file_handler.setFormatter(formatter)
        console_handler.setFormatter(formatter)

        # 8. 添加处理器到logger
        logger.addHandler(file_handler)
        logger.addHandler(console_handler)

    return logger
