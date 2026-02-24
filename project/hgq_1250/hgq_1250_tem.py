# 英迪戈光钎测温通用标准协议文档
import socket
import threading
from typing import Optional
import time

from application import hgq1250_logger


# 英迪戈光纤测温传感器
class Hgq1250Tem:
    def __init__(self, host="192.168.2.254", port=1030):
        """
        英迪戈光钎测温通用标准协议文档
        :param host: 英迪戈IP地址
        :param port: 英迪戈端口
        """
        self.name = "互感器 1250kV 温度传感器"
        self.host = host
        self.port = port
        self.temp_id = 2013176996808396802

        self.sock: Optional[socket.socket] = None  # Socket for communication
        self.is_connected = False
        self.reading_thread = None
        self.stop_reading = threading.Event()
        self.data_callback = None  # 单个回调函数

        self.channel_configs = [
            {"name": "channelOne", "command": "01031000000840CC"},
            {"name": "channelTwo", "command": "0103101000084109"},
            {"name": "channelThree", "command": "0103102000084106"},
            {"name": "channelFour", "command": "01031030000841C5"},  # 修正了这个命令
        ]

    def connect(self):
        """
        连接温度传感器
        :return: True表示连接成功，报错给上层抛出异常
        """

        if self.sock and self.is_connected:
            return True

        try:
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
        self.stop_reading.set()

        if self.reading_thread and self.reading_thread.is_alive():
            self.reading_thread.join(timeout=2)

        if self.sock:
            self.sock.close()
            self.sock = None

        self.is_connected = False
        hgq1250_logger.info(f"[{self.name}] 已断开连接")

    # 设置回调函数，用于将数据传递给主应用
    def set_data_callback(self, callback):
        self.data_callback = callback

    # 读取温度传感器数据
    def read_data(self):
        if self.reading_thread is not None and self.reading_thread.is_alive():
            err_msg = f"[{self.name}] 读取线程已在运行，禁止重复启动"
            hgq1250_logger.warning(err_msg)
            raise RuntimeError(err_msg)

        if not self.is_connected:
            self.connect()

        try:
            self.stop_reading.clear()
            self.reading_thread = threading.Thread(
                target=self.continuous_read, daemon=True
            )
            self.reading_thread.start()
            hgq1250_logger.info(f"[{self.name}] 持续读取线程已启动")
        except Exception as e:
            err_msg = f"[{self.name}] 启动读取线程失败：{str(e)[:100]}"
            raise Exception(err_msg) from e

    def continuous_read(self):
        hgq1250_logger.info(f"[{self.name}] 开始持续读取温度数据循环")
        while not self.stop_reading.is_set():
            try:
                data = self.read_data_once()
                if data and self.data_callback:
                    try:
                        self.data_callback(data)
                    except Exception as e:
                        hgq1250_logger.error(
                            f"[{self.name}] 回调执行异常: {str(e)[:100]}"
                        )
                else:
                    hgq1250_logger.warning(f"[{self.name}] 单次读取无有效数据")

                # 每隔一段时间读取一次数据，可根据实际需要调整间隔时间
                time.sleep(1)

            except socket.timeout:
                hgq1250_logger.warning(f"[{self.name}] 数据读取超时，即将重试")
                time.sleep(1)
            except Exception as e:
                hgq1250_logger.error(
                    f"[{self.name}] 循环异常: {str(e)[:100]}，即将重试"
                )
                time.sleep(1)
                continue

    def read_data_once(self):
        """读取一次温度数据"""
        temperatures = {"connectTag": True}

        for channel_config in self.channel_configs:
            cmd = channel_config["command"]
            ch_name = channel_config["name"]

            try:
                # 发送十六进制指令
                self.sock.send(bytes.fromhex(cmd))
                # 接收设备响应
                response = self.sock.recv(1024)
                # 解析有效数据段
                hex_str = response.hex().upper()[6:14]
                temperatures[ch_name] = self.calculate_temperature_from_hex(hex_str)

            except Exception as e:
                hgq1250_logger.error(
                    f"[{self.name}] {ch_name} 读取异常: {str(e)[:100]}"
                )
                temperatures[ch_name] = None
                # 单通道失败不中断整体读取
                continue

        return temperatures

    def calculate_temperature_from_hex(self, hex_data):
        """
        计算16进制的温度值，接收16进制参数
        """

        data = []
        for i in range(0, len(hex_data), 2):
            byte_val = int(hex_data[i : i + 2], 16)
            data.append(byte_val)

        t_temp_val_0 = (data[0] << 8) + data[1]
        t_temp_val_1 = (data[2] << 8) + data[3]
        temperature = (t_temp_val_0 + t_temp_val_1 / 65536.0) - 273

        return temperature
