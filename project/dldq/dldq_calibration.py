# 丹迪克 互感器校验仪 通讯协议-DK-56K互感器检定装置(V01.01)
from flask import request
from flask_socketio import Namespace, emit
import random
import struct
import time
import threading
import serial
import socket
from application import dldq_logger


## ddk 的校验仪命名空间
class DldqCalibrationNamespace(Namespace):
    def __init__(self, namespace):
        super().__init__(namespace)
        self.client = socket.socket(
            socket.AF_INET, socket.SOCK_STREAM
        )  #  初始化 tcp 连接
        self.serial = None  # 初始化串口实例但不连接
        self.background_task = None
        self.running = False  # 添加运行状态控制

    def on_connect(self):
        dldq_logger.info(f"客户端已连接，丹迪克三相校验仪服务: {request.sid}")

    # 校验仪停止
    def on_stop_calibration(self):
        if self.running:
            self.running = False
            if self.background_task and self.background_task.is_alive():
                self.background_task.join(timeout=2)
            dldq_logger.info("校验仪通讯线程已停止")

    # 开始下发指令，需关闭其他线程
    def on_calibration_order(self, data):
        print("收到校验仪指令：", data)
        is_valid, result = validate_calibration_data(data)
        if not is_valid:
            error_messsage = f"三相校验仪指令下发异常"
            # create_device_error_log(data, error_messsage)  # 错误日志
            self.emit("error", error_messsage)
            return

        # 先停止之前的线程
        self.on_stop_calibration()

        # communication_type = data["communicationType"]

        # if communication_type == "1" or communication_type == "2":
        # 传递data参数给后台线程
        self.background_task = threading.Thread(
            target=self.serial_type, args=(result,), daemon=True
        )
        self.background_task.start()

        # elif communication_type == "5":
        #     self.tcp_type(result)
        # elif communication_type == "7":  # 新增模拟模式
        #     self.background_task = threading.Thread(
        #         target=self.simulate_type, daemon=True
        #     )
        #     self.background_task.start()

    # 串口通讯方式
    def serial_type(self, data):
        """
        处理串口通信方式
        """
        ser = None
        try:
            ser = serial.Serial(
                port="COM5",
                baudrate=19200,  # 默认 19200
                bytesize=8,
                parity="N",
                stopbits=1,
                timeout=0.1,
            )

            # 下发 aa aa 55 55
            byte_sequence = [0xAA, 0xAA, 0x55, 0x55]
            for byte_val in byte_sequence:
                ser.write(bytearray([byte_val]))
                response = ser.read(1)
                print(f"初始化序列响应: {response.hex()}")

            # 下发参数
            ser.write(bytes.fromhex(data["byte_data"]))
            response = ser.read(1)
            print(f"初始化序列响应: {response.hex()}")
            # create_device_success_log(data, "校验仪指令下发成功")
            self.emit("success", "校验仪指令下发成功")

            # 将串口实例赋值给self.serial，以便后台线程使用

            self.running = True  # 设置运行标志
            while self.running:
                # 在这里执行串口读写操作
                byte_sequence = [0x22, 0x22, 0x33, 0x33]
                for byte_val in byte_sequence:
                    ser.write(bytearray([byte_val]))
                    cal_value = ser.read(255)

                    if len(cal_value) > 5:
                        res = handle_calibration_data(cal_value.hex().upper())
                        self.emit("calibration-data", res)
                        dldq_logger.info(f"三相校验仪读取的数据: {res}")

                    time.sleep(0.2)

        except serial.SerialException as e:
            # ... 现有的 SerialException 处理 ...
            error_msg = f"三相校验仪 串口通信异常: {str(e)}"
            dldq_logger.error(error_msg)  # 添加这行确保日志被记录
            # create_device_error_log(data, error_msg)
            self.emit("error", error_msg)
        except Exception as e:
            # 确保所有异常都被处理
            error_msg = f"三相校验仪发生未预期错误: {str(e)}"
            # logger.error(error_msg)  # 添加日志记录
            # create_device_error_log(data, error_msg)
            self.emit("error", error_msg)

        # 注意：不要在finally块中关闭串口，因为后台线程还需要使用它
        # 串口应在后台线程结束时关闭

    # tcp 通讯方式
    # def tcp_type(self, data):
    #     if not self.running:
    #         try:
    #             # 修复TCP连接方式 - 需要传递元组 (address, port)
    #             self.client.connect((data["ipAddress"], int(data["port"])))  # 连接TCP
    #             self.running = True
    #             logger.info(
    #                 "TCP连接成功 " + data["ipAddress"] + ":" + str(data["port"])
    #             )

    #             # 下发 aa aa 55 55 (与串口相同的初始化序列)
    #             init_sequence = [0xAA, 0xAA, 0x55, 0x55]
    #             for byte_val in init_sequence:
    #                 self.client.send(bytearray([byte_val]))
    #                 # 等待响应
    #                 response = self.client.recv(1)
    #                 if response:
    #                     logger.info(f"TCP初始化序列响应: {response.hex()}")

    #             # 处理byte_data格式
    #             if isinstance(data["byte_data"], str):
    #                 byte_data = bytes.fromhex(data["byte_data"])
    #             else:
    #                 byte_data = data["byte_data"]
    #             self.client.send(byte_data)
    #             create_device_success_log(data, "校验仪指令下发成功")
    #             self.emit("success", "校验仪指令下发成功")
    #             time.sleep(0.2)

    #             self.background_task = threading.Thread(
    #                 target=self.tcp_background_thread, args=(data,), daemon=True
    #             )
    #             self.background_task.start()
    #             logger.info("启动校验仪TCP后台读取任务")

    #         except ConnectionRefusedError:
    #             error_msg = (
    #                 f"无法连接到设备 {data['ipAddress']}:{data['port']}，连接被拒绝"
    #             )
    #             self.emit("error", error_msg)
    #             create_device_error_log(data, error_msg)
    #         except TimeoutError:
    #             error_msg = f"{data['deviceName']}连接超时"
    #             self.emit("error", error_msg)
    #             create_device_error_log(data, error_msg)
    #         except Exception as e:
    #             error_msg = f"TCP通讯异常: {e}"
    #             self.emit("error", error_msg)
    #             create_device_error_log(data, error_msg)

    # def tcp_background_thread(self, data):
    #     """使用 Flask-SocketIO 后台任务持续发送数据"""
    #     while self.running:  # 使用运行标志控制循环
    #         try:
    #             query_sequence = [0x22, 0x22, 0x33, 0x33]
    #             for byte_val in query_sequence:

    #                 self.client.send(bytearray([byte_val]))

    #                 cal_value = self.client.recv(255)

    #                 if len(cal_value) > 5:
    #                     res = handle_calibration_data(cal_value.hex().upper())
    #                     self.emit("calibration", res)
    #                     logger.info(f"{data['deviceName']}读取的数据: {res}")
    #                     time.sleep(0.2)
    #         except ConnectionResetError as e:
    #             error_msg = f"{data['deviceName']}连接已断开,{e}"
    #             create_device_error_log(data, error_msg)
    #             self.emit("connection_lost", error_msg)
    #             try:
    #                 self.client.close()
    #             except:
    #                 pass
    #             self.running = False
    #             break
    #         except Exception as e:
    #             error_msg = f"{data['deviceName']}TCP后台线程异常: {e}"
    #             create_device_error_log(data, error_msg)
    #             self.emit("error", error_msg)
    #             self.running = False
    #             break

    # # 模拟方式
    # def simulate_type(self):
    #     """
    #     模拟数据发送功能，用于测试环境
    #     """
    #     logger.info("开始模拟数据发送")
    #     try:
    #         # 模拟初始化过程

    #         while True:  # 限制发送50次数据后停止
    #             # 生成模拟的校准数据
    #             simulated_data = generate_simulated_data()
    #             self.emit("calibration", simulated_data)
    #             time.sleep(1)  # 每秒发送一次数据

    #     except Exception as e:
    #         logger.error(f"模拟数据发送错误: {str(e)}")
    #         self.emit("error", f"模拟数据发送错误: {str(e)}")
    #     finally:
    #         logger.info("模拟数据发送结束")


