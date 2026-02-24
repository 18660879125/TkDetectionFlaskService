import struct

from sonyflake import Sonyflake
import time
from datetime import datetime, UTC

# ==================== 生产环境标准配置 ====================
# 1. 定义固定的起始时间（UTC时区，2020-01-01，项目上线后永不修改）
START_DATETIME = datetime(2020, 1, 1, tzinfo=UTC)
# 2. 机器ID(0~255)，分布式多实例部署时每个实例设置唯一值
MACHINE_ID = 1

# 初始化全局单例 Sonyflake 生成器（适配新版API）
sf = Sonyflake(start_time=START_DATETIME, machine_id=MACHINE_ID)


def generate_sonyflake_id() -> int:
    """
    生成Sonyflake分布式ID
    供 DeviceLog 模型主键默认值调用，对外接口保持不变
    """
    # 重试机制，保证ID稳定生成
    while True:
        try:
            sf_id = sf.next_id()
            if sf_id:
                return sf_id
        except Exception:
            # 发生异常时短暂休眠后重试，避免服务阻塞
            time.sleep(0.001)


def decimal_to_binary_big_endian(decimal_str):
    """
    将十进制字符串转换为二进制大端序数组，补齐到16位后分别倒置前8和后8

    Args:
        decimal_str (str): 十进制字符串

    Returns:
        list: 处理后的二进制数组
    """
    # 将十进制字符串转换为整数
    decimal_value = int(decimal_str)

    # 转换为二进制字符串（去掉'0b'前缀）
    binary_str = bin(decimal_value)[2:]

    # 补齐到16位
    binary_str = binary_str.zfill(16)

    # 确保不超过16位
    if len(binary_str) > 16:
        binary_str = binary_str[-16:]

    # 分割成前后两部分
    front_8 = binary_str[:8]
    back_8 = binary_str[8:]

    # 分别倒置前8位和后8位
    front_8_reversed = front_8[::-1]
    back_8_reversed = back_8[::-1]

    # 合并结果
    result_str = front_8_reversed + back_8_reversed

    # 转换为整数数组
    result_array = [int(bit) for bit in result_str]

    return result_array


def binary_to_decimal(binary_str):
    """
    将二进制字符串转换为十进制数值

    Args:
        self: 类实例对象
        binary_str (str): 二进制字符串，可能包含空格

    Returns:
        int: 转换后的十进制数值
    """
    binary_str = binary_str.replace(" ", "")
    decimal_value = int(binary_str, 2)  # 2进制转换为10进制
    return decimal_value


def convert_registers_to_float(registers):
    """
    将两个16位寄存器值转换为IEEE 754单精度浮点数

    Args:
        registers[0] (int): 高16位寄存器值
        registers[1] (int): 低16位寄存器值

    Returns:
        float: 转换后的浮点数值
    """
    # 组合两个16位寄存器为32位数据
    combined = (registers[0] << 16) | registers[1]
    # 转换为字节再解析为浮点数
    packed = struct.pack(">I", combined)  # >I表示大端序无符号整数
    ieee_float = struct.unpack(">f", packed)[0]  # >f表示大端序单精度浮点数
    return round(ieee_float, 2)


# 丹迪克 校验仪、负荷箱 指令
def get_ddk_current_load_command(data, device_address):
    current_load = data.get("load")
    power_factor = data.get("powerFactor")
    two_current = data.get("twoCurrent")

    # 验证必需参数
    if current_load is None:
        return (
            False,
            "电流负荷不能为空",
        )
    if power_factor is None:
        return (
            False,
            "功率因数不能为空",
        )
    if two_current is None:
        return (
            False,
            "二次电流不能为空",
        )
    if device_address is None:
        return (
            False,
            "设备地址不能为空",
        )

    # 验证二次电流值只能为 1 或 5
    if two_current not in ["1A", "5A"]:
        return (
            False,
            "二次电流值只能为 1A 或 5A",
        )

    # 验证功率因数值只能为 0.8 或 1.0
    if power_factor not in ["0.8", "1.0"]:
        return (
            False,
            "功率因数只能为 0.8 或 1.0",
        )

    # 验证负载值格式
    try:
        load_value = float(current_load)
    except ValueError:
        return (
            False,
            "电流负载值格式错误",
        )

    # 计算指令地址（根据实际协议调整） 地址为  66 06 00 10
    orderAddress = None
    if two_current == "5A" and power_factor == "0.8":
        orderAddress = device_address + "060011"
    elif two_current == "5A" and power_factor == "1.0":
        orderAddress = device_address + "060010"
    elif two_current == "1A" and power_factor == "0.8":
        orderAddress = device_address + "060012"
    elif two_current == "1A" and power_factor == "1.0":
        orderAddress = device_address + "060013"
    else:
        return (
            False,
            "不支持的二次电流和功率因数组合",
        )

    # 计算指令值
    orderValue = int(load_value * 100)
    hex_value = format(orderValue, "04X")
    loadOrder = get_ddk_load_order(orderAddress + hex_value)
    return True, loadOrder


