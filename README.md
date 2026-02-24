# 检测系统设备接入服务

## 📖 项目简介

设备接入服务（Detection Device Service）是山东泰开检测有限公司开发的核心服务模块，用于统一管理和接入各类检测设备。本服务通过标准化的通信协议，实现了对多种工业设备的集中控制和数据采集。

## 📚 项目名单
dldq 电力电器组合互感器
hgq_1250 互感器 1250kV 综合计量平台
sxdky 陕西电科院
gzjly 贵州计量院
xmrl_1500 厦门日立 1500kV

## 🏗️ 项目架构



## 🔧 支持设备类型

### 1. 校验仪设备

- **汉测校验仪** 
- **丹迪克三相校验仪** 

### 2. 负载箱设备

- **汉测电压负载箱** 
- **汉测电流负载箱** 
- **丹迪克三相负载箱** 

### 3. 电源设备

- **丹迪克程控电源** 

### 4. PLC 控制设备

- **互感器1250 PLC**

- **安靠1000 PLC** 

- **电力电气 PLC** 

### 5. 专业检测设备

- **保定天威局放仪** 

- **温度控制系统**

## 🚀 核心特性

### 统一设备管理
- 通过 [ModbusRTUManager](file://c:\Users\chenxin\Desktop\project\detection-system-bs\detection-device-service\utils\modbus_rtu.py#L3-L42) 实现串口资源共享
- 支持多设备并发访问同一串口（如 COM1）
- 自动连接管理和异常恢复机制

### 实时通信
- 基于 WebSocket 的双向实时通信
- 设备状态实时推送
- 命令响应即时反馈

### 协议支持
- **Modbus RTU** 串口通信
- **Modbus TCP** 网络通信
- **TCP/IP** 自定义协议

## 📡 通信架构



## ⚙️ 部署说明
- Python 3.8+
- Flask-SocketIO
- pymodbus
- gevent

# 启动主服务
python app.py

# 启动独立设备服务
python ws/temperature/temp.py
python ws/plc/zt_plc.py


## 🔒 安全特性
- CORS 跨域访问控制
- 设备连接状态监控
- 异常自动恢复机制
- 日志记录与审计
## 📊 监控与维护
- 连接状态监控
- 实时设备连接状态
- 通信异常报警
- 自动重连机制
- 性能优化
- 连接池管理
- 资源复用
- 异步处理
## 📞 技术支持
山东泰开检测有限公司
- 电话: 400-XXX-XXXX
- 邮箱: support@taikai.com
- 官网: https://www.taikai.com