# 处理校验仪返回数据
def handle_calibration_data(data):
    """
    处理校验仪数据
    """
    # 0000 0000 0300 0000 0000 0000 0000 0000 0000 0000 0000 0000
    # a2e2 ac37 d222 e238 0000 0000 0000 0000 0000 0000 0000 0000
    # 523a 8f38 3ce3 3139 0000 0000 0000 0000 0000 0000 0000 0000
    # 1d82 c937 b6d6 0b3a 0000 0000 0000 0000 0000 0000 0000 0000
    # 6B41 7C3B 6613 FF3C 0000 0000 0000 0000 0000 0000 0000 0000

    # 初始化结果字典
    result = {
        "code": "正常",
        "currentRatioA": 0,
        "currentAngleA": 0,
        "voltageRatioA": 0,
        "voltageAngleA": 0,
        "currentPercentageA": 0,
        "voltagePercentageA": 0,
        "currentRatioB": 0,
        "currentAngleB": 0,
        "voltageRatioB": 0,
        "voltageAngleB": 0,
        "currentPercentageB": 0,
        "voltagePercentageB": 0,
        "currentRatioC": 0,
        "currentAngleC": 0,
        "voltageRatioC": 0,
        "voltageAngleC": 0,
        "currentPercentageC": 0,
        "voltagePercentageC": 0,
    }

    # 状态码映射
    status_codes = {"0": "极性错误", "1": "变比错误", "2": "接线错误", "3": "正常"}

    # 解析状态码
    result["code"] = status_codes.get(data[9], "未知状态")

    # 定义三相数据的解析规则
    phase_config = {
        "A": {
            "offset": 16,
            "fields": [
                ("currentRatio", 3),  # 电流比差，保留3位小数
                ("currentAngle", 2),  # 电流角差，保留2位小数
                ("voltageRatio", 3),  # 电压比差，保留3位小数
                ("voltageAngle", 2),  # 电压角差，保留2位小数
                ("currentPercentage", 2),  # 电流百分比，保留2位小数
                ("voltagePercentage", 2),  # 电压百分比，保留2位小数
            ],
        },
        "B": {
            "offset": 64,
            "fields": [
                ("currentRatio", 3),
                ("currentAngle", 2),
                ("voltageRatio", 3),
                ("voltageAngle", 2),
                ("currentPercentage", 2),
                ("voltagePercentage", 2),
            ],
        },
        "C": {
            "offset": 112,
            "fields": [
                ("currentRatio", 3),
                ("currentAngle", 2),
                ("voltageRatio", 3),
                ("voltageAngle", 2),
                ("currentPercentage", 2),
                ("voltagePercentage", 2),
            ],
        },
    }

    # 解析三相数据
    for phase, config in phase_config.items():
        offset = config["offset"]

        for i, (field, decimals) in enumerate(config["fields"]):
            # 计算当前字段的十六进制字符串位置（每个字段8个字符）
            start_idx = offset + (i * 8)
            end_idx = start_idx + 8

            # 确保不超出数据范围
            if end_idx > len(data):
                continue

            hex_str = data[start_idx:end_idx]

            try:
                # 解析十六进制为浮点数
                value = struct.unpack("<f", bytes.fromhex(hex_str))[0]
                # 四舍五入到指定小数位
                rounded_value = round(value, decimals)

                # 设置结果字典中的对应字段
                result[f"{field}{phase}"] = rounded_value
            except (ValueError, struct.error) as e:
                # 记录解析错误，但继续处理其他数据
                print(f"解析错误 {field}{phase}: {e}")
                result[f"{field}{phase}"] = 0

    return result


