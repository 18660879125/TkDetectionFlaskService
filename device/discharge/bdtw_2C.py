# 保定天威局放仪
from collections import deque
import socket

from utils.logger_config import setup_logger

logger = setup_logger("xmrl_1500")


class Bdtw2CDischarge:
    def __init__(self, host="192.168.2.16", port=8234):
        """
        保定天威局放仪TCP客户端
        :param host: 局放仪IP地址
        :param port: 局放仪端口
        """
        self.host = host
        self.port = port
        self.socket = None

        self.discharge_history = deque(maxlen=1000)  # 局放值历史

    def connect(self):
        """
        连接局放仪
        :return: True表示连接成功，False表示连接失败
        """
        try:
            self.socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            # 设置连接超时
            self.socket.settimeout(3)  # 减少超时时间，便于快速响应
            self.socket.connect((self.host, self.port))
            logger.info(f"成功连接到保定天威局放仪: {self.host}:{self.port}")
            return True
        except Exception as e:
            logger.error(f"连接保定天威局放仪失败: {e}")
            return False

    def disconnect(self):
        """断开与局放仪的连接"""
        if self.socket:
            self.socket.close()
            self.socket = None
        logger.info("已断开与保定天威局放仪的连接")

    def read_data(self):
        """读取局放仪的数据"""
        try:
            if not self.socket:
                self.connect()

            if self.socket:
                hex_string = "EAEAEAEA00000000000000153145DE4B2EAEAEAEAE"
                hex_data = bytes.fromhex(hex_string)  # 16进制字符串转字节

                self.socket.send(hex_data)  # 发送数据
                response = self.socket.recv(1024)  # 接收数据

                if response:
                    hex_string = response.hex()
                    if len(hex_string) >= 32:
                        hex_value = hex_string[24:32]
                        int_little_endian = int.from_bytes(
                            bytes.fromhex(hex_value), byteorder="little"
                        )
                        discharge = int_little_endian / 1000
                        self.discharge_history.append(discharge)
                        return {
                            "discharge": discharge,
                            "discharge_history": self.discharge_history,
                        }

        except Exception as e:
            logger.error(f"读取保定天威局放仪数据失败: {e}")

    def reset(self):
        self.discharge_history.clear()
