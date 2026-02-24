# # 新增：Windows下的WebRTC流控制逻辑（集成到你的设备模块）
# import requests
# import json
# from flask import Blueprint, request, jsonify
# from application import sxdky_logger
# from db.device_log import create_device_error_log, create_device_order_log

# # 1. ZLMediaKit配置（Windows本地地址，端口和config.ini一致）
# ZLM_SERVER = "http://127.0.0.1:8080"  # Windows本地启动的ZLMediaKit
# ZLM_API_KEY = "035c73f7-bb6b-4889-a71d-5982e73712a5"  # 和config.ini中apiSecret一致

# # 2. 设备ID与RTSP地址映射（建议存数据库，Windows路径无特殊限制）
# DEVICE_RTSP_MAP = {
#     "camer": "rtsp://admin:123456@192.168.1.100:554/stream1",  # 隔离开关摄像头
# }

# DEVICE_LIST = [
#     {
#         "device_name": "隔开关摄像头",
#         "device_id": "calibration_01",
#         "rtsp_url": "rtsp://admin:123456@192.168.1.100:554/stream1",  # 摄像头RTSP地址
#     },
#     {
#         "device_id": "接地开关摄像头",
#         "rtsp_url": "rtsp://admin:123456@192.168.1.101:554/stream1",  # 摄像头RTSP地址
#     },
# ]


# # 3. 创建蓝图（集成到你的Flask应用）
# video_bp = Blueprint("video", __name__)


# @video_bp.route("/webrtc/start>", methods=["POST"])
# def start_webrtc_stream():
#     """启动设备RTSP转WebRTC流"""

#     try:
#         zlm_params = {
#             "api": "addStreamProxy",
#             "secret": ZLM_API_KEY,
#             # "streamPath": f"/rtsp/{device_id}",  # 流标识（和设备ID绑定）
#             # "srcUrl": rtsp_url,
#             "rtspTransport": "tcp",  # Windows下TCP更稳定
#             "enableHls": 0,
#             "enableRtmp": 0,
#             "enableWebrtc": 1,
#         }
#         # Windows下requests调用本地ZLMediaKit
#         response = requests.get(
#             f"{ZLM_SERVER}/index/api", params=zlm_params, timeout=10
#         )
#         res_data = response.json()

#         if res_data.get("code") != 0:
#             error_msg = f"ZLMediaKit拉流失败：{res_data.get('msg')}"
#             sxdky_logger.error(error_msg)
#             create_device_error_log(
#                 # device_id=device_id,
#                 log_content={
#                     # "device_id": device_id,
#                     # "rtsp_url": rtsp_url,
#                     "zlm_res": res_data,
#                 },
#                 test_model="实时监控",
#                 log_msg=error_msg,
#             )
#             return jsonify({"message": error_msg}), 500

#         # 4. 生成Windows下的WebRTC播放地址（本地/局域网访问）
#         # 若前端在其他机器访问，需替换为Windows服务器的局域网IP（如192.168.1.200）
#         server_ip = "127.0.0.1"  # 本地测试用，局域网访问改为服务器IP
#         webrtc_url = f"ws://{server_ip}:8080/webrtc/rtsp/.webrtc"

#         # 5. 写入成功日志
#         create_device_order_log(
#             data={

#                 "testModel": "实时监控",
#                 "deviceId": 111,
#                 # "param": {"rtsp_url": , "webrtc_url": },
#             },
#             message="WebRTC实时流启动成功",
#             log_msg=f"设备RTSP转WebRTC成功（Windows），播放地址：",
#         )

#         return jsonify(
#             {
#                 "message": "WebRTC流启动成功",
#                 "data": {
#                     "device_id": ,
#                     "webrtc_url": webrtc_url,
#                     "delay": "200-500ms",
#                 },
#             }
#         )

#     except requests.exceptions.ConnectionError:
#         error_msg = "ZLMediaKit未启动或端口被占用，请检查MediaServer.exe是否运行"
#         sxdky_logger.error(error_msg)
#         create_device_error_log(
#             device_id=,
#             log_content={"device_id":, "rtsp_url": rtsp_url},
#             test_model="实时监控",
#             log_msg=error_msg,
#         )
#         return jsonify({"message": error_msg}), 503
#     except Exception as e:
#         error_msg = f"启动WebRTC流异常：{str(e)}"
#         sxdky_logger.error(error_msg, exc_info=True)
#         create_device_error_log(
#             device_id=,
#             log_content={"device_id": , "rtsp_url": rtsp_url},
#             test_model="实时监控",
#             log_msg=error_msg,
#         )
#         return jsonify({"message": error_msg}), 500


# @video_bp.route("/webrtc/stop", methods=["POST"])
# def stop_webrtc_stream():
#     """停止设备RTSP转WebRTC流"""
#     try:
#         zlm_params = {
#             "api": "delStreamProxy",
#             "secret": ZLM_API_KEY,
#             "streamPath": f"/rtsp/",
#         }
#         response = requests.get(
#             f"{ZLM_SERVER}/index/api", params=zlm_params, timeout=10
#         )
#         res_data = response.json()

#         if res_data.get("code") == 0:
#             sxdky_logger.info(f"设备WebRTC流已停止（Windows）")
#             return jsonify({"message": "WebRTC流停止成功"})
#         else:
#             error_msg = f"停止流失败：{res_data.get('msg')}"
#             sxdky_logger.error(error_msg)
#             return jsonify({"message": error_msg}), 500
#     except Exception as e:
#         error_msg = f"停止WebRTC流异常：{str(e)}"
#         sxdky_logger.error(error_msg)
#         return jsonify({"message": error_msg}), 500
