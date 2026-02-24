from datetime import datetime, timezone
import logging

from application import db
from typing import Optional, Dict

# 引入Sonyflake ID生成工具
from utils.index import generate_sonyflake_id

# 初始化日志器，用于打印数据库操作异常
logger = logging.getLogger(__name__)


# ==================== 设备日志模型 ====================
class DeviceLog(db.Model):
    __tablename__ = "detection_device_log"

    # 主键：Sonyflake 分布式ID
    device_log_id = db.Column(
        db.BigInteger, primary_key=True, default=generate_sonyflake_id
    )
    # 新增：互感器ID（必填）
    transformer_id = db.Column(db.BigInteger, nullable=False, index=True)
    # 设备ID（非必填，索引）
    device_id = db.Column(db.BigInteger, index=True)
    # 新增：试验模块（必填，如：误差手动/误差自动/耐压手动等）
    test_model = db.Column(db.String(20), nullable=False)
    # 日志类型枚举（仅保留 INFO/ORDER/ERROR）
    log_type = db.Column(
        db.Enum("INFO", "ORDER", "ERROR", name="log_type_enum"),
        nullable=False,
        default="INFO",
    )
    # 日志核心内容（必填）
    log_content = db.Column(db.Text, nullable=False)
    # 扩展日志消息
    log_msg = db.Column(db.Text, nullable=True)
    # 时间字段
    create_time = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    update_time = db.Column(
        db.DateTime,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )
    # 软删除标识
    del_flag = db.Column(db.CHAR(1), default="0", nullable=False)

    def __init__(
        self,
        # 新增必填字段
        transformer_id: int,
        test_model: str,
        # 原有字段
        log_content: str,
        log_type: str = "INFO",
        device_id: Optional[int] = None,
        log_msg: Optional[str] = None,
    ):
        """
        构造函数对齐表结构，补全新增必填字段
        :param transformer_id: 互感器ID（必填）
        :param test_model: 试验模块标识（必填）
        :param log_content: 日志核心内容（必填）
        """
        self.transformer_id = transformer_id
        self.test_model = test_model
        self.device_id = device_id
        self.log_content = log_content
        self.log_type = log_type
        self.log_msg = log_msg

    def to_dict(self):
        """模型转字典，补全所有业务字段，适配接口返回"""
        return {
            "device_log_id": self.device_log_id,
            "transformer_id": self.transformer_id,
            "device_id": self.device_id,
            "test_model": self.test_model,
            "log_type": self.log_type,
            "log_content": self.log_content,
            "log_msg": self.log_msg,
            "create_time": self.create_time.isoformat() if self.create_time else None,
            "update_time": self.update_time.isoformat() if self.update_time else None,
            "del_flag": self.del_flag,
        }


# ==================== 日志入库工具函数 ====================
def create_device_error_log(
    transformer_id: Optional[int] = None,
    device_id: Optional[int] = None,
    log_content: Optional[Dict] = None,
    test_model: str = "误差试验",
    log_msg: str = "设备指令下发成功",
):

    try:
        device_log = DeviceLog(
            transformer_id=transformer_id,
            test_model=test_model,
            device_id=device_id,
            log_content=log_content,
            log_type="ERROR",
            log_msg=log_msg,
        )
        db.session.add(device_log)
        db.session.commit()
        logger.info(f"错误日志写入成功，互感器ID：{transformer_id}")
    except Exception as e:
        db.session.rollback()
        logger.error(f"错误日志入库异常：{str(e)}", exc_info=True)


def create_device_info_log(
    transformer_id: Optional[int] = None,
    device_id: Optional[int] = None,
    log_content: Optional[Dict] = None,
    test_model: str = "误差试验",
    log_msg: str = "设备指令下发成功",
):

    try:
        device_log = DeviceLog(
            transformer_id=transformer_id,
            test_model=test_model,
            device_id=device_id,
            log_content=log_content,
            log_type="INFO",
            log_msg=log_msg,
        )
        db.session.add(device_log)
        db.session.commit()
        logger.info(f"普通日志写入成功，互感器ID：{transformer_id}")
    except Exception as e:
        db.session.rollback()
        logger.error(f"信息日志入库异常：{str(e)}", exc_info=True)


def create_device_order_log(
    data: Optional[Dict] = None,
    message: str = "设备指令下发成功",
    log_msg: Optional[str] = None,
):
    """专用指令日志，log_type 使用枚举值 ORDER，贴合业务定义"""
    if not isinstance(data, dict):
        logger.warning("指令日志写入失败：data参数格式非法，非字典类型")
        return

    # 提取并校验必填字段
    transformer_id = data.get("transformerId")
    test_model = data.get("testModel")
    device_id = data.get("deviceId")

    if not transformer_id:
        logger.warning("指令日志写入失败：未获取到有效 transformerId（互感器ID）")
        return
    if not test_model:
        logger.warning("指令日志写入失败：未获取到有效 testModel（试验模块）")
        return

    # 指令内容：优先取param字段，无则使用默认文案
    log_content = data.get("param") or "无指令参数"
    try:
        device_log = DeviceLog(
            transformer_id=transformer_id,
            test_model=test_model,
            device_id=device_id,
            log_content=log_content,
            log_type="ORDER",  # 使用专用枚举类型
            log_msg=log_msg or message,
        )
        db.session.add(device_log)
        db.session.commit()
        logger.info(f"指令日志写入成功，互感器ID：{transformer_id}")
    except Exception as e:
        db.session.rollback()
        logger.error(f"指令日志入库异常：{str(e)}", exc_info=True)
