# 丹迪克 电压电流负载箱 通讯协议
from typing import Any, Dict
from flask import request
from flask_socketio import Namespace, emit
import serial
from utils.index import get_ddk_current_load_command, get_ddk_voltage_load_command
from utils.serial_manager import serial_manager
from application import dldq_logger


# 常量定义
SERIAL_CONFIG_DDK_LOAD_BOX = {
    "port": "COM1",
    "baudrate": 9600,
    "owner": "load_box",
}
SERIAL_ERROR_MAP = {
    "FileNotFoundError": "串口不存在或连接失败",
    "PermissionError": "串口已被占用或无访问权限",
}


# 丹迪克电压、电流等负载箱通用协议
class DldqLoadBoxNamespace(Namespace):
    def on_connect(self) -> None:
        """客户端连接回调"""
        dldq_logger.info(f"客户端已连接，连接丹迪克负载箱服务: {request.sid}")

    def on_disconnect(self) -> None:
        """客户端断开连接回调"""
        dldq_logger.info(f"客户端已断开: {request.sid}")
        # serial_manager.close_serial(SERIAL_CONFIG_DDK_LOAD_BOX["owner"])

    def on_voltage_load(self, data: Dict[str, Any]) -> None:
        """处理电压负荷箱控制指令"""
        self._handle_load_command(data, "voltage")

    def on_current_load(self, data: Dict[str, Any]) -> None:
        """处理电流负荷箱控制指令"""
        self._handle_load_command(data, "current")

    def _handle_load_command(self, data: Dict[str, Any], load_type: str) -> None:
        """统一处理负载箱指令（减少冗余）"""
        # 验证指令
        if load_type == "voltage":
            is_valid, result = get_ddk_voltage_load_command(data, 65)
            error_prefix = "电压负荷箱"
        else:
            is_valid, result = get_ddk_current_load_command(data, 66)
            error_prefix = "电流负荷箱"

        if not is_valid:
            error_message = f"{error_prefix}指令下发异常: {result}"
            # ✅ 修改：error事件返回字典格式 {"message": 错误信息}
            self.emit("error", {"message": error_message})
            # create_device_error_log(data, error_message)
            return

        # 统一通过串口管理器操作
        self.operate_serial(result, data, error_prefix)

    def operate_serial(
        self, order: str | bytes, data: Dict[str, Any], prefix: str
    ) -> None:
        """
        统一串口操作逻辑（通过管理器）

        Args:
            order: 要发送的指令（16进制字符串/bytes）
            data: 原始指令数据（用于日志）
            prefix: 日志/提示信息前缀（如"电压负荷箱"）
        """
        try:
            # 1. 打开串口
            if not serial_manager.open_serial(
                port=SERIAL_CONFIG_DDK_LOAD_BOX["port"],
                baudrate=SERIAL_CONFIG_DDK_LOAD_BOX["baudrate"],
                owner=SERIAL_CONFIG_DDK_LOAD_BOX["owner"],
            ):
                error_msg = "串口占用中或打开失败，请稍后重试"
                # ✅ 修改：error事件返回字典格式
                self.emit("error", {"message": error_msg})
                return

            # 2. 处理指令格式
            if isinstance(order, str):
                send_data = bytes.fromhex(order)
            else:
                send_data = order

            # 3. 发送指令
            if not serial_manager.write_data(
                send_data, SERIAL_CONFIG_DDK_LOAD_BOX["owner"]
            ):
                error_msg = f"{prefix}指令发送失败"
                # ✅ 修改：error事件返回字典格式
                self.emit("error", {"message": error_msg})
                return

            # 4. 发送成功反馈
            success_msg = f"{prefix}发送成功: {send_data.hex().upper()}"
            dldq_logger.info(success_msg)
            # create_device_success_log(data, success_msg)
            self.emit("success", success_msg)

        except serial.SerialException as e:
            # 细分串口异常类型
            error_msg = SERIAL_ERROR_MAP.get(
                type(e).__name__, f"{prefix}串口通信异常: {str(e)}"
            )
            dldq_logger.error(error_msg)
            # create_device_error_log(data, error_msg)
            # ✅ 修改：error事件返回字典格式
            self.emit("error", {"message": error_msg})
        except Exception as e:
            error_msg = f"{prefix}未预期错误: {str(e)}"
            dldq_logger.error(error_msg)
            # create_device_error_log(data, error_msg)
            # ✅ 修改：error事件返回字典格式
            self.emit("error", {"message": error_msg})
        finally:
            # 释放串口资源
            serial_manager.close_serial(SERIAL_CONFIG_DDK_LOAD_BOX["owner"])
