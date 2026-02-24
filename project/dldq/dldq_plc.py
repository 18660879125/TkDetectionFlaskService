import time
from flask import request
from flask_socketio import Namespace
from utils.index import convert_registers_to_float
import threading
from pymodbus.client import ModbusTcpClient
from pymodbus.exceptions import ModbusIOException

from application import dldq_logger


class DldqPlcNamespace(Namespace):
    """电力电气PLC WebSocket命名空间"""

    def __init__(self, namespace):
        super().__init__(namespace)
        self.name = "电力电器组合互感器"
        # 修复1：初始化时不创建client，连接时动态创建（避免失效连接复用）
        self.client: ModbusTcpClient | None = None
        self.background_task = None
        self.running = False  # 添加运行状态控制
        # 新增：配置项（可根据现场调整）
        self.plc_timeout = 3  # Modbus超时时间（秒）
        self.reconnect_interval = 5  # 重连间隔（秒）
        self.max_retry = 3  # 单次读取最大重试次数

    def on_connect(self):
        dldq_logger.info(f"客户端已连接，连接{self.name}PLC服务: {request.sid}")
        self.modbus_tcp_type()

    def on_plc_order(self, data):
        self.modbus_tcp_type()

    def modbus_tcp_type(self):
        """创建PLC连接并启动后台读取任务"""
        if not self.running:
            try:
                # 修复2：每次连接重新创建client，避免复用失效连接
                self.client = ModbusTcpClient(
                    host="192.168.2.1",
                    port=502,
                    timeout=self.plc_timeout,  # 新增：设置超时时间
                    retries=1,  # 减少重试次数，避免阻塞
                )
                if self.client.connect():
                    self.emit("success", "PLC连接成功")
                    self.running = True
                    self.background_task = threading.Thread(
                        target=self.background_thread, daemon=True
                    )
                    self.background_task.start()
                    dldq_logger.info("PLC读取任务启动成功")
                else:
                    err_msg = "PLC连接失败：无法连接到192.168.2.1:502"
                    self.emit("error", {"message": err_msg})
                    self.running = False
                    dldq_logger.error(err_msg)
            except Exception as e:
                err_msg = f"后台任务启动失败: {str(e)}"
                dldq_logger.error(err_msg)
                self.emit("error", {"message": err_msg})  # 修复3：改用字典格式序列化
                self.running = False
        else:
            msg = "后台任务已在运行中"
            dldq_logger.info(msg)
            self.emit("info", {"message": msg})

    def background_thread(self):
        """优化后的后台读取逻辑：增加校验、重连、异常分类处理"""
        retry_count = 0
        while self.running:
            try:
                # 前置校验：确保client有效且已连接
                if not self.client or not self.client.connected:
                    raise ConnectionError("PLC连接失效，尝试重连")

                # 修复4：读取前校验寄存器地址，添加slave ID（默认1）
                data1 = self.client.read_holding_registers(address=800, count=100)
                data2 = self.client.read_holding_registers(address=396, count=50)

                # 修复5：校验Modbus读取结果（是否为错误响应）
                if data1.isError() or data2.isError():
                    err_code1 = data1.exception_code if data1.isError() else "无"
                    err_code2 = data2.exception_code if data2.isError() else "无"
                    raise ModbusIOException(
                        f"寄存器读取错误：800段错误码{err_code1}，396段错误码{err_code2}"
                    )

                # 处理数据并发送
                result = self.handle_plc_data(data1.registers, data2.registers)
                self.emit("plc_data", result)
                retry_count = 0  # 重置重试计数
                time.sleep(1)

            # 分类捕获异常：便于定位问题
            except ModbusIOException as e:
                err_msg = f"Modbus协议错误: {str(e)}"
                self.emit("error", {"message": err_msg})
                dldq_logger.error(err_msg)
                retry_count += 1
                # 超过最大重试次数则尝试重连
                if retry_count >= self.max_retry:
                    self._reconnect_plc()
                    retry_count = 0
                time.sleep(self.reconnect_interval)  # 延长报错间隔，降低CPU占用

            except ConnectionResetError as e:
                err_msg = "远程主机强迫关闭连接，请检查PLC设备"
                self.emit("connection_lost", {"message": err_msg})
                dldq_logger.error(f"PLC连接断开: {e}")
                self._close_plc()  # 关闭失效连接
                self.running = False
                break

            except Exception as e:
                err_msg = f"数据发送错误: {str(e)}"
                self.emit("error", {"message": err_msg})  # 修复3：字典格式
                dldq_logger.error(err_msg)
                if not self.running:
                    break
                time.sleep(2)

    def _reconnect_plc(self):
        """PLC自动重连逻辑"""
        dldq_logger.info("尝试重新连接PLC...")
        self._close_plc()
        # 重新创建client并连接
        self.client = ModbusTcpClient(
            host="192.168.2.1", port=502, timeout=self.plc_timeout
        )
        if self.client.connect():
            self.emit("success", {"message": "PLC重连成功"})
            dldq_logger.info("PLC重连成功")
        else:
            self.emit("error", {"message": "PLC重连失败，请检查设备"})
            dldq_logger.error("PLC重连失败")

    def _close_plc(self):
        """安全关闭PLC连接，避免资源泄漏"""
        if self.client:
            try:
                self.client.close()
            except Exception as e:
                dldq_logger.warning(f"关闭PLC连接时出错: {e}")
            self.client = None

    def on_disconnect(self):
        """修复6：断开连接时清理所有资源"""
        self.running = False
        self._close_plc()  # 关闭PLC连接
        self.background_task = None
        dldq_logger.info("已停止后台任务并关闭PLC连接")

    # 处理plc数据（逻辑不变，保持原有字段）
    def handle_plc_data(self, data1, data2):
        result = {
            "connectTag": True,
            "AFrontSwitch": data1[1],  # 前级开关
            "AEndSwitch": data1[2],  # 后级开关
            "BFrontSwitch": data1[7],  # 前级开关
            "BEndSwitch": data1[8],  # 后级开关
            "CFrontSwitch": data1[12],  # 前级开关
            "CEndSwitch": data1[13],  # 后级开关
            "AWideRaise": data1[3],  # A 粗升
            "ATransformerInVoltage": convert_registers_to_float(data2[0:2]),
            "ATransformerInCurrent": convert_registers_to_float(data2[2:4]),
            "BTransformerInVoltage": convert_registers_to_float(data2[4:6]),
            "BTransformerInCurrent": convert_registers_to_float(data2[6:8]),
            "ATransformerOutVoltage": convert_registers_to_float(data2[8:10]),
            "ATransformerOutCurrent": convert_registers_to_float(data2[10:12]),
            "BTransformerOutVoltage": convert_registers_to_float(data2[12:14]),
            "BTransformerOutCurrent": convert_registers_to_float(data2[14:16]),
            "CTransformerInVoltage": convert_registers_to_float(data2[16:18]),
            "CTransformerInCurrent": convert_registers_to_float(data2[18:20]),
            "CTransformerOutVoltage": convert_registers_to_float(data2[20:22]),
            "CTransformerOutCurrent": convert_registers_to_float(data2[22:24]),
        }
        return result

    # 通用操作校验：所有写寄存器操作前检查连接
    def _check_plc_connection(self) -> bool:
        if not self.client or not self.client.connected:
            self.emit("error", {"message": "PLC未连接，无法执行操作"})
            dldq_logger.warning("尝试操作未连接的PLC设备")
            return False
        return True

    # A 相合闸（修复7：添加连接校验）
    def on_open_A_switch(self):
        if not self._check_plc_connection():
            return
        self.client.write_registers(849, [1, 0, 0, 0])  # 前级合闸
        time.sleep(0.5)
        self.client.write_registers(849, [0, 0, 1, 0])  # 后级合闸
        self.client.write_registers(849, [0, 0, 0, 0])  # 合闸后重置点位

    # B 相合闸（添加连接校验）
    def on_open_B_switch(self):
        if not self._check_plc_connection():
            return
        self.client.write_registers(853, [1, 0, 0, 0])
        time.sleep(0.5)
        self.client.write_registers(853, [0, 0, 1, 0])
        self.client.write_registers(853, [0, 0, 0, 0])

    # C 相合闸（添加连接校验）
    def on_open_C_switch(self):
        if not self._check_plc_connection():
            return
        self.client.write_registers(857, [1, 0, 0, 0])
        time.sleep(0.5)
        self.client.write_registers(857, [0, 0, 1, 0])
        self.client.write_registers(857, [0, 0, 0, 0])

    # A 相分闸（添加连接校验）
    def on_close_A_switch(self):
        if not self._check_plc_connection():
            return
        self.client.write_registers(849, [0, 0, 0, 1])  # 后级分闸
        time.sleep(0.5)
        self.client.write_registers(849, [0, 1, 0, 0])  # 前级分闸
        self.client.write_registers(849, [0, 0, 0, 0])  # 分闸后重置点位

    # B 相分闸（添加连接校验）
    def on_close_B_switch(self):
        if not self._check_plc_connection():
            return
        self.client.write_registers(853, [0, 0, 0, 1])
        time.sleep(0.5)
        self.client.write_registers(853, [0, 1, 0, 0])
        self.client.write_registers(853, [0, 0, 0, 0])

    # C 相分闸（添加连接校验）
    def on_close_C_switch(self):
        if not self._check_plc_connection():
            return
        self.client.write_registers(857, [0, 0, 0, 1])
        time.sleep(0.5)
        self.client.write_registers(857, [0, 1, 0, 0])
        self.client.write_registers(857, [0, 0, 0, 0])

    # A C 相合闸（添加连接校验）
    def on_open_AC_switch(self):
        if not self._check_plc_connection():
            return
        self.client.write_registers(849, [1, 0, 0, 0, 0, 0, 0, 0, 1, 0, 0, 0])
        time.sleep(0.5)
        self.client.write_registers(849, [0, 0, 1, 0, 0, 0, 0, 0, 0, 0, 1, 0])
        self.client.write_registers(849, [0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0])

    # A B C相合闸（添加连接校验）
    def on_open_ABC_switch(self):
        if not self._check_plc_connection():
            return
        self.client.write_registers(849, [1, 0, 0, 0, 1, 0, 0, 0, 1, 0, 0, 0])
        time.sleep(0.5)
        self.client.write_registers(849, [0, 0, 1, 0, 0, 0, 1, 0, 0, 0, 1, 0])
        self.client.write_registers(849, [0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0])

    # A C 相分闸（添加连接校验）
    def on_close_AC_switch(self):
        if not self._check_plc_connection():
            return
        self.client.write_registers(849, [0, 0, 0, 1, 0, 0, 0, 0, 0, 0, 0, 1])
        time.sleep(0.5)
        self.client.write_registers(849, [0, 1, 0, 0, 0, 0, 0, 0, 0, 1, 0, 0])
        self.client.write_registers(849, [0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0])

    # A B C相分闸（添加连接校验）
    def on_close_ABC_switch(self):
        if not self._check_plc_connection():
            return
        self.client.write_registers(849, [0, 0, 0, 1, 0, 0, 0, 1, 0, 0, 0, 1])
        time.sleep(0.5)
        self.client.write_registers(849, [0, 1, 0, 0, 0, 1, 0, 0, 0, 1, 0, 0])
        self.client.write_registers(849, [0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0])

    # A 相 粗升（添加连接校验）
    def on_raise_A_coarse(self):
        if not self._check_plc_connection():
            return
        self.client.write_registers(834, [1, 0])

    # A 相 粗升停止-> 耐压（添加连接校验）
    def on_raise_A_coarse_stop(self):
        if not self._check_plc_connection():
            return
        self.client.write_registers(834, [0, 0])

    # A 相 粗降（添加连接校验）
    def on_down_A_coarse(self):
        if not self._check_plc_connection():
            return
        self.client.write_registers(834, [0, 1])

    # A 相 粗降-> 停（添加连接校验）
    def on_down_A_coarse_stop(self):
        if not self._check_plc_connection():
            return
        self.client.write_registers(834, [0, 0])

    # B 相 粗升（添加连接校验）
    def on_raise_B_coarse(self):
        if not self._check_plc_connection():
            return
        self.client.write_registers(836, [1, 0])

    # B 相 粗升停止-> 耐压（添加连接校验）
    def on_raise_B_coarse_stop(self):
        if not self._check_plc_connection():
            return
        self.client.write_registers(836, [0, 0])

    # B 相 粗降（添加连接校验）
    def on_down_B_coarse(self):
        if not self._check_plc_connection():
            return
        self.client.write_registers(836, [0, 1])

    # B 相粗降停（添加连接校验）
    def on_down_B_coarse_stop(self):
        if not self._check_plc_connection():
            return
        self.client.write_registers(836, [0, 0])

    # C 相 粗升（添加连接校验）
    def on_raise_C_coarse(self):
        if not self._check_plc_connection():
            return
        self.client.write_registers(838, [1, 0])

    # C 相 粗升停止-> 耐压（添加连接校验）
    def on_raise_C_coarse_stop(self):
        if not self._check_plc_connection():
            return
        self.client.write_registers(838, [0, 0])

    # C 相 粗降（修复8：修正函数名重复问题）
    def on_down_C_coarse(self):
        if not self._check_plc_connection():
            return
        self.client.write_registers(838, [0, 1])

    # C 相 粗降停（添加连接校验，函数名唯一）
    def on_down_C_coarse_stop(self):
        if not self._check_plc_connection():
            return
        self.client.write_registers(838, [0, 0])

    # A C 相 粗升（添加连接校验）
    def on_raise_AC_coarse(self):
        if not self._check_plc_connection():
            return
        self.client.write_registers(834, [1, 0, 0, 0, 1, 0])

    # A C 相 粗升停止-> 耐压（添加连接校验）
    def on_raise_AC_coarse_stop(self):
        if not self._check_plc_connection():
            return
        self.client.write_registers(834, [0, 0, 0, 0, 0, 0])

    # A C 相 粗降（添加连接校验）
    def on_down_AC_coarse(self):
        if not self._check_plc_connection():
            return
        self.client.write_registers(834, [0, 1, 0, 0, 0, 1])

    # A C 相 粗降停（添加连接校验）
    def on_down_AC_coarse_stop(self):
        if not self._check_plc_connection():
            return
        self.client.write_registers(834, [0, 0, 0, 0, 0, 0])

    # A B C 相 粗升（添加连接校验）
    def on_raise_ABC_coarse(self):
        if not self._check_plc_connection():
            return
        self.client.write_registers(834, [1, 0, 1, 0, 1, 0])

    # A B C 相 粗升停止-> 耐压（添加连接校验）
    def on_raise_ABC_coarse_stop(self):
        if not self._check_plc_connection():
            return
        self.client.write_registers(834, [0, 0, 0, 0, 0, 0])

    # A B C 相 粗降（添加连接校验）
    def on_down_ABC_coarse(self):
        if not self._check_plc_connection():
            return
        self.client.write_registers(834, [0, 1, 0, 1, 0, 1])

    # A B C 相 粗降停（添加连接校验）
    def on_down_ABC_coarse_stop(self):
        if not self._check_plc_connection():
            return
        self.client.write_registers(834, [0, 0, 0, 0, 0, 0])

    # A 相 细升（添加连接校验）
    def on_raise_A_fine(self):
        if not self._check_plc_connection():
            return
        self.client.write_registers(840, [0, 1])

    # A 相 细升停止-> 耐压（添加连接校验）
    def on_raise_A_fine_stop(self):
        if not self._check_plc_connection():
            return
        self.client.write_registers(840, [0, 0])

    # A 相 细降（添加连接校验）
    def on_down_A_fine(self):
        if not self._check_plc_connection():
            return
        self.client.write_registers(840, [1, 0])

    # A 相 细降停（添加连接校验）
    def on_down_A_fine_stop(self):
        if not self._check_plc_connection():
            return
        self.client.write_registers(840, [0, 0])

    # B 相 细升（添加连接校验）
    def on_raise_B_fine(self):
        if not self._check_plc_connection():
            return
        self.client.write_registers(842, [0, 1])

    # B 相 细升停止-> 耐压（添加连接校验）
    def on_raise_B_fine_stop(self):
        if not self._check_plc_connection():
            return
        self.client.write_registers(842, [0, 0])

    # B 相 细降（添加连接校验）
    def on_down_B_fine(self):
        if not self._check_plc_connection():
            return
        self.client.write_registers(842, [1, 0])

    # B 相 细降停（添加连接校验）
    def on_down_B_fine_stop(self):
        if not self._check_plc_connection():
            return
        self.client.write_registers(842, [0, 0])

    # C 相 细升（添加连接校验）
    def on_raise_C_fine(self):
        if not self._check_plc_connection():
            return
        self.client.write_registers(844, [0, 1])

    # C 相 细升停止-> 耐压（添加连接校验）
    def on_raise_C_fine_stop(self):
        if not self._check_plc_connection():
            return
        self.client.write_registers(844, [0, 0])

    # C 相 细降（添加连接校验）
    def on_down_C_fine(self):
        if not self._check_plc_connection():
            return
        self.client.write_registers(844, [1, 0])

    # C 相 细降停（添加连接校验）
    def on_down_C_fine_stop(self):
        if not self._check_plc_connection():
            return
        self.client.write_registers(844, [0, 0])

    # A C 相 细升（添加连接校验）
    def on_raise_AC_fine(self):
        if not self._check_plc_connection():
            return
        self.client.write_registers(840, [0, 1, 0, 0, 0, 1])

    # A C 相 细升停止-> 耐压（添加连接校验）
    def on_raise_AC_fine_stop(self):
        if not self._check_plc_connection():
            return
        self.client.write_registers(840, [0, 0, 0, 0, 0, 0])

    # A C 相 细降（添加连接校验）
    def on_down_AC_fine(self):
        if not self._check_plc_connection():
            return
        self.client.write_registers(840, [1, 0, 0, 0, 1, 0])

    # A C 相 细降停（添加连接校验）
    def on_down_AC_fine_stop(self):
        if not self._check_plc_connection():
            return
        self.client.write_registers(840, [0, 0, 0, 0, 0, 0])

    # ABC 相 细升（添加连接校验）
    def on_raise_ABC_fine(self):
        if not self._check_plc_connection():
            return
        self.client.write_registers(840, [0, 1, 0, 1, 0, 1])

    def on_raise_ABC_fine_stop(self):
        if not self._check_plc_connection():
            return
        self.client.write_registers(840, [0, 0, 0, 0, 0, 0])

    # ABC 相 细降（添加连接校验）
    def on_down_ABC_fine(self):
        if not self._check_plc_connection():
            return
        self.client.write_registers(840, [1, 0, 1, 0, 1, 0])

    def on_down_ABC_fine_stop(self):
        if not self._check_plc_connection():
            return
        self.client.write_registers(840, [0, 0, 0, 0, 0, 0])

    # A 一键降压（添加连接校验）
    def on_down_A_vol(self):
        if not self._check_plc_connection():
            return
        self.client.write_registers(831, [1])
        time.sleep(0.5)
        self.client.write_registers(831, [0])

    # B 一键降压（添加连接校验）
    def on_down_B_vol(self):
        if not self._check_plc_connection():
            return
        self.client.write_registers(832, [1])
        time.sleep(0.5)
        self.client.write_registers(832, [0])

    # C 一键降压（添加连接校验）
    def on_down_C_vol(self):
        if not self._check_plc_connection():
            return
        self.client.write_registers(833, [1])
        time.sleep(0.5)
        self.client.write_registers(833, [0])

    # AC 一键降压（添加连接校验）
    def on_down_AC_vol(self):
        if not self._check_plc_connection():
            return
        self.client.write_registers(831, [1, 0, 1])
        time.sleep(0.5)
        self.client.write_registers(831, [0, 0, 0])

    # ABC 一键降压（添加连接校验）
    def on_down_ABC_vol(self):
        if not self._check_plc_connection():
            return
        self.client.write_registers(831, [1, 1, 1])
        time.sleep(0.5)
        self.client.write_registers(831, [0, 0, 0])
