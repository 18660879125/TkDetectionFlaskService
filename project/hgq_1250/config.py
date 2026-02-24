# 设备连接配置
DEVICE_CONFIG = {
    "plc": {
        "host": "192.168.2.1",
        "port": 504,
        "timeout": 10,
        "read_interval": 1,
        "reg_addr": 1650,
        "reg_count": 100,
        "device_id": 1,
    },
    "temperature": {
        "host": "192.168.2.254",
        "port": 1030,
        "timeout": 3,
        "read_interval": 1,
        "device_id": 2,
    },
    "peak": {
        "host": "192.168.2.254",
        "port": 1031,
        "timeout": 3,
        "read_interval": 10,
        "device_id": 2,
    },
    "calibration": {
        "host": "192.168.2.253",
        "port": 1030,
        "timeout": 3,
        "read_interval": 1,
        "device_id": 2,
    },
    "load_box": {
        "host": "192.168.2.253",
        "port": 1031,
        "timeout": 3,
        "cmd_interval": 2,
        "device1_id": 2,
        "device2_id": 2,
        "device3_id": 2,
        "device4_id": 2,
        "device5_id": 2,
    },
}

# 温度传感器通道指令
CHANNEL_COMMANDS = [
    {"name": "channelOne", "command": "01031000000840CC"},
    {"name": "channelTwo", "command": "0103101000084109"},
    {"name": "channelThree", "command": "0103102000084106"},
    {"name": "channelFour", "command": "01031030000841C5"},
]

# 峰值表指令
PEAK_COMMAND = "FF030002000671D6"

# 校验仪电压映射
CAL_VOLTAGE_MAP = {"100V": "2", "100/3V": "3", "100/√3V": "4"}
