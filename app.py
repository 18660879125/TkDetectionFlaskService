from application import create_app

if __name__ == "__main__":
    app, socketio = create_app()
    socketio.run(
        app, host="0.0.0.0", port=5005, debug=True, use_reloader=False, log_output=True
    )
