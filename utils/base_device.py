import threading
import time
from abc import ABC, abstractmethod
from typing import Optional, Callable
import logging


class BaseDevice(ABC):
    """设备抽象基类，封装所有设备通用逻辑"""

    def __init__(
        self,
        name: str,
        read_interval: float = 1.0,
        logger: logging.Logger = logging.getLogger("app"),
    ):
        self.name = name
        self.read_interval = read_interval
        self.logger = logger

        # 连接状态
        self.is_connected = False
        # 线程管理
        self.reading_thread: Optional[threading.Thread] = None
        self.stop_reading = threading.Event()
        self.thread_lock = threading.RLock()
        # 回调函数
        self.data_callback: Optional[Callable[[dict], None]] = None

        # self.log_callback =

    @abstractmethod
    def connect(self) -> bool:
        """抽象连接方法，子类必须实现"""
        pass

    @abstractmethod
    def disconnect(self) -> None:
        """抽象断开方法，子类必须实现"""
        pass

    @abstractmethod
    def read_once(self) -> Optional[dict]:
        """单次读取数据，子类实现设备专属逻辑"""
        pass

    def set_data_callback(self, callback: Callable[[dict], None]) -> None:
        """设置数据回调函数"""
        self.data_callback = callback

    def set_log_callback(self, callback: Callable[[str, str], None]):
        """
        设置日志回调
        :param callback: 参数1(level: INFO/WARNING/ERROR)，参数2(msg: 日志内容)
        """
        self.log_callback = callback

    def reconnect(self) -> bool:
        """通用重连逻辑"""
        self.logger.warning(f"[{self.name}] 尝试重连设备")
        self.disconnect()
        try:
            return self.connect()
        except Exception as e:
            self.logger.error(f"[{self.name}] 重连失败: {str(e)[:100]}")
            return False

    def start_read_thread(self) -> None:
        """启动读取线程，线程安全防护"""
        with self.thread_lock:
            if self.reading_thread and self.reading_thread.is_alive():
                self.logger.warning(f"[{self.name}] 读取线程已运行，禁止重复启动")
                return

            if not self.is_connected and not self.connect():
                raise Exception(f"[{self.name}] 连接失败，无法启动读取线程")

            self.stop_reading.clear()
            self.reading_thread = threading.Thread(
                target=self.continuous_read,
                daemon=True,
                name=f"{self.name}_read_thread",
            )
            self.reading_thread.start()
            self.logger.info(f"[{self.name}] 读取线程启动成功")

    def stop_read_thread(self) -> None:
        """停止读取线程，超时释放"""
        with self.thread_lock:
            if self.reading_thread and self.reading_thread.is_alive():
                self.stop_reading.set()
                self.reading_thread.join(timeout=2)
                self.logger.info(f"[{self.name}] 读取线程已停止")

    def continuous_read(self) -> None:
        """持续读取循环，通用逻辑"""
        self.logger.info(f"[{self.name}] 开始持续读取数据")
        while not self.stop_reading.is_set():
            try:
                data = self.read_once()
                # 执行回调
                if data and self.data_callback:
                    try:
                        self.data_callback(data)
                    except Exception as e:
                        self.logger.error(f"[{self.name}] 回调执行异常: {str(e)[:100]}")
            except Exception as e:
                self.logger.error(f"[{self.name}] 读取循环异常: {str(e)[:100]}")

            time.sleep(self.read_interval)

    def __del__(self):
        """析构函数，自动释放资源"""
        self.disconnect()