# 验证并返回校验仪下发指令
def validate_calibration_data(data):
    """
    验证校准指令数据
    返回: (is_valid, error_message)
    """
    # 检查必需字段
    if "type" not in data:
        return False, "缺少必需字段，实验类型 type"

    # if "communicationType" not in data:
    #     return False, "缺少必需字段，通信类型 communicationType"

    # 检查 deviceId 和 deviceName
    # if "deviceId" not in data:
    #     return False, "缺少必需字段，设备ID deviceId"

    # if "deviceName" not in data:
    #     return False, "缺少必需字段，设备名称 deviceName"

    valid_types = ["current", "voltage"]
    if data["type"] not in valid_types:
        return False, f"type 字段值无效，必须为以下值之一：{valid_types}"

    # 1 485  、2 232 、5 tcp 、7 模拟
    # valid_comm_types = ["1", "2", "5", "7"]
    # if data["communicationType"] not in valid_comm_types:
    #     return (
    #         False,
    #         f"communicationType 字段值无效，必须为以下值之一：{valid_comm_types}",
    #     )

    # # 根据通信类型验证必要参数
    # if data["communicationType"] in ["1", "2"]:  # 串口通信
    #     if "serialPort" not in data or not data["serialPort"]:
    #         return False, "缺少必需字段，串口号"
    #     if "baudrate" not in data or not data["baudrate"]:
    #         return False, "缺少必需字段，波特率"
    # elif data["communicationType"] == "5":  # TCP通信
    #     if "ipAddress" not in data or not data["ipAddress"]:
    #         return False, "缺少必需字段，IP 地址"
    #     if "port" not in data or not data["port"]:
    #         return False, "缺少必需字段，端口地址"

    if data["type"] == "current":
        two_current = data.get("twoCurrent")
        if two_current and two_current not in ["1A", "5A"]:
            return False, "二次电流值无效，必须为 '1A' 或 '5A'"

    elif data["type"] == "voltage":
        two_voltage = data.get("twoVoltage")
        if two_voltage and two_voltage not in [
            "100V",
            "100/√3V",
            "100/3V",
            "0.1kV",
            "0.1/√3kV",
            "0.1/3kV",
        ]:
            return (
                False,
                "二次电压值无效，必须为 100V、0.1kV 或 100/√3V、0.1/√3kV 或 100/3V、0.1/3kV",
            )

    test_tag = "0000" if data["type"] == "current" else "0a00"

    # 初始化标签变量
    current_tag = "0000"  # 默认值
    voltage_tag = "0000"  # 默认值

    if data["type"] == "current":
        two_current = data.get("twoCurrent")
        current_tag = (
            "0000" if two_current == "5A" else "0100"
        )  # 1A对应0001，5A对应0000
    else:
        two_voltage = data.get("twoVoltage")
        if two_voltage == "100V" or two_voltage == "0.1kV":
            voltage_tag = "0000"
        elif two_voltage == "100/√3V" or two_voltage == "0.1/√3kV":
            voltage_tag = "0100"
        elif two_voltage == "100/3V" or two_voltage == "0.1/3kV":
            voltage_tag = "0200"

    random_number = random.randint(0, 65535)
    random_hex = f"{random_number:04X}"

    # 下发参数
    cal_order = f"{test_tag}00000000{current_tag}{voltage_tag}{random_hex}00000000000000000000000000000000000000000000000000000000"
    try:
        result = {
            # "deviceId": data["deviceId"],
            # "deviceName": data["deviceName"],
            # "communicationType": data["communicationType"],
            "byte_data": cal_order,  # 保持十六进制字符串格式
        }

        # 根据通信类型添加相应字段
        # if data["communicationType"] in ["1", "2"]:  # 串口通信
        #     result["serialPort"] = data["serialPort"]
        #     try:
        #         result["baudrate"] = int(data["baudrate"])
        #     except (ValueError, TypeError):
        #         return False, "波特率格式错误"

        # elif data["communicationType"] == "5":  # TCP通信
        #     result["ipAddress"] = data["ipAddress"]
        #     try:
        #         result["port"] = int(data["port"])
        #     except (ValueError, TypeError):
        #         return False, "端口格式错误"

        return True, result
    except ValueError as e:
        return False, f"参数格式错误: {e}"


