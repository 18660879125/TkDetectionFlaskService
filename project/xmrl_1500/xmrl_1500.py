# 厦门日立1500kV绝缘件设备服务
# 连接设备 plc 、局放仪、峰值表、

# 1. 服务启动的时候，就要连接 plc ，如果连接不上，就会报错！！！直接在日志中打印错误信息
# 2. 试验分为耐压试验、局放试验等，其中耐压试验和局放试验分别包含自动模式和手动模式
# 5. 耐压局放试验手动模式
# 6. 耐压局放试验自动模式


from collections import deque
from flask_socketio import Namespace, emit
from project.xmrl_1500.xmrl_1500_plc import Xmrl1500Plc
from utils.logger_config import setup_logger
from flask import request

logger = setup_logger("xmrl_1500")


class Xmrl1500Namespace(Namespace):
    def __init__(self, namespace):
        super().__init__(namespace)
        self.name = "厦门日立 1500kV 服务"

        self.connected_clients = set()  # 连接的客户端集合
        self.device_controller = None  # 控制设备的客户端

        # 试验信息
        self.test_info = {
            "auto_status": False,  # 自动状态 自动 True 手动 False
            "test_status": False,  # 试验状态 实验中 True 结束 False
            "now_test": False,  # 当前设备进行的试验
        }

        self.plc = None  # plc 服务

    def on_connect(self):
        client_id = request.sid
        self.connected_clients.add(client_id)
        logger.info(
            f"客户端 {client_id} 已连接，当前连接数: {len(self.connected_clients)}"
        )

        connection_status = {
            "client_id": client_id,
            "connected_count": len(self.connected_clients),
            "test_info": self.test_info,
        }
        emit("connection_status", connection_status)

        self.on_begin_read_data()

    def on_disconnect(self):
        client_id = request.sid
        if client_id in self.connected_clients:
            self.connected_clients.remove(client_id)

        if self.device_controller == client_id:
            self.device_controller = None
            logger.info(f"设备控制器 {client_id} 断开连接，已释放设备控制权")
            emit("device_control_released", broadcast=True)

        logger.info(
            f"客户端 {client_id} 已断开连接，当前连接数: {len(self.connected_clients)}"
        )

    def send_plc_data(self, data):
        """PLC数据回调函数，将数据发送到前端"""
        emit("plc_data", data, broadcast=True)

    # 耐压局放试验的手动测试模式
    def on_begin_read_data(self):
        self.plc = Xmrl1500Plc(host="192.168.2.1", port=502)
        plc_connect = self.plc.connect()
        if not plc_connect:
            emit("error", {"status": "plc", "message": "plc连接失败"})
        else:
            self.plc.set_data_callback(self.send_plc_data)
            self.plc.read_data()

    # 耐压局放试验的自动测试模式
    def on_withstand_auto_test(self, data):
        print("测试")