def get_ddk_voltage_load_command(data, device_address):
    """
    生成电压负载箱指令
    :param data: 包含 load/powerFactor/twoVoltage 的字典
    :return: (是否成功, 指令/错误信息)
    """
    # 1. 提取并验证必需参数
    voltage_load = data.get("load")
    power_factor = data.get("powerFactor")
    two_voltage = data.get("twoVoltage")

    # 验证参数非空
    if voltage_load is None:
        return (False, "负载值不能为空")
    if power_factor is None:
        return (False, "功率因数不能为空")
    if two_voltage is None:
        return (False, "二次电压值不能为空")

    # 2. 定义二次电压单位映射表：将kV单位归一化为V单位（核心修正点）
    voltage_unit_map = {
        "100V": "100V",
        "100/3V": "100/3V",
        "100/√3V": "100/√3V",
        "0.1kV": "100V",
        "0.1/3kV": "100/3V",
        "0.1/√3kV": "100/√3V",
    }

    # 3. 验证二次电压合法性（支持V和kV单位）
    valid_voltages = list(voltage_unit_map.keys())
    if two_voltage not in valid_voltages:
        return (
            False,
            "二次电压值只能为 100V/100/3V/100/√3V 或 0.1kV/0.1/3kV/0.1/√3kV",
        )

    # 4. 归一化二次电压为V单位（关键：后续地址计算用归一化后的值）
    normalized_voltage = voltage_unit_map[two_voltage]

    # 5. 验证功率因数合法性
    if power_factor not in ["0.8", "1.0"]:
        return (False, "功率因数只能为 0.8 或 1.0")

    # 6. 验证并转换负载值格式
    try:
        load_value = float(voltage_load)
        # 可选：增加负载值范围校验（根据实际设备限制补充）
        if load_value < 0 or load_value > 999.99:
            return (False, "负载值超出范围（0~999.99）")
    except ValueError:
        return (False, "负载值格式错误，请输入数字（如 50.5、100）")

    # 7. 计算指令地址（使用归一化后的电压值，核心修正点）
    orderAddress = None
    if normalized_voltage == "100V" and power_factor == "1.0":
        orderAddress = device_address + "060000"
    elif normalized_voltage == "100V" and power_factor == "0.8":
        orderAddress = device_address + "060001"
    elif normalized_voltage == "100/√3V" and power_factor == "1.0":
        orderAddress = device_address + "060002"
    elif normalized_voltage == "100/√3V" and power_factor == "0.8":
        orderAddress = device_address + "060003"
    elif normalized_voltage == "100/3V" and power_factor == "1.0":
        orderAddress = device_address + "060004"
    elif normalized_voltage == "100/3V" and power_factor == "0.8":
        orderAddress = device_address + "060005"
    else:
        return (False, f"不支持的电压({two_voltage})和功率因数({power_factor})组合")

    # 8. 计算指令值（负载值×100后转4位16进制）
    orderValue = int(load_value * 100)
    hex_value = format(orderValue, "04X")  # 确保是4位大写16进制

    # 9. 生成最终负载箱指令
    loadOrder = get_ddk_load_order(orderAddress + hex_value)
    return True, loadOrder


# 丹迪克 负载箱 ，传递拼接好的字符串， 例如 66 06 0011 03E8 生成校验位，返回下发的指令，返回的是字节数据
def get_ddk_load_order(hex_string):
    """传入16进制字符串，返回CRC校验码字节"""
    # 将16进制字符串转换为字节
    data_bytes = bytearray.fromhex(hex_string)

    crc = 0xFFFF
    for byte in data_bytes:
        crc ^= byte
        for _ in range(8):
            if crc & 0x0001:
                crc >>= 1
                crc ^= 0xA001
            else:
                crc >>= 1

    # 返回CRC字节（大端序）
    crc_bytes = crc.to_bytes(2, byteorder="big")
    return bytearray.fromhex(hex_string) + crc_bytes


def calculate_crc16(data_bytes):
    """
    计算Modbus CRC16校验码
    :param data_bytes: 字节数组
    :return: CRC16校验码
    """
    crc = 0xFFFF
    for byte in data_bytes:
        crc ^= byte
        for _ in range(8):
            if crc & 0x0001:
                crc >>= 1
                crc ^= 0xA001
            else:
                crc >>= 1
    return crc


def modbus_crc16(hex_string, tag):
    """
    接收字符串转换为16进制字符串，生成modbus crc16并返回
    :param hex_string: 16进制字符串
    :param tag: True表示正序，False表示反序
    :return: 添加CRC校验码的16进制字符串
    """
    # 将16进制字符串转换为字节数组
    byte_array = bytes.fromhex(hex_string)

    # 计算CRC16校验码
    crc = calculate_crc16(byte_array)

    # 根据tag参数决定字节顺序
    if tag:
        # 正序: 低字节在前，高字节在后
        crc_hex = f"{crc & 0xFF:02X}{(crc >> 8) & 0xFF:02X}"
    else:
        # 反序: 高字节在前，低字节在后
        crc_hex = f"{(crc >> 8) & 0xFF:02X}{crc & 0xFF:02X}"

    # 返回原字符串加上CRC校验码
    return hex_string + crc_hex
