from flask_socketio import Namespace, emit
from project.hgq_1250.hgq_1250_cal import Hgq1250Cal
from project.hgq_1250.hgq_1250_load import Hgq1250LoadBox
from project.hgq_1250.hgq_1250_peak import Hgq1250Peak
from project.hgq_1250.hgq_1250_plc import Hgq1250Plc
from project.hgq_1250.hgq_1250_tem import Hgq1250Tem
from flask import request
from application import hgq1250_logger
from db import device_log


class Hgq1250Namespace(Namespace):
    def __init__(self, namespace):
        super().__init__(namespace)
        self.name = "互感器 1250kV 服务"

        self.connected_clients = set()  # 连接的客户端集合
        self.device_controller = None  # 控制设备的客户端
        self.transformer_id = None  # 目前试验的互感器编号
        self.test_model = "误差试验"  # 试验模式，误差试验、耐压试验等
        self.coil_id = None  # 目前试验的绕组
        self.load_status = None  # 目前测试的负荷状态 满载或者轻载
        # 试验信息
        self.test_info = {
            "auto_status": False,  # 自动状态 自动 True 手动 False
            "test_status": False,  # 试验状态 实验中 True 结束 False
            "now_test": False,  # 当前设备进行的试验
        }

        self.calibration: Hgq1250Cal | None = None  # 校验仪服务
        self.plc = Hgq1250Plc()  # plc 服务
        self.temperature = Hgq1250Tem()  # 温度传感器服务
        self.peak = Hgq1250Peak()  # 峰值表服务
        self.loadbox = None  # 负荷箱服务
        self.discharge = None  # 局放仪服务

        # 全量的,该互感器所有的数据
        self.transformer_mistake_info = {}

    def on_connect(self):
        client_id = request.sid
        self.connected_clients.add(client_id)

        # 连接后的状态
        connection_status = {
            "client_id": client_id,
            "connected_count": len(self.connected_clients),
            "test_info": self.test_info,
        }
        emit("connection_status", connection_status)

        hgq1250_logger.info(
            f"客户端 {client_id} 已连接，当前连接数: {len(self.connected_clients)}"
        )

    def on_disconnect(self):
        client_id = request.sid
        if client_id in self.connected_clients:
            self.connected_clients.remove(client_id)

        if self.device_controller == client_id:
            self.device_controller = None
            hgq1250_logger.info(f"设备控制器 {client_id} 断开连接，已释放设备控制权")
            self.emit("device_control_released", broadcast=True)

        hgq1250_logger.info(
            f"客户端 {client_id} 断开连接，当前连接数: {len(self.connected_clients)}"
        )

    # ==================== 通用设备读取 ====================
    def on_read_all_device(self, data=None):
        client_id = request.sid

        try:
            self.on_read_plc_data()
        except Exception as e:
            err_msg = f"客户端{client_id}读取PLC失败：{str(e)[:100]}"
            self.push_device_log(level="ERROR", msg=err_msg, client_id=client_id)

        try:
            self.on_read_temperature_data()
        except Exception as e:
            err_msg = f"客户端{client_id}读取温度传感器失败：{str(e)[:100]}"
            self.push_device_log(level="ERROR", msg=err_msg, client_id=client_id)

    def on_read_plc_data(self):
        self.plc.set_data_callback(self.send_plc_data)
        self.plc.read_data()

    def on_read_temperature_data(self):
        self.temperature.set_data_callback(self.send_temperature_data)
        self.temperature.read_data()

    # ==================== 数据回调函数（推送前端） ====================
    def send_plc_data(self, data):
        self.emit("plc_data", data)

    def send_temperature_data(self, data):
        self.emit("temperature_data", data)

    def send_peak_data(self, data):
        self.emit("peak_data", data)

    def send_calibration_data(self, data):
        self.emit("calibration_data", data)

    # ==================== 校验仪 ====================
    def init_calibration(self):
        if self.calibration is None:
            self.calibration = Hgq1250Cal()
            self.calibration.set_data_callback(self.send_calibration_data)

    def on_read_calibration_data(self, data):
        client_id = request.sid
        hgq1250_logger.info(f"客户端 {client_id} 请求读取校验仪数据")
        try:
            # 初始化校验仪+绑定回调
            self.init_calibration()
            # 下发指令并启动读取线程
            self.calibration.send_calibration_commands(data)
            emit(
                "calibration_status",
                {"code": "SUCCESS", "message": "校验仪指令下发成功，数据读取中"},
            )
        except Exception as e:
            err_msg = str(e)[:100]
            hgq1250_logger.error(f"客户端 {client_id} {err_msg}")
            emit("device_error", {"device": "calibration", "message": err_msg})

    # ==================== 负荷箱 ====================
    def send_loadbox_order(self, data):
        """
        负荷箱指令下发入口（适配重构后的Hgq1250LoadBox）
        流程：实例化/重连 → 批量下发指令 → 结果反馈
        """
        client_id = request.sid
        load_orders = data.get("loadbox", [])
        if not load_orders:
            self.push_device_log(level="ERROR", msg="未获取到负荷箱指令数据")
            return

        try:
            # 懒加载初始化负荷箱实例
            if self.loadbox is None:
                self.loadbox = Hgq1250LoadBox()

            # 连接/重连设备
            if not self.loadbox.is_connected:
                connect_res = (
                    self.loadbox.connect()
                    if self.loadbox.sock is None
                    else self.loadbox.reconnect()
                )
                if not connect_res:
                    err_msg = "负荷箱连接/重连失败"
                    hgq1250_logger.error(f"客户端{client_id} {err_msg}")
                    emit("device_error", {"device": "loadbox", "message": err_msg})
                    return

            # 核心：批量下发指令
            result = self.loadbox.send_load_commands_batch(load_orders)
            # 推送执行结果到前端
            emit("loadbox_status", result, to=client_id)
            hgq1250_logger.info(f"客户端{client_id} 负荷箱指令下发完成，结果：{result}")

        except Exception as e:
            err_msg = f"负荷箱指令执行异常：{str(e)[:100]}"
            hgq1250_logger.error(f"客户端{client_id} {err_msg}")
            emit("device_error", {"device": "loadbox", "message": err_msg})

    # ==================== 核心:开启误差试验 ，判断是 电压、电流、单相、三相、自动、手动等 ====================
    def on_mistake_experiment_begin(self, data):
        client_id = self.acquire_device_control()
        if client_id is None:
            return

        transformer_id = data.get("transformerId")

        if not self.validate_transformer_id(transformer_id):
            return

        self.test_info.update(
            {"auto_status": False, "test_status": True, "now_test": "误差手动试验"}
        )

        self.transformer_id = transformer_id
        self.test_model = "误差试验"
        self.transformer_mistake_info = data
        self.load_status = data.get("loadStatus")
        self.coil_id = data.get("coilValue")

        self.push_device_log(
            level="INFO",
            msg=f"客户端{client_id}启动手动误差试验，互感器ID：{transformer_id}",
        )
        # 先发负荷箱，再发校验仪，按这个流程下发指令
        try:
            # 第一步：下发负荷箱指令（已适配新代码）
            self.send_loadbox_order(data)

            # 第二步：下发校验仪指令
            coil_config = data["coilList"][data["coilValue"]]["calibration"]
            voltage_param = coil_config["twoVoltage"]
            cal_order = {"voltage": voltage_param}
            self.execute_calibration_command(cal_order)

            # 推送试验运行状态
            emit(
                "test_status",
                {
                    "status": "running",
                    "type": "误差手动试验",
                    "transformer_id": transformer_id,
                },
                broadcast=True,
            )
        except Exception as e:
            self.push_device_log(
                level="ERROR",
                msg=f"手动试验执行失败：{str(e)[:100]}",
            )
            self.reset_test_status()

    def execute_calibration_command(self, order: dict):
        """
        核心增强：支持参数切换时 停止旧线程 → 重置连接 → 下发新指令 → 启动新线程
        :param order: 校验仪配置参数（包含voltage字段）
        """
        # 初始化校验仪实例（懒加载）
        self.init_calibration()

        # ===================== 核心逻辑：停止旧线程 =====================
        hgq1250_logger.info(
            f"[{self.calibration.name}] 检测到新参数，准备停止旧读取线程"
        )
        self.calibration.stop_read_thread()
        hgq1250_logger.info(f"[{self.calibration.name}] 旧线程已安全停止")

        # ===================== 可选：断开旧连接，使用新参数重连 =====================
        # 适用场景：IP/端口/通信参数变更，必须重建连接；仅电压参数变更可注释此段
        try:
            self.calibration.disconnect()
            hgq1250_logger.info(f"[{self.calibration.name}] 旧连接已断开，准备重连")
            self.calibration.connect()
            hgq1250_logger.info(f"[{self.calibration.name}] 重连成功")
        except Exception as e:
            err_msg = f"校验仪重连失败, {str(e)[:100]}"
            hgq1250_logger.error(err_msg)
            raise Exception(err_msg) from e

        # ===================== 下发新指令 + 启动新线程 =====================
        try:
            # 调用校验仪专属方法：下发协议指令，自动启动新读取线程
            self.calibration.send_calibration_commands(order)
            hgq1250_logger.info(
                f"[{self.calibration.name}] 新指令下发完成，新读取线程已启动"
            )
        except Exception as e:
            err_msg = f"下发校验仪指令失败：{str(e)[:100]}"
            hgq1250_logger.error(err_msg)
            raise Exception(err_msg) from e

    # # 误差手动试验，三相测试
    # def on_mistake_handle_three_test(self, data):
    #     pass

    # # 误差自动试验，需要连接设备，并且下发指令，来实现自动试验
    # def on_mistake_auto_test(self, data):
    #     """接收来自客户端的“auto_test”事件及参数，并开始自动测试"""

    #     # 检查是否有其他客户端正在控制设备
    #     client_id = self.acquire_device_control()
    #     if client_id is None:
    #         return

    #     # 设置当前客户端为设备控制器
    #     self.device_controller = client_id

    #     self.withstand_voltage = data.get("insulationWithstandValue", 0)
    #     self.withstand_time = data.get("insulationWithstandTime", 5)
    #     self.discharge_voltage = data.get("insulationDischargeValue", 0)
    #     self.discharge_time = data.get("insulationDischargeTime", 5)

    #     # 清空局放数据列表、清空plc电压及时间列表

    #     if self.discharge:
    #         self.discharge.reset()
    #     if self.plc:
    #         self.plc.reset()

    #     self.auto_tag = True
    #     self.is_raising_voltage = False  # 重置升压状态
    #     self.plc.send_plc_order("openSwitch")  # 合闸

    #     # 广播设备控制权变更
    #     emit("device_control_acquired", {"controller_id": client_id}, broadcast=True)

    # # 误差试验中对于校验仪数据的处理，根据当前要读取的点位及点位范围
    # def process_calibration_data_point(self):
    #     """根据校验仪数据点位处理"""
    #     # 首先我得知道当前做的是哪个互感器的，知道它的id 记录一下。

    # # 误差实验中自动实验对于校验仪数据的处理及plc 指令的下发
    # def process_calibration_data_for_plc(self, cal_data):
    #     """根据校验仪数据处理PLC指令"""
    #     # 示例逻辑：根据校验仪数据决定是否给PLC下发指令
    #     # 你可以根据实际业务需求修改这里的逻辑
    #     percentage = cal_data.get("percentage", "")
    #     ratio = cal_data.get("ratio", "")
    #     angle = cal_data.get("angle", "")
    #     voltage = cal_data.get("voltage", "")
    #     current = cal_data.get("current", "")
    #     frequency = cal_data.get("frequency", "")

    #     # 示例：如果校验仪数据显示电压超过某个值，给PLC下发指令
    #     try:
    #         voltage_value = float(voltage.strip()) if voltage.strip() else 0
    #         if voltage_value > 1000:  # 假设电压超过1000V时需要调整PLC
    #             hgq1250_logger.info(
    #                 f"校验仪电压过高 ({voltage_value}V)，给PLC下发调整指令"
    #             )
    #             # self.plc.send_plc_order("adjustVoltage")  # 根据实际PLC指令修改
    #     except ValueError:
    #         hgq1250_logger.warning(f"无法解析校验仪电压数据: {voltage}")

    # def acquire_device_control(self):
    #     """获取设备控制权限，检查是否有其他客户端正在控制设备"""
    #     client_id = request.sid  # 获取发起请求的客户端ID

    #     if self.device_controller and self.device_controller != client_id:
    #         # 如果有其他客户端正在控制，拒绝当前请求
    #         print("设备正在被其他客户端控制")
    #         emit("device_busy", {"message": "设备正在被其他客户端控制"}, to=request.sid)
    #         return None

    #     # 设置当前客户端为设备控制器
    #     self.device_controller = client_id
    #     return client_id

    # # 给校验仪发送数据
    # def send_calibration_order(self, data):
    #     """校验仪数据回调函数，将数据发送到前端"""
    #     self.emit("calibration_data", data)

    #     percentage_str = data.get("percentage", "")
    #     try:
    #         # 移除可能的符号并转换为浮点数
    #         percentage_value = float(percentage_str.replace("+", "").replace("-", ""))
    #         if 75 <= percentage_value <= 85:
    #             self.update_mistake_table_with_calibration_data(data, "80%")
    #         elif 95 <= percentage_value <= 105:
    #             self.update_mistake_table_with_calibration_data(data, "100%")
    #         elif 115 <= percentage_value <= 125:
    #             self.update_mistake_table_with_calibration_data(data, "120%")

    #     except ValueError:
    #         # 如果无法解析percentage，则忽略
    #         pass

    #     if self.test_info.get("auto_status", False) and self.plc:
    #         self.process_calibration_data_for_plc(data)

    # def on_send_calibration_order(self, data):
    #     """接收来自客户端的“send_calibration_order”事件及参数，并开始校准"""

    #     client_id = self.acquire_device_control()
    #     if client_id is None:
    #         return

    #     self.send_calibration_order(data["calibrationInfo"])

    # # 给校验仪发送指令
    # def send_calibration_order(self, data):
    #     # 校验仪服务
    #     if self.calibration is None:
    #         self.calibration = Hgq1250Cal()
    #         cal_connect = self.calibration.connect()
    #         if not cal_connect:
    #             self.emit(
    #                 "error", {"status": "calibration", "message": "校验仪连接失败"}
    #             )
    #         else:
    #             self.calibration.set_data_callback(self.send_calibration_data)
    #             self.calibration.read_data(data)

    #     elif not self.calibration.is_connected:
    #         cal_reconnect = self.calibration.reconnect()
    #         if not cal_reconnect:
    #             self.emit(
    #                 "error", {"status": "calibration", "message": "校验仪连接失败"}
    #             )
    #         else:
    #             self.calibration.set_data_callback(self.send_calibration_data)
    #             self.calibration.read_data(data)
    #     else:
    #         # 实例存在且已连接，直接发送数据
    #         self.calibration.read_data(data)

    # # 给负荷箱发送指令
    # def send_loadbox_order(self, data):
    #     # 负荷箱服务
    #     if self.loadbox is None:
    #         # 实例不存在，创建新实例并连接
    #         self.loadbox = Hgq1250LoadBox()
    #         loadbox_connect = self.loadbox.connect()
    #         if not loadbox_connect:
    #             emit("error", {"status": "loadbox", "message": "负荷箱连接失败"})
    #         else:
    #             self.loadbox.send_load_commands_batch(data["loadbox"])
    #     elif not self.loadbox.is_connected:
    #         # 实例存在但未连接，尝试重连
    #         load_reconnect = self.loadbox.reconnect()
    #         if not load_reconnect:
    #             emit("error", {"status": "loadbox", "message": "负荷箱连接失败"})
    #         else:
    #             self.loadbox.send_load_commands_batch(data["loadbox"])
    #     else:
    #         # 实例存在且已连接，直接发送数据
    #         self.loadbox.send_load_commands_batch(data["loadbox"])

    # def validate_transformer_id(self, transformer_id):
    #     """
    #     校验传入的 transformer_id 是否允许执行试验
    #     如果当前已有试验进行中且 ID 不匹配，则返回 False 并发送错误消息
    #     否则返回 True
    #     """
    #     if self.transformer_id and self.transformer_id != transformer_id:
    #         self.emit(
    #             "error",
    #             {
    #                 "status": "transformer",
    #                 "message": f"当前设备正在试验互感器 {self.transformer_id}，不能切换到 {transformer_id}",
    #             },
    #         )
    #         return False
    #     return True

    # def update_mistake_table_with_calibration_data(
    #     self, calibration_data, target_percentage
    # ):
    #     """使用校验仪数据更新指定百分比点的误差表格"""
    #     ratio = calibration_data.get("ratio", "")
    #     angle = calibration_data.get("angle", "")

    #     # 增量更新表格数据使用

    # def update_mistake_table_with_calibration_data(
    #     self, calibration_data, target_percentage
    # ):
    #     """使用校验仪数据更新指定百分比点的误差表格"""
    #     ratio = calibration_data.get("ratio", "")
    #     angle = calibration_data.get("angle", "")

    #     table = self.transformer_mistake_info["coilList"][
    #         self.transformer_mistake_info["coilValue"]
    #     ]["table"]

    #     if self.transformer_mistake_info["loadStatus"] == "full":
    #         table_to_update = table[:2]
    #     else:
    #         table_to_update = table[-2:]

    #     for row in table_to_update:
    #         if "比差" in row.get("param", ""):
    #             if target_percentage in row:
    #                 row[target_percentage] = ratio
    #         elif "角差" in row.get("param", ""):
    #             if target_percentage in row:
    #                 row[target_percentage] = angle

    #     transformer_info = {
    #         "transformerId": self.transformer_id,
    #         "coilList": self.transformer_mistake_info["coilList"],
    #     }

    #     print("数据为:::", transformer_info)

    #     # # 发送更新后的表格到前端
    #     self.emit("mistake_table", self.transformer_mistake_info)
    #     # logger.info(
    #     #     f"已更新误差表格: 百分比={target_percentage}, 比差={ratio}, 角差={angle}"
    #     # )

    # ==================== 工具方法：封装复用逻辑 ====================
    def acquire_device_control(self):
        """设备互斥控制，防止多客户端同时操作"""
        client_id = request.sid
        if self.device_controller and self.device_controller != client_id:
            emit("device_busy", {"message": "设备已被其他客户端控制"}, to=client_id)
            return None
        self.device_controller = client_id
        return client_id

    def validate_transformer_id(self, transformer_id):
        """校验设备是否被占用"""
        if self.transformer_id and self.transformer_id != transformer_id:
            emit(
                "error",
                {
                    "status": "transformer",
                    "message": f"当前试验互感器：{self.transformer_id}，禁止切换至：{transformer_id}",
                },
            )
            return False
        return True

    def push_device_log(
        self,
        level: str,  # ;
        msg: str,
        data: dict = None,
        device_id: int = None,
        client_id: str = None,
    ):
        """
        统一设备日志处理：终端打印 + 数据库入库 + 前端推送
        :param level: 日志级别 INFO/ERROR/ORDER
        :param device: 设备名称
        :param msg: 日志描述信息
        :param data: 附加数据, 设备下发指令等
        :param device_id: 设备ID
        """

        if level == "INFO":
            hgq1250_logger.info(msg)
            emit("device_log", {"type": level, "message": msg})
            device_log.create_device_info_log(
                transformer_id=self.transformer_id,
                test_model=self.test_model,
                log_msg=msg,
            )
        elif level == "ERROR":
            hgq1250_logger.error(msg)
            emit("device_log", {"type": level, "message": msg})
            device_log.create_device_error_log(
                transformer_id=self.transformer_id,
                test_model=self.test_model,
                log_msg=msg,
            )
        elif level == "ORDER":
            hgq1250_logger.info(msg)
