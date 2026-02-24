import time
from flask import request
from flask_socketio import Namespace, emit
from utils.index import modbus_crc16
from queue import Queue
import threading

# 导入串口管理器
from utils.serial_manager import serial_manager

from application import dldq_logger


class DldqPowerNamespace(Namespace):
    """丹迪克电源控制 WebSocket 命名空间"""

    def __init__(self, namespace=None):
        super().__init__(namespace)
        self.running = False
        self.data_thread = None
        self.voltage = 0

    def on_connect(self):
        dldq_logger.info(f"客户端已连接，连接丹迪克电源控制服务: {request.sid}")

    def on_disconnect(self):
        dldq_logger.info(f"客户端已断开: {request.sid}")
        self.stop_data_thread()
        # 断开连接时释放串口
        serial_manager.close_serial("power")

    def on_power_order(self, data):
        """电源控制指令"""
        print("程控源指令", data)

        # 1. 先停止之前的线程和释放串口
        self.stop_data_thread()
        serial_manager.close_serial("power")

        self.voltage = data["voltage"]

        # 设置升压电压
        set_order = modbus_crc16(
            "0010010E000102" + f"{int(data['voltage'] * 100):04X}", True
        )

        try:
            # 2. 通过管理器打开串口
            if not serial_manager.open_serial(
                port="COM1", baudrate=9600, owner="power"
            ):
                self.emit("error", "串口占用中，无法设置电源参数")
                return

            # 3. 发送电源控制指令
            # 上位机控制模式
            serial_manager.write_data(bytes.fromhex("0010011300010200023862"), "power")
            dldq_logger.debug("上位机控制模式指令响应：" + serial_manager.read_data())

            # 电压设置
            serial_manager.write_data(bytes.fromhex(set_order), "power")
            dldq_logger.debug("电压设置指令响应：" + serial_manager.read_data())

            # 电压输出
            serial_manager.write_data(bytes.fromhex("0010011000010200017850"), "power")
            dldq_logger.debug("电压输出指令响应：" + serial_manager.read_data())

            # 4. 启动持续读取线程
            self.start_data_thread()

        except Exception as e:
            dldq_logger.error(f"电源指令发送失败：{str(e)}")
            self.emit("error", "发送异常")

    def start_data_thread(self):
        """启动持续读取数据线程（通过管理器标记状态）"""
        if self.data_thread is None or not self.data_thread.is_alive():
            self.running = True
            # 告诉管理器：有持续任务，禁止其他操作占用串口
            serial_manager.set_running_state(True, "power")
            self.data_thread = threading.Thread(target=self.read_data_continuously)
            self.data_thread.daemon = True
            self.data_thread.start()

    def stop_data_thread(self):
        """停止持续读取数据线程"""
        self.running = False
        # 告诉管理器：持续任务结束，释放串口
        serial_manager.set_running_state(False, "power")
        if self.data_thread:
            self.data_thread.join(timeout=1)
            self.data_thread = None

    def read_data_continuously(self):
        """持续读取数据的线程函数（通过管理器操作串口）"""
        while self.running:
            try:
                # 1. 发送读取指令（通过管理器）
                serial_manager.write_data(bytes.fromhex("00030201000c1466"), "power")
                # 2. 读取响应（通过管理器）
                res = serial_manager.read_data()

                if res and len(res) >= 54:  # 确保有足够的数据
                    data = {
                        "AV": int(res[6:10], 16) / 100,
                        "BV": int(res[10:14], 16) / 100,
                        "CV": int(res[14:18], 16) / 100,
                        "AA": int(res[18:22], 16) / 100,
                        "BA": int(res[22:26], 16) / 100,
                        "CA": int(res[26:30], 16) / 100,
                        "AKW": int(res[30:34], 16) / 100,
                        "BKW": int(res[34:38], 16) / 100,
                        "CKW": int(res[38:42], 16) / 100,
                        "APF": int(res[42:46], 16) / 100,
                        "BPF": int(res[46:50], 16) / 100,
                        "CPF": int(res[50:54], 16) / 100,
                    }
                    # 发送数据给前端
                    self.emit("power_data", data)

                # 等待一段时间再继续读取
                time.sleep(1)

            except Exception as e:
                dldq_logger.error(f"持续读取数据时发生错误: {str(e)}")
                break
