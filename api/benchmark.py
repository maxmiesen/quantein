from research_ui.server import WorkspaceHandler, benchmark


class handler(WorkspaceHandler):
    def do_POST(self):
        self.handle_json_post(lambda payload: benchmark(payload, hosted=True))
