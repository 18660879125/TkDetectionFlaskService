# 汉测的校验仪
import random
import time
from typing import Optional
import socket
import threading

from utils.base_device import BaseDevice

from application import hgq1250_logger


# 汉测校验仪
class Hgq1250Cal(BaseDevice):
    def __init__(self, host: str = "192.168.2.253", port: int = 1030):
        """
        汉测校验仪协议文档
        :param host: IP地址
        :param port: 端口
        """
        super().__init__(name="互感器 1250kV 校验仪", read_interval=1.0)

        self.host = host
        self.port = port
        self.calibration_id = 1985658368843235329

        self.sock: Optional[socket.socket] = None  # Socket for communication

    #  校验仪连接服务
    def connect(self):
        """
        连接校验仪
        :return: True表示连接成功，报错给上层抛出异常
        """
        if self.sock and self.is_connected:
            return True

        try:
            # 创建TCP套接字
            self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self.sock.settimeout(3)  # 减少超时时间，便于快速响应
            self.sock.connect((self.host, self.port))

            self.is_connected = True
            hgq1250_logger.info(f"[{self.name}] 连接成功: {self.host}:{self.port}")
            return True
        except Exception as e:
            err_msg = f"{self.name}连接失败：{str(e)[:100]}"
            raise Exception(err_msg) from e

    # 断开连接
    def disconnect(self):
        self.stop_read_thread()

        # 关闭并清空套接字
        if self.sock:
            try:
                self.sock.close()
            except Exception as e:
                hgq1250_logger.warning(f"[{self.name}] 关闭套接字异常: {str(e)[:80]}")
            finally:
                self.sock = None
        # 更新连接状态
        self.is_connected = False
        hgq1250_logger.info(f"[{self.name}] 已断开连接")

    def read_once(self) -> Optional[dict]:
        """实现基类抽象单次读取方法，封装原有read_data_once逻辑"""
        if not self.sock or not self.is_connected:
            hgq1250_logger.error(f"[{self.name}] 未连接，无法读取数据")
            return None

        try:
            response = self.sock.recv(1024)
            ascii_data = response.decode("ascii")
            # 数据长度校验
            if len(ascii_data) >= 48:
                data = {
                    "percentage": ascii_data[2:8].strip(),
                    "ratio": ascii_data[8:15].strip(),
                    "angle": ascii_data[15:22].strip(),
                    "voltage": ascii_data[24:32].strip(),
                    "current": ascii_data[32:40].strip(),
                    "frequency": ascii_data[40:48].strip(),
                }
                return data
            hgq1250_logger.warning(f"[{self.name}] 数据格式不完整")
            return None
        except socket.timeout:
            hgq1250_logger.warning(f"[{self.name}] 数据读取超时")
            return None
        except Exception as e:
            hgq1250_logger.error(f"[{self.name}] 读取异常: {str(e)[:100]}")
            return None

    # ==================== 校验仪专属业务方法 ====================
    def send_calibration_commands(self, order: dict) -> Optional[dict]:
        """
        下发校验仪配置指令（原有read_data核心业务逻辑）
        :param order: 前端传入的配置参数，包含voltage字段
        :return: 执行状态
        """
        # 线程安全锁，防止并发下发指令
        with self.thread_lock:
            # 前置连接检查
            if not self.is_connected:
                self.connect()

            # 电压参数映射（原有业务逻辑）
            voltage = order.get("voltage", "")
            param_map = {"100V": "2", "100/3V": "3", "100/√3V": "4"}
            param = param_map.get(voltage, "")
            if not param:
                err_msg = f"[{self.name}] 不支持的电压参数: {voltage}"
                hgq1250_logger.error(err_msg)
                raise ValueError(err_msg)

            # 指令序列（固定协议指令）
            commands = [
                f"SJ1{param}540000@",
                "SD50acemox@",
                "SD01xxxxxx@",
                "SD32cemxxx@",
                "SF02211xxx@",
            ]

            try:
                # 批量下发指令
                for command in commands:
                    self.sock.send(command.encode("ascii"))
                    time.sleep(1)

                hgq1250_logger.info(f"[{self.name}] 指令序列下发完成，启动数据读取线程")
                # 调用基类方法，启动持续读取线程
                self.start_read_thread()
                return {
                    "status": "cal_success",
                    "message": "指令下发成功，开始读取数据...",
                }
            except Exception as e:
                err_msg = f"[{self.name}] 发送命令序列失败: {str(e)[:100]}"
                hgq1250_logger.error(err_msg)
                raise Exception(err_msg) from e