# 产生模拟数据
# def generate_simulated_data():
#     """
#     生成模拟的校准数据
#     """
#     # 模拟不同类型的状态
#     status_codes = ["正常", "极性错误", "变比错误", "接线错误"]
#     status_code = random.choice(status_codes)  # 随机选择状态

#     return {
#         "code": status_code,
#         "currentRatioA": round(random.uniform(0.8, 1.2), 3),
#         "currentAngleA": round(random.uniform(-1.0, 1.0), 2),
#         "voltageRatioA": round(random.uniform(0.8, 1.2), 3),
#         "voltageAngleA": round(random.uniform(-1.0, 1.0), 2),
#         "currentPercentageA": round(random.uniform(0.8, 1.0), 2),
#         "voltagePercentageA": round(random.uniform(75, 122), 2),
#         "currentRatioB": round(random.uniform(0.8, 1.2), 3),
#         "currentAngleB": round(random.uniform(-1.0, 1.0), 2),
#         "voltageRatioB": round(random.uniform(0.8, 1.2), 3),
#         "voltageAngleB": round(random.uniform(-1.0, 1.0), 2),
#         "currentPercentageB": round(random.uniform(0.8, 1.0), 2),
#         "voltagePercentageB": round(random.uniform(75, 122), 2),
#         "currentRatioC": round(random.uniform(0.8, 1.2), 3),
#         "currentAngleC": round(random.uniform(-1.0, 1.0), 2),
#         "voltageRatioC": round(random.uniform(0.8, 1.2), 3),
#         "voltageAngleC": round(random.uniform(-1.0, 1.0), 2),
#         "currentPercentageC": round(random.uniform(0.8, 1.0), 2),
#         "voltagePercentageC": round(random.uniform(75, 122), 2),
#     }
