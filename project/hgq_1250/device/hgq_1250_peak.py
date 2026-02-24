# 峰值表测温通用标准协议文档
import socket
import threading
from typing import Optional
import time

from utils.logger_config import setup_logger

logger = setup_logger("hgq_1250")


# 峰值表
class Hgq1250Peak:
    def __init__(self, host="192.168.2.254", port=1031):

        self.name = "互感器 1250kV 峰值表"
        self.host = host
        self.port = port
        self.peak_id = 1

        self.sock: Optional[socket.socket] = None  # Socket for communication
        self.is_connected = False
        self.reading_thread = None
        self.stop_reading = threading.Event()
        self.data_callback = None  # 单个回调函数

    def connect(self):
        """
        连接网关服务
        :return: True表示连接成功，False表示连接失败
        """

        if self.sock and self.is_connected:
            return True

        try:
            self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self.sock.settimeout(3)  # 减少超时时间，便于快速响应
            self.sock.connect((self.host, self.port))

            self.is_connected = True
            logger.info(f"[{self.name}] 连接成功: {self.host}:{self.port}")
            return True
        except Exception as e:
            logger.error(f"[{self.name}] 连接异常: {e}")
            self.is_connected = False
            return False

    # 断开连接
    def disconnect(self):
        self.stop_reading.set()

        if self.reading_thread and self.reading_thread.is_alive():
            self.reading_thread.join()

        if self.sock:
            self.sock.close()
            self.sock = None

        self.is_connected = False
        logger.info(f"[{self.name}] 已断开连接")

    # 设置回调函数，用于将数据传递给主应用
    def set_data_callback(self, callback):
        self.data_callback = callback

    # 读取数据
    def read_data(self):
        print("开始读取峰值表数据")
        if not self.sock or not self.is_connected:
            return None

        if self.reading_thread and self.reading_thread.is_alive():
            logger.warning("峰值表已经在连续读取数据")
            return True

        self.stop_reading.clear()
        self.reading_thread = threading.Thread(target=self.continuous_read, daemon=True)
        self.reading_thread.start()

        logger.info("峰值表开始连续读取数据")
        return True

        # 持续读取校验仪数据的线程函数

    def continuous_read(self):
        print("开始持续读取峰值表数据")
        while not self.stop_reading.is_set():
            try:
                data = self.read_data_once()
                if data:
                    if self.data_callback:
                        try:
                            self.data_callback(data)
                        except Exception as e:
                            logger.error(f"执行回调函数时出错: {e}")
                else:
                    logger.warning("未能读取到峰值表数据")

                # 每隔一段时间读取一次数据，可根据实际需要调整间隔时间
                time.sleep(10)
            except socket.timeout:
                logger.warning("峰值表读取超时")
                continue
            except Exception as e:
                logger.error(f"持续读取峰值表数据异常: {e}")
                break

    def read_data_once(self):
        """读取一次峰值表数据"""
        peak = {"connectTag": True}
        command = "FF030002000671D6"
        self.sock.send(bytes.fromhex(command))
        response = self.sock.recv(1024)
        print(f"峰值表数据: {response.hex()}")

        return peak
