from collections import deque
import time
from typing import Optional

from pymodbus import ModbusException
from utils.index import convert_registers_to_float, decimal_to_binary_big_endian
from utils.logger_config import setup_logger
from pymodbus.client import ModbusTcpClient
import threading

from application import hgq1250_logger


class Hgq1250Plc:
    def __init__(self, host: str = "192.168.2.1", port: int = 504):
        super().__init__()
        self.name = "互感器 1250kV PLC"
        self.host = host
        self.port = port
        self.plc_id = 1985873596512133122
        self.read_interval = 1  # 读取间隔，统一维护

        self.client: Optional[ModbusTcpClient] = None  # ModbusTcpClient
        self.is_connected = False  # 连接状态
        self.reading_thread = None
        self.stop_reading = threading.Event()
        self.data_callback = None  # 单个回调函数

        # 历史数据存储数组 - 使用双端队列限制大小
        self.voltage_history = deque(maxlen=1000)  # 电压值历史
        self.current_history = deque(maxlen=1000)  # 电流值历史
        self.time_history = deque(maxlen=1000)  # 时间历史

    # plc 连接服务
    def connect(self) -> bool:
        """
        建立PLC连接
        核心优化：
        1. 完善空指针防护
        2. 细化异常类型捕获
        3. 标准化连接状态校验
        4. 确保资源闭环（关闭旧连接）
        """
        # 1. 前置检查：如果已有有效连接，直接返回
        if self.client and self.is_connected:
            try:
                if hasattr(self.client, "connected") and self.client.connected:
                    hgq1250_logger.info(
                        f"[{self.name}] 已有有效连接，无需重复连接: {self.host}:{self.port}"
                    )
                    return True
            except Exception as e:
                err_msg = f"检查现有连接状态失败，将重建连接：{str(e)[:100]}"
                raise Exception(err_msg) from e  # 抛出异常，保留原始上下文

        # 2. 清理旧连接：确保资源释放（重构后完整代码）
        if self.client is not None:  # 先判断是否为有效对象（排除None/类型对象）
            try:
                # 双重校验：1. 有connected属性 2. 连接状态为True 才执行关闭
                if hasattr(self.client, "connected") and self.client.connected:
                    self.client.close()
                    hgq1250_logger.info(
                        f"[{self.name}] 已正常关闭旧连接: {self.host}:{self.port}"
                    )
            except Exception as e:
                # 非核心异常：仅打印日志，不raise，避免阻断新连接
                err_msg = (
                    f"关闭旧连接时出现异常（非核心，继续建立新连接）：{str(e)[:80]}"
                )
                hgq1250_logger.warning(f"[{self.name}] {err_msg}")
            finally:
                # 无论是否关闭成功，最终都置空client+重置连接状态，避免脏数据
                self.client = None
                self.is_connected = False

        # 3. 建立新连接（细化异常捕获）
        try:
            # 创建客户端实例（显式指定超时）
            self.client = ModbusTcpClient(
                host=self.host,
                port=self.port,
                timeout=10,
                retries=3,  # 增加重试次数
            )

            # 执行连接
            connect_result = self.client.connect()
            if connect_result:
                self.is_connected = True
                hgq1250_logger.info(f"[{self.name}] 连接成功: {self.host}:{self.port}")
                return True
            else:
                err_msg = f"{self.name}连接失败（设备无响应）：{self.host}:{self.port}，请检查设备是否开机/IP端口是否正确"
                raise Exception(err_msg)

        except ConnectionRefusedError as cre:
            err_msg = f"{self.name}连接被拒绝：{self.host}:{self.port}（设备未开启Modbus服务/端口错误），具体错误：{str(cre)[:100]}"
            raise Exception(err_msg) from cre
        except TimeoutError as te:
            err_msg = f"{self.name}连接超时：{self.host}:{self.port}（超时10秒，网络不通/设备离线），具体错误：{str(te)[:100]}"
            raise Exception(err_msg) from te
        except OSError as oe:
            err_msg = f"{self.name}网络错误：{self.host}:{self.port}，错误类型：{oe.__class__.__name__}，具体信息：{str(oe)[:100]}"
            raise Exception(err_msg) from oe

    def disconnect(self):
        """断开连接"""
        self.stop_reading.set()

        if self.reading_thread and self.reading_thread.is_alive():
            self.reading_thread.join()

        if self.client:
            self.client.close()
            self.client = None

        self.is_connected = False
        hgq1250_logger.info(f"[{self.name}] 已断开连接")

    def reconnect(self):
        """重新连接"""
        if self.client.connect():
            self.is_connected = True
            hgq1250_logger.info(f"[{self.name}] 连接成功: {self.host}:{self.port}")
            return True
        else:
            hgq1250_logger.error(f"[{self.name}] 连接失败: {self.host}:{self.port}")
            return False

    def set_data_callback(self, callback):
        """设置数据回调函数"""
        self.data_callback = callback

    # 读取 plc 数据
    def read_data(self):
        """
        集成全逻辑：线程重复检查 → 自动连接 → 启动读取线程
        所有失败场景均抛出异常，由上层统一捕获处理
        """
        # 1. 集成原上层的前置检查：防止重复启动读取线程
        if self.reading_thread is not None and self.reading_thread.is_alive():
            err_msg = f"[{self.name}] 读取线程已在运行，禁止重复启动"
            hgq1250_logger.warning(err_msg)
            raise RuntimeError(err_msg)

        # 2. 集成原上层的连接逻辑：未连接则自动建立连接
        if not self.is_connected:
            self.connect()

        # 3. 原逻辑：启动持续读取线程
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
        hgq1250_logger.info(f"[{self.name}] 开始持续读取循环")
        while not self.stop_reading.is_set():
            try:
                data = self.read_data_once()
                if data and self.data_callback:
                    try:
                        self.data_callback(data)
                    except Exception as e:
                        hgq1250_logger.error(
                            f"[{self.name}] 执行回调函数时出错: {str(e)[:100]}"
                        )
                elif data is None:
                    hgq1250_logger.warning(f"[{self.name}] 单次读取无有效数据")

                # 固定读取间隔
                time.sleep(self.read_interval)

            except Exception as e:
                hgq1250_logger.error(f"[{self.name}] 持续读取循环异常: {str(e)[:100]}")
                time.sleep(self.read_interval)
                continue

    def read_data_once(self) -> Optional[dict]:
        try:
            """读取一次PLC数据"""
            data = self.client.read_holding_registers(
                address=1650, count=100
            ).registers  # 显示点位
            data1 = self.client.read_holding_registers(address=46, count=100).registers
            hgq1250_logger.info(f"[{self.name}] 读取数据: {data}")
            return self.handle_plc_data(data, data1)

        except ModbusException as e:
            hgq1250_logger.error(f"[{self.name}] Modbus通信异常: {str(e)[:100]}")
            return None
        except Exception as e:
            hgq1250_logger.error(f"[{self.name}] 单次读取未知异常: {str(e)[:100]}")
            return None

    # 处理 plc 数据
    def handle_plc_data(self, data, data1):

        result = {
            "connectTag": True,
            "frontSwitch": data[0] == 1,  # 前级合闸
            "endSwitch": data[1] == 1,  # 后级合闸
            "raiseSwitch": data[2] == 1,  # 升压显示"
            "downSwitch": data[3] == 1,  # 降压显示"
            "raiseLimit": data[4] == 1,  # 升压上限"
            "downLimit": data[5] == 1,  # 降压下限
            "lowPressureAlarm": data[6] == 1,  # 低气压报警
            "quickProtectionFlashover": data[7] == 1,  # 快保闪络
            "compensatoryOutputOvercurrent": data[8] == 1,  # 补偿输出过流
            "testTransformerInputOverCurrent": data[9] == 1,  # 试验变压器输入过流
            "testTransformerOutputOverCurrent": data[10] == 1,  # 试验变压器输出过流"
            "voltageRegulatorInputOverCurrent": data[11] == 1,  # 调压器输出过流,
            "interlocking": data[12] == 1,  # 连锁显示
            "powerFrequencySwitch": data[13] == 1,  # 工频合闸显示
            "variableFrequencySwitch": data[14] == 1,  # 变频合闸显示
            "compensationSwitch": data[15] == 1,  # 补偿合闸显示
            "increaseGap": data[16] == 1,  # 增隙返回显示
            "reductionGap": data[17] == 1,  # 减隙返回显示
            "increaseGapLimit": data[18] == 1,  # 增隙上限显示
            "reductionGapLimit": data[19] == 1,  # 减隙下限显示
            "regulatorOutputOverCurrent": data[20] == 1,  # 调压器输出过流显示
            "isolationInputOverCurrent": data[21] == 1,  # 隔离变输入过流显示
            "stop": data[22] == 1,  # 急停显示
            "isolationInputVoltageOverThreshold": data[23] == 1,  # 隔离变输入电压超阈值
            "isolationInputCurrentOverThreshold": data[24] == 1,  # 隔离变输入电流超阈值
            "regulatorInputVoltageOverThreshold": data[25] == 1,  # 调压器输入电压超阈值
            "regulatorInputCurrentOverThreshold": data[26] == 1,  # 调压器输入电流超阈值
            "regulatorOutputCurrentOverThreshold": data[27] == 1,
            "reactorOutputCurrent": convert_registers_to_float(data1[0:2]),
            "compensationOutputCurrentOverThreshold": data[28] == 1,
            "transfromerInputVoltageOverThreshold": data[29] == 1,
            "transfromerInputCurrentOverThreshold": data[30] == 1,
            "isolationInputVoltage": convert_registers_to_float(data1[0:2]),
            "isolationInputCurrent": convert_registers_to_float(data1[2:4]),
            "regulatorInputVoltage": convert_registers_to_float(data1[4:6]),
            "regulatorInputCurrent": convert_registers_to_float(data1[6:8]),
            "regulatorOutputCurrent": convert_registers_to_float(data1[8:10]),
            "reactorOutputCurrent": convert_registers_to_float(data1[10:12]),
            "transformerInputVoltage": convert_registers_to_float(data1[12:14]),
            "transformerInputCurrent": convert_registers_to_float(data1[14:16]),
            "transformerOutputVoltage": convert_registers_to_float(data1[16:18]),
            "transformerOutputCurrent": convert_registers_to_float(data1[18:20]),
        }

        # # 存储历史数据到队列
        # # current_time = time.strftime("%H:%M:%S")
        # voltage = result.get("transformerOutputVoltage", 0.0)
        # current = result.get("transformerOutputCurrent", 0.0)
        # # discharge = result.get("discharge", 0.0)

        # self.voltage_history.append(voltage)
        # self.current_history.append(current)
        # # self.time_history.append(current_time)
        # # self.discharge_history.append(discharge)

        # # 将历史数据添加到返回结果中
        # result["voltage_history"] = list(self.voltage_history)
        # result["current_history"] = list(self.current_history)
        # result["time_history"] = list(self.time_history)
        # result["discharge_history"] = list(self.discharge_history)

        return result
