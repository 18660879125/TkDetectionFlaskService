from flask_socketio import Namespace, emit


class GzjlyNamespace(Namespace):
    def __init__(self, namespace):
        super().__init__(namespace)
        self.name = "贵州计量院电力互感器检定装置"
