from flask import Flask
from flask_socketio import SocketIO

# from .extensions import db  # 从扩展模块导入

from flask_sqlalchemy import SQLAlchemy
from utils.logger_config import setup_logger

# 创建全局唯一的 SQLAlchemy 实例
db = SQLAlchemy()

hgq1250_logger = setup_logger("hgq_1250")  # 全局日志器，名称与业务模块一致
xmrl1500_logger = setup_logger("xmrl_1500")
dldq_logger = setup_logger("dldq")
sxdky_logger = setup_logger("sxdky")

from project import register_namespaces

# 导入路由管理函数
# from application.routes import register_all_blueprints


def create_app():
    """应用工厂函数"""
    app = Flask(__name__)
    app.config["SECRET_KEY"] = "huKTkkS3fjZ8PJiD02jjtpNObGugQ2zCgkDm8qIriGY"

    # 数据库配置
    app.config["SQLALCHEMY_DATABASE_URI"] = (
        "mysql+pymysql://root:admin@localhost/tk_detection_experiment?charset=utf8mb4"
    )
    app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False  # 禁用信号追踪，节省内存
    app.config["SQLALCHEMY_ECHO"] = True  # 开发环境下可查看生成的SQL语句

    # 初始化扩展
    db.init_app(app)

    # 注册所有蓝图
    # register_all_blueprints(app)

    # 初始化 SocketIO
    socketio = SocketIO(app, cors_allowed_origins="*", async_mode="gevent")

    # 注册命名空间
    register_namespaces(socketio)

    return app, socketio
