import socket

# 全局配置
TARGET_IP = "192.168.1.253"
LISTEN_PORT = 1030  # 监听数据端口
SEND_PORT = 1031  # 发送指令端口
# 待发送的十六进制指令（空格分隔格式）
SEND_HEX_COMMAND = "21bb31014602"


def send_hex_command():
    """
    向指定端口发送十六进制指令
    """
    # 1. 处理十六进制字符串：去除空格，转换为二进制字节流
    hex_str = SEND_HEX_COMMAND.replace(" ", "")
    send_data = bytes.fromhex(hex_str)

    # 2. 创建发送用的TCP套接字
    send_socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    send_socket.settimeout(3)  # 设置连接/发送超时

    try:
        # 连接目标端口
        send_socket.connect((TARGET_IP, SEND_PORT))
        # 发送二进制指令
        send_socket.sendall(send_data)
        print(f"✅ 指令发送成功 | 目标地址：{TARGET_IP}:{SEND_PORT}")
        print(f"📤 发送原始十六进制：{SEND_HEX_COMMAND}")
        print(f"📤 发送二进制数据：{send_data}\n")
    except Exception as e:
        print(f"❌ 指令发送失败：{str(e)}")
        raise
    finally:
        # 发送完成后关闭套接字，释放资源
        send_socket.close()


def tcp_client_listen():
    """
    监听1030端口数据，解析为十六进制+ASCII格式
    """
    client_socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    client_socket.settimeout(3)  # 防止recv无限阻塞

    try:
        # 连接监听端口
        client_socket.connect((TARGET_IP, LISTEN_PORT))
        print(f"✅ 成功连接监听端口：{TARGET_IP}:{LISTEN_PORT}，开始接收数据...\n")

        while True:
            try:
                data = client_socket.recv(1024)
                # 判断连接是否被对端关闭
                if not data:
                    print("🔌 设备已主动断开连接")
                    break

                # 数据格式转换
                hex_compact = data.hex()
                try:
                    ascii_str = data.decode("ascii").strip()
                except UnicodeDecodeError:
                    ascii_str = "数据非标准ASCII格式"

                # 打印调试信息
                print("-" * 60)
                print(f"原始字节数据：{data}")
                print(f"16进制数据：{hex_compact}")
                print(f"解码后ASCII数据：{ascii_str}")
                print("-" * 60 + "\n")

            except socket.timeout:
                # 超时无数据，继续循环监听
                continue
            except Exception as e:
                print(f"⚠️ 数据读取异常：{str(e)}")
                break

    except Exception as e:
        print(f"❌ 连接监听端口失败：{str(e)}")
    finally:
        client_socket.close()
        print("🔌 监听套接字已关闭")


if __name__ == "__main__":
    # 执行流程：先发送指令 -> 再启动数据监听
    send_hex_command()
    tcp_client_listen()
