from project.sxdky.sxdky_cam import video_bp


def register_all_blueprints(app):
    """注册所有蓝图"""
    app.register_blueprint(video_bp, url_prefix="/api")  # 添加前缀以避免路由冲突
