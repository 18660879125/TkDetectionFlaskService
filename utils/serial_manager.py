import serial
import threading
import logging
from typing import Optional

logger = logging.getLogger(__name__)


class SerialManager:
    """全局串口管理器（单例模式）"""

    _instance = None
    _lock = threading.Lock()  # 类级锁，保证单例创建安全
    _serial_lock = threading.Lock()  # 串口操作互斥锁，保证同一时间只有一个操作

    def __new__(cls):
        """单例模式：确保全局只有一个串口管理器实例"""
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    cls._instance = super().__new__(cls)
                    cls._instance.serial_client: Optional[serial.Serial] = None
                    cls._instance.current_owner = (
                        None  # 记录当前串口占用者（如 "load_box" / "power"）
                    )
                    cls._instance.is_running = (
                        False  # 标记是否有持续读取任务（如电源的线程）
                    )
        return cls._instance

    def open_serial(
        self, port: str = "COM1", baudrate: int = 9600, owner: str = ""
    ) -> bool:
        """
        打开串口（带互斥和状态检查）
        :param port: 串口名
        :param baudrate: 波特率
        :param owner: 占用者标识（如 "load_box" / "power"）
        :return: 是否打开成功
        """
        with self._serial_lock:
            # 1. 如果串口已打开，检查占用者
            if self.serial_client and self.serial_client.is_open:
                if self.current_owner != owner and not self.is_running:
                    # 非当前占用者且无持续任务，先关闭原有连接
                    logger.warning(
                        f"串口已被 {self.current_owner} 占用，正在释放并重新分配给 {owner}"
                    )
                    self.serial_client.close()
                elif self.is_running:
                    # 有持续读取线程（如电源），拒绝其他操作
                    logger.error(
                        f"串口被 {self.current_owner} 的持续任务占用，无法切换"
                    )
                    return False

            # 2. 重新打开串口
            try:
                self.serial_client = serial.Serial(
                    port=port,
                    baudrate=baudrate,
                    bytesize=8,
                    parity="N",
                    stopbits=1,
                    timeout=3,  # 默认超时，可根据业务调整
                )
                self.current_owner = owner
                logger.info(f"串口 {port} 已打开，当前占用者：{owner}")
                return True
            except serial.SerialException as e:
                logger.error(f"打开串口失败：{str(e)}")
                return False

    def write_data(self, data: bytes, owner: str = "") -> bool:
        """
        写入数据到串口（带互斥锁）
        :param data: 要发送的字节数据
        :param owner: 操作发起者
        :return: 是否成功
        """
        if not self.serial_client or not self.serial_client.is_open:
            logger.error("串口未打开，无法写入数据")
            return False

        with self._serial_lock:
            # 检查占用者（非持续任务时允许临时切换，持续任务时拒绝）
            if self.is_running and self.current_owner != owner:
                logger.error(
                    f"串口被 {self.current_owner} 的持续任务占用，{owner} 无法写入"
                )
                return False

            try:
                self.serial_client.write(data)
                logger.debug(f"串口写入成功：{data.hex().upper()}")
                return True
            except Exception as e:
                logger.error(f"串口写入失败：{str(e)}")
                return False

    def read_data(self, size: int = 1000) -> Optional[str]:
        """
        从串口读取数据（带互斥锁）
        :param size: 读取字节数
        :return: 读取到的16进制字符串（None表示失败）
        """
        if not self.serial_client or not self.serial_client.is_open:
            logger.error("串口未打开，无法读取数据")
            return None

        with self._serial_lock:
            try:
                res = self.serial_client.read(size)
                hex_res = res.hex()
                logger.debug(f"串口读取到数据：{hex_res}")
                return hex_res
            except Exception as e:
                logger.error(f"串口读取失败：{str(e)}")
                return None

    def set_running_state(self, is_running: bool, owner: str = ""):
        """设置持续运行状态（如电源的读取线程）"""
        with self._serial_lock:
            self.is_running = is_running
            if is_running:
                self.current_owner = owner
            logger.info(
                f"串口持续运行状态：{is_running}，当前占用者：{self.current_owner}"
            )

    def close_serial(self, owner: str = "") -> bool:
        """
        关闭串口（仅占用者或强制关闭）
        :param owner: 操作发起者
        :return: 是否成功
        """
        with self._serial_lock:
            if not self.serial_client or not self.serial_client.is_open:
                return True

            # 检查权限：仅占用者可关闭，或强制关闭（owner为空）
            if self.current_owner != owner and owner != "":
                logger.error(f"{owner} 无权关闭 {self.current_owner} 占用的串口")
                return False

            try:
                self.serial_client.close()
                self.current_owner = None
                self.is_running = False
                logger.info(f"串口已关闭，原占用者：{owner}")
                return True
            except Exception as e:
                logger.error(f"关闭串口失败：{str(e)}")
                return False


# 创建全局串口管理器实例
serial_manager = SerialManager()
