from project.xmrl_1500.xmrl_1500 import Xmrl1500Namespace
from project.hgq_1250.hgq_1250 import Hgq1250Namespace

from project.dldq.dldq_plc import DldqPlcNamespace
from project.dldq.dldq_loadbox import DldqLoadBoxNamespace
from project.dldq.dldq_calibration import DldqCalibrationNamespace
from project.dldq.dldq_power import DldqPowerNamespace


def register_namespaces(socketio):
    """注册所有命名空间"""
    socketio.on_namespace(Xmrl1500Namespace("/xmrl_1500"))  # 厦门日立 1500kV 服务
    socketio.on_namespace(Hgq1250Namespace("/hgq_1250"))  # 互感器 1250kV 服务

    socketio.on_namespace(DldqPlcNamespace("/dldq_plc"))
    socketio.on_namespace(DldqCalibrationNamespace("/dldq_calibration"))
    socketio.on_namespace(DldqPowerNamespace("/dldq_power"))  # 电力电器 plc 服务
    socketio.on_namespace(DldqLoadBoxNamespace("/dldq_loadbox"))  # 电力电器 plc 服务
