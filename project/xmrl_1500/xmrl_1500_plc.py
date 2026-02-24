# 厦门日立 1500kV PLC 数据读写
from collections import deque
import random
from typing import Optional
from pymodbus.client import ModbusTcpClient
import time
from utils.index import (
    binary_to_decimal,
    convert_registers_to_float,
    decimal_to_binary_big_endian,
)
from utils.logger_config import setup_logger
import threading

logger = setup_logger("xmrl_1500")


class Xmrl1500Plc:
    def __init__(self, host: str = "192.168.1.1", port: int = 502):
        super().__init__()
        self.name = "厦门日立 1500kV PLC"
        self.host = host
        self.port = port

        self.client = Optional[ModbusTcpClient]  # ModbusTcpClient
        self.is_connected = False  # 连接状态
        self.reading_thread = None
        self.stop_reading = threading.Event()
        self.data_callback = None  # 单个回调函数

        # 历史数据存储数组 - 使用双端队列限制大小
        self.voltage_history = deque(maxlen=1000)  # 电压值历史
        self.current_history = deque(maxlen=1000)
        # self.discharge_history = deque(maxlen=1000)  # 局放值历史
        self.time_history = deque(maxlen=1000)  # 时间历史

    # plc 连接服务
    def connect(self) -> bool:

        if self.client and self.is_connected:
            return True

        try:
            self.client = ModbusTcpClient(host=self.host, port=self.port)
            if self.client.connect():
                self.is_connected = True
                logger.info(f"[{self.name}] 连接成功: {self.host}:{self.port}")
                return True
            else:
                logger.error(f"[{self.name}] 连接失败: {self.host}:{self.port}")
                return False
        except Exception as e:
            logger.error(f"[{self.name}] 连接异常: {e}")
            self.is_connected = False
            return False

    def disconnect(self):
        """断开连接"""
        self.stop_reading.set()

        if self.reading_thread and self.reading_thread.is_alive():
            self.reading_thread.join()

        if self.client:
            self.client.close()
            self.client = None

        self.is_connected = False
        logger.info(f"[{self.name}] 已断开连接")

    def set_data_callback(self, callback):
        """设置数据回调函数"""
        self.data_callback = callback

    # 读取 plc 数据
    def read_data(self):
        if not self.is_connected:
            logger.error(f"[{self.name}] 未连接")
            return False

        if self.reading_thread and self.reading_thread.is_alive():
            logger.warning(f"[{self.name}] 正在读取数据")
            return True

        self.stop_reading.clear()
        self.reading_thread = threading.Thread(target=self.continuous_read, daemon=True)
        self.reading_thread.start()

    def continuous_read(self):
        print("开始持续读取PLC数据")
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
                    logger.warning("未能读取到PLC数据")

                # 每隔一段时间读取一次数据，可根据实际需要调整间隔时间
                time.sleep(1)
            except Exception as e:
                logger.error(f"持续读取PLC数据异常: {e}")
                time.sleep(1)  # 出错后等待一下再继续
                continue

    def read_data_once(self):
        """读取一次PLC数据"""
        data = self.client.read_holding_registers(
            address=5, count=100
        ).registers  # 显示点位
        logger.info(f"[{self.name}] 读取数据: {data}")
        return self.handle_plc_data(data)

    # 处理 plc 数据
    def handle_plc_data(self, data1, data2):
        point1 = decimal_to_binary_big_endian(data1[0])
        point2 = decimal_to_binary_big_endian(data1[1])

        result = {
            "connectTag": True,
            "frontSwitch": point1[0] == 1,  # 前级合闸
            "endSwitch": point1[1] == 1,  # 后级合闸
            "raiseSwitch": point1[2] == 1,  # 升压开关"
            "downSwitch": point1[3] == 1,  # 降压开关"
            "raiseLimit": point1[4] == 1,  # 升压上限"
            "downLimit": point1[5] == 1,  # 升压下限
            "lowPressureAlarm": point1[6] == 1,  # 低压报警"
            "quickProtectionFlashover": point1[7] == 1,  # 快保闪络
            "compensatoryOutputOvercurrent": point1[8] == 1,  # 补偿输出过流
            "testTransformerInputOverCurrent": point1[9] == 1,  # 试验变压器输入过流
            "testTransformerOutputOverCurrent": point1[10] == 1,  # 试验变压器输出过流"
            "interlocking": point1[11] == 1,  # 连锁显示,
            "increaseGap": point2[0] == 1,  # 增隙返回显示
            "reductionGap": point2[1] == 1,  # 减隙返回显示
            "increaseGapLimit": point2[2] == 1,  # 增隙上限显示
            "reductionGapLimit": point2[3] == 1,  # 减隙下限显示
            "highPressureAlarm": point2[4] == 1,  # 高气压报警"
            "stop": point2[10] == 1,  # 急停显示
            # "transformerInputVoltage": convert_registers_to_float(data2[0:2]),
            # "transformerInputCurrent": convert_registers_to_float(data2[2:4]),
            # "transformerOutputVoltage": convert_registers_to_float(data2[4:6]),
            # "transformerOutputCurrent": convert_registers_to_float(data2[6:8]),
            "transformerInputVoltage": round(
                random.uniform(370, 390), 2
            ),  # 随机输入电压
            "transformerInputCurrent": round(random.uniform(9, 11), 2),  # 随机输入电流
            "transformerOutputVoltage": round(
                random.uniform(210, 230), 2
            ),  # 随机输出电压
            "transformerOutputCurrent": round(random.uniform(4, 6), 2),  # 随机输出电流
            # "discharge": round(random.uniform(1, 3), 2),  # 局放值
        }

        # 存储历史数据到队列
        current_time = time.strftime("%H:%M:%S")
        voltage = result.get("transformerOutputVoltage", 0.0)
        current = result.get("transformerOutputCurrent", 0.0)
        # discharge = result.get("discharge", 0.0)

        self.voltage_history.append(voltage)
        self.current_history.append(current)
        self.time_history.append(current_time)
        # self.discharge_history.append(discharge)

        # 将历史数据添加到返回结果中
        result["voltage_history"] = list(self.voltage_history)
        result["current_history"] = list(self.current_history)
        result["time_history"] = list(self.time_history)
        # result["discharge_history"] = list(self.discharge_history)

        return result

    # 发送 plc 指令
    def send_plc_order(self, order):
        if order == "openSwitch":

            self.client.write_register(
                10, binary_to_decimal("0000 0001 0000 0000")
            )  # 前级合闸
            self.client.write_register(10, binary_to_decimal("0000 0000 0000 0000"))
            time.sleep(1)
            self.client.write_register(
                10, binary_to_decimal("0000 0100 0000 0000")
            )  # 后级合闸
            self.client.write_register(10, binary_to_decimal("0000 0000 0000 0000"))
        elif order == "closeSwitch":
            self.client.write_register(
                10, binary_to_decimal("0000 1000 0000 0000")
            )  # 后级分闸
            self.client.write_register(10, binary_to_decimal("0000 0000 0000 0000"))
            time.sleep(1)
            self.client.write_register(
                10, binary_to_decimal("0000 0010 0000 0000")
            )  # 前级分闸
            self.client.write_register(10, binary_to_decimal("0000 0000 0000 0000"))

        elif order == "slowRaiseVoltage":
            self.client.write_register(
                10, binary_to_decimal("0101 0000 0000 0000")
            )  # 慢速升压
        elif order == "mediumRaiseVoltage":
            self.client.write_register(
                10, binary_to_decimal("1001 0000 0000 0000")
            )  # 中速升压
        elif order == "fastRaiseVoltage":
            self.client.write_register(
                10, binary_to_decimal("0001 0000 0000 0001")
            )  # 快速升压
        elif order == "raiseVoltageStop":
            self.client.write_register(
                10, binary_to_decimal("0000 0000 0000 0000")
            )  # 升压停止
        elif order == "downVoltage":
            self.client.write_register(
                10, binary_to_decimal("0010 0000 0000 0000")
            )  # 降压
        elif order == "downVoltageStop":
            self.client.write_register(
                10, binary_to_decimal("0000 0000 0000 0000")
            )  # 降压停止

    # 重置
    def reset(self):
        self.time_history.clear()
        self.voltage_history.clear()
        self.current_history.clear()
