# 汉测的负荷箱1 100/√3、2 100/√3、3 100/√3、4 100/3、5 100
import time
from typing import Optional
import socket
from utils.base_device import BaseDevice
from application import hgq1250_logger


class Hgq1250LoadBox(BaseDevice):
    def __init__(self, host: str = "192.168.1.253", port: int = 1031):
        super().__init__(name="互感器 1250kV 负荷箱", read_interval=1.0)

        self.loadbox_ids = {
            1: 1972966657997373449,
            2: 1972172342661349377,
            3: 1976198126110666753,
            4: 1976198630467334146,
            5: 1976198682522841090,
        }

        self.host = host
        self.port = port

        self.sock: Optional[socket.socket] = None  # Socket for communication

    #  校验仪连接服务
    def connect(self) -> bool:

        with self.thread_lock:
            # 已有有效连接，直接返回
            if self.sock and self.is_connected:
                return True

            try:
                # 创建TCP流式套接字
                self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                self.sock.settimeout(3)
                self.sock.connect((self.host, self.port))

                self.is_connected = True
                hgq1250_logger.info(f"[{self.name}] 连接成功: {self.host}:{self.port}")
                return True
            except Exception as e:
                err_msg = f"连接失败: {str(e)[:100]}"
                hgq1250_logger.error(f"[{self.name}] {err_msg}")
                self.is_connected = False
                # 清理失效套接字
                if self.sock:
                    self.sock.close()
                    self.sock = None
                return False

    # 断开连接
    def disconnect(self):
        """实现基类断开方法，安全释放资源"""
        with self.thread_lock:
            # 停止基类管理的线程（负荷箱无读取线程，兼容规范）
            self.stop_read_thread()
            # 关闭并释放套接字
            if self.sock:
                try:
                    self.sock.close()
                except Exception as e:
                    hgq1250_logger.warning(
                        f"[{self.name}] 关闭套接字异常: {str(e)[:80]}"
                    )
                finally:
                    self.sock = None
            self.is_connected = False
            hgq1250_logger.info(f"[{self.name}] 已断开连接")

    def read_once(self) -> Optional[dict]:
        """
        实现基类抽象方法
        负荷箱为指令下发型设备，无主动上报数据，返回空字典兼容规范
        """
        return {}

    # ==================== 核心业务：负荷箱指令下发 ====================
    def send_load_commands_batch(self, orders):
        """
        批量发送负荷箱指令（线程安全）
        :param orders: 指令数组，每个元素包含 boxNumber、loads
        :return: 指令执行汇总结果
        """
        with self.thread_lock:
            # 参数格式校验
            if not isinstance(orders, list):
                err_msg = "输入参数必须为数组格式"
                hgq1250_logger.error(f"[{self.name}] {err_msg}")
                return {"status": "error", "message": err_msg}

            # 连接状态校验
            if not self.is_connected or not self.sock:
                err_msg = "设备未连接，无法下发指令"
                hgq1250_logger.error(f"[{self.name}] {err_msg}")
                return {"status": "error", "message": err_msg}

            results = []
            success_count = 0
            failed_count = 0

            for idx, order in enumerate(orders, start=1):
                hgq1250_logger.info(f"[{self.name}] 下发第 {idx}/{len(orders)} 条指令")
                # 执行单条指令
                res = self.send_single_load_command(order)
                results.append(res)

                if res["status"] == "success":
                    success_count += 1
                else:
                    failed_count += 1

                # 指令间隔，避免通信拥堵
                time.sleep(2)

            # 汇总执行结果
            summary = {
                "status": "success" if failed_count == 0 else "partial_fail",
                "total": len(orders),
                "success": success_count,
                "failed": failed_count,
                "details": results,
            }
            hgq1250_logger.info(f"[{self.name}] 批量指令执行完成: {summary}")
            return summary

    def send_single_load_command(self, order):
        """
        下发单条负荷箱指令，协议逻辑完全保留原逻辑
        :param order: {"boxNumber": int, "loads": list[str]}
        :return: 指令执行结果
        """
        # 基础参数校验
        required_keys = ["boxNumber", "loads"]
        if not all(key in order for key in required_keys):
            err_msg = "指令缺失必填参数：boxNumber/loads"
            hgq1250_logger.error(f"[{self.name}] {err_msg}")
            return {"status": "error", "message": err_msg}

        box_number = order["boxNumber"]
        loads = order["loads"]

        # 映射设备地址（保留原逻辑：3号箱地址为00，特殊标记注释）
        address_map = {1: "01", 2: "02", 3: "00", 4: "03", 5: "04"}
        device_address = address_map.get(box_number, "00")
        if box_number == 3:
            hgq1250_logger.warning(f"[{self.name}] 3号负荷箱使用特殊地址: 00")

        # 负荷值映射计算（保留原计算逻辑）
        load_map = {
            "0": 0,
            "1.25": 1,
            "2.5": 10,
            "5": 100,
            "10": 1000,
            "20": 10000,
            "40": 100000,
            "80_1": 1000000,
            "80_2": 10000000,
        }
        result = 0
        for load in loads:
            result += load_map.get(load, 0)

        # 协议数据拼接：二进制转十六进制
        bin_str = str(result).zfill(8)
        hex_result = hex(int(bin_str, 2))[2:].upper().zfill(2)
        # 完整通信帧格式
        frame = f"21BB30{hex_result}46{device_address}"

        try:
            # 十六进制转字节流并发送
            send_data = bytes.fromhex(frame)
            self.sock.send(send_data)
            hgq1250_logger.info(f"[{self.name}] 指令下发成功，帧数据: {frame}")
            return {"status": "success", "frame": frame, "box_number": box_number}
        except Exception as e:
            err_msg = f"数据发送失败: {str(e)[:100]}"
            hgq1250_logger.error(f"[{self.name}] {err_msg}")
            return {"status": "error", "message": err_msg, "box_number": box_number}
